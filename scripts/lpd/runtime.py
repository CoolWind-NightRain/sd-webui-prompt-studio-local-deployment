"""模型运行时：目录解析、加载/卸载、推理、下载。"""
import os
import glob
import threading
import time
from collections import OrderedDict

from . import config, paths, registry


class LpdError(Exception):
    pass


# ---------------------------------------------------------------------------
# 懒加载 torch / transformers
# ---------------------------------------------------------------------------
_TORCH = None


def torch():
    global _TORCH
    if _TORCH is None:
        try:
            import torch as _t
        except Exception as e:  # pragma: no cover
            raise LpdError(f'torch 不可用：{e}')
        _TORCH = _t
    return _TORCH


def _free_vram_bytes():
    try:
        t = torch()
        if not t.cuda.is_available():
            return 0
        free, _total = t.cuda.mem_get_info()
        return int(free)
    except Exception:
        return 0


# ---------------------------------------------------------------------------
# 目录解析
# ---------------------------------------------------------------------------
WEIGHT_NAMES = ('pytorch_model.bin', 'model.safetensors',
                'pytorch_model.bin.index.json', 'model.safetensors.index.json')


def _has_weights(path):
    if not path:
        return False
    if os.path.isfile(path):
        return path.lower().endswith('.gguf')
    if not os.path.isdir(path):
        return False
    for name in WEIGHT_NAMES:
        if os.path.isfile(os.path.join(path, name)):
            return True
    return bool(glob.glob(os.path.join(path, '*.safetensors')) or glob.glob(os.path.join(path, '*.bin'))
                or glob.glob(os.path.join(path, '*.gguf')))


def _dir_names(asset):
    names = [asset['repo'].split('/')[-1]]
    for n in asset.get('local_names') or []:
        if n not in names:
            names.append(n)
    if asset.get('target_dir') and asset['target_dir'] not in names:
        names.insert(0, asset['target_dir'])
    return names


def asset_dest(asset):
    """该资产的下载目标目录（一律落在本扩展 models/ 下，扩展升级不受影响）。"""
    if asset.get('local_only') and asset.get('dir'):
        return asset['dir']
    name = asset.get('target_dir') or asset['repo'].split('/')[-1]
    return os.path.join(config.models_dir(), name)


def _gguf_candidates(asset, md):
    out = []
    names = _dir_names(asset)
    fname = asset.get('file')
    if fname:
        for name in names:
            out.append(os.path.join(md, name, fname))
        out.append(os.path.join(md, fname))
    for name in names:
        d = os.path.join(md, name)
        if os.path.isdir(d):
            out.extend(sorted(glob.glob(os.path.join(d, '*.gguf'))))
    out.extend(sorted(glob.glob(os.path.join(md, '*.gguf'))))
    return out


def _expand_snapshots(path):
    """HF 缓存布局（<dir>/snapshots/<rev>/）展开成真正可加载的目录；普通目录原样返回。"""
    snaps = os.path.join(path, 'snapshots')
    if os.path.isdir(snaps):
        out = [os.path.join(snaps, s) for s in sorted(os.listdir(snaps), reverse=True)
               if os.path.isdir(os.path.join(snaps, s))]
        if out:
            return out
    return [path]


def local_candidates(asset):
    """返回该资产可能的本地路径（目录或 .gguf 文件），按优先级排序：
    1) 搜索目录下与仓库/目标目录同名的目录
    2) 该仓库的 HF 缓存快照（models--org--name/snapshots/*）
    3) local_names 里的备用目录（例如 many-to-one 顶替 many-to-many）
    """
    if asset.get('local_only') and asset.get('path'):
        p = asset['path']
        return [p] if os.path.exists(p) else []
    repo_name = asset['repo'].split('/')[-1]
    names = _dir_names(asset)
    is_gguf = asset.get('engine') == 'gguf'

    ordered = []
    for md in config.search_dirs():
        if is_gguf:
            ordered.extend(_gguf_candidates(asset, md))
        ordered.append(os.path.join(md, repo_name))
        snapshots = os.path.join(md, 'models--' + asset['repo'].replace('/', '--'), 'snapshots')
        if os.path.isdir(snapshots):
            for snap in sorted(os.listdir(snapshots), reverse=True):
                ordered.append(os.path.join(snapshots, snap))
        for name in names:
            if name == repo_name:
                continue
            ordered.append(os.path.join(md, name))
            alt = os.path.join(md, 'models--' + name.replace('_', '--'), 'snapshots')
            if os.path.isdir(alt):
                for snap in sorted(os.listdir(alt), reverse=True):
                    ordered.append(os.path.join(alt, snap))

    res = []
    for p in ordered:
        for real in _expand_snapshots(p):
            if real in res:
                continue
            if is_gguf and os.path.isfile(real) and real.lower().endswith('.gguf'):
                res.append(real)
            elif os.path.isdir(real) and (os.path.isfile(os.path.join(real, 'config.json'))
                                          or os.path.isfile(os.path.join(real, 'chat_template.jinja'))
                                          or glob.glob(os.path.join(real, '*.gguf'))):
                res.append(real)
    return res


