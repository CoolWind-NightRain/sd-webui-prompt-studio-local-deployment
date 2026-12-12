"""与 prompt-studio / prompt-all-in-one 的运行时对接。

不改动对方任何文件：只在进程内按「函数对象身份」替换对方模块里的
`get_translate_apis` / `translate` / `mbart50.initialize` / `mbart50.translate`，
因此对方扩展升级后依旧生效（每次启动重新注入）。

接管 `mbart50` 的原因：prompt-studio 的「初始化」按钮在前端是硬编码
`apiItem.key === "mbart50"` 才会渲染，后端点是 `/physton_prompt/mbart50_initialize`
→ `mbart50_initialize(True)`。把这两个函数换成我们自己的实现，就能在不改对方任何
文件的前提下，让原插件的【初始化】按钮把模型下载到本扩展的 models/ 目录。
"""
import os
import sys
import threading
import time

from . import config, paths, registry, runtime

_STATE = {
    'patched': False,
    'api_wrappers': 0,
    'translate_wrappers': 0,
    'mbart_wrappers': 0,
    'mbart_init_wrappers': 0,
    'patched_modules': [],
    'message': '未执行',
}

API_MODULE = 'scripts.physton_prompt.get_translate_apis'
TRANSLATE_MODULE = 'scripts.physton_prompt.translate'
MBART_MODULE = 'scripts.physton_prompt.mbart50'


# ---------------------------------------------------------------------------
# 注入下拉选项
# ---------------------------------------------------------------------------
def _rewrite_native_mbart50(apis):
    """把原插件自带的 mbart50 条目改写成「本地部署」条目（保留 key，才能用初始化按钮）。"""
    want = registry.get_api('mbart50')
    if not want:
        return
    for group in apis:
        for item in (group.get('children') or []):
            if isinstance(item, dict) and item.get('key') == 'mbart50':
                item['name'] = want['name']
                item['support'] = dict(want['support'])
                item['help'] = [dict(h) for h in want['help'] if isinstance(h, dict)]
                item['config'] = []
                item['concurrent'] = 999


def inject_apis(data):
    """把本地部署接口塞进 get_translate_apis() 的返回结构（幂等）。"""
    if not isinstance(data, dict):
        return data
    apis = data.get('apis')
    if not isinstance(apis, list):
        return data

    existing = set()
    for group in apis:
        for item in (group.get('children') or []):
            if isinstance(item, dict) and item.get('key'):
                existing.add(item['key'])

    if config.get('rewrite_native_api', True):
        _rewrite_native_mbart50(apis)

    children = []
    for api in registry.api_keys():
        if api in existing:
            continue
        item = registry.api_support_item(api)
        if item:
            children.append(item)
    if not children:
        return data

    target_group = None
    for group in apis:
        if group.get('type') == 'offline_api':
            target_group = group
            break
    if target_group is None:
        target_group = {'type': 'offline_api', 'children': []}
        apis.append(target_group)
    target_group.setdefault('children', [])
    target_group['children'].extend(children)
    return data


def _make_api_wrapper(original):
    def get_translate_apis(reload=False):
        data = original(reload)
        if not config.get('inject_translate_apis', True):
            return data
        try:
            inject_apis(data)
        except Exception as e:
            print(f'[lpd] 注入翻译接口失败：{e}')
        return data

    get_translate_apis.__lpd_patched__ = True
    get_translate_apis.__wrapped__ = original
    return get_translate_apis


# ---------------------------------------------------------------------------
# 拦截翻译调用
# ---------------------------------------------------------------------------
def _result(success, message, text, translated_text, from_lang, to_lang, api):
    return {
        'success': bool(success),
        'message': message,
        'text': text,
        'translated_text': translated_text,
        'from_lang': from_lang,
        'to_lang': to_lang,
        'api': api,
    }


def local_translate(text, from_lang, to_lang, api):
    """走本地模型翻译，返回与 physton 扩展一致的结果结构。"""
    is_batch = isinstance(text, list)
    if is_batch:
        items = ['' if t is None else str(t) for t in text]
        payload = [t.strip() for t in items]
    else:
        items = None
        payload = ['' if text is None else str(text).strip()]

    if not any(payload):
        return _result(True, '', text, ([''] * len(payload)) if is_batch else '', from_lang, to_lang, api)

    try:
        todo_index = [i for i, t in enumerate(payload) if t]
        todo = [payload[i] for i in todo_index]
        out = runtime.translate_texts(api, todo, from_lang, to_lang)
        result = [''] * len(payload)
        for i, value in zip(todo_index, out):
            result[i] = value
    except runtime.LpdError as e:
        return _result(False, str(e), text, '' if not is_batch else [], from_lang, to_lang, api)
    except Exception as e:
        return _result(False, f'本地翻译失败：{type(e).__name__}: {e}', text, '' if not is_batch else [], from_lang, to_lang, api)

    if is_batch:
        return _result(True, '', text, result, from_lang, to_lang, api)
    return _result(True, '', text, result[0], from_lang, to_lang, api)


