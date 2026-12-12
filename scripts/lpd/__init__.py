"""sd-webui-prompt-studio-local-deployment 的核心包。

模块职责：
- paths    : 目录定位（扩展自身 / extensions / 共享 models）
- config   : config.json 读写
- registry : 语言映射、可下载资产、对外 api 定义
- runtime  : 加载/卸载模型、推理、下载
- integration : 把本地接口注入 prompt-studio / prompt-all-in-one（运行时打补丁）
- httpapi  : FastAPI 路由
- ui       : 设置页面板
"""

__version__ = '1.0.0'

from . import config, integration, paths, registry, runtime  # noqa: F401


def translate(text, from_lang, to_lang, api):
    """便捷入口：与 physton 扩展的 translate() 返回结构一致。"""
    return integration.local_translate(text, from_lang, to_lang, api)
