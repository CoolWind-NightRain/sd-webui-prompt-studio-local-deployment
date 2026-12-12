"""设置页里的「本地翻译模型部署」面板。"""
import os
import traceback

from . import config, integration, paths, registry, runtime

TAB_NAME = '本地翻译模型部署'


def _status_markdown():
    lines = []
    lines.append(f'**模型目录**：`{config.models_dir()}`')
    lines.append(f'**配置文件**：`{paths.CONFIG_FILE}`')
    lines.append(f'**设备**：`{config.device()}`  ·  **精度**：`{config.dtype()}`  ·  **同时驻留**：{config.max_loaded_models()}')
    st = integration.status()
    lines.append(f'**接口注入**：{st["message"]}')
    if not st['target_extensions']:
        lines.append('> 没有在 extensions 目录里发现 prompt-studio / prompt-all-in-one。')
    lines.append('')
    lines.append('| 模型 | 引擎 | 大小 | 状态 |')
    lines.append('| --- | --- | --- | --- |')
    ready_count = 0
    for item in runtime.all_asset_states():
        if not item:
            continue
        if item['ready']:
            ready_count += 1
        state = '✅ 已就绪' if item['ready'] else '⬇️ 未下载'
        if item['loaded']:
            state = '🟢 已加载（常驻）'
        lines.append(f'| {item["label"]} | `{item["engine"]}` | {item["size_mb"]} MB | {state} |')
    if ready_count == 0:
        rec = '、'.join((registry.get_asset(a) or {}).get('label', a) for a in registry.recommended_asset_ids())
        lines.append('')
        lines.append('> **当前没有任何本地模型。**')
        lines.append('> 1）点「下载推荐最小集」（' + rec + '，合计约 1.9 GB，可先只下 OPUS 那对 ~600 MB）；')
        lines.append('> 2）下载完成后点「初始化 / 预加载」；')
        lines.append('> 3）刷新页面（Ctrl+F5），在 prompt-studio 的「翻译接口」里选 `本地部署 / ...`。')
    loaded = runtime.loaded_info()
    if loaded:
        lines.append('')
        lines.append('**当前驻留内存的模型**：')
        for it in loaded:
            lines.append(f'- `{it["repo"]}` · {it["device"]}/{it["dtype"]} · {it["load_seconds"]}s')
    return '\n'.join(lines)


def build():
    import gradio as gr

    lang_choices = [(code, code) for code in registry.MBART_SUPPORT]
    asset_choices = [(f'{a["label"]}（{a.get("size_mb")} MB）', a['id']) for a in registry.all_assets()]
    api_choices = [(a['name'], a['key']) for a in registry.api_list()]
    default_asset = 'opus_en_zh' if registry.get_asset('opus_en_zh') else registry.all_assets()[0]['id']
    default_api = 'lpd_opus_mt' if registry.get_api('lpd_opus_mt') else registry.api_list()[0]['key']

    with gr.Blocks(analytics_enabled=False, title=TAB_NAME) as demo:
        gr.Markdown(
            '## 本地翻译模型部署\n'
            '给 prompt-studio / prompt-all-in-one 增加**离线**翻译接口：mBART-50、NLLB-200、M2M-100、OPUS-MT、Hy-MT2/3。\n'
            '模型目录里你自己放进去的 GGUF / transformers 模型会自动出现在下拉里（`本地部署 / <目录名>`）。\n'
            '接口会以 `本地部署 / ...` 的名字出现在对方的「翻译接口」下拉里，扩展升级不会覆盖这里的代码。'
        )
        status_md = gr.Markdown(_status_markdown())

        with gr.Row():
            with gr.Column(scale=2):
                asset_dd = gr.Dropdown(label='选择要下载的模型', choices=asset_choices, value=default_asset)
                with gr.Row():
                    btn_dl = gr.Button('下载 / 校验', variant='primary')
                    btn_dl_rec = gr.Button('下载推荐最小集（约 1.9 GB）')
                    btn_refresh = gr.Button('刷新状态')
            with gr.Column(scale=2):
                api_dd = gr.Dropdown(label='预加载接口（初始化）', choices=api_choices, value=default_api)
                with gr.Row():
                    btn_init = gr.Button('初始化 / 预加载', variant='primary')
                    btn_unload = gr.Button('卸载全部模型')
        log_box = gr.Textbox(label='日志', lines=6, max_lines=12, interactive=False)

        gr.Markdown('### 试译')
        with gr.Row():
            src_dd = gr.Dropdown(label='源语言', choices=lang_choices, value='zh_CN')
            tgt_dd = gr.Dropdown(label='目标语言', choices=lang_choices, value='en_US')
            tran_api_dd = gr.Dropdown(label='接口', choices=api_choices, value=default_api)
        text_in = gr.Textbox(label='原文', lines=3, value='夕阳下的城市，一位长发少女')
        btn_tran = gr.Button('翻译', variant='primary')
        text_out = gr.Textbox(label='译文', lines=3, interactive=False)

        def _refresh():
            return _status_markdown()

        def _download(asset_id):
            """流式输出下载进度（gradio 生成器：边下边刷日志框）。"""
            if not asset_id:
                yield _status_markdown(), '请先选择要下载的模型'
                return
            last = ''
            for text in runtime.download_iter([asset_id]):
                last = text
                yield gr.update(), text
            yield _status_markdown(), last

        def _download_recommended():
            ids = registry.recommended_asset_ids()
            last = ''
            for text in runtime.download_iter(ids):
                last = text
                yield gr.update(), text
            yield _status_markdown(), last

        def _init(api_key):
            try:
                info = registry.get_api(api_key)
                if not info:
                    return _status_markdown(), f'❌ 未知接口 {api_key}'
                asset_id = 'opus_en_zh' if info['engine'] == 'opus_mt' else runtime.pick_asset_id(info)
                if not asset_id:
                    return _status_markdown(), '❌ 该接口没有登记任何模型'
                entry = runtime.load_asset(asset_id)
                return _status_markdown(), f'✅ {entry["repo"]} 已加载（{entry["device"]}/{entry["dtype"]}，{entry.get("load_seconds")}s）'
            except Exception as e:
                return _status_markdown(), f'❌ {type(e).__name__}: {e}'

        def _unload():
            try:
                runtime.unload(None)
                return _status_markdown(), '✅ 已卸载'
            except Exception as e:
                return _status_markdown(), f'❌ {type(e).__name__}: {e}'

        def _translate(api_key, src, tgt, text):
            try:
                res = integration.local_translate(text, src, tgt, api_key)
                if res.get('success'):
                    return res.get('translated_text') or ''
                return f'❌ {res.get("message")}'
            except Exception:
                return '❌ ' + traceback.format_exc(limit=2)

        btn_refresh.click(_refresh, outputs=[status_md])
        btn_dl.click(_download, inputs=[asset_dd], outputs=[status_md, log_box])
        btn_dl_rec.click(_download_recommended, outputs=[status_md, log_box])
        btn_init.click(_init, inputs=[api_dd], outputs=[status_md, log_box])
        btn_unload.click(_unload, outputs=[status_md, log_box])
        btn_tran.click(_translate, inputs=[tran_api_dd, src_dd, tgt_dd, text_in], outputs=[text_out])

    return demo, TAB_NAME, 'lpd_tab'
