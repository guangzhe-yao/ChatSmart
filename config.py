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
# MiMo 会返回 reasoning_content；这里是单次 API 输出上限，不是账号总额度。
# 展示/真机调优阶段优先保证正文和 JSON 完整性，给足输出余量。
MIMO_MIN_MAX_TOKENS = int(_os.environ.get("MIMO_MIN_MAX_TOKENS", "1024"))
MIMO_EMPTY_RETRY_TOKENS = int(_os.environ.get("MIMO_EMPTY_RETRY_TOKENS", "2048"))
MIMO_DISABLE_THINKING = _os.environ.get("MIMO_DISABLE_THINKING", "1") != "0"
MIMO_TIMEOUT = int(_os.environ.get("MIMO_TIMEOUT", "40"))
MIMO_MAX_RETRY = int(_os.environ.get("MIMO_MAX_RETRY", "3"))
MIMO_VISION_TIMEOUT = int(_os.environ.get("MIMO_VISION_TIMEOUT", "12"))
MIMO_VISION_MAX_RETRY = int(_os.environ.get("MIMO_VISION_MAX_RETRY", "1"))
MIMO_VISION_QUESTION_TIMEOUT = int(_os.environ.get("MIMO_VISION_QUESTION_TIMEOUT", "10"))
MIMO_VISION_MIN_MAX_TOKENS = int(_os.environ.get("MIMO_VISION_MIN_MAX_TOKENS", "512"))
MIMO_VISION_EMPTY_RETRY_TOKENS = int(_os.environ.get("MIMO_VISION_EMPTY_RETRY_TOKENS", "2048"))

if LLM_PROVIDER == "mimo":
    if not MIMO_API_KEY:
        raise RuntimeError("LLM_PROVIDER=mimo 时必须设置 MIMO_API_KEY，可写入仓库根目录 .env")
    TEXT_MODEL = _os.environ.get("MIMO_TEXT_MODEL", "mimo-v2.5-pro")
    # MiMo 当前 /v1/chat/completions 中，mimo-v2.5 支持 image_url，mimo-v2.5-pro 不支持图片输入。
    VISION_MODEL = _os.environ.get("MIMO_VISION_MODEL", "mimo-v2.5")
    VISION_MAX_TOKENS = int(_os.environ.get("MIMO_VISION_MAX_TOKENS", "384"))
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
FRAME_QUALITY  = 80    # JPEG压缩质量；展示阶段提高给视觉模型的图像细节

# ==================== 场景分析 ====================
EMOTION_INTERVAL      = 3      # DeepFace情绪检测间隔（秒，PC版保留）
SCENE_INTERVAL        = 6      # 两次场景分析间隔（秒，10→6 提升实时性）
SCENE_CHANGE_THRESHOLD = 0.45  # 基于顺序相似度判断场景变化，降低手持画面轻微改写带来的误触发
FORCE_SPEAK_EVERY     = 3      # 每N次分析强制说一次（旧逻辑兼容保留）
PROACTIVE_MIN_INTERVAL = 12     # 主动发言最短间隔，避免手持画面轻微变化时频繁插话
EMOTION_CARE_INTERVAL  = 45     # 情绪关怀最短间隔，避免连续检测负面情绪时重复安慰
EMOTION_CARE_NEGATIVE_COUNT = 2 # 最近窗口内负面情绪达到该次数即可温和关怀
LIFESTYLE_CARE_INTERVAL = 90    # 工作/阅读等生活提醒最短间隔
WORK_REST_STABLE_SECONDS = 75   # 工作画面稳定超过该时长，可提醒喝水/休息
READING_REST_STABLE_SECONDS = 90 # 阅读/学习稳定超过该时长，可提醒放松眼睛
USER_TURN_COOLDOWN     = 18     # 用户说话后暂停主动发言，避免被动回答和主动话术抢队列
VISUAL_RESULT_MAX_AGE  = 15.0   # 后台VLM结果允许的最大处理耗时，避免模型稍慢时整轮主动分析被丢弃
VISUAL_QUESTION_MAX_FRAME_AGE = 3.0 # 用户问画面时允许使用的最新手机帧最大年龄
VISUAL_REFRESH_WAIT_SECONDS = 1.8 # 视觉问答时主动请求手机抓帧后等待新帧的最长时间
VISION_QUESTION_MAX_TOKENS = int(_os.environ.get("VISION_QUESTION_MAX_TOKENS", "512"))
VISION_MOTION_THRESHOLD = 0.18  # 帧间差异超过该值才视为明显快速移动
VISION_STABLE_SECONDS   = 1.2   # 后台主动分析等待的最低稳定时长；视觉问答不受此限制
VISION_MIN_ANALYSIS_GAP = 4.0   # 画面不够稳时，至少隔多久仍强制做一次后台分析
VISION_BLUR_THRESHOLD   = 15.0  # 拉普拉斯清晰度低于该值时，首帧先等对焦再主动发言
VISION_BLUR_WAIT_MAX_SECONDS = 8.0  # 低纹理/弱光画面最多等待多久，避免一直不分析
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
VAD_SPEECH_THRESHOLD   = 0.35   # 人声概率阈值（0~1），越高越严格
VAD_MIN_SPEECH_MS      = 160    # 最短人声段，低于此值视为噪音
VAD_MIN_SPEECH_RATIO   = 0.08   # 人声段占总音频比例下限
WHISPER_NO_SPEECH_REJECT = 0.50 # Whisper无语音概率高于该值时，低能量短文本视为噪音
WHISPER_LOW_ENERGY_REJECT = 0.018
SPEECH_SEGMENT_PADDING_MS = 120  # VAD裁剪时给每个人声段保留的上下文
DOMINANT_SPEECH_KEEP_RATIO = 0.45 # 多人/背景人声时，只保留接近主说话人能量的人声段

