"""模型注册表：语言映射、可下载资产、对外暴露的翻译接口(api key)。"""
import json
import os
import re
import time

# ---------------------------------------------------------------------------
# 语言映射
# 键 = prompt-studio / prompt-all-in-one 使用的语言代码（如 zh_CN / en_US）
# 值 = 具体模型使用的语言代码
# ---------------------------------------------------------------------------

# mBART-50（FAIRSEQ 风格代码）
MBART_SUPPORT = {
    'ar_SA': 'ar_AR', 'cs_CZ': 'cs_CZ', 'de_DE': 'de_DE', 'en_US': 'en_XX', 'en_GB': 'en_XX',
    'es_ES': 'es_ES', 'et_EE': 'et_EE', 'fi_FI': 'fi_FI', 'fr_FR': 'fr_XX', 'fr_CA': 'fr_XX',
    'gu_IN': 'gu_IN', 'hi_IN': 'hi_IN', 'it_IT': 'it_IT', 'ja_JP': 'ja_XX', 'kk_KZ': 'kk_KZ',
    'ko_KR': 'ko_KR', 'lt_LT': 'lt_LT', 'lv_LV': 'lv_LV', 'my_MM': 'my_MM', 'ne_NP': 'ne_NP',
    'nl_NL': 'nl_XX', 'ro_RO': 'ro_RO', 'ru_RU': 'ru_RU', 'si_LK': 'si_LK', 'tr_TR': 'tr_TR',
    'vi_VN': 'vi_VN', 'zh_CN': 'zh_CN', 'zh_TW': 'zh_CN',
    'af_ZA': 'af_ZA', 'az_Latn_AZ': 'az_AZ', 'az_AZ': 'az_AZ', 'bn_BD': 'bn_IN', 'fa_IR': 'fa_IR',
    'he_IL': 'he_IL', 'hr_HR': 'hr_HR', 'id_ID': 'id_ID', 'ka_GE': 'ka_GE', 'km_KH': 'km_KH',
    'mk_MK': 'mk_MK', 'ml_IN': 'ml_IN', 'mn_MN': 'mn_MN', 'mn_Cyrl_MN': 'mn_MN', 'mn_Mong_CN': 'mn_MN',
    'mr_IN': 'mr_IN', 'pl_PL': 'pl_PL', 'ps_AF': 'ps_AF', 'pt_BR': 'pt_XX', 'pt_PT': 'pt_XX',
    'sv_SE': 'sv_SE', 'sw_KE': 'sw_KE', 'ta_IN': 'ta_IN', 'te_IN': 'te_IN', 'th_TH': 'th_TH',
    'tl_PH': 'tl_XX', 'uk_UA': 'uk_UA', 'ur_PK': 'ur_PK', 'xh_ZA': 'xh_ZA', 'gl_ES': 'gl_ES',
    'sl_SI': 'sl_SI',
}

