# sd-webui-prompt-studio-local-deployment

> **本地离线翻译接口**，给 `sd-webui-prompt-studio` / `prompt-all-in-one` 这类提示词扩展用，完全不依赖 Google / Bing / DeepL 等在线 API。
> 支持 mBART-50、NLLB-200、M2M-100、OPUS-MT、腾讯 Hy-MT2 / Hy-MT3（GGUF 或 FP8）、以及任意本地 GGUF 大模型。
> **仓库不含任何模型权重**：`models/` 是空的，模型在 WebUI 设置面板里点「下载 / 校验」按需拉到本地。

## 安装

```bash
cd <你的 WebUI 目录>/extensions
git clone https://github.com/CoolWind-NightRain/sd-webui-prompt-studio-local-deployment.git
```

重启 WebUI → **设置 → 本地翻译模型部署** → 选模型「下载 / 校验」→「初始化 / 预加载」→ 前端 Ctrl+F5 → 回 prompt-studio 的「翻译接口」下拉，选 `本地部署 / ...`。


给 **sd-webui-prompt-studio-neo** / **sd-webui-prompt-all-in-one-neo** 这类提示词翻译扩展加一组**本地离线翻译接口**，可完全脱离 Google / Bing / DeepL 等在线接口工作。

- 不改对方任何文件：只在 WebUI 进程里给对方的 `get_translate_apis()` 和 `translate()` 打包装函数（monkey patch）。
- 因此对方扩展升级、重新 `git pull` 都不会覆盖这里的东西，只要本扩展还在，注入就一直生效。
- 模型文件默认放在**本扩展自己的 `models/`**（`models_dir` 默认 `models`），对方扩展升级/重装都碰不到；需要复用别处已有模型时用 `extra_models_dirs` 挂只读搜索目录。

## 原插件的【初始化】按钮也被接管了

prompt-studio 的「翻译接口 = facebook / mbart-large-50-many-to-one-mmt」那一项，是被对方前端**写死**在离线翻译分组里的，而且它的【初始化】按钮走的是 `/physton_prompt/mbart50_initialize`。

本扩展做了两件事：

- 把这一项**改名为** `本地部署 / mBART-50（点左侧【初始化】下载到本扩展 models）`，`key` 仍是 `mbart50`，所以前端照样渲染，选了它、点【初始化】的时候：
  1. 先检查本扩展 `models/mbart-large-50-many-to-many-mmt` 在不在；
  2. 不在就从 Hugging Face **下载到本扩展 `models/`**（不是对方扩展的 models）；
  3. 在就跳过下载，直接加载（cuda/fp16，约 66 秒），返回 `{"success": true}`。
- 同时把 `mbart50_translator` 的 `initialize()` / `translate()` 换成走本扩展的 runtime，所以它翻译时用的也是本扩展的模型和显存管理，不会去碰对方 `models/` 里那份。

对方原来的 `extensions/sd-webui-prompt-studio-neo/models/` 现在可以完全空着；本扩展不读它（除非你在 `extra_models_dirs` 里显式加回去）。

## 支持的接口

