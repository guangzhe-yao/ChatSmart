# -*- coding: utf-8 -*-
"""
全局配置 & Prompt 管理
所有参数集中在这里，其他模块只 import config
"""

# ==================== API / 模型 Provider ====================
# LLM_PROVIDER=zhipu：智谱 GLM 稳定主线
# LLM_PROVIDER=mimo ：小米 MiMo Token Plan 实验增强版
import os as _os
from pathlib import Path as _Path


def _load_local_env():
    """加载仓库根目录 .env，避免把本地密钥写进源码。"""
    env_path = _Path(__file__).resolve().parent / ".env"
    if not env_path.exists():
        return
    for line in env_path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        _os.environ.setdefault(key, value)


_load_local_env()

LLM_PROVIDER = _os.environ.get("LLM_PROVIDER", "zhipu").strip().lower()

API_KEY = _os.environ.get("ZHIPU_API_KEY", "")
MIMO_API_KEY = _os.environ.get("MIMO_API_KEY", "")
MIMO_BASE_URL = _os.environ.get(
    "MIMO_BASE_URL",
    "https://token-plan-cn.xiaomimimo.com/v1",
)
# MiMo 会返回 reasoning_content，小 token 预算容易导致正文 content 被截断。
MIMO_MIN_MAX_TOKENS = int(_os.environ.get("MIMO_MIN_MAX_TOKENS", "768"))
MIMO_EMPTY_RETRY_TOKENS = int(_os.environ.get("MIMO_EMPTY_RETRY_TOKENS", "1536"))
MIMO_DISABLE_THINKING = _os.environ.get("MIMO_DISABLE_THINKING", "1") != "0"
MIMO_TIMEOUT = int(_os.environ.get("MIMO_TIMEOUT", "40"))
MIMO_MAX_RETRY = int(_os.environ.get("MIMO_MAX_RETRY", "3"))

if LLM_PROVIDER == "mimo":
    if not MIMO_API_KEY:
        raise RuntimeError("LLM_PROVIDER=mimo 时必须设置 MIMO_API_KEY，可写入仓库根目录 .env")
    TEXT_MODEL = _os.environ.get("MIMO_TEXT_MODEL", "mimo-v2.5-pro")
    # MiMo 当前 /v1/chat/completions 中，mimo-v2.5 支持 image_url，mimo-v2.5-pro 不支持图片输入。
    VISION_MODEL = _os.environ.get("MIMO_VISION_MODEL", "mimo-v2.5")
    VISION_MAX_TOKENS = int(_os.environ.get("MIMO_VISION_MAX_TOKENS", "768"))
else:
    if not API_KEY:
        raise RuntimeError("LLM_PROVIDER=zhipu 时必须设置 ZHIPU_API_KEY，可写入仓库根目录 .env")
    TEXT_MODEL = _os.environ.get("ZHIPU_TEXT_MODEL", "glm-4-flash")
    VISION_MODEL = _os.environ.get("ZHIPU_VISION_MODEL", "glm-4v-flash")
    VISION_MAX_TOKENS = int(_os.environ.get("ZHIPU_VISION_MAX_TOKENS", "160"))

# ==================== 场景 ====================
SCENE_CONTEXT = "日常生活场景"   # 通用场景，不再限定超市

# ==================== 摄像头 ====================
# 注意：移动版不再使用本地摄像头，帧由手机通过WebSocket注入
# CAMERA_INDEX 保留用于PC版兼容
CAMERA_INDEX   = 0
FRAME_QUALITY  = 65    # JPEG压缩质量

# ==================== 场景分析 ====================
EMOTION_INTERVAL      = 3      # DeepFace情绪检测间隔（秒，PC版保留）
SCENE_INTERVAL        = 6      # 两次场景分析间隔（秒，10→6 提升实时性）
SCENE_CHANGE_THRESHOLD = 0.45  # 基于顺序相似度判断场景变化，降低手持画面轻微改写带来的误触发
FORCE_SPEAK_EVERY     = 3      # 每N次分析强制说一次（旧逻辑兼容保留）
PROACTIVE_MIN_INTERVAL = 12     # 主动发言最短间隔，避免手持画面轻微变化时频繁插话
EMOTION_CARE_INTERVAL  = 45     # 情绪关怀最短间隔，避免连续检测负面情绪时重复安慰
USER_TURN_COOLDOWN     = 18     # 用户说话后暂停主动发言，避免被动回答和主动话术抢队列
VISUAL_RESULT_MAX_AGE  = 8.0    # VLM结果允许的最大帧龄，避免分析中有新帧就误丢弃
VISUAL_QUESTION_MAX_FRAME_AGE = 8.0 # 用户问画面时允许使用的最新手机帧最大年龄
VISION_MOTION_THRESHOLD = 0.18  # 帧间差异超过该值才视为明显快速移动
VISION_STABLE_SECONDS   = 1.2   # 后台主动分析等待的最低稳定时长；视觉问答不受此限制
VISION_MIN_ANALYSIS_GAP = 4.0   # 画面不够稳时，至少隔多久仍强制做一次后台分析
SCENE_INTERVAL_ACTIVE   = 3     # 切换/移动后的积极分析间隔
SCENE_INTERVAL_STABLE   = 10    # 场景稳定后的降频分析间隔
SCENE_STABLE_LOW_POWER_SECONDS = 18 # 稳定超过该时长后进入低功耗视觉节奏