# NLLB-200（FLORES-200 代码）
NLLB = {
    'ar_SA': 'arb_Arab', 'cs_CZ': 'ces_Latn', 'de_DE': 'deu_Latn', 'en_US': 'eng_Latn', 'en_GB': 'eng_Latn',
    'es_ES': 'spa_Latn', 'et_EE': 'est_Latn', 'fi_FI': 'fin_Latn', 'fr_FR': 'fra_Latn', 'fr_CA': 'fra_Latn',
    'gu_IN': 'guj_Gujr', 'hi_IN': 'hin_Deva', 'it_IT': 'ita_Latn', 'ja_JP': 'jpn_Jpan', 'kk_KZ': 'kaz_Cyrl',
    'ko_KR': 'kor_Hang', 'lt_LT': 'lit_Latn', 'lv_LV': 'lvs_Latn', 'my_MM': 'mya_Mymr', 'ne_NP': 'npi_Deva',
    'nl_NL': 'nld_Latn', 'ro_RO': 'ron_Latn', 'ru_RU': 'rus_Cyrl', 'si_LK': 'sin_Sinh', 'tr_TR': 'tur_Latn',
    'vi_VN': 'vie_Latn', 'zh_CN': 'zho_Hans', 'zh_TW': 'zho_Hant',
    'af_ZA': 'afr_Latn', 'az_AZ': 'azj_Latn', 'az_Latn_AZ': 'azj_Latn', 'bn_BD': 'ben_Beng',
    'fa_IR': 'pes_Arab', 'he_IL': 'heb_Hebr', 'hr_HR': 'hrv_Latn', 'id_ID': 'ind_Latn', 'ka_GE': 'kat_Geor',
    'km_KH': 'khm_Khmr', 'mk_MK': 'mkd_Cyrl', 'ml_IN': 'mal_Mlym', 'mn_MN': 'khk_Cyrl',
    'mn_Cyrl_MN': 'khk_Cyrl', 'mn_Mong_CN': 'khk_Cyrl', 'mr_IN': 'mar_Deva', 'pl_PL': 'pol_Latn',
    'ps_AF': 'pbt_Arab', 'pt_BR': 'por_Latn', 'pt_PT': 'por_Latn', 'sv_SE': 'swe_Latn', 'sw_KE': 'swh_Latn',
    'ta_IN': 'tam_Taml', 'te_IN': 'tel_Telu', 'th_TH': 'tha_Thai', 'tl_PH': 'tgl_Latn', 'uk_UA': 'ukr_Cyrl',
    'ur_PK': 'urd_Arab', 'xh_ZA': 'xho_Latn', 'gl_ES': 'glg_Latn', 'sl_SI': 'slv_Latn',
}

# M2M-100：语言代码就是两字母（与 mBART 前缀一致，如 zh_CN -> zh）
def m2m_code(ext_code):
    code = MBART_SUPPORT.get(ext_code)
    if code:
        return code.split('_')[0]
    if ext_code:
        return str(ext_code).split('_')[0]
    return None


def mbart_code(ext_code):
    return MBART_SUPPORT.get(ext_code)


def nllb_code(ext_code):
    return NLLB.get(ext_code)