| 下拉里显示的名字 | 引擎 | 体积 | 说明 |
| --- | --- | --- | --- |
| 本地部署 / mBART-50 many-to-many | `facebook/mbart-large-50-many-to-many-mmt` | ~2.4 GB | 50 语互译，和内置 mBART 同源但支持任意方向 |
| 本地部署 / NLLB-200 distilled-600M | `facebook/nllb-200-distilled-600M` | ~2.5 GB | 200 语互译，句子级质量更好 |
| 本地部署 / M2M-100 418M | `facebook/m2m100_418M` | ~1.9 GB | 100 语互译，比 mBART 小 |
| 本地部署 / OPUS-MT 小模型 | `Helsinki-NLP/opus-mt-*` | 每个 ~300 MB | 中英/日英/韩英/俄英/德英/法英/西英，支持英语中转；短标签翻译最稳 |
| 本地部署 / Hy-MT3-1.8B | `tencent/Hy-MT3-1.8B-GGUF`（Q4_K_M）或 `tencent/Hy-MT3-1.8B-FP8` | ~1.3 GB / ~2.2 GB | 腾讯混元翻译模型，102 语，指令式；质量明显高于上面几个，CPU 也能跑 |
| 本地部署 / Hy-MT3-7B | `tencent/Hy-MT3-7B-GGUF`（IQ2/Q4_K_M/Q8_0）或 `tencent/Hy-MT3-7B-FP8` | ~2.7 / 4.7 / 7.9 GB | 同上，7B 版；GGUF 走 CPU，FP8 走显卡（bf16 反量化，约 15 GB 显存） |
| 本地部署 / Hy-MT2-1.8B | `tencent/Hy-MT2-1.8B` / `Hy-MT2-1.8B-FP8` | ~3.6 GB / ~2.2 GB | 上一代混元翻译，指令式，够用且比 MT3 稳 |
| 本地部署 / Hy-MT2-7B | `tencent/Hy-MT2-7B-FP8` | ~15 GB | 上一代 7B，FP8 走显卡 |
| 本地部署 / Qwen3.5-4B-… | 你自己丢弃任何 GGUF 到 `models/<随便起名>/` | 视量化而定 | **自动发现**：`models/` 下任何含 `.gguf` 的目录都会出现在下拉里，按通用 LLM + 翻译 prompt 驱动 |

提示词场景建议：

- **标签级短词**（`1girl, long hair`）→ 用 OPUS-MT 或 Hy-MT3-1.8B，快且不改写。
- **整句描述**（`a girl sitting on a bench at sunset`）→ 用 Hy-MT3-1.8B / NLLB-200 / mBART-50。
- **日/韩 → 英**：OPUS 有 `ja→en`、`ko→en`，效果好；**英 → 日/韩**只有 `en→ja`（无 `en→ko`），且日文输出会带空格，建议目标语言用 NLLB-200 或 Hy-MT3。
- **想要「按指令翻」**（地名保留、术语表、风格约束）→ Hy-MT3，它是指令式模型（`将以下文本翻译为{目标语言}，注意只需要输出翻译后的结果`），102 语互译。
- 显存紧张（< 4 GB 空闲）→ OPUS-MT 或 Hy-MT3-1.8B-GGUF 走 CPU 也够快。

## Hy-MT3（GGUF / FP8）细节

- **GGUF**：走 `llama-cpp-python`，`n_gpu_layers=-1`（能 offload 就全上 GPU，否则纯 CPU）。模型文件放在 `models/Hy-MT3-<size>-GGUF/`，程序按 `IQ2 → Q4_K_M → Q8_0` 顺序找第一个存在的。
- **FP8**：走 `transformers` 的因果 LM。官方权重是 `compressed-tensors` 的 **naive-quantized FP8**（权重存储为 `float8_e4m3fn` + 每层 `weight_scale`）。
  - 装了 `compressed-tensors` 就交给它处理；
  - 没装时本扩展会自己把 `weight_scale` 乘回权重（等价 bf16），实测与 GGUF 输出一致；
  - 必须 `del cfg.quantization_config`，置 `None` 会触发 `AttributeError: 'NoneType' object has no attribute 'get'`。
- **GGUF 的思考链**：`Hy-MT3`/`Qwen3.5` 这类模板带 `enable_thinking` 开关。本扩展会先用 GGUF 自带的 `tokenizer.chat_template` 亲手渲染（`jinja2` 沙箱），默认传 `enable_thinking=False`；万一模型仍然吐 `Thinking Process:` 前言，输出阶段还会再剥一次。想反开着思考就设 `"gguf_disable_thinking": false`。
- 首次调用会慢（CUDA 预热：FP8 1.8B 首次约 15~60 秒，GGUF 首次含 mmap 约 1~100 秒），之后单句都在 1 秒内。
- 两者都在 `models/` 下各自独立目录，删除重下互不影响。
- 本机（py3.13 + Windows）`llama-cpp-python` 只有 CPU 轮子（cu12x 都没有 cp313 win 轮子），所以 GGUF 是 CPU 推理；要 GPU 加速就用 FP8 那条路。