def resolve_path(asset):
    """返回 (可加载路径, 是否本地)。本地找不到就返回 HF 仓库 id（联网下载）。"""
    cands = local_candidates(asset)
    for p in cands:
        if _has_weights(p):
            return p, True
    return asset['repo'], False


def asset_state(asset_id):
    asset = registry.get_asset(asset_id)
    if not asset:
        return None
    cands = local_candidates(asset)
    ready = any(_has_weights(p) for p in cands)
    return {
        'id': asset['id'],
        'label': asset['label'],
        'repo': asset['repo'],
        'size_mb': asset.get('size_mb', 0),
        'recommend': bool(asset.get('recommend')),
        'engine': asset['engine'],
        'ready': ready,
        'paths': cands[:4],
        'loaded': asset['repo'] in _LOADED,
    }


def all_asset_states():
    return [asset_state(a['id']) for a in registry.all_assets()]


# ---------------------------------------------------------------------------
# 加载 / 卸载
# ---------------------------------------------------------------------------
_LOADED = OrderedDict()  # repo -> entry
_LOCK = threading.RLock()


def _pick_device(asset):
    t = torch()
    want = config.device()
    if want == 'cpu':
        return 'cpu', t.float32
    if want == 'cuda':
        if not t.cuda.is_available():
            raise LpdError('config.json 指定了 device=cuda，但当前环境没有可用 CUDA。')
        return 'cuda', t.float16 if config.dtype() in ('auto', 'float16') else t.float32
    # auto
    if t.cuda.is_available():
        need = int(asset.get('size_mb', 1000)) * 1024 * 1024 * 0.62
        vram_mb = int(asset.get('vram_mb', 0) or 0)
        if vram_mb:
            need = max(need, vram_mb * 1024 * 1024)
        free = _free_vram_bytes()
        if free > need * 1.25:
            dtype = t.float16 if config.dtype() in ('auto', 'float16') else t.float32
            return 'cuda', dtype
    return 'cpu', t.float32


def _load_tokenizer(engine, path, asset):
    from transformers import AutoTokenizer
    if engine == 'mbart50':
        from transformers import MBart50TokenizerFast
        tok_files = []
        if os.path.isdir(path):
            tok_files.append(os.path.join(path, 'tokenizer.json'))
        for md in config.search_dirs():
            tok_files.append(os.path.join(md, 'tokenizer_mbart50.json'))
            for name in _dir_names(asset):
                tok_files.append(os.path.join(md, name, 'tokenizer.json'))
        seen = set()
        for tf in tok_files:
            if not tf or tf in seen or not os.path.isfile(tf):
                continue
            seen.add(tf)
            try:
                return MBart50TokenizerFast.from_pretrained(path, tokenizer_file=tf)
            except Exception as e:
                print(f'[lpd] tokenizer_file={tf} 加载失败，继续尝试：{e}')
        return MBart50TokenizerFast.from_pretrained(path)

    if engine == 'nllb200':
        try:
            from transformers import NllbTokenizerFast
            return NllbTokenizerFast.from_pretrained(path)
        except Exception:
            return AutoTokenizer.from_pretrained(path)

    if engine == 'm2m100':
        try:
            from transformers import M2M100Tokenizer
            return M2M100Tokenizer.from_pretrained(path)
        except Exception:
            return AutoTokenizer.from_pretrained(path)

    return AutoTokenizer.from_pretrained(path)


def _load_model(engine, path, device, dtype):
    from transformers import AutoModelForSeq2SeqLM
    kw = {'low_cpu_mem_usage': True}
    try:
        model = AutoModelForSeq2SeqLM.from_pretrained(path, dtype=dtype, **kw)
    except TypeError:
        model = AutoModelForSeq2SeqLM.from_pretrained(path, torch_dtype=dtype, **kw)
    except Exception:
        model = AutoModelForSeq2SeqLM.from_pretrained(path, **kw)
    model.eval()
    if device != 'cpu':
        model.to(device)
    return model


def _build(asset):
    if asset.get('engine') == 'gguf':
        return _build_gguf(asset)
    if asset.get('engine') == 'hf_causal':
        return _build_causal(asset)
    return _build_seq2seq(asset)


def _build_seq2seq(asset):
    path, is_local = resolve_path(asset)
    if not is_local:
        print(f'[lpd] 本地未找到 {asset["repo"]}，将从 Hugging Face 在线加载（体积较大，注意网络）')
    device, dtype = _pick_device(asset)
    t0 = time.time()
    print(f'[lpd] 加载 {asset["repo"]} | path={path} | device={device} | dtype={dtype}')
    tok = _load_tokenizer(asset['engine'], path, asset)
    model = _load_model(asset['engine'], path, device, dtype)
    entry = {
        'repo': asset['repo'],
        'asset_id': asset['id'],
        'engine': asset['engine'],
        'path': path,
        'device': device,
        'dtype': str(dtype).replace('torch.', ''),
        'tokenizer': tok,
        'model': model,
        'max_len': 1024 if asset['engine'] in ('mbart50', 'nllb200', 'm2m100') else 512,
        'loaded_at': time.time(),
        'load_seconds': round(time.time() - t0, 2),
    }
    print(f'[lpd] 完成 {asset["repo"]} 加载，用时 {entry["load_seconds"]}s')
    return entry


