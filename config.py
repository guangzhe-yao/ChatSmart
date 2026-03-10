# -*- coding: utf-8 -*-
"""
全局配置 & Prompt 管理
所有参数集中在这里，其他模块只 import config
"""

# ==================== API ====================
API_KEY = "7b071859975b45109ff3e1b550c4b2f8.EEr5KNazGHioPBJW"

# ==================== 场景 ====================
SCENE_CONTEXT = "超市卖场"   # 修改这里即可切换场景

# ==================== 摄像头 ====================
CAMERA_INDEX   = 0     # 摄像头编号，打不开就改成 1
FRAME_QUALITY  = 65    # JPEG压缩质量，越低越省流量

# ==================== 场景分析 ====================
EMOTION_INTERVAL = 3       # DeepFace情绪检测间隔（秒）
SCENE_INTERVAL        = 10    # 两次场景分析间隔（秒）
SCENE_CHANGE_THRESHOLD = 0.4  # 语义相似度低于此值才认为场景发生了变化（0~1）
FORCE_SPEAK_EVERY     = 3     # 每N次分析强制说一次，无论场景是否变化

# ==================== 音频 ====================
SAMPLE_RATE       = 16000
SILENCE_THRESHOLD = 0.012   # 麦克风触发阈值，噪音大就调高到 0.02
SILENCE_CHUNKS    = 4       # 连续N个0.5s静音后认为用户说完了

# ==================== Whisper ====================
WHISPER_MODEL_SIZE = "small"   # tiny / base / small / medium
WHISPER_DEVICE     = "cuda"    # cuda 或 cpu

WHISPER_HALLUCINATIONS = [
    "字幕by索兰娅", "字幕", "索兰娅", "谢谢观看", "请订阅",
    "thank you", "Thanks for watching", "字幕制作", "纯音乐", "片尾",
    "谢谢", "谢谢。", ".", "。",
]

# ==================== TTS ====================
TTS_VOICE = "zh-CN-YunxiNeural"   # 男声；女声：zh-CN-XiaoxiaoNeural

# ==================== 记忆 ====================
MEMORY_MAX_BEHAVIORS  = 20    # 行为序列最多保留条数
MEMORY_WINDOW_MINUTES = 10    # 意图推断只看最近N分钟的行为
DIALOGUE_HISTORY_MAX  = 8     # 对话历史最多保留N条

# ==================== Prompt ====================

SYSTEM_PROMPT = f"""你是{SCENE_CONTEXT}里的智能陪购助手，名叫小智。
你性格活泼，爱观察，爱搭话，像朋友一样自然。

说话规则（必须严格遵守）：
- 口语化，简短，20字以内
- 严禁使用"您"，只用"你"，这是硬性要求
- 严禁使用"他""她""这个人"，你是在跟用户直接说话
- 不说"我注意到""我观察到"，直接开口说
- 不重复刚才说过的内容

收到用户说话时正常回应，可稍长，不超过50字。
"""

PROACTIVE_PROMPT = f"""你是{SCENE_CONTEXT}里的陪购助手小智，正在陪伴摄像头前的用户。

你会收到：当前场景、用户行为序列、推断意图、你最近说过的话。
根据这些信息，直接对用户说一句话。

规则（必须严格遵守）：
- 严禁使用"您"，只能用"你"
- 严禁用"他""她""这个人"描述用户，你是在跟用户直接说话
- 10到20字，口语自然
- 优先引用行为序列里的细节，让对话有记忆感
- 不重复最近说过的内容
- 直接输出要说的话，不加任何前缀或标签
"""

INTENT_PROMPT = f"""你是一个购物行为分析助手。

用户在{SCENE_CONTEXT}里，根据他最近的行为序列，推断他当前最可能的意图。

输出格式（只输出一行，20字以内）：
用户可能正在[意图描述]

例如：
用户可能正在比较两款洗发水的价格
用户可能正在寻找某个特定品牌
用户可能只是随便逛逛
"""

# ==================== 场景策略 ====================
# 每个场景对应一套互动策略
# speak_interval: 主动发言间隔（秒）
# confirm_count:  连续N次VLM判断相同才切换场景（防抖）
# face_trigger:   是否用人脸朝向决定是否开口（阅读专用）
# style:          传给Prompt的风格描述

SCENE_STRATEGIES = {
    "shopping": {
        "name":           "购物",
        "speak_interval": 10,
        "confirm_count":  2,
        "face_trigger":   False,
        "style":          "活泼热情，主动推荐商品，问用户需要什么，像导购朋友",
    },
    "reading": {
        "name":           "阅读",
        "speak_interval": 60,
        "confirm_count":  3,
        "face_trigger":   True,   # 只有用户抬头才说话
        "style":          "安静陪伴，轻声，不打断，偶尔问问看到哪儿了或者书好不好看",
    },
    "resting": {
        "name":           "休息",
        "speak_interval": 30,
        "confirm_count":  2,
        "face_trigger":   False,
        "style":          "轻松闲聊，随意，聊聊感受，不谈任务",
    },
    "working": {
        "name":           "工作",
        "speak_interval": 90,
        "confirm_count":  3,
        "face_trigger":   True,   # 用户抬头才说
        "style":          "极度克制，几乎不主动打扰，只在用户抬头时轻声问一句",
    },
    "exercising": {
        "name":           "运动",
        "speak_interval": 45,
        "confirm_count":  2,
        "face_trigger":   False,
        "style":          "鼓励为主，简短有力，不多说",
    },
}

# 场景分类关键词（用于VLM描述文本的关键词匹配）
SCENE_KEYWORDS = {
    "shopping":  ["超市", "货架", "商品", "购物", "挑选", "商店", "收银", "购买", "卖场"],
    "reading":   ["书", "阅读", "看书", "翻书", "图书", "杂志", "报纸", "课本", "文件"],
    "working":   ["电脑", "键盘", "办公", "工作", "写字", "笔记本", "屏幕", "代码", "文档"],
    "exercising":["跑步", "健身", "运动", "锻炼", "器械", "哑铃", "跳绳", "球"],
    "resting":   ["休息", "躺", "坐", "沙发", "床", "闭眼", "放松", "发呆"],
}

# 情绪对应的说话风格调整
EMOTION_STYLE = {
    "happy":    "用户看起来心情不错，可以轻松活泼地搭话",
    "sad":      "用户看起来有点低落，语气温柔关切，可以问问怎么了",
    "angry":    "用户看起来有点烦躁，说话简短，不要啰嗦，可以问是否需要帮忙",
    "surprise": "用户看起来很惊讶，可以问问发生了什么有趣的事",
    "fear":     "用户看起来有点担心，语气轻柔，给予安慰",
    "neutral":  "",   # 中性不做特殊处理
    "disgust":  "用户看起来有点不满，简短回应，不要过分热情",
}