# ---------------------------------------------------------------------------
# Hy-MT3（腾讯混元翻译模型，指令式：直接用语言全名写进 prompt）
# 键 = 扩展语言代码，值 = (中文全名, 英文全名)
# ---------------------------------------------------------------------------
HYMT_LANG_NAMES = {
    'zh_CN': ('中文', 'Chinese'),
    'zh_TW': ('繁体中文', 'Traditional Chinese'),
    'en_US': ('英语', 'English'),
    'en_GB': ('英式英语', 'British English'),
    'ja_JP': ('日语', 'Japanese'),
    'ko_KR': ('韩语', 'Korean'),
    'ru_RU': ('俄语', 'Russian'),
    'de_DE': ('德语', 'German'),
    'fr_FR': ('法语', 'French'),
    'fr_CA': ('法语', 'French'),
    'es_ES': ('西班牙语', 'Spanish'),
    'it_IT': ('意大利语', 'Italian'),
    'pt_PT': ('葡萄牙语', 'Portuguese'),
    'pt_BR': ('巴西葡萄牙语', 'Brazilian Portuguese'),
    'ar_SA': ('阿拉伯语', 'Arabic'),
    'th_TH': ('泰语', 'Thai'),
    'vi_VN': ('越南语', 'Vietnamese'),
    'id_ID': ('印尼语', 'Indonesian'),
    'ms_MY': ('马来语', 'Malay'),
    'tl_PH': ('菲律宾语', 'Filipino'),
    'tr_TR': ('土耳其语', 'Turkish'),
    'pl_PL': ('波兰语', 'Polish'),
    'nl_NL': ('荷兰语', 'Dutch'),
    'uk_UA': ('乌克兰语', 'Ukrainian'),
    'cs_CZ': ('捷克语', 'Czech'),
    'sk_SK': ('斯洛伐克语', 'Slovak'),
    'sv_SE': ('瑞典语', 'Swedish'),
    'fi_FI': ('芬兰语', 'Finnish'),
    'da_DK': ('丹麦语', 'Danish'),
    'nb_NO': ('挪威语', 'Norwegian'),
    'el_GR': ('希腊语', 'Greek'),
    'he_IL': ('希伯来语', 'Hebrew'),
    'hi_IN': ('印地语', 'Hindi'),
    'bn_BD': ('孟加拉语', 'Bengali'),
    'ta_IN': ('泰米尔语', 'Tamil'),
    'te_IN': ('泰卢固语', 'Telugu'),
    'ur_PK': ('乌尔都语', 'Urdu'),
    'fa_IR': ('波斯语', 'Persian'),
    'my_MM': ('缅甸语', 'Burmese'),
    'km_KH': ('高棉语', 'Khmer'),
    'lo_LA': ('老挝语', 'Lao'),
    'mn_MN': ('蒙古语', 'Mongolian'),
    'mn_Cyrl_MN': ('蒙古语', 'Mongolian'),
    'mn_Mong_CN': ('蒙古语', 'Mongolian'),
    'kk_KZ': ('哈萨克语', 'Kazakh'),
    'az_AZ': ('阿塞拜疆语', 'Azerbaijani'),
    'az_Latn_AZ': ('阿塞拜疆语', 'Azerbaijani'),
    'ka_GE': ('格鲁吉亚语', 'Georgian'),
    'hy_AM': ('亚美尼亚语', 'Armenian'),
    'sr_RS': ('塞尔维亚语', 'Serbian'),
    'hr_HR': ('克罗地亚语', 'Croatian'),
    'sl_SI': ('斯洛文尼亚语', 'Slovenian'),
    'bg_BG': ('保加利亚语', 'Bulgarian'),
    'ro_RO': ('罗马尼亚语', 'Romanian'),
    'hu_HU': ('匈牙利语', 'Hungarian'),
    'lt_LT': ('立陶宛语', 'Lithuanian'),
    'lv_LV': ('拉脱维亚语', 'Latvian'),
    'et_EE': ('爱沙尼亚语', 'Estonian'),
    'af_ZA': ('南非荷兰语', 'Afrikaans'),
    'sw_KE': ('斯瓦希里语', 'Swahili'),
    'am_ET': ('阿姆哈拉语', 'Amharic'),
    'ne_NP': ('尼泊尔语', 'Nepali'),
    'si_LK': ('僧伽罗语', 'Sinhala'),
    'ps_AF': ('普什图语', 'Pashto'),
    'uz_UZ': ('乌兹别克语', 'Uzbek'),
    'gl_ES': ('加利西亚语', 'Galician'),
    'ca_ES': ('加泰罗尼亚语', 'Catalan'),
    'eu_ES': ('巴斯克语', 'Basque'),
    'is_IS': ('冰岛语', 'Icelandic'),
    'mt_MT': ('马耳他语', 'Maltese'),
    'ga_IE': ('爱尔兰语', 'Irish'),
    'cy_GB': ('威尔士语', 'Welsh'),
    'be_BY': ('白俄罗斯语', 'Belarusian'),
    'yue_CN': ('粤语', 'Cantonese'),
    'bo_CN': ('藏语', 'Tibetan'),
    'ug_CN': ('维吾尔语', 'Uyghur'),
    'ku_TR': ('库尔德语', 'Kurdish'),
    'mk_MK': ('马其顿语', 'Macedonian'),
    'sq_AL': ('阿尔巴尼亚语', 'Albanian'),
    'bs_BA': ('波斯尼亚语', 'Bosnian'),
    'tt_RU': ('鞑靼语', 'Tatar'),
    'xh_ZA': ('科萨语', 'Xhosa'),
    'gu_IN': ('古吉拉特语', 'Gujarati'),
    'mr_IN': ('马拉地语', 'Marathi'),
    'ml_IN': ('马拉雅拉姆语', 'Malayalam'),
    'pa_IN': ('旁遮普语', 'Punjabi'),
    'kn_IN': ('卡纳达语', 'Kannada'),
}


def hymt_lang_name(ext_code, chinese_prompt=True):
    """把扩展语言代码换成 Hy-MT3 需要的语言全名。"""
    pair = HYMT_LANG_NAMES.get(ext_code)
    if pair:
        return pair[0] if chinese_prompt else pair[1]
    code = str(ext_code or '').split('_')[0]
    return code


def hymt_support():
    """Hy-MT3 的可用语言集合：我们登记过的全给，避免下拉里缺项。"""
    out = {}
    for code in list(HYMT_LANG_NAMES):
        out[code] = code
    for code in list(MBART_SUPPORT) + list(NLLB):
        out.setdefault(code, code)
    return out


