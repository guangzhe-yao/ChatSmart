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

from datetime import datetime, timedelta
from collections import deque
from zhipuai import ZhipuAI
import config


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


class MemoryModule:
    def __init__(self, client: ZhipuAI):
        self.client = client

        # 行为序列（有界队列）
        self._behaviors: deque = deque(maxlen=config.MEMORY_MAX_BEHAVIORS)

        # 对话历史
        self._dialogue: list = []

    # -------------------- 行为记录 --------------------

    def record_behavior(self, scene_desc: str, intent: str = ""):
        """记录一条新行为"""
        event = BehaviorEvent(scene_desc, intent)
        self._behaviors.append(event)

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
                model="glm-4-flash",
                messages=[
                    {"role": "system", "content": config.INTENT_PROMPT},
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

    # -------------------- 对话历史 --------------------

    def add_dialogue(self, role: str, content: str):
        self._dialogue.append({"role": role, "content": content})
        # 超出上限时从头裁剪，保留偶数条保持role交替
        if len(self._dialogue) > config.DIALOGUE_HISTORY_MAX:
            self._dialogue = self._dialogue[-config.DIALOGUE_HISTORY_MAX:]

    def get_dialogue_history(self) -> list[dict]:
        return list(self._dialogue)

    def get_recent_assistant_replies(self, n: int = 3) -> list[str]:
        """取最近N条小智说的话，用于避免重复"""
        replies = [m["content"] for m in self._dialogue if m["role"] == "assistant"]
        return replies[-n:]