def _causal_dtype():
    t = torch()
    if config.dtype() == 'float32':
        return t.float32
    if t.cuda.is_available():
        try:
            if t.cuda.is_bf16_supported():
                return t.bfloat16
        except Exception:
            pass
        return t.float16
    return t.float32


def _from_pretrained(cls, path, **kw):
    try:
        return cls.from_pretrained(path, dtype=kw['dtype'], **{k: v for k, v in kw.items() if k != 'dtype'})
    except TypeError:
        return cls.from_pretrained(path, torch_dtype=kw['dtype'], **{k: v for k, v in kw.items() if k != 'dtype'})


def _has_compressed_tensors():
    try:
        import compressed_tensors  # noqa: F401
        return True
    except Exception:
        return False


def _causal_tokenizer(cls, path):
    """尽量用修好正则的 tokenizer（新版 transformers 对 Hunyuan/Qwen 词表有警告）。"""
    for kwargs in ({'fix_mistral_regex': True}, {}):
        try:
            return cls.from_pretrained(path, **kwargs)
        except Exception as e:
            last = e
    raise last


def _apply_fp8_scales(model, path, dtype):
    """compressed-tensors 缺席时，手工把 FP8 权重乘回 weight_scale（否则数值全是放大的垃圾）。"""
    from safetensors import safe_open
    files = sorted(glob.glob(os.path.join(path, '*.safetensors')))
    if not files:
        return 0
    scales = {}
    for f in files:
        try:
            with safe_open(f, framework='pt', device='cpu') as sf:
                for k in sf.keys():
                    if k.endswith('.weight_scale'):
                        scales[k[:-len('_scale')]] = sf.get_tensor(k).float().reshape(-1)[:1]
        except Exception as e:
            print(f'[lpd] 读取 {os.path.basename(f)} 的量化尺度失败：{type(e).__name__}: {e}')
    params = dict(model.named_parameters())
    applied = 0
    for wname, scale in scales.items():
        p = params.get(wname)
        if p is None:
            continue
        try:
            p.data = (p.data.float() * scale.to(p.data.device)).to(dtype)
            applied += 1
        except Exception as e:
            print(f'[lpd] 反量化 {wname} 失败：{type(e).__name__}: {e}')
    print(f'[lpd] 反量化完成：{applied}/{len(scales)} 个 FP8 线性层'
          f'{"（有窗口未匹配，请检查权重命名）" if applied != len(scales) else ""}')
    return applied


def _build_causal(asset):
    """指令式因果语言模型（如腾讯 Hy-MT3-FP8），用 transformers 在显卡/CPU 上跑。"""
    from transformers import AutoConfig, AutoTokenizer, AutoModelForCausalLM
    import transformers.utils.logging as hf_logging
    path, is_local = resolve_path(asset)
    if not is_local:
        raise LpdError(f'模型未下载：{asset["label"]}')
    device, _ = _pick_device(asset)
    dtype = _causal_dtype() if device != 'cpu' else torch().float32
    t0 = time.time()
    print(f'[lpd] 加载 {asset["repo"]} | path={path} | device={device} | dtype={dtype}')
    tok = _causal_tokenizer(AutoTokenizer, path)
    if tok.pad_token is None:
        tok.pad_token = tok.eos_token
    tok.padding_side = 'left'
    cfg = AutoConfig.from_pretrained(path)
    qc = getattr(cfg, 'quantization_config', None)
    dequant = bool(qc) and not _has_compressed_tensors()
    if dequant:
        print('[lpd] 未安装 compressed-tensors，按反量化方式读取 FP8 权重（等价 bf16 精度）')
        try:
            del cfg.quantization_config
        except Exception:
            cfg.quantization_config = None
        cfg.torch_dtype = 'bfloat16' if dtype == torch().bfloat16 else 'float16'
    kw = {'low_cpu_mem_usage': True}
    if device != 'cpu':
        kw['device_map'] = device
    old_verbosity = hf_logging.get_verbosity()
    try:
        hf_logging.set_verbosity_error()
        model = _from_pretrained(AutoModelForCausalLM, path, config=cfg, dtype=dtype, **kw)
    except Exception as e:
        if dequant:
            print(f'[lpd] 反量化加载失败（{type(e).__name__}: {e}），可选安装：pip install compressed-tensors')
        raise
    finally:
        hf_logging.set_verbosity(old_verbosity)
    model.eval()
    if dequant:
        _apply_fp8_scales(model, path, dtype)
    t1 = time.time()
    if device != 'cpu':
        try:
            model.to(device)
        except Exception:
            pass
    return {
        'repo': asset['repo'],
        'asset_id': asset['id'],
        'engine': 'hf_causal',
        'path': path,
        'device': str(getattr(model, 'device', device)),
        'dtype': str(dtype).replace('torch.', ''),
        'tokenizer': tok,
        'model': model,
        'max_len': 1024,
        'loaded_at': time.time(),
        'load_seconds': round(time.time() - t0, 2),
    }