## 安装

1. 把整个 `sd-webui-prompt-studio-local-deployment` 目录放进 `<webui>/extensions/`。
2. 重启 WebUI。`install.py` 会检查 `sentencepiece==0.2.2`（版本不对会重装）、`sacremoses`、`transformers`、`huggingface_hub`。
3. 打开 WebUI **设置 → 本地翻译模型部署**：
   - 选模型 → 「下载 / 校验」；
   - 选接口 → 「初始化 / 预加载」（首次会加载进显存/内存）；
   - 刷新前端页面（Ctrl+F5），回到 prompt-studio 的「翻译接口」下拉，就能看到 `本地部署 / ...` 开头的项。

## 一个模型都没有时怎么下

面板顶部会提示「当前没有任何本地模型」，然后按三行走：

1. **点「下载推荐最小集」**（约 1.9 GB）＝ 中英双向 OPUS-MT（各 ~300 MB）+ Hy-MT3-1.8B GGUF Q4（~1.3 GB）。
   只要中英直译的话，也可以在下拉里单挑 `OPUS-MT zh → en`、`OPUS-MT en → zh`，两个共 ~600 MB。
2. **点「初始化 / 预加载」**，日志框里出现 `✅ … 已加载（cuda/float16，7.9s）` 就算成功。
3. **Ctrl+F5 刷新页面**，回 prompt-studio 的「翻译接口」下拉选 `本地部署 / OPUS-MT 小模型` 或 `本地部署 / Hy-MT3-1.8B`，点「测试」。

下载过程的细节：

- 「下载 / 校验」是**流式**的：日志框里每秒刷一行进度条（`███·· 12.3%  40.1 MB / 320.0 MB`），不会看起来像卡死；
- 支持断点续传，关掉页面/断网后重点一次会接着下；
- 已下载的模型再点一次只会立刻返回「已存在，跳过下载」；
- 下载落在 `models_dir`（默认本扩展 `models/`），目录会自动创建；
- 国内网络可在 `config.json` 里设 `"hf_endpoint": "https://hf-mirror.com"`（等价于 `HF_ENDPOINT`，会同时改写 `huggingface_hub.constants`，不用重启进程外的其他工具）；
- 失败时日志里会写清是网络还是目录权限问题；`allow_online_load` 保持 `false` 时，没下模型直接翻译不会偷偷触发几 GB 下载，只会返回「模型未下载：… 请到 设置 → 本地翻译模型部署 面板 …」。

## 目测检查点

- 设置页面板里 `接口注入` 一行应显示 `已注入 8 个本地翻译接口(...)`（含对 `mbart50` 的接管），日志里还会打印实际被替换的模块名。
- 模型目录里应能看到 `opus-mt-zh-en/`、`Hy-MT3-1.8B-GGUF/` 之类的目录；HF 缓存布局（`mbart-large-50-many-to-many-mmt/snapshots/<rev>/`）也认。

## 配置 `config.json`

```json
{
  "models_dir": "models",
  "extra_models_dirs": ["../sd-webui-prompt-studio-neo/models"],
  "device": "auto",
  "dtype": "auto",
  "max_loaded_models": 2,
  "unload_after_seconds": 0,
  "num_beams": 4,
  "max_new_tokens": 512,
  "inject_translate_apis": true,
  "preload_api": "",
  "preload_delay": 10,
  "allow_online_load": false
}
```