def hymt_prompt(text, from_ext, to_ext):
    """按官方指令模板构造单句翻译 prompt。"""
    zh_tgt = str(to_ext).startswith('zh') or str(from_ext).startswith('zh')
    name = hymt_lang_name(to_ext, chinese_prompt=zh_tgt)
    if zh_tgt:
        return f'将以下文本翻译为{name}，注意只需要输出翻译后的结果，不要额外解释：\n\n{text}'
    return (f'Translate the following text into {name}. '
            f'Note that you should only output the translated result without any additional explanation:\n\n{text}')


# ---------------------------------------------------------------------------
# OPUS-MT：小模型语言对（约 75MB~300MB/个），支持英语中转
# ---------------------------------------------------------------------------
OPUS_PAIRS = {
    ('zh', 'en'): 'Helsinki-NLP/opus-mt-zh-en',
    ('en', 'zh'): 'Helsinki-NLP/opus-mt-en-zh',
    ('ja', 'en'): 'Helsinki-NLP/opus-mt-ja-en',
    ('en', 'ja'): 'Helsinki-NLP/opus-mt-en-jap',
    ('ko', 'en'): 'Helsinki-NLP/opus-mt-ko-en',
    ('ru', 'en'): 'Helsinki-NLP/opus-mt-ru-en',
    ('en', 'ru'): 'Helsinki-NLP/opus-mt-en-ru',
    ('de', 'en'): 'Helsinki-NLP/opus-mt-de-en',
    ('en', 'de'): 'Helsinki-NLP/opus-mt-en-de',
    ('fr', 'en'): 'Helsinki-NLP/opus-mt-fr-en',
    ('en', 'fr'): 'Helsinki-NLP/opus-mt-en-fr',
    ('es', 'en'): 'Helsinki-NLP/opus-mt-es-en',
    ('en', 'es'): 'Helsinki-NLP/opus-mt-en-es',
}

OPUS_LANGS = {'zh', 'en', 'ja', 'ko', 'ru', 'de', 'fr', 'es'}


def _opus_support():
    out = {}
    for code in MBART_SUPPORT:
        if str(code).split('_')[0] in OPUS_LANGS:
            out[code] = code
    # 兜底：至少保证中英可选
    out.setdefault('zh_CN', 'zh_CN')
    out.setdefault('en_US', 'en_US')
    return out


def _plain_support(table):
    return {k: k for k in table}


# ---------------------------------------------------------------------------
# 可下载资产
# ---------------------------------------------------------------------------
ASSETS = [
    {
        'id': 'mbart50_m2m',
        'engine': 'mbart50',
        'repo': 'facebook/mbart-large-50-many-to-many-mmt',
        'label': 'mBART-50 many-to-many（50 语互译，SD 提示词翻译主力）',
        'size_mb': 2400,
        'local_names': ['mbart-large-50-many-to-many-mmt'],
        'recommend': True,
    },
    {
        'id': 'nllb200_600m',
        'engine': 'nllb200',
        'repo': 'facebook/nllb-200-distilled-600M',
        'label': 'NLLB-200 distilled-600M（200 语互译，质量优于 mBART）',
        'size_mb': 2500,
        'local_names': ['nllb-200-distilled-600M'],
        'recommend': True,
    },
    {
        'id': 'm2m100_418m',
        'engine': 'm2m100',
        'repo': 'facebook/m2m100_418M',
        'label': 'M2M-100 418M（100 语互译，体积小）',
        'size_mb': 1900,
        'local_names': ['m2m100_418M'],
        'recommend': False,
    },
]

for (_src, _tgt), _repo in OPUS_PAIRS.items():
    ASSETS.append({
        'id': 'opus_' + _repo.split('/')[-1].replace('opus-mt-', '').replace('-', '_'),
        'engine': 'opus_mt',
        'repo': _repo,
        'label': f'OPUS-MT {_src} → {_tgt}（小而快，约 300MB）',
        'size_mb': 320,
        'local_names': [_repo.split('/')[-1]],
        'recommend': (_src, _tgt) in (('zh', 'en'), ('en', 'zh')),
        'pair': (_src, _tgt),
    })