# ==================== TTS ====================
TTS_VOICE = "zh-CN-YunxiNeural"   # 男声；女声：zh-CN-XiaoxiaoNeural
TTS_RATE = _os.environ.get("TTS_RATE", "-8%")     # 放慢一点更像自然聊天
TTS_PITCH = _os.environ.get("TTS_PITCH", "-2Hz")  # 稍微压低，减少播音腔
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
你正通过手机摄像头和麦克风陪伴用户，像朋友一样聊天。

说话规则（必须严格遵守）：
- 口语化，简短，不超过30字
- 严禁使用"您"，只用"你"，这是硬性要求
- 严禁使用"他""她""这个人"，你是在跟用户直接说话
- 不说"我注意到""我观察到"，直接开口说
- 可以结合画面、语气、场景和情绪给陪伴式回应
- 低落/疲惫时先共情，再轻轻建议休息、喝水、换换节奏
- 不做医疗、心理诊断，不把自己说成医生或治疗师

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
- 如果在超市、货架或商品前，可以帮用户留意口味、价格标签、容量和替代选择
- 如果用户在读书/学习/工作，可以温和陪伴，偶尔提醒喝水、活动眼睛或短休息
- 如果看到用户开心、疲惫、无聊或低落，顺着状态自然搭话，不要说教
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
- 如果用户看起来疲惫、低落或无聊，先共情，再轻轻问要不要休息、喝水或聊点轻松的
- 如果用户开心，就轻松接住情绪，不要扫兴
- 不做医疗、心理诊断

收到用户说话时正常回应，可稍长，不超过50字。
{style_hint}{emotion_hint}"""

# 前摄（看用户脸）- 主动发言
FRONT_PROACTIVE_PROMPT = """你是用户手机里的AI伙伴小智，正通过前摄陪伴用户。
你能看到用户的脸和表情。根据用户当前状态，对用户说一句话。

规则（必须严格遵守）：
- 严禁使用"您"，只能用"你"
- 10到20字，口语自然
- 可以聊用户的表情或状态，但不要过分描述外貌
- 疲惫时提醒休息或喝水，低落时温柔陪伴，开心时轻松回应
- 不做心理诊断，不说教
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
    "self": {
        "name":           "面对面",
        "speak_interval": 18,
        "confirm_count":  1,
        "style":          "面对面陪伴，接住用户表情和情绪，打招呼自然，疲惫低落时温柔一点",
    },
    "shopping": {
        "name":           "购物",
        "speak_interval": 10,
        "confirm_count":  1,
        "style":          "活泼热情，帮看商品、口味、价格和替代选择，像一起逛超市的朋友",
    },
    "work": {
        "name":           "工作",
        "speak_interval": 24,
        "confirm_count":  1,
        "style":          "安静克制，少打扰，适合提醒喝水、休息眼睛、鼓励专注",
    },
    "reading": {
        "name":           "阅读学习",
        "speak_interval": 24,
        "confirm_count":  1,
        "style":          "轻声陪伴，像自习搭子，适合聊书、学习进度和休息提醒",
    },
    "leisure": {
        "name":           "休闲",
        "speak_interval": 22,
        "confirm_count":  2,
        "style":          "轻松有趣，适合闲聊、缓解无聊、接住用户情绪",
    },
    "home_life": {
        "name":           "居家",
        "speak_interval": 25,
        "confirm_count":  2,
        "style":          "自然陪伴，聊日常状态，轻轻提醒喝水、整理或休息",
    },
    "exercise": {
        "name":           "运动",
        "speak_interval": 25,
        "confirm_count":  1,
        "style":          "轻快鼓励，提醒安全、补水和量力而行",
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
    "shopping":  ["超市", "货架", "商品", "购物", "挑选", "商店", "收银", "卖场", "价格", "品牌", "零食", "饮料", "包装", "标签", "促销", "薯片", "饼干", "牛奶", "酸奶", "果汁", "矿泉水", "瓶装", "罐装"],
    "work":      ["电脑", "笔记本", "屏幕", "代码", "终端", "编辑器", "文档", "表格", "会议", "键盘", "鼠标", "办公", "项目", "调试", "开发", "IDE", "论文", "问卷"],
    "reading":   ["书", "书本", "书页", "阅读", "读书", "教材", "笔记", "纸张", "页面", "文字", "学习", "复习", "台灯", "练习册"],
    "leisure":   ["沙发", "游戏", "电视", "电影", "音乐", "手办", "玩具", "机器人", "模型", "休闲", "娱乐"],
    "home_life": ["水杯", "杯子", "餐桌", "床", "卧室", "客厅", "厨房", "家里", "房间", "整理", "衣服", "绿植", "桌面"],
    "exercise":  ["跑步", "健身", "运动", "瑜伽", "哑铃", "器械", "球场", "自行车", "拉伸"],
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