def _build_gguf(asset):
    """GGUF 权重，用 llama-cpp-python 跑（装了 CUDA 版会自动吃显卡）。"""
    path, is_local = resolve_path(asset)
    if not is_local:
        raise LpdError(f'模型未下载：{asset["label"]}')
    try:
        import llama_cpp
    except Exception as e:
        raise LpdError(
            'GGUF 引擎需要 llama-cpp-python。安装：'
            'pip install llama-cpp-python --extra-index-url https://abetlen.github.io/llama-cpp-python/whl/cpu'
            f'（当前环境导入失败：{type(e).__name__}: {e}）'
        )
    t0 = time.time()
    n_threads = max(1, (os.cpu_count() or 4) - 1)
    kw = dict(model_path=path, n_ctx=int(asset.get('n_ctx', 2048)), n_threads=n_threads,
              n_batch=256, verbose=False)
    gpu_layers = 0
    try:
        if llama_cpp.llama_supports_gpu_offload():
            gpu_layers = int(asset.get('n_gpu_layers', -1))
            kw['n_gpu_layers'] = gpu_layers
    except Exception:
        pass
    print(f'[lpd] 加载 GGUF {os.path.basename(path)} | gpu_layers={gpu_layers} | threads={n_threads}')
    llm = llama_cpp.Llama(**kw)
    return {
        'repo': asset['repo'],
        'asset_id': asset['id'],
        'engine': 'gguf',
        'path': path,
        'device': 'gpu(%d 层)' % gpu_layers if gpu_layers else 'cpu',
        'dtype': 'gguf',
        'tokenizer': None,
        'model': llm,
        'chat_template': _gguf_chat_template(llm),
        'max_len': int(asset.get('n_ctx', 2048)),
        'loaded_at': time.time(),
        'load_seconds': round(time.time() - t0, 2),
    }


_HY_BOS = '<｜hy_begin▁of▁sentence｜>'
_HY_USER = '<｜hy_User｜>'
_HY_ASSISTANT = '<｜hy_Assistant｜>'
_HY_EOS = '<｜hy_place▁holder▁no▁2｜>'


def _hymt_raw_prompt(text):
    return f'{_HY_BOS}{_HY_USER}{text}{_HY_ASSISTANT}'


_THINK_MARKS = ('Final Answer:', 'Final answer:', '**Final', '译文：', '译文:')


def _strip_thinking(text):
    """去掉 Qwen 之类思考模型吐出的 `Thinking Process: ...` 前言。"""
    out = text or ''
    if '<think' in out:
        while '<｜end▁of▁thinking｜>' in out:
            head, out = out.split('<｜end▁of▁thinking｜>', 1)
            if '<think' in head:
                out = out.lstrip('\n')
                continue
            out = head + out
            break
        out = out.replace(' thinking', '').replace('<｜end▁of▁thinking｜>', '')
    if out.lstrip().lower().startswith(('thinking process', 'reasoning:')):
        idx = -1
        for mark in _THINK_MARKS:
            pos = out.rfind(mark)
            if pos > idx:
                idx = pos
        if idx >= 0:
            mark = next((m for m in _THINK_MARKS if out.rfind(m) == idx), '')
            out = out[idx + len(mark):]
        else:
            # 找不到明确结尾就退化成最后一段非空行
            blocks = [b for b in out.split('\n\n') if b.strip()]
            out = blocks[-1] if blocks else out
    return out


def _clean_output(text):
    out = _strip_thinking(text or '').strip()
    # 有些 GGUF 会把角色/结束标记一起吐出来（如 7B 的 <｜hy_Assistant｜>），从标记处截断
    for marker in ('<｜hy', '<|hy', '<|endoftext|>', '<|im_end|>', '</s>', '<s>'):
        if marker in out:
            out = out.split(marker)[0]
    out = out.strip().strip('"\'“”‘’')
    for prefix in ('译文：', '译文:', '翻译：', '翻译:', 'Translation:', 'translation:'):
        if out.startswith(prefix):
            out = out[len(prefix):].strip()
    return out