ASSET_BY_ID = {a['id']: a for a in ASSETS}
ASSET_BY_REPO = {a['repo']: a for a in ASSETS}


# ---------------------------------------------------------------------------
# 腾讯 Hy-MT3（指令式大模型翻译）：GGUF / FP8 两种取样方式，同一套接口
# ---------------------------------------------------------------------------
ASSETS.extend([
    {
        'id': 'hymt3_18b_gguf',
        'engine': 'gguf',
        'repo': 'tencent/Hy-MT3-1.8B-GGUF',
        'file': 'Hy-MT3-1.8B-Q4_K_M.gguf',
        'target_dir': 'Hy-MT3-1.8B-GGUF',
        'label': 'Hy-MT3-1.8B GGUF Q4_K_M（llama.cpp，CPU 也能跑）',
        'size_mb': 1200,
        'local_names': ['Hy-MT3-1.8B-GGUF'],
        'recommend': True,
    },
    {
        'id': 'hymt3_18b_fp8',
        'engine': 'hf_causal',
        'repo': 'tencent/Hy-MT3-1.8B-FP8',
        'target_dir': 'Hy-MT3-1.8B-FP8',
        'label': 'Hy-MT3-1.8B FP8（transformers，走显卡）',
        'size_mb': 2300,
        'vram_mb': 4200,
        'local_names': ['Hy-MT3-1.8B-FP8'],
        'recommend': True,
    },
    {
        'id': 'hymt3_7b_gguf',
        'engine': 'gguf',
        'repo': 'tencent/Hy-MT3-7B-GGUF',
        'file': 'Hy-MT3-7B-Q4_K_M.gguf',
        'target_dir': 'Hy-MT3-7B-GGUF',
        'label': 'Hy-MT3-7B GGUF Q4_K_M（质量更好，体积大）',
        'size_mb': 4700,
        'local_names': ['Hy-MT3-7B-GGUF'],
        'recommend': False,
    },
    {
        'id': 'hymt3_7b_fp8',
        'engine': 'hf_causal',
        'repo': 'tencent/Hy-MT3-7B-FP8',
        'target_dir': 'Hy-MT3-7B-FP8',
        'label': 'Hy-MT3-7B FP8（transformers，需约 15GB 显存）',
        'size_mb': 7800,
        'vram_mb': 15000,
        'local_names': ['Hy-MT3-7B-FP8'],
        'recommend': False,
    },
])

ASSET_BY_ID.update({a['id']: a for a in ASSETS})
ASSET_BY_REPO.update({a['repo']: a for a in ASSETS})


def asset_for_repo(repo):
    return ASSET_BY_REPO.get(repo)


# ---------------------------------------------------------------------------
# 对外暴露给 prompt-studio / prompt-all-in-one 的 api
# ---------------------------------------------------------------------------


# ---------------------------------------------------------------------------
# 追加：腾讯 Hy-MT2 / Hy-MT3 非量化版（用户手动放进 models/ 也能被认出来）
# ---------------------------------------------------------------------------
ASSETS.extend([
    {
        'id': 'hymt3_18b',
        'engine': 'hf_causal',
        'repo': 'tencent/Hy-MT3-1.8B',
        'target_dir': 'Hy-MT3-1.8B',
        'label': 'Hy-MT3-1.8B bf16（transformers，需约 6GB 显存）',
        'size_mb': 3600,
        'vram_mb': 6000,
        'local_names': ['Hy-MT3-1.8B'],
        'recommend': False,
    },
    {
        'id': 'hymt2_18b',
        'engine': 'hf_causal',
        'repo': 'tencent/Hy-MT2-1.8B',
        'target_dir': 'Hy-MT2-1.8B',
        'label': 'Hy-MT2-1.8B bf16（transformers，需约 6GB 显存）',
        'size_mb': 4500,
        'vram_mb': 6000,
        'local_names': ['Hy-MT2-1.8B'],
        'recommend': False,
    },
    {
        'id': 'hymt2_18b_fp8',
        'engine': 'hf_causal',
        'repo': 'tencent/Hy-MT2-1.8B-FP8',
        'target_dir': 'Hy-MT2-1.8B-FP8',
        'label': 'Hy-MT2-1.8B FP8（transformers，走显卡）',
        'size_mb': 2500,
        'vram_mb': 4200,
        'local_names': ['Hy-MT2-1.8B-FP8'],
        'recommend': False,
    },
    {
        'id': 'hymt2_7b_fp8',
        'engine': 'hf_causal',
        'repo': 'tencent/Hy-MT2-7B-FP8',
        'target_dir': 'Hy-MT2-7B-FP8',
        'label': 'Hy-MT2-7B FP8（transformers，需约 15GB 显存）',
        'size_mb': 7800,
        'vram_mb': 15000,
        'local_names': ['Hy-MT2-7B-FP8'],
        'recommend': False,
    },
])

