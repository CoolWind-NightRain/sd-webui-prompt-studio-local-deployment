"""sd-webui-prompt-studio-local-deployment 入口脚本。

由 WebUI 的扩展脚本加载器自动执行。仅做三件事：
1. 以独立包名加载 lpd 包（不污染 sys.path，避免和 prompt-studio 的 scripts 包冲突）；
2. 在 on_app_started 里把本地翻译接口注入已加载的翻译扩展，并注册 /lpd/* 路由；
3. 在设置页加一个「本地翻译模型部署」面板。
"""
import importlib.util
import os
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))
_PKG_DIR = os.path.join(_HERE, 'lpd')
_PKG_NAME = 'lpd_local_deploy'


def _load_package():
    if _PKG_NAME in sys.modules:
        return sys.modules[_PKG_NAME]
    init_file = os.path.join(_PKG_DIR, '__init__.py')
    spec = importlib.util.spec_from_file_location(
        _PKG_NAME, init_file, submodule_search_locations=[_PKG_DIR]
    )
    module = importlib.util.module_from_spec(spec)
    sys.modules[_PKG_NAME] = module
    spec.loader.exec_module(module)
    return module


try:
    lpd = _load_package()
except Exception as e:  # pragma: no cover
    print(f'[lpd] 加载本地部署包失败：{type(e).__name__}: {e}')
    lpd = None


if lpd is not None:
    try:
        from modules import script_callbacks
    except Exception as e:  # pragma: no cover
        print(f'[lpd] 非 WebUI 环境，跳过回调注册：{e}')
        script_callbacks = None

    if script_callbacks is not None:
        def on_app_started(demo, app):
            try:
                lpd.integration.patch_all()
            except Exception as e:
                print(f'[lpd] 注入翻译接口失败：{type(e).__name__}: {e}')
            try:
                from lpd_local_deploy import httpapi as lpd_httpapi
                lpd_httpapi.register(app)
            except Exception as e:
                print(f'[lpd] 注册路由失败：{type(e).__name__}: {e}')
            try:
                lpd.integration.preload_async()
            except Exception as e:
                print(f'[lpd] 预加载调度失败：{type(e).__name__}: {e}')

        def on_ui_tabs():
            try:
                from lpd_local_deploy import ui as lpd_ui
                return [lpd_ui.build()]
            except Exception as e:
                print(f'[lpd] 构建设置页面板失败：{type(e).__name__}: {e}')
                return []

        script_callbacks.on_app_started(on_app_started)
        script_callbacks.on_ui_tabs(on_ui_tabs)
        print('[lpd] sd-webui-prompt-studio-local-deployment 已加载')