def _generate_causal(entry, prompts):
    t = torch()
    tok, model = entry['tokenizer'], entry['model']
    texts = []
    for p in prompts:
        try:
            texts.append(tok.apply_chat_template([{'role': 'user', 'content': p}],
                                                 tokenize=False, add_generation_prompt=True))
        except Exception:
            texts.append(_hymt_raw_prompt(p))
    enc = tok(texts, return_tensors='pt', padding=True, truncation=True, max_length=entry['max_len'])
    for bad in ('token_type_ids', 'position_ids'):
        enc.pop(bad, None)
    try:
        enc = enc.to(model.device)
    except Exception:
        pass
    limit = min(config.max_new_tokens(), 400)
    kwargs = {'max_new_tokens': limit, 'do_sample': False, 'num_beams': 1}
    if tok.pad_token_id is not None:
        kwargs['pad_token_id'] = tok.pad_token_id
    with t.no_grad():
        out = model.generate(**enc, **kwargs)
    gen = out[:, enc['input_ids'].shape[1]:]
    return [_clean_output(s) for s in tok.batch_decode(gen, skip_special_tokens=True)]


def _gguf_chat_template(llm):
    """llama-cpp 没有 .chat_template 属性，模板在 metadata['tokenizer.chat_template']。"""
    meta = getattr(llm, 'metadata', None) or {}
    try:
        tpl = meta.get('tokenizer.chat_template')
    except Exception:
        return None
    return tpl if isinstance(tpl, str) and tpl.strip() else None


def _render_gguf_prompt(llm, text):
    """用 GGUF 自带的 jinja 模板手渲 prompt，才能关掉思考模式（llama-cpp 不透传模板参数）。"""
    tpl = _gguf_chat_template(llm)
    if not tpl:
        return None
    try:
        from jinja2.sandbox import ImmutableSandboxedEnvironment
    except Exception:
        return None
    disable_thinking = bool(config.get('gguf_disable_thinking', True))
    try:
        env = ImmutableSandboxedEnvironment(trim_blocks=True, lstrip_blocks=True)
        env.globals['raise_exception'] = lambda msg: (_ for _ in ()).throw(RuntimeError(msg))
        t = env.from_string(tpl)
        msgs = [{'role': 'user', 'content': text}]
        kwargs = {'messages': msgs, 'add_generation_prompt': True,
                  'bos_token': '', 'eos_token': '',
                  'enable_thinking': not disable_thinking}
        try:
            return t.render(**kwargs)
        except Exception:
            kwargs.pop('enable_thinking', None)
            return t.render(**kwargs)
    except Exception:
        return None


def _generate_gguf(entry, prompts):
    llm = entry['model']
    limit = min(config.max_new_tokens(), 400)
    has_tpl = bool(entry.get('chat_template'))
    stops = [_HY_EOS, '<｜hy_place▁holder▁no▁2｜>', '<｜hy_Assistant｜>', '<｜hy_User｜>',
             '<|im_end|>', '<|endoftext|>', '<|eot_id|>', '<|end|>', '</s>']
    results = []
    for p in prompts:
        rendered = _render_gguf_prompt(llm, p) if has_tpl else None
        if rendered:
            resp = llm(rendered, max_tokens=limit, temperature=0.0, echo=False, stop=stops)
            results.append(_clean_output(resp['choices'][0]['text']))
            continue
        try:
            if has_tpl:
                resp = llm.create_chat_completion(messages=[{'role': 'user', 'content': p}],
                                                  max_tokens=limit, temperature=0.0)
                results.append(_clean_output(resp['choices'][0]['message']['content']))
                continue
        except Exception:
            pass
        resp = llm(_hymt_raw_prompt(p), max_tokens=limit, temperature=0.0, echo=False,
                   stop=[_HY_EOS, '<｜hy_place▁holder▁no▁2｜>', '<｜hy_Assistant｜>', '<｜hy_User｜>', '\n\n'])
        results.append(_clean_output(resp['choices'][0]['text']))
    return results


def pick_asset_id(info):
    """按 assets 列表顺序挑第一个已就绪的资产；都没就绪就返回第一个（给报错用）。"""
    ids = info.get('assets') or ([info['asset']] if info.get('asset') else [])
    for aid in ids:
        st = asset_state(aid)
        if st and st['ready']:
            return aid
    return ids[0] if ids else None


def _drop_entry(entry):
    model = entry.get('model')
    try:
        if entry.get('engine') == 'gguf' and model is not None and hasattr(model, 'close'):
            model.close()
            # llama.cpp 的 __del__ 会再调一次 close()，对已关闭的 ctx 直接抛 TypeError；置空实例方法即可
            model.close = lambda *a, **k: None
    except Exception:
        pass
    for key in ('model', 'tokenizer'):
        try:
            entry.pop(key, None)
        except Exception:
            pass


def _evict_one():
    if not _LOADED:
        return
    repo, entry = _LOADED.popitem(last=False)
    print(f'[lpd] 卸载 {repo}（LRU）')
    _drop_entry(entry)
    try:
        if torch().cuda.is_available():
            torch().cuda.empty_cache()
    except Exception:
        pass