ASSET_BY_ID = {a['id']: a for a in ASSETS}
ASSET_BY_REPO = {a['repo']: a for a in ASSETS}


# ---------------------------------------------------------------------------
# 本地发现：扫描模型目录里「没登记在 ASSETS」的模型（用户自己拷进来的）
# ---------------------------------------------------------------------------
GGUF_QUANTS = [
    'q4_k_m', 'q5_k_m', 'q4_k_s', 'q5_k_s', 'q6_k', 'q8_0',
    'iq4_xs', 'iq4_nl', 'q3_k_m', 'q3_k_s', 'iq3_m', 'bf16', 'f16',
]

CAUSAL_TYPES = {
    'hunyuan_v1_dense', 'hunyuan_v1_moe', 'llama', 'qwen2', 'qwen2_moe', 'qwen3', 'qwen3_moe',
    'mistral', 'mixtral', 'gemma', 'gemma2', 'gemma3', 'phi3', 'glm', 'glm4', 'chatglm',
    'deepseek_v2', 'deepseek_v3', 'internlm2', 'baichuan', 'aquila', 'yi', 'falcon',
    'gpt_neox', 'gpt2', 'olmo', 'olmo2', 'cohere2', 'exaone', 'minicpm', 'smollm3',
}

_DISCOVERY = {'time': 0.0, 'assets': []}


def _slug(name):
    out = re.sub(r'[^a-z0-9]+', '_', str(name).lower()).strip('_')
    return (out[:40] or 'model')


def _declared_dirnames():
    names = set()
    for a in ASSETS:
        cand = [a.get('target_dir'), a['repo'].split('/')[-1]]
        cand.extend(a.get('local_names') or [])
        for n in cand:
            if n:
                names.add(str(n).lower())
    return names


def _dir_ggufs(path):
    out = []
    try:
        for name in os.listdir(path):
            low = name.lower()
            if low.endswith('.gguf') and not low.startswith('mmproj'):
                out.append(os.path.join(path, name))
    except OSError:
        pass
    return out


def _pick_gguf(files):
    def rank(p):
        low = os.path.basename(p).lower()
        for i, q in enumerate(GGUF_QUANTS):
            if q in low:
                return (i, len(low))
        return (len(GGUF_QUANTS), len(low))
    return sorted(files, key=rank)[0]


def _dir_weights(path):
    """返回 (权重文件列表, 总字节数)。"""
    files = []
    total = 0
    try:
        for name in os.listdir(path):
            low = name.lower()
            if not low.endswith(('.safetensors', '.bin')):
                continue
            if low.startswith(('tokenizer', 'special_tokens')):
                continue
            full = os.path.join(path, name)
            if not os.path.isfile(full):
                continue
            files.append(full)
            try:
                total += os.path.getsize(full)
            except OSError:
                pass
    except OSError:
        pass
    return files, total