| 键 | 说明 |
| --- | --- |
| `models_dir` | 模型主目录**也是下载目标**，相对路径以本扩展根目录为基准，默认 `models`（本扩展自带，扩展升级不影响）。留空 = 自动（邻近扩展的 `models`，否则本扩展 `models/`）。也支持环境变量 `LPD_MODELS_DIR`。 |
| `extra_models_dirs` | 额外**只读**搜索目录（列表）。留空则自动挂上邻近扩展的 `sd-webui-prompt-studio-neo/models`、`sd-webui-prompt-all-in-one-neo/models`、`sd-webui-tagcomplete-prompt-all-in-one/models`。已有模型不用搬家，但**下载永远落在 `models_dir`**。 |
| `device` | `auto` / `cpu` / `cuda`。`auto` 会在空闲显存 > 模型估算占用的 1.35 倍时上 GPU。 |
| `dtype` | `auto` / `float16` / `float32`。 |
| `max_loaded_models` | 同时驻留的模型数，超出按 LRU 卸载（默认 2，够 OPUS 双向对）。 |
| `unload_after_seconds` | 空闲多少秒后自动卸载模型（0 = 常驻）。 |
| `num_beams` | 生成宽度，4 略慢但更稳；`1` 最快。 |
| `max_new_tokens` | 单次生成上限。 |
| `inject_translate_apis` | 关掉就不再往对方下拉里塞接口（只保留 `/lpd/*` 路由）。 |
| `preload_api` | 启动后台预加载哪个接口，如 `"lpd_opus_mt"`；留空不预加载。 |
| `preload_delay` | 预加载延迟秒数，避开 SD 自身加载模型的高峰。 |
| `allow_online_load` | 本地没有模型时是否允许直接从 Hugging Face 拉取。默认 `false`，避免选错接口时静默下载几个 GB。 |

改完保存会自动生效（下一次调用重新读取；`device`/`dtype` 对已加载的模型需先卸载）。

首次加载耗时参考（本机 CPU 侧读盘 + 上 GPU）：OPUS-MT ~8 秒，mBART-50 ~40~80 秒（2.4 GB 权重），加载后常驻，单次翻译 < 1 秒。

## HTTP 路由（可选，方便脚本调用）

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | `/lpd/status` | 配置、模型目录、已加载模型、注入状态、全部资产状态 |
| GET | `/lpd/assets` | 资产列表 + 是否已下载 |
| POST | `/lpd/download` | `{"asset": "opus_en_zh"}` 或 `{"assets": [...]}` |
| POST | `/lpd/initialize` | `{"api": "lpd_mbart50"}` 预加载 |
| POST | `/lpd/unload` | `{"repo": "可选"}`，不带则全卸载 |
| POST | `/lpd/translate` | `{"api":"lpd_opus_mt","from_lang":"zh_CN","to_lang":"en_US","text":"..."}` |
| POST | `/lpd/config` | 合并写入 config.json |

## 实现方式（为什么升级不会失效）

- 目标扩展里存在两个模块：`scripts.physton_prompt.get_translate_apis`（产出接口列表）与 `scripts.physton_prompt.translate`（真正发请求）。
- 本扩展在 `on_app_started` 时扫描 `sys.modules` **以及** `modules.script_loading.loaded_scripts`（扩展脚本不进 `sys.modules`），凡是持有这两个函数的模块，都把属性替换成包装函数：
  - `get_translate_apis()` → 调原函数，再把 4 个 `lpd_*` 条目塞进 `offline_api` 分组；
  - `translate(text, from_lang, to_lang, api, api_config)` → `api` 以 `lpd_` 开头就走本地推理，其余原样交给原函数。
- 只改运行时属性、不落盘，所以对方仓库怎么更新都碰不到它；本扩展自身也不依赖对方内部实现细节（只依赖这两个函数名与返回结构）。

## 排障