def load_asset(asset_id):
    asset = registry.get_asset(asset_id)
    if not asset:
        raise LpdError(f'未知模型：{asset_id}')
    with _LOCK:
        repo = asset['repo']
        if repo in _LOADED:
            _LOADED.move_to_end(repo)
            return _LOADED[repo]
        while len(_LOADED) >= config.max_loaded_models():
            _evict_one()
        if not any(_has_weights(p) for p in local_candidates(asset)) and not config.get('allow_online_load', False):
            raise LpdError(
                f'模型未下载：{asset["label"]}。'
                f'请到 设置 → 本地翻译模型部署 面板，选择该模型并点击「下载 / 校验」'
                f'（模型目录：{config.models_dir()}）。'
            )
        entry = _build(asset)
        _LOADED[repo] = entry
        return entry


def unload(repo=None):
    with _LOCK:
        if repo:
            if repo in _LOADED:
                _drop_entry(_LOADED.pop(repo))
        else:
            while _LOADED:
                _drop_entry(_LOADED.popitem()[1])
        try:
            if torch().cuda.is_available():
                torch().cuda.empty_cache()
        except Exception:
            pass
    return loaded_info()


def loaded_info():
    return [{
        'repo': e['repo'],
        'asset_id': e['asset_id'],
        'device': e['device'],
        'dtype': e['dtype'],
        'path': e['path'],
        'load_seconds': e.get('load_seconds'),
    } for e in _LOADED.values()]


# ---------------------------------------------------------------------------
# 空闲自动卸载（config.unload_after_seconds > 0 时启用）
# ---------------------------------------------------------------------------
_IDLE = {'last': 0.0, 'thread': None}


def touch():
    _IDLE['last'] = time.time()
    if _IDLE['thread'] is not None:
        return
    try:
        timeout = int(config.get('unload_after_seconds', 0) or 0)
    except Exception:
        timeout = 0
    if timeout <= 0:
        return

    def _watch():
        while True:
            time.sleep(20)
            try:
                limit = int(config.get('unload_after_seconds', 0) or 0)
            except Exception:
                limit = 0
            if limit <= 0:
                continue
            if _LOADED and (time.time() - _IDLE['last']) > limit:
                print(f'[lpd] 空闲 {limit}s，自动卸载全部本地翻译模型')
                unload(None)

    th = threading.Thread(target=_watch, name='lpd-idle-unloader', daemon=True)
    _IDLE['thread'] = th
    th.start()


# ---------------------------------------------------------------------------
# 推理
# ---------------------------------------------------------------------------
def _generate(entry, texts, forced_bos_token_id=None, src_lang=None):
    t = torch()
    tok, model, device = entry['tokenizer'], entry['model'], entry['device']
    if src_lang:
        try:
            tok.src_lang = src_lang
        except Exception:
            pass
    enc = tok(texts, return_tensors='pt', padding=True, truncation=True, max_length=entry['max_len'])
    try:
        enc = enc.to(device)
    except Exception:
        pass
    kwargs = {
        'num_beams': config.num_beams(),
        'max_new_tokens': config.max_new_tokens(),
    }
    if forced_bos_token_id is not None:
        kwargs['forced_bos_token_id'] = forced_bos_token_id
    with t.no_grad():
        out = model.generate(**enc, **kwargs)
    return tok.batch_decode(out, skip_special_tokens=True)


def _lang_id(tok, code):
    m = getattr(tok, 'lang_code_to_id', None)
    if isinstance(m, dict) and code in m:
        return m[code]
    fn = getattr(tok, 'get_lang_id', None)
    if callable(fn):
        try:
            return fn(code)
        except Exception:
            pass
    return tok.convert_tokens_to_ids(code)


def _mbart_asset_id():
    return 'mbart50_m2m'


_SENT_END = ('.', '!', '?', '。', '！', '？', '…', ';', '；', ',')


def _opus_prepare(text):
    """Marian 对极短输入（如 '1girl'）会重复输出，补一个句末句点可显著改善。"""
    t = (text or '').strip()
    if not t:
        return t
    if t.endswith(_SENT_END):
        return t
    return t + '.'


def _opus_clean(output, source):
    """去掉为压制重复而补的句点。"""
    out = (output or '').strip()
    src = (source or '').strip()
    if src.endswith(_SENT_END):
        return out
    while out.endswith('。') or out.endswith('.'):
        out = out[:-1].rstrip()
    return out


def _opus_run(texts, repo):
    asset = registry.asset_for_repo(repo)
    if not asset:
        raise LpdError(f'未登记的 OPUS-MT 模型：{repo}')
    entry = load_asset(asset['id'])
    prepared = [_opus_prepare(t) for t in texts]
    out = _generate(entry, prepared)
    return [_opus_clean(o, texts[i]) for i, o in enumerate(out)]


