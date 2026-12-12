"""安装依赖。

要点：
- sentencepiece 必须可导入，且用 0.2.2：0.2.3 的 pb2 由 protobuf 7.x 生成，
  与本环境 protobuf 6.x 运行时不兼容（VersionError: gencode 7.36.1 runtime ...）。
- mBART-50 仓库没有 tokenizer.json，缺 sentencepiece 时 transformers 会走
  convert_slow_tokenizer 的 tiktoken 兜底分支并抛 `'NoneType' object has no attribute 'endswith'`。
- OPUS-MT (Marian) 的预处理需要 sacremoses（可选但建议装）。
"""
import subprocess
import sys


def _pip(args):
    cmd = [sys.executable, '-m', 'pip'] + args
    print(f'[lpd] pip {" ".join(args)}')
    try:
        subprocess.run(cmd, check=False)
    except Exception as e:
        print(f'[lpd] 执行 pip 失败：{e}')


def _sp_version():
    try:
        from importlib.metadata import version
        return version('sentencepiece')
    except Exception:
        return None


def _installed(name):
    try:
        from importlib.metadata import version
        version(name)
        return True
    except Exception:
        return False


def run():
    v = _sp_version()
    if v is None:
        _pip(['install', 'sentencepiece==0.2.2'])
    elif v != '0.2.2':
        print(f'[lpd] sentencepiece 版本为 {v}，为兼容 protobuf 6.x 将重装为 0.2.2')
        _pip(['install', 'sentencepiece==0.2.2'])

    if not _installed('sacremoses'):
        _pip(['install', 'sacremoses'])

    for pkg in ('transformers', 'huggingface_hub'):
        if not _installed(pkg):
            _pip(['install', pkg])


if __name__ == '__main__':
    run()
