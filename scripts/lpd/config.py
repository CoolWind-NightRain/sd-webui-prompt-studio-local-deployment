"""扩展配置：config.json + 环境变量覆盖。"""
import json
import os

from . import paths

DEFAULTS = {
    # 模型存放目录（下载目标）；相对路径相对扩展根。默认 = 本扩展自带 models/
    'models_dir': 'models',
    # 扫描模型目录里用户自己放进去的模型（GGUF / transformers），自动变成可选接口
    'discover_local_models': True,
    # 把原插件自带的 mbart50 条目改写成「本地部署」，让它的【初始化】下载到本扩展 models/
    'rewrite_native_api': True,
    # 额外的模型搜索目录（只读复用，不往里下载）；留空 = 自动用邻近扩展的 models/
    'extra_models_dirs': [],
    # 设备：auto / cpu / cuda
    'device': 'auto',
    # 精度：auto / float16 / float32
    'dtype': 'auto',
    # 同时驻留的模型数量（超出按 LRU 卸载）
    'max_loaded_models': 2,
    # 自动卸载（秒）：0 = 不自动卸载
    'unload_after_seconds': 0,
    # GGUF 指令模型：渲染模板时关闭思考模式（Qwen3.5 之类不关会输出思维链）
    'gguf_disable_thinking': True,
    # 生成参数
    'num_beams': 4,
    'max_new_tokens': 512,
    # 是否把新增的本地翻译接口注入到 prompt-studio / prompt-all-in-one 的下拉里
    'inject_translate_apis': True,
    # 启动后台预加载（留空 = 不预加载），例如 "lpd_opus_mt"
    'preload_api': '',
    'preload_delay': 10,
    # 本地找不到模型时，是否允许直接从 Hugging Face 在线拉取（默认关：避免误触几 GB 下载）
    'allow_online_load': False,
    # 下载镜像，例如 "https://hf-mirror.com"；留空 = 用 huggingface_hub 默认（也尊重 HF_ENDPOINT 环境变量）
    'hf_endpoint': '',
}

_cache = None


def _read_file():
    data = {}
    try:
        if os.path.isfile(paths.CONFIG_FILE):
            with open(paths.CONFIG_FILE, 'r', encoding='utf8') as f:
                raw = json.load(f)
            if isinstance(raw, dict):
                data = raw
    except Exception as e:
        print(f'[lpd] 读取 config.json 失败：{e}')
    return data


def all():
    global _cache
    if _cache is None:
        cfg = dict(DEFAULTS)
        cfg.update(_read_file())

        env_models = os.environ.get('LPD_MODELS_DIR', '').strip()
        if env_models:
            cfg['models_dir'] = env_models
        env_device = os.environ.get('LPD_DEVICE', '').strip()
        if env_device:
            cfg['device'] = env_device
        _cache = cfg
        _apply_hf_endpoint(cfg.get('hf_endpoint'))
    return _cache


def _apply_hf_endpoint(endpoint):
    """huggingface_hub 在 import 时就定死了 ENDPOINT，运行期改 env 不够，得同时改常量。"""
    endpoint = (endpoint or os.environ.get('HF_ENDPOINT', '') or '').strip().rstrip('/')
    if not endpoint:
        return
    os.environ['HF_ENDPOINT'] = endpoint
    try:
        import huggingface_hub.constants as C
        C.ENDPOINT = endpoint
        C.HUGGINGFACE_CO_URL_TEMPLATE = endpoint + '/{repo_id}/resolve/{revision}/{filename}'
        print(f'[lpd] Hugging Face 端点已切换为 {endpoint}')
    except Exception:
        pass


def get(key, default=None):
    cfg = all()
    if key in cfg:
        return cfg[key]
    return DEFAULTS.get(key, default)


def reload():
    global _cache
    _cache = None
    return all()


def save(cfg):
    global _cache
    data = dict(all())
    data.update(cfg or {})
    try:
        with open(paths.CONFIG_FILE, 'w', encoding='utf8') as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        _cache = None
        return True, '已保存 config.json'
    except Exception as e:
        return False, f'保存失败：{e}'


def models_dir():
    d = (get('models_dir') or '').strip()
    if not d:
        d = paths.default_models_dir()
    d = os.path.expanduser(d)
    if not os.path.isabs(d):
        d = os.path.join(paths.EXT_DIR, d)
    return os.path.normpath(d)


def _norm_dir(d):
    d = os.path.expanduser(str(d or '').strip())
    if not d:
        return None
    if not os.path.isabs(d):
        d = os.path.join(paths.EXT_DIR, d)
    return os.path.normpath(d)


def search_dirs():
    """模型搜索目录列表：第一个是本扩展自己的 models（下载目标），后面是额外目录。"""
    out = [models_dir()]
    extra = get('extra_models_dirs') or []
    if isinstance(extra, str):
        extra = [x for x in extra.replace(';', os.pathsep).split(os.pathsep) if x.strip()]
    if not extra:
        extra = paths.related_models_dirs()
    for item in extra:
        d = _norm_dir(item)
        if d and d not in out and os.path.isdir(d):
            out.append(d)
    return out


def device():
    return str(get('device') or 'auto').lower()


def dtype():
    return str(get('dtype') or 'auto').lower()


def num_beams():
    try:
        return max(1, int(get('num_beams', 4)))
    except Exception:
        return 4


def max_new_tokens():
    try:
        return max(16, int(get('max_new_tokens', 512)))
    except Exception:
        return 512


def max_loaded_models():
    try:
        return max(1, int(get('max_loaded_models', 2)))
    except Exception:
        return 2


def as_dict():
    cfg = dict(all())
    cfg['models_dir_resolved'] = models_dir()
    cfg['config_file'] = paths.CONFIG_FILE
    return cfg