def _opus_translate(texts, src_prefix, tgt_prefix):
    if (src_prefix, tgt_prefix) in registry.OPUS_PAIRS:
        return _opus_run(texts, registry.OPUS_PAIRS[(src_prefix, tgt_prefix)])
    first = registry.OPUS_PAIRS.get((src_prefix, 'en'))
    second = registry.OPUS_PAIRS.get(('en', tgt_prefix))
    if src_prefix == 'en':
        if not second:
            raise LpdError(f'OPUS-MT 没有 en→{tgt_prefix} 的模型')
        return _opus_run(texts, second)
    if tgt_prefix == 'en':
        if not first:
            raise LpdError(f'OPUS-MT 没有 {src_prefix}→en 的模型')
        return _opus_run(texts, first)
    if not first or not second:
        raise LpdError(f'OPUS-MT 缺少 {src_prefix}→en 或 en→{tgt_prefix} 的中转模型')
    mid = _opus_run(texts, first)
    return _opus_run(mid, second)


def translate_texts(api, texts, from_ext, to_ext):
    """按 api key 翻译一批文本，返回 list[str]。"""
    info = registry.get_api(api)
    if not info:
        raise LpdError(f'未知的本地翻译接口：{api}')
    if not texts:
        return []
    engine = info['engine']
    touch()

    with _LOCK:
        if engine == 'mbart50':
            src = registry.mbart_code(from_ext)
            tgt = registry.mbart_code(to_ext)
            if not src or not tgt:
                raise LpdError(f'mBART-50 不支持的语言：{from_ext} -> {to_ext}')
            entry = load_asset(_mbart_asset_id())
            return _generate(entry, texts, forced_bos_token_id=_lang_id(entry['tokenizer'], tgt), src_lang=src)

        if engine == 'nllb200':
            src = registry.nllb_code(from_ext)
            tgt = registry.nllb_code(to_ext)
            if not src or not tgt:
                raise LpdError(f'NLLB-200 未登记该语言：{from_ext} -> {to_ext}')
            entry = load_asset(info['asset'])
            return _generate(entry, texts, forced_bos_token_id=_lang_id(entry['tokenizer'], tgt), src_lang=src)

        if engine == 'm2m100':
            src = registry.m2m_code(from_ext)
            tgt = registry.m2m_code(to_ext)
            if not src or not tgt:
                raise LpdError(f'M2M-100 不支持的语言：{from_ext} -> {to_ext}')
            entry = load_asset(info['asset'])
            return _generate(entry, texts, forced_bos_token_id=_lang_id(entry['tokenizer'], tgt), src_lang=src)

        if engine == 'hymt':
            if str(from_ext) == str(to_ext):
                return list(texts)
            asset_id = pick_asset_id(info)
            entry = load_asset(asset_id)
            prompts = [registry.hymt_prompt(t, from_ext, to_ext) for t in texts]
            out = _generate_gguf(entry, prompts) if entry['engine'] == 'gguf' else _generate_causal(entry, prompts)
            return [o or '' for o in out]

        if engine == 'opus_mt':
            src = str(from_ext).split('_')[0]
            tgt = str(to_ext).split('_')[0]
            if src == tgt:
                return list(texts)
            return _opus_translate(texts, src, tgt)

    raise LpdError(f'未实现的引擎：{engine}')


# ---------------------------------------------------------------------------
# 下载
# ---------------------------------------------------------------------------
def _fmt_bytes(n):
    n = float(n or 0)
    for unit in ('B', 'KB', 'MB', 'GB', 'TB'):
        if n < 1024 or unit == 'TB':
            return f'{n:.1f} {unit}'
        n /= 1024


def _dir_size(path):
    total = 0
    try:
        for root, _dirs, files in os.walk(path):
            for f in files:
                try:
                    total += os.path.getsize(os.path.join(root, f))
                except Exception:
                    pass
    except Exception:
        pass
    return total


def _watch_progress(path, expected_bytes, on_progress, stop):
    """轮询目标目录/文件大小来报进度（比 hook tqdm 可靠，GGUF 与 snapshot 都能用）。"""
    while not stop['v']:
        try:
            got = os.path.getsize(path) if os.path.isfile(path) else _dir_size(path)
            on_progress(got, expected_bytes, os.path.basename(path))
        except Exception:
            pass
        time.sleep(1.0)


