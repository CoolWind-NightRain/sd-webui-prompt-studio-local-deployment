"""加载 lpd 包（与 scripts/prompt_local_deploy.py 相同方式），供离线测试/命令行使用。"""
import importlib.util
import os
import sys

EXT_DIR = os.path.dirname(os.path.abspath(__file__))
PKG_DIR = os.path.join(EXT_DIR, 'scripts', 'lpd')


def load(name='lpd_local_deploy'):
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(
        name, os.path.join(PKG_DIR, '__init__.py'), submodule_search_locations=[PKG_DIR]
    )
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


if __name__ == '__main__':
    lpd = load()
    print('models_dir =', lpd.config.models_dir())
    print('apis       =', lpd.registry.api_keys())
