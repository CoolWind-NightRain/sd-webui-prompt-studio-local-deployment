"""离线自检：确认注入生效，并直接调用 physton 扩展的 translate() 走本地模型。

用法（在 webui 根目录）：
  "<webui>/python/python.exe" extensions/sd-webui-prompt-studio-local-deployment/tests/selftest.py [api] [src] [tgt]
"""
import os
import sys

THIS = os.path.abspath(__file__)
EXT_DIR = os.path.dirname(os.path.dirname(THIS))
WEBUI = os.path.dirname(os.path.dirname(os.path.dirname(EXT_DIR)))  # extensions/<ext> -> webui
STUDIO = os.path.join(os.path.dirname(EXT_DIR), 'sd-webui-prompt-studio-neo')

sys.path.insert(0, EXT_DIR)
import lpd_cli  # noqa: E402

lpd = lpd_cli.load()

if STUDIO not in sys.path:
    sys.path.insert(0, STUDIO)
if WEBUI not in sys.path:
    sys.path.insert(0, WEBUI)
try:
    os.chdir(WEBUI)
except Exception:
    pass


def main():
    api = sys.argv[1] if len(sys.argv) > 1 else 'lpd_mbart50'
    src = sys.argv[2] if len(sys.argv) > 2 else 'en_US'
    tgt = sys.argv[3] if len(sys.argv) > 3 else 'zh_CN'

    print('[1] models_dir =', lpd.config.models_dir())

    import scripts.physton_prompt.get_translate_apis as api_mod
    try:
        import scripts.physton_prompt.translate as tr_mod
    except Exception as e:
        print('[!] 导入 scripts.physton_prompt.translate 失败：', type(e).__name__, e)
        tr_mod = None

    print('[2] 注入前接口数 =', len(api_mod.get_translate_apis()['apis']))
    ok = lpd.integration.patch_all()
    print('[3] patch_all =', ok, lpd.integration.status()['message'])

    data = api_mod.get_translate_apis()
    keys = [c['key'] for g in data['apis'] for c in g['children']]
    print('[4] 下拉里出现本地接口 =', [k for k in keys if k.startswith('lpd_')])
    off = [g for g in data['apis'] if g.get('type') == 'offline_api']
    print('[4b] 离线分组 =', [(c['key'], c['name'], len(c.get('support') or {})) for g in off for c in g['children']])

    if tr_mod is None:
        print('[5] 跳过 translate()，改走 integration.local_translate')
        for text, s, t in (('1girl, solo, long hair', 'en_US', 'zh_CN'), ('夕阳下的城市，一位长发少女', 'zh_CN', 'en_US')):
            r = lpd.integration.local_translate(text, s, t, api)
            print('   ', s, '->', t, '|', text, '=>', r['translated_text'], '| success =', r['success'], r['message'])
        return

    print('[5] 通过 physton translate() 调用（真集成路径）')
    cases = [('1girl, solo, long hair', 'en_US', 'zh_CN'), ('夕阳下的城市，一位长发少女', 'zh_CN', 'en_US')]
    for text, s, t in cases:
        r = tr_mod.translate(text, s, t, api)
        print(f'    {s} -> {t} | {text} => {r.get("translated_text")!r} | success={r.get("success")} {r.get("message")}')
    r = tr_mod.translate(['1girl', '1boy', '', 'long hair'], 'en_US', 'zh_CN', api)
    print('    批量 =>', r.get('translated_text'), '| success =', r.get('success'), r.get('message'))
    r = tr_mod.translate('hello', 'en_US', 'zh_CN', 'google_free')
    print('    非本地接口仍走原逻辑 =>', r.get('success'), r.get('message'))


if __name__ == '__main__':
    main()