def download(asset_id, log=print, on_progress=None):
    asset = registry.get_asset(asset_id)
    if not asset:
        raise LpdError(f'未知模型：{asset_id}')
    if asset.get('local_only'):
        msg = f'{asset["label"]} 是本地已有模型，无需下载'
        log(msg)
        return True, msg
    st = asset_state(asset_id)
    if st and st['ready']:
        msg = f'{asset["label"]} 已存在，跳过下载'
        log(msg)
        return True, msg

    try:
        from huggingface_hub import snapshot_download, hf_hub_download
    except Exception as e:
        raise LpdError(f'huggingface_hub 不可用：{e}')

    md = config.models_dir()
    paths.ensure_dir(md)
    dest = asset_dest(asset)
    paths.ensure_dir(dest)
    total_mb = int(asset.get('size_mb', 0) or 0)
    expected = total_mb * 1024 * 1024
    stop = {'v': False}
    watcher = None
    if on_progress:
        target = os.path.join(dest, asset['file']) if (asset.get('engine') == 'gguf' and asset.get('file')) else dest
        watcher = threading.Thread(target=_watch_progress, args=(target, expected, on_progress, stop), daemon=True)
        watcher.start()

    try:
        if asset.get('engine') == 'gguf' and asset.get('file'):
            fname = asset['file']
            log(f'开始下载 {asset["repo"]}/{fname} -> {dest}  （约 {total_mb} MB，断点续传）')
            try:
                hf_hub_download(repo_id=asset['repo'], filename=fname, local_dir=dest)
            except Exception as e:
                raise LpdError(f'下载失败：{type(e).__name__}: {e}')
            st = asset_state(asset_id)
            if not st or not st['ready']:
                raise LpdError('下载结束但没找到 .gguf 文件，请检查网络或 models 目录权限')
            log(f'{asset["label"]} 下载完成')
            return True, f'{asset["label"]} 下载完成'

        log(f'开始下载 {asset["repo"]} -> {dest}  （约 {total_mb} MB，断点续传）')

        allow = ['*.json', '*.spm', '*.model', '*.txt', '*.bin', '*.safetensors', '*.jinja', 'sentencepiece*.*']
        ignore = ['*.h5', '*.msgpack', '*.onnx', 'onnx/*', '*.ot', 'flax_model*', 'tf_model*', '*.tflite',
                  '*.mlmodel', '*.gguf', 'imgs/*', '*.png', '*.jpg']

        kwargs = dict(repo_id=asset['repo'], local_dir=dest, allow_patterns=allow, ignore_patterns=ignore)
        last = None
        for extra in ({'local_dir_use_symlinks': False}, {}):
            try:
                snapshot_download(**kwargs, **extra)
                last = None
                break
            except TypeError as e:
                last = e
                continue
            except Exception as e:
                last = e
                break
    finally:
        stop['v'] = True
        if watcher is not None:
            watcher.join(timeout=2)
    if last is not None:
        raise LpdError(f'下载失败：{last}')
    st = asset_state(asset_id)
    if not st or not st['ready']:
        raise LpdError('下载结束但没找到权重文件，请检查网络或 models 目录权限')
    log(f'{asset["label"]} 下载完成')
    return True, f'{asset["label"]} 下载完成'


def download_iter(asset_ids, poll=0.6, min_interval=0.35):
    """生成器版下载：边下边 yield 日志文本，给 gradio 面板用（也可命令行直接用）。"""
    import queue

    asset_ids = [a for a in (asset_ids or []) if a]
    if not asset_ids:
        yield '没有指定要下载的模型'
        return

    q = queue.Queue()
    prog = {'text': ''}

    def _worker():
        for aid in asset_ids:
            try:
                download(aid,
                         log=lambda m: q.put(('log', str(m))),
                         on_progress=lambda n, t, d: q.put(('prog', _progress_line(n, t, d))))
            except Exception as e:
                q.put(('log', f'❌ {aid}: {type(e).__name__}: {e}'))
        q.put(('done', None))

    threading.Thread(target=_worker, name='lpd-download', daemon=True).start()

    lines = []
    last_yield = 0.0
    while True:
        try:
            kind, payload = q.get(timeout=poll)
        except queue.Empty:
            now = time.time()
            if now - last_yield >= min_interval and prog['text']:
                last_yield = now
                yield '\n'.join(lines + [prog['text']])
            continue
        if kind == 'log':
            lines.append(payload)
            prog['text'] = ''
        elif kind == 'prog':
            prog['text'] = payload
        elif kind == 'done':
            break
        now = time.time()
        if now - last_yield >= min_interval:
            last_yield = now
            yield '\n'.join(lines + ([prog['text']] if prog['text'] else []))

    tail = []
    for aid in asset_ids:
        st = asset_state(aid)
        if st:
            tail.append(('✅ ' if st['ready'] else '⚠️ ') + st['label'] + ('（已就绪）' if st['ready'] else '（未就绪）'))
    yield '\n'.join(lines + tail)


def _progress_line(n, total, desc):
    try:
        n = float(n or 0)
        total = float(total or 0)
    except Exception:
        return ''
    if total > 0:
        pct = max(0.0, min(100.0, n * 100.0 / total))
        bar = '█' * int(pct / 5) + '·' * (20 - int(pct / 5))
        return f'{desc}  [{bar}] {pct:5.1f}%  {_fmt_bytes(n)} / {_fmt_bytes(total)}'
    if n > 0:
        return f'{desc}  已下载 {_fmt_bytes(n)}'
    return ''


def models_dir_info():
    md = config.models_dir()
    exists = os.path.isdir(md)
    return {'models_dir': md, 'exists': exists, 'writable': os.access(md, os.W_OK) if exists else os.access(os.path.dirname(md), os.W_OK)}
