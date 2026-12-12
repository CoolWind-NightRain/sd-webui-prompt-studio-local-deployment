"""路径解析：扩展自身目录、WebUI extensions 目录、共享 models 目录。"""
import os
import sys

# scripts/lpd/paths.py -> scripts/lpd -> scripts -> <扩展根>
LPD_DIR = os.path.dirname(os.path.abspath(__file__))
SCRIPTS_DIR = os.path.dirname(LPD_DIR)
EXT_DIR = os.path.dirname(SCRIPTS_DIR)
EXT_NAME = os.path.basename(EXT_DIR)

# 本扩展所在的两个可能的 extensions 根
_EXT_ROOTS = []
_root = EXT_DIR
while True:
    if os.path.basename(_root) == 'extensions':
        _EXT_ROOTS.append(_root)
        break
    parent = os.path.dirname(_root)
    if parent == _root:
        break
    _root = parent

EXTENSIONS_DIR = _EXT_ROOTS[0] if _EXT_ROOTS else os.path.dirname(EXT_DIR)

# 邻近的翻译类扩展（用于共享 models 目录 & 运行时对接）
RELATED_EXTENSIONS = (
    'sd-webui-prompt-studio-neo',
    'sd-webui-prompt-all-in-one-neo',
    'sd-webui-tagcomplete-prompt-all-in-one',
    'sd-webui-prompt-all-in-one',
    'sd-webui-prompt-studio',
)

OWN_MODELS_DIR = os.path.join(EXT_DIR, 'models')
CONFIG_FILE = os.path.join(EXT_DIR, 'config.json')


def sibling_models_dirs():
    out = []
    for name in RELATED_EXTENSIONS:
        out.append(os.path.join(EXTENSIONS_DIR, name, 'models'))
    return out


def related_models_dirs():
    """邻近扩展里实际存在的 models 目录（作为额外只读搜索路径）。"""
    out = []
    for d in sibling_models_dirs():
        if os.path.isdir(d):
            out.append(d)
    return out


def default_models_dir():
    """默认用本扩展自带的 models/：扩展升级/重装都不会清空这里，模型可以长期寄存。"""
    return OWN_MODELS_DIR


def webui_root():
    """扩展根 -> webui 根（extensions 的上一级）。"""
    return os.path.dirname(EXTENSIONS_DIR)


def ensure_dir(path):
    try:
        os.makedirs(path, exist_ok=True)
    except Exception:
        pass
    return path


def find_studio_json(filename):
    """在邻近扩展根目录里找某个 json（例如 translate_apis.json）。"""
    for name in RELATED_EXTENSIONS:
        p = os.path.join(EXTENSIONS_DIR, name, filename)
        if os.path.isfile(p):
            return p
    return None


def is_frozen():
    return bool(getattr(sys, 'frozen', False))
