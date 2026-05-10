# -*- coding: utf-8 -*-
"""
memory.py - 行为序列记录 + 情境记忆 + 意图推断

创新点2：用户意图推断
  不只描述"你拿着饮料"，而是推断"你可能在比较价格"，
  让主动发言从播报变成真正的陪伴。

创新点3：跨轮次情境记忆
  记录用户本次逛店的行为序列，对话时引用历史行为，
  让系统像记得你的朋友一样说话。
"""

import threading
from datetime import datetime, timedelta
from collections import Counter, deque
from difflib import SequenceMatcher
from zhipuai import ZhipuAI
import config

# 情绪标签的中文映射（单一来源，避免重复定义）
_EMOTION_LABELS = {
    "happy": "开心", "sad": "低落", "angry": "烦躁",
    "neutral": "平静", "surprise": "惊讶",
    "fear": "紧张", "disgust": "不满",
}


class BehaviorEvent:
    """单条行为记录"""
    def __init__(self, scene_desc: str, intent: str = ""):
        self.time       = datetime.now()
        self.scene_desc = scene_desc
        self.intent     = intent

    def age_minutes(self) -> float:
        return (datetime.now() - self.time).total_seconds() / 60

    def __str__(self):
        t = self.time.strftime("%H:%M")
        return f"[{t}] {self.scene_desc}" + (f"（{self.intent}）" if self.intent else "")


class EmotionEvent:
    """单条情绪记录"""
    def __init__(self, emotion: str):
        self.time    = datetime.now()
        self.emotion = emotion

    def age_minutes(self) -> float:
        return (datetime.now() - self.time).total_seconds() / 60


class MemoryModule:
    def __init__(self, client: ZhipuAI):
        self.client = client

        # 行为序列（有界队列）
        self._behaviors: deque = deque(maxlen=config.MEMORY_MAX_BEHAVIORS)

        # 情绪记录（最近10次，用于趋势分析）
        self._emotions: deque = deque(maxlen=10)

        # 对话历史（带线程锁，因读写来自不同线程）
        self._dialogue: list = []
        self._dialogue_lock = threading.Lock()

    # -------------------- 行为记录 --------------------

    def record_behavior(self, scene_desc: str, intent: str = ""):
        """记录一条新行为"""
        if self._behaviors:
            last = self._behaviors[-1]
            sim = SequenceMatcher(None, last.scene_desc, scene_desc).ratio()
            if sim >= 0.55:
                last.scene_desc = scene_desc
                last.time = datetime.now()
                if intent:
                    last.intent = intent
                return
        event = BehaviorEvent(scene_desc, intent)
        self._behaviors.append(event)

    def clear_behaviors(self, reason: str = ""):
        """清空行为序列（场景大变/镜头切换时调用，避免意图卡在旧场景）"""
        if self._behaviors:
            print(f"[Memory] 清空行为序列（{len(self._behaviors)}条）{reason}")
        self._behaviors.clear()

    def get_recent_behaviors(self) -> list[BehaviorEvent]:
        """返回最近时间窗口内的行为"""
        cutoff = datetime.now() - timedelta(minutes=config.MEMORY_WINDOW_MINUTES)
        return [b for b in self._behaviors if b.time >= cutoff]

    def format_behavior_summary(self) -> str:
        """
        将行为序列格式化为一段文字，供Prompt使用。
        例如：10:02 拿起一瓶饮料 / 10:05 查看书籍
        """
        recent = self.get_recent_behaviors()
        if not recent:
            return "暂无行为记录"
        return " → ".join(str(b) for b in recent[-6:])  # 只取最近6条

    # -------------------- 意图推断 --------------------

    def infer_intent(self) -> str:
        """
        根据最近行为序列，调用LLM推断用户当前意图。
        返回意图字符串，失败返回空字符串。
        """
        recent = self.get_recent_behaviors()
        if len(recent) < 2:
            return ""   # 行为太少，推断没意义

        behavior_text = self.format_behavior_summary()

        try:
            resp = self.client.chat.completions.create(
                model=config.TEXT_MODEL,
                messages=[
                    {"role": "system", "content": config.INTENT_PROMPT.format(
                        scene_context=config.SCENE_CONTEXT,
                    )},
                    {"role": "user",   "content": f"行为序列：{behavior_text}"}
                ],
                max_tokens=40,
                temperature=0.5
            )
            intent = resp.choices[0].message.content.strip()
            print(f"[Memory] 推断意图: {intent}")
            return intent
        except Exception as e:
            print(f"[Memory] 意图推断失败: {e}")
            return ""

    # -------------------- 情绪记忆 --------------------

    def record_emotion(self, emotion: str):
        """记录一条情绪事件"""
        self._emotions.append(EmotionEvent(emotion))

    def get_emotion_trend(self) -> str:
        """
        分析最近情绪趋势，返回简短描述。
        例如："持续开心" / "从低落转为平静" / ""（数据不足）
        """
        recent = [e for e in self._emotions if e.age_minutes() <= 5]
        if len(recent) < 2:
            return ""

        emotions = [e.emotion for e in recent]
        counts = Counter(emotions)
        dominant = counts.most_common(1)[0][0]
        ratio = counts[dominant] / len(emotions)

        # 单一情绪主导
        if ratio >= 0.7:
            label = _EMOTION_LABELS.get(dominant, "")
            if not label:
                return ""
            return f"状态{label}" if dominant == "neutral" else f"持续{label}"

        # 情绪变化：比较前半和后半
        mid = len(emotions) // 2
        first_half = Counter(emotions[:mid]).most_common(1)[0][0]
        second_half = Counter(emotions[mid:]).most_common(1)[0][0]

        if first_half != second_half:
            f = _EMOTION_LABELS.get(first_half, first_half)
            s = _EMOTION_LABELS.get(second_half, second_half)
            return f"从{f}转为{s}"

        return ""

    def get_recent_negative_count(self) -> int:
        """返回最近5分钟内的负面情绪次数（sad/angry/fear/disgust）"""
        negative = {"sad", "angry", "fear", "disgust"}
        recent = [e for e in self._emotions if e.age_minutes() <= 5]
        return sum(1 for e in recent if e.emotion in negative)

    # -------------------- 用户交互风格分析（创新点：对话自适应）----

    def get_user_style(self) -> dict:
        """分析用户近期的交互风格，用于动态调整AI回复长度和语气。"""
        with self._dialogue_lock:
            user_msgs = [m["content"] for m in self._dialogue if m["role"] == "user"]
        if not user_msgs:
            return {"avg_length": 0, "talkativeness": "normal"}

        recent = user_msgs[-5:]
        avg_len = sum(len(m) for m in recent) / len(recent)

        if avg_len > 30:
            talkativeness = "talkative"
        elif avg_len < 8:
            talkativeness = "brief"
        else:
            talkativeness = "normal"

        return {"avg_length": avg_len, "talkativeness": talkativeness}

    # -------------------- 对话历史 --------------------

    def add_dialogue(self, role: str, content: str):
        with self._dialogue_lock:
            self._dialogue.append({"role": role, "content": content})
            if len(self._dialogue) > config.DIALOGUE_HISTORY_MAX:
                self._dialogue = self._dialogue[-config.DIALOGUE_HISTORY_MAX:]

    def get_dialogue_history(self) -> list[dict]:
        with self._dialogue_lock:
            return list(self._dialogue)

    def get_recent_assistant_replies(self, n: int = 3) -> list[str]:
        with self._dialogue_lock:
            replies = [m["content"] for m in self._dialogue if m["role"] == "assistant"]
            return replies[-n:]