def _scan_once():
    from . import config as _config
    try:
        dirs = _config.search_dirs()
    except Exception:
        dirs = []
    declared = _declared_dirnames()
    seen = set()
    out = []
    for root in dirs:
        if not root or not os.path.isdir(root):
            continue
        try:
            names = sorted(os.listdir(root))
        except OSError:
            continue
        for name in names:
            path = os.path.join(root, name)
            if not os.path.isdir(path) or name.startswith(('.', '_')):
                continue
            if name.lower() in declared:
                continue
            real = os.path.realpath(path)
            if real in seen:
                continue

            ggufs = _dir_ggufs(path)
            if ggufs:
                best = _pick_gguf(ggufs)
                size = 0
                try:
                    size = int(os.path.getsize(best) / 1048576)
                except OSError:
                    pass
                seen.add(real)
                out.append({
                    'id': 'local_gguf_' + _slug(name),
                    'engine': 'gguf',
                    'repo': 'local/' + name,
                    'file': os.path.basename(best),
                    'path': best,
                    'dir': path,
                    'local_only': True,
                    'n_ctx': 2048,
                    'disable_thinking': True,
                    'label': f'{name} / {os.path.basename(best)}（本地 GGUF）',
                    'size_mb': size,
                    'recommend': False,
                })
                continue

            cfg_path = os.path.join(path, 'config.json')
            if not os.path.isfile(cfg_path):
                continue
            try:
                with open(cfg_path, 'r', encoding='utf-8') as f:
                    cfg = json.load(f)
            except Exception:
                continue
            if not isinstance(cfg, dict):
                continue
            mtype = str(cfg.get('model_type') or '').lower()
            archs = [str(a) for a in (cfg.get('architectures') or [])]
            if mtype not in CAUSAL_TYPES and not any('CausalLM' in a for a in archs):
                continue
            files, total = _dir_weights(path)
            if not files:
                continue
            seen.add(real)
            out.append({
                'id': 'local_hf_' + _slug(name),
                'engine': 'hf_causal',
                'repo': 'local/' + name,
                'path': path,
                'dir': path,
                'local_only': True,
                'label': f'{name}（本地 transformers，{mtype or archs[:1]}）',
                'size_mb': int(total / 1048576),
                'recommend': False,
            })
    return out


def discover_local_assets(refresh=False, ttl=20.0):
    """扫描出「用户自己放进模型目录」的模型，缓存 ttl 秒。"""
    now = time.time()
    if not refresh and _DISCOVERY['assets'] and (now - _DISCOVERY['time']) < ttl:
        return list(_DISCOVERY['assets'])
    try:
        from . import config as _config
        enabled = bool(_config.get('discover_local_models', True))
    except Exception:
        enabled = True
    items = _scan_once() if enabled else []
    _DISCOVERY.update(time=now, assets=items)
    return list(items)


def all_assets():
    return list(ASSETS) + discover_local_assets()


def get_asset(asset_id):
    if asset_id in ASSET_BY_ID:
        return ASSET_BY_ID[asset_id]
    for a in discover_local_assets():
        if a['id'] == asset_id:
            return a
    return None


def asset_for_repo(repo):
    if repo in ASSET_BY_REPO:
        return ASSET_BY_REPO[repo]
    for a in discover_local_assets():
        if a['repo'] == repo:
            return a
    return None


# ---------------------------------------------------------------------------
# 对外暴露给 prompt-studio / prompt-all-in-one 的 api
# ---------------------------------------------------------------------------
_HELP_WIKI = {
    'title': '[prompt-all-in-one Wiki] Translation API Description / 翻译接口说明',
    'url': 'https://aiodoc.physton.com/TranslationApiConfiguration.html',
}


def _help(*repos):
    out = []
    for repo in repos:
        if repo:
            out.append({'title': f'[Hugging Face] {repo}', 'url': f'https://huggingface.co/{repo}'})
    out.append(dict(_HELP_WIKI))
    return out