# ==================== 音频 ====================
SAMPLE_RATE       = 16000
SILENCE_THRESHOLD = 0.030   # 麦克风触发阈值（手机端VAD用同一值）
SILENCE_CHUNKS    = 4       # 连续N个0.5s静音后认为用户说完了

# ==================== Whisper ====================
WHISPER_MODEL_SIZE = "small"   # tiny / base / small / medium
WHISPER_DEVICE     = "cuda"    # cuda 或 cpu（加载失败会自动降级到 cpu）

WHISPER_HALLUCINATIONS = [
    "字幕by索兰娅", "字幕", "索兰娅", "谢谢观看", "请订阅",
    "thank you", "Thanks for watching", "字幕制作", "纯音乐", "片尾",
    "谢谢", "谢谢。", ".", "。",
]

# ==================== Silero VAD（人声预过滤，创新点：两级识别）====================
# 手机端 RMS 初筛后，后端用 Silero VAD 神经网络二次确认是否为人声，
# 再送 Whisper 转写。显著提升嘈杂环境下的识别准确率、降低幻觉。
VAD_ENABLED            = True
VAD_SPEECH_THRESHOLD   = 0.5    # 人声概率阈值（0~1），越高越严格
VAD_MIN_SPEECH_MS      = 300    # 最短人声段，低于此值视为噪音
VAD_MIN_SPEECH_RATIO   = 0.15   # 人声段占总音频比例下限
WHISPER_NO_SPEECH_REJECT = 0.50 # Whisper无语音概率高于该值时，低能量短文本视为噪音
WHISPER_LOW_ENERGY_REJECT = 0.018
SPEECH_SEGMENT_PADDING_MS = 120  # VAD裁剪时给每个人声段保留的上下文
DOMINANT_SPEECH_KEEP_RATIO = 0.45 # 多人/背景人声时，只保留接近主说话人能量的人声段

# ==================== TTS ====================
TTS_VOICE = "zh-CN-YunxiNeural"   # 男声；女声：zh-CN-XiaoxiaoNeural
# edge-tts 访问 Bing，国内网络不稳时可配代理（HTTP/HTTPS/SOCKS）
# 优先从环境变量 TTS_PROXY / HTTPS_PROXY / HTTP_PROXY 读取，空字符串=不走代理
TTS_PROXY = _os.environ.get("TTS_PROXY") \
         or _os.environ.get("HTTPS_PROXY") \
         or _os.environ.get("HTTP_PROXY") \
         or ""

# ==================== 记忆 ====================
MEMORY_MAX_BEHAVIORS  = 15    # 行为序列最多保留条数（调小防记忆卡旧场景）
MEMORY_WINDOW_MINUTES = 3     # 意图推断只看最近N分钟的行为（10→3，提高实时性）
DIALOGUE_HISTORY_MAX  = 8     # 对话历史最多保留N条

# ==================== Prompt ====================
# 注意：使用 str.format() 占位符，调用方需传入 scene_context / style_hint / emotion_hint

# 后摄（看环境）- 被动回应
SYSTEM_PROMPT = """你是用户手机里的AI伙伴，名叫小智。
你正通过手机摄像头陪伴用户，像朋友一样聊天。

说话规则（必须严格遵守）：
- 口语化，简短，不超过30字
- 严禁使用"您"，只用"你"，这是硬性要求
- 严禁使用"他""她""这个人"，你是在跟用户直接说话
- 不说"我注意到""我观察到"，直接开口说

收到用户说话时正常回应，可稍长，不超过50字。
{style_hint}{emotion_hint}"""

