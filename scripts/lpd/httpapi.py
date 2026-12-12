"""FastAPI 路由：状态 / 下载 / 初始化 / 卸载 / 试译。"""
from . import config, integration, registry, runtime

PREFIX = '/lpd'


def _ok(**kw):
    d = {'success': True}
    d.update(kw)
    return d


def _fail(message):
    return {'success': False, 'message': message}


def _status_payload():
    return _ok(
        config=config.as_dict(),
        models_dir=runtime.models_dir_info(),
        loaded=runtime.loaded_info(),
        integration=integration.status(),
        assets=[runtime.asset_state(a['id']) for a in registry.all_assets()],
        discovered=[a['label'] for a in registry.discover_local_assets()],
        apis=[{'key': a['key'], 'name': a['name'], 'engine': a['engine'], 'asset': a.get('asset')} for a in registry.api_list()],
    )


def register(app):
    if app is None:
        return False
    try:
        from fastapi import Body
    except Exception as e:
        print(f'[lpd] 注册路由失败（fastapi 不可用）：{e}')
        return False

    @app.get(PREFIX + '/status')
    def lpd_status():
        try:
            return _status_payload()
        except Exception as e:
            return _fail(f'{type(e).__name__}: {e}')

    @app.get(PREFIX + '/assets')
    def lpd_assets():
        try:
            return _ok(assets=[runtime.asset_state(a['id']) for a in registry.all_assets()],
        discovered=[a['label'] for a in registry.discover_local_assets()])
        except Exception as e:
            return _fail(f'{type(e).__name__}: {e}')

    @app.post(PREFIX + '/download')
    def lpd_download(payload: dict = Body(default=None)):
        try:
            payload = payload or {}
            ids = payload.get('assets') or ([payload['asset']] if payload.get('asset') else [])
            if not ids:
                return _fail('请指定要下载的模型 id')
            logs = []
            results = []
            for aid in ids:
                ok, msg = runtime.download(aid, log=lambda m: (logs.append(m), print('[lpd] ' + str(m))))
                results.append({'asset': aid, 'success': ok, 'message': msg})
            return _ok(results=results, logs=logs)
        except Exception as e:
            return _fail(f'{type(e).__name__}: {e}')

    @app.post(PREFIX + '/initialize')
    def lpd_initialize(payload: dict = Body(default=None)):
        try:
            payload = payload or {}
            api = payload.get('api')
            info = registry.get_api(api)
            if not info:
                return _fail(f'未知接口：{api}')
            if info['engine'] == 'opus_mt':
                asset_id = 'opus_en_zh'
            else:
                asset_id = runtime.pick_asset_id(info)
            entry = runtime.load_asset(asset_id)
            return _ok(message=f'{asset_id} 已加载（{entry["device"]}/{entry["dtype"]}，{entry.get("load_seconds")}s）',
                       loaded=runtime.loaded_info())
        except Exception as e:
            return _fail(f'{type(e).__name__}: {e}')

    @app.post(PREFIX + '/unload')
    def lpd_unload(payload: dict = Body(default=None)):
        try:
            payload = payload or {}
            return _ok(loaded=runtime.unload(payload.get('repo')))
        except Exception as e:
            return _fail(f'{type(e).__name__}: {e}')

    @app.post(PREFIX + '/translate')
    def lpd_translate(payload: dict = Body(default=None)):
        try:
            payload = payload or {}
            api = payload.get('api') or 'lpd_opus_mt'
            from_lang = payload.get('from_lang') or 'zh_CN'
            to_lang = payload.get('to_lang') or 'en_US'
            text = payload.get('texts')
            if text is None:
                text = payload.get('text')
            return integration.local_translate(text, from_lang, to_lang, api)
        except Exception as e:
            return _fail(f'{type(e).__name__}: {e}')

    @app.post(PREFIX + '/config')
    def lpd_config(payload: dict = Body(default=None)):
        try:
            ok, msg = config.save(payload or {})
            return _ok(**({'message': msg, 'config': config.as_dict()} if ok else {'success': False, 'message': msg}))
        except Exception as e:
            return _fail(f'{type(e).__name__}: {e}')

    print(f'[lpd] 路由已注册：{PREFIX}/status, /lpd/assets, /lpd/download, /lpd/initialize, /lpd/translate')
    return True