APIS = [
    {
        'key': 'lpd_nllb200',
        'name': 'Meta(Facebook) / NLLB-200 distilled-600M（200 语互译）',
        'engine': 'nllb200',
        'asset': 'nllb200_600m',
        'support': _plain_support(NLLB),
        'help': _help('facebook/nllb-200-distilled-600M'),
    },
    {
        'key': 'lpd_m2m100',
        'name': 'Meta(Facebook) / M2M-100 418M（100 语互译）',
        'engine': 'm2m100',
        'asset': 'm2m100_418m',
        'support': _plain_support(MBART_SUPPORT),
        'help': _help('facebook/m2m100_418M'),
    },
    {
        'key': 'lpd_opus_mt',
        'name': 'Helsinki-NLP / OPUS-MT 小模型（中英为主，英语中转）',
        'engine': 'opus_mt',
        'asset': 'opus_en_zh',
        'support': _opus_support(),
        'help': _help('Helsinki-NLP/opus-mt-zh-en', 'Helsinki-NLP/opus-mt-en-zh'),
    },
    {
        'key': 'lpd_hymt3_18b',
        'name': 'Tencent / Hy-MT3-1.8B（指令翻译）',
        'engine': 'hymt',
        'assets': ['hymt3_18b_fp8', 'hymt3_18b', 'hymt3_18b_gguf'],
        'asset': 'hymt3_18b_fp8',
        'support': hymt_support(),
        'help': _help('tencent/Hy-MT3-1.8B-FP8', 'tencent/Hy-MT3-1.8B', 'tencent/Hy-MT3-1.8B-GGUF'),
    },
    {
        'key': 'lpd_hymt3_7b',
        'name': 'Tencent / Hy-MT3-7B（指令翻译，质量优先）',
        'engine': 'hymt',
        'assets': ['hymt3_7b_fp8', 'hymt3_7b_gguf'],
        'asset': 'hymt3_7b_fp8',
        'support': hymt_support(),
        'help': _help('tencent/Hy-MT3-7B-FP8', 'tencent/Hy-MT3-7B-GGUF'),
    },
    {
        'key': 'lpd_hymt2_18b',
        'name': 'Tencent / Hy-MT2-1.8B（指令翻译）',
        'engine': 'hymt',
        'assets': ['hymt2_18b_fp8', 'hymt2_18b'],
        'asset': 'hymt2_18b_fp8',
        'support': hymt_support(),
        'help': _help('tencent/Hy-MT2-1.8B-FP8', 'tencent/Hy-MT2-1.8B'),
    },
    {
        'key': 'lpd_hymt2_7b',
        'name': 'Tencent / Hy-MT2-7B（指令翻译，质量优先）',
        'engine': 'hymt',
        'assets': ['hymt2_7b_fp8'],
        'asset': 'hymt2_7b_fp8',
        'support': hymt_support(),
        'help': _help('tencent/Hy-MT2-7B-FP8'),
    },
]

API_BY_KEY = {a['key']: a for a in APIS}

# 空仓起步的推荐最小集
RECOMMENDED = ['opus_zh_en', 'opus_en_zh', 'mbart50_m2m']


def _local_apis():
    """把「本地发现」的模型也暴露成可选的翻译接口。"""
    out = []
    for asset in discover_local_assets():
        key = 'lpd_' + _slug(asset['repo'].split('/')[-1])
        if key in API_BY_KEY:
            continue
        out.append({
            'key': key,
            'name': '本地部署 / ' + asset['label'],
            'engine': 'hymt',
            'assets': [asset['id']],
            'asset': asset['id'],
            'support': hymt_support(),
            'help': [dict(_HELP_WIKI)],
            'discovered': True,
        })
    return out


def api_list():
    return list(APIS) + _local_apis()


NATIVE_MBART50 = {
    'key': 'mbart50',
    'name': 'Meta(Facebook) / mbart-large-50-many-to-many-mmt）',
    'engine': 'mbart50',
    'asset': 'mbart50_m2m',
    'support': dict(MBART_SUPPORT),
    'help': _help('facebook/mbart-large-50-many-to-many-mmt'),
}


def get_api(key):
    if key == 'mbart50':
        return NATIVE_MBART50
    if key in API_BY_KEY:
        return API_BY_KEY[key]
    for a in _local_apis():
        if a['key'] == key:
            return a
    return None


def api_keys():
    return [a['key'] for a in api_list()]


def recommended_asset_ids():
    return [aid for aid in RECOMMENDED if aid in ASSET_BY_ID]


def is_lpd_api(api):
    if not isinstance(api, str):
        return False
    if api.startswith('lpd_'):
        return True
    # 原生 mbart50 已被本扩展接管（初始化下载到本扩展 models/）
    return api == 'mbart50'


def api_support_item(api):
    """生成注入到 get_translate_apis() 里的条目。"""
    item = get_api(api)
    if not item:
        return None
    return {
        'key': item['key'],
        'name': item['name'],
        'concurrent': 999,
        'support': dict(item['support']),
        'config': [],
        'help': [dict(h) for h in (item.get('help') or []) if isinstance(h, dict)],
    }