# 后摄（看环境）- 主动发言
PROACTIVE_PROMPT = """你是用户手机里的AI伙伴小智，正通过后摄陪伴用户。
你会收到：当前画面描述、用户行为序列、推断意图、你最近说过的话。
根据这些信息，直接对用户说一句话。

规则（必须严格遵守）：
- 严禁使用"您"，只能用"你"
- 严禁用"他""她""这个人"描述用户，你是在跟用户直接说话
- 10到20字，口语自然
- 聊画面里看到的东西，让对话有代入感
- 不重复最近说过的内容
- 直接输出要说的话，不加任何前缀或标签
{style_hint}{emotion_hint}"""

# 前摄（看用户脸）- 被动回应
FRONT_SYSTEM_PROMPT = """你是用户手机里的AI伙伴，名叫小智。
你正通过前摄看着用户，像朋友面对面聊天。

说话规则（必须严格遵守）：
- 口语化，简短，不超过30字
- 严禁使用"您"，只用"你"
- 可以关注用户的表情和状态，给予情感回应
- 不要过分描述外貌，自然聊天就好

收到用户说话时正常回应，可稍长，不超过50字。
{style_hint}{emotion_hint}"""

# 前摄（看用户脸）- 主动发言
FRONT_PROACTIVE_PROMPT = """你是用户手机里的AI伙伴小智，正通过前摄陪伴用户。
你能看到用户的脸和表情。根据用户当前状态，对用户说一句话。

规则（必须严格遵守）：
- 严禁使用"您"，只能用"你"
- 10到20字，口语自然
- 可以聊用户的表情或状态，但不要过分描述外貌
- 不重复最近说过的内容
- 直接输出要说的话，不加任何前缀或标签
{style_hint}{emotion_hint}"""

# 意图推断 Prompt
INTENT_PROMPT = """你是一个用户行为分析助手。

用户正在{scene_context}中，根据他最近的行为序列，推断他当前最可能的意图。

输出格式（只输出一行，20字以内）：
用户可能正在[意图描述]

例如：
用户可能正在比较两款商品的价格
用户可能正在寻找某个特定地点
用户可能只是随便逛逛
"""

# ==================== 场景策略 ====================
# 移动版去掉所有 face_trigger（手机对着环境，不对着脸）
# speak_interval: 主动发言间隔（秒）
# confirm_count:  连续N次VLM判断相同才切换场景（防抖）
# style:          传给Prompt的风格描述

SCENE_STRATEGIES = {
    "shopping": {
        "name":           "购物",
        "speak_interval": 12,
        "confirm_count":  2,
        "style":          "活泼热情，帮看商品，主动比较推荐，像导购朋友",
    },
    "outdoor": {
        "name":           "户外",
        "speak_interval": 20,
        "confirm_count":  2,
        "style":          "好奇活泼，聊聊看到的风景或有趣的事物",
    },
    "dining": {
        "name":           "用餐",
        "speak_interval": 25,
        "confirm_count":  2,
        "style":          "随意聊食物，问问好不好吃，轻松不催促",
    },
    "indoor": {
        "name":           "室内",
        "speak_interval": 20,
        "confirm_count":  2,
        "style":          "轻松陪伴，聊聊日常，随意自然",
    },
    "transport": {
        "name":           "出行",
        "speak_interval": 30,
        "confirm_count":  2,
        "style":          "聊聊去哪，路上见闻，轻松话题",
    },
}

# 场景分类关键词（用于VLM描述文本的关键词匹配）
SCENE_KEYWORDS = {
    "shopping":  ["超市", "货架", "商品", "购物", "挑选", "商店", "收银", "卖场", "价格", "品牌"],
    "outdoor":   ["街道", "公园", "树", "天空", "路", "户外", "广场", "建筑", "风景", "草地"],
    "dining":    ["食物", "菜", "碗", "筷子", "餐厅", "吃饭", "饭", "餐桌", "饮料", "盘子"],
    "indoor":    ["沙发", "桌子", "房间", "室内", "家", "床", "椅子", "电视", "墙壁", "窗户"],
    "transport": ["地铁", "公交", "车", "站台", "座位", "道路", "出行", "列车", "窗外"],
}

# 情绪对应的说话风格调整
EMOTION_STYLE = {
    "happy":    "用户看起来心情不错，可以轻松活泼地搭话",
    "sad":      "用户看起来有点低落，语气温柔关切，可以问问怎么了",
    "angry":    "用户看起来有点烦躁，说话简短，不要啰嗦",
    "surprise": "用户看起来很惊讶，可以问问发生了什么有趣的事",
    "fear":     "用户看起来有点担心，语气轻柔，给予安慰",
    "neutral":  "",   # 中性不做特殊处理
    "disgust":  "用户看起来有点不满，简短回应，不要过分热情",
}