def _make_translate_wrapper(original):
    def translate(text=None, from_lang=None, to_lang=None, api=None, api_config=None):
        if registry.is_lpd_api(api):
            return local_translate(text, from_lang, to_lang, api)
        return original(text, from_lang, to_lang, api, api_config)

    translate.__lpd_patched__ = True
    translate.__wrapped__ = original
    return translate


# ---------------------------------------------------------------------------
# 接管原插件的 mbart50 初始化 / 翻译
#   - 面板【初始化】按钮 → POST /physton_prompt/mbart50_initialize → initialize(True)
#     → 这里下载 mBART-50 many-to-many 到本扩展 models/（不是原插件的 models/）
#   - 启动时对方用 initialize()（无参）自检 → 只判断有没有模型，不在启动阶段加载
# ---------------------------------------------------------------------------
def local_mbart50_initialize(reload=False, *args, **kwargs):
    asset_id = 'mbart50_m2m'
    if not reload:
        # 启动自检：绝不能在这里做下载或大模型加载，否则 WebUI 启动会被卡住
        try:
            st = runtime.asset_state(asset_id)
        except Exception:
            st = None
        if not st or not st.get('ready'):
            print('[lpd] mBART-50 未就绪，可在面板里点【初始化】下载到本扩展 models/')
        return True

    print('[lpd] 【初始化】mBART-50 many-to-many → 本扩展 models/')
    runtime.download(asset_id, log=print)
    try:
        runtime.load_asset(asset_id)
    except Exception as e:
        print(f'[lpd] mBART-50 下载完成但加载失败：{type(e).__name__}: {e}')
    return True


def _make_mbart_init_wrapper(original):
    def mbart50_initialize(reload=False, *args, **kwargs):
        try:
            return local_mbart50_initialize(reload)
        except Exception as e:
            # 抛回去，让 /physton_prompt/mbart50_initialize 把消息显示到面板上
            raise RuntimeError(f'{type(e).__name__}: {e}')

    mbart50_initialize.__lpd_patched__ = True
    mbart50_initialize.__wrapped__ = original
    return mbart50_initialize


def local_mbart50_translate(text, src_lang, target_lang):
    if not text:
        return text
    single = not isinstance(text, list)
    payload = [str(text)] if single else ['' if t is None else str(t) for t in text]
    out = runtime.translate_texts('mbart50', payload, src_lang, target_lang)
    return out[0] if single else out


def _make_mbart_translate_wrapper(original):
    def mbart50_translate(text, src_lang=None, target_lang=None, *args, **kwargs):
        try:
            return local_mbart50_translate(text, src_lang, target_lang)
        except Exception as e:
            print(f'[lpd] mBART-50 本地翻译失败，回退原实现：{type(e).__name__}: {e}')
            return original(text, src_lang, target_lang, *args, **kwargs)

    mbart50_translate.__lpd_patched__ = True
    mbart50_translate.__wrapped__ = original
    return mbart50_translate


# ---------------------------------------------------------------------------
# 安装 / 状态
# ---------------------------------------------------------------------------
def _iter_modules():
    """遍历所有可能持有目标函数的模块对象。

    **关键**：WebUI 的 `modules.script_loading.load_module()` 只是 `exec_module`，
    既不写 sys.modules，也不回填。所以 `scripts/on_app_started.py`（真正定义
    /physton_prompt/* 路由的那个模块）**不在 sys.modules 里**，只能从
    `modules.script_loading.loaded_scripts`（以及 scripts_data）里捞。
    """
    seen = set()
    out = []

    def _add(mod):
        if mod is None or id(mod) in seen:
            return
        seen.add(id(mod))
        out.append(mod)

    for mod in list(sys.modules.values()):
        _add(mod)

    try:
        from modules import script_loading
        for mod in list(getattr(script_loading, 'loaded_scripts', {}).values()):
            _add(mod)
    except Exception:
        pass

    try:
        from modules import scripts as _scripts
        for item in list(getattr(_scripts, 'scripts_data', []) or []):
            _add(getattr(item, 'module', None))
    except Exception:
        pass

    return out


def _module_name(mod):
    return getattr(mod, '__name__', None) or str(id(mod))