- **`'NoneType' object has no attribute 'endswith'`**：老问题，根源是 `sentencepiece` 不可导入 → transformers 走 tiktoken 兜底分支。本扩展加载 mBART 时会显式优先用本地 `tokenizer.json`（含 `sd-webui-prompt-studio-neo/models/tokenizer_mbart50.json`），并在 `install.py` 里锁定 `sentencepiece==0.2.2`（0.2.3 与 protobuf 6.x 不兼容）。
- **下拉里没出现本地接口**：先看面板里「接口注入」状态，再访问 `http://<host>:<port>/lpd/status`，确认 `integration.route_module_patched` 为 `true`（列表里的 `on_app_started` 表示路由模块也被替换了）；再确认对方扩展已加载（启动日志里应有 `scripts.physton_prompt` 相关导入）；最后 Ctrl+F5 刷新浏览器。
- **为什么必须管 `on_app_started`**：WebUI 用 `importlib.util.module_from_spec` 执行扩展脚本但**不注册进 `sys.modules`**，而 `/physton_prompt/get_config` 里的 `translate_apis` 正是那个模块持有的名字。早期版本只扫 `sys.modules`，所以本地接口进不了前端的离线翻译分组。现在同时扫 `modules.script_loading.loaded_scripts`。
- **选中本地接口后下面出现空的 `[?]`**：`help` 必须是 `[{title, url}]` 而不是纯文本，`config` 必须是 `null`；旧版本已修。
- **显存不够 / 卡顿**：`config.json` 里 `"device": "cpu"`，或改用 OPUS-MT。
- **OPUS 输出重复**（`long hair` → `长头发长发`）：已内置处理——对没有句末标点的短输入自动补 `.` 再译，输出后去掉补的句点。
- **Hy-MT3 报 `The following model_kwargs are not used by the model: ['token_type_ids']`**：Hunyuan dense 不吃 `token_type_ids`，本扩展已统一 pop 掉；只有自己写脚本时才需要注意。
- **Hy-MT3-FP8 输出乱码 / 全是奇怪符号**：FP8 权重必须乘回 `weight_scale`。见上面「FP8」一节，或 `pip install compressed-tensors` 让 transformers 自己处理。
- **GGUF 提示 `n_ctx_seq (2048) < n_ctx_train (262144)`**：正常，只用了 2048 上下文；提示词翻译够用，忽略即可。
- **7B GGUF 首次加载 ~90 秒**：4.7 GB 权重冷读 + CPU 上表，属正常；常驻后单句 < 1 秒。想快就配 `preload_api` 或让 `max_loaded_models` ≥ 2。
- **想完全停用**：删掉本扩展目录或把 `inject_translate_apis` 设为 `false` 后重启。

## 自检脚本

```bat
cd /d "<webui>"
python\python.exe extensions\sd-webui-prompt-studio-local-deployment\tests\selftest.py lpd_opus_mt zh_CN en_US
python\python.exe extensions\sd-webui-prompt-studio-local-deployment\tests\selftest.py lpd_hymt18 zh_CN en_US
```

会打印注入状态、下拉里出现的 `lpd_*` 键，并直接调用对方 `translate()` 走真集成路径（含批量与空串）。

## 完全空仓的一键自检

```bat
cd /d "<webui>"
python\python.exe extensions\sd-webui-prompt-studio-local-deployment\tests\selftest_empty.py
```

它会用临时目录（`_empty_state_test`）模拟「一个模型都没有」：
打印空仓面板提示 → 验证未下载时的错误文案 → 走 `download_iter()` 流式下载（默认只下 `opus_en_zh`，约 300 MB）→ 加载并双向翻译 → 删掉临时目录。

## 目录结构

```
sd-webui-prompt-studio-local-deployment/
├── install.py                    # 依赖检查（sentencepiece / sacremoses / transformers / huggingface_hub）
├── lpd_cli.py                    # 脱离 WebUI 的单文件加载器（自检脚本用）
├── config.json                   # 接口/模型/设备/下载源配置
├── models/                       # 空目录：模型下载到这里（不进 git）
├── scripts/
│   ├── prompt_local_deploy.py    # WebUI 入口：注入 + 路由 + 设置面板
│   └── lpd/
│       ├── registry.py           # 模型清单、接口清单、语言代码映射
│       ├── runtime.py            # 加载 / 推理 / 显存管理 / GGUF / FP8 反量化
│       ├── integration.py        # 对 physton 扩展的 monkey patch（含 mbart50 接管）
│       ├── httpapi.py            # /lpd/* 路由
│       ├── ui.py                 # 设置页 Gradio 面板
│       ├── config.py             # config.json 读写
│       └── paths.py              # 目录解析
└── tests/selftest.py             # 离线自检
```

## 许可

MIT，见 [LICENSE](LICENSE)。