_TARGETS = [
    ('get_translate_apis', API_MODULE, _make_api_wrapper),
    ('translate', TRANSLATE_MODULE, _make_translate_wrapper),
    ('mbart50_initialize', MBART_MODULE, _make_mbart_init_wrapper),
    ('mbart50_translate', MBART_MODULE, _make_mbart_translate_wrapper),
]


def _find_originals():
    """按 `函数.__module__` + 身份找到未被包装过的原函数。"""
    found = {}
    for mod in _iter_modules():
        for attr, module_name, _maker in _TARGETS:
            if attr in found:
                continue
            fn = getattr(mod, attr, None)
            if (callable(fn)
                    and getattr(fn, '__module__', '') == module_name
                    and not getattr(fn, '__lpd_patched__', False)):
                found[attr] = fn
    return found


def patch_all(verbose=True):
    """把本地接口注入到已加载的翻译扩展模块里。可重复调用。"""
    originals = _find_originals()
    if not originals:
        _STATE.update(patched=False, message='未检测到 prompt-studio / prompt-all-in-one 的翻译模块')
        if verbose:
            print('[lpd] ' + _STATE['message'])
        return False

    wrappers = {}
    for attr, module_name, maker in _TARGETS:
        orig = originals.get(attr)
        if orig is not None:
            wrappers[attr] = maker(orig)

    counts = {attr: 0 for attr in wrappers}
    hit = []
    for mod in _iter_modules():
        changed = False
        for attr, wrapper in wrappers.items():
            try:
                if getattr(mod, attr, None) is originals[attr]:
                    setattr(mod, attr, wrapper)
                    counts[attr] += 1
                    changed = True
            except Exception:
                pass
        if changed:
            hit.append(_module_name(mod))

    ok = bool(any(counts.values()))
    _STATE.update(
        patched=ok,
        api_wrappers=counts.get('get_translate_apis', 0),
        translate_wrappers=counts.get('translate', 0),
        mbart_wrappers=counts.get('mbart50_initialize', 0) + counts.get('mbart50_translate', 0),
        mbart_init_wrappers=counts.get('mbart50_initialize', 0),
        patched_modules=hit,
        message=(
            f'已注入 {len(registry.api_keys())} 个本地翻译接口'
            f'（get_translate_apis x{counts.get("get_translate_apis", 0)}, '
            f'translate x{counts.get("translate", 0)}, '
            f'mbart50 x{counts.get("mbart50_initialize", 0) + counts.get("mbart50_translate", 0)}；'
            f'模块：{", ".join(hit) or "无"}）'
            if ok else '检测到模块，但替换失败（可能已被其他扩展抢先包装）'
        ),
    )
    if verbose:
        print('[lpd] ' + _STATE['message'])
    return ok


def preload_async():
    """按 config.preload_api 在后台线程预加载模型（默认关闭）。"""
    api = (config.get('preload_api') or '').strip()
    if not api:
        return False
    info = registry.get_api(api)
    if not info:
        print(f'[lpd] preload_api={api} 不是有效的本地接口，跳过预加载')
        return False
    asset_id = 'opus_en_zh' if info['engine'] == 'opus_mt' else runtime.pick_asset_id(info)
    try:
        delay = float(config.get('preload_delay', 10) or 0)
    except Exception:
        delay = 10

    def _run():
        if delay > 0:
            time.sleep(delay)
        try:
            entry = runtime.load_asset(asset_id)
            print(f'[lpd] 预加载完成：{entry["repo"]}（{entry["device"]}/{entry["dtype"]}，{entry.get("load_seconds")}s）')
        except Exception as e:
            print(f'[lpd] 预加载失败：{type(e).__name__}: {e}')

    threading.Thread(target=_run, name='lpd-preload', daemon=True).start()
    return True


def status():
    found = []
    for name in paths.RELATED_EXTENSIONS:
        p = os.path.join(paths.EXTENSIONS_DIR, name)
        if os.path.isdir(p):
            found.append(name)
    hit = _STATE.get('patched_modules') or []
    return {
        'target_extensions': found,
        'api_module_loaded': API_MODULE in sys.modules,
        'translate_module_loaded': TRANSLATE_MODULE in sys.modules,
        'patched': _STATE['patched'],
        'api_wrappers': _STATE['api_wrappers'],
        'translate_wrappers': _STATE['translate_wrappers'],
        'mbart_wrappers': _STATE.get('mbart_wrappers', 0),
        'patched_modules': hit,
        'route_module_patched': any('on_app_started' in str(n) for n in hit),
        'mbart50_initialize_patched': bool(_STATE.get('mbart_init_wrappers')),
        'message': _STATE['message'],
        'api_keys': registry.api_keys(),
        'discovered': [a['label'] for a in registry.discover_local_assets()],
    }
