# -*- coding: utf-8 -*-
"""
dialogue.py - 对话管理

负责两件事：
1. 主动发言：融合场景变化 + 行为序列 + 意图推断，生成有记忆感的主动话语
2. 被动回应：用户说话后，结合当前场景和对话历史生成回应
"""

from zhipuai import ZhipuAI
from agent.memory import MemoryModule
import config


class DialogueModule:
    def __init__(self, client: ZhipuAI, memory: MemoryModule):
        self.client = client
        self.memory = memory
        self._scene_count = 0  # 场景分析次数，用于强制触发

    # -------------------- 主动发言 --------------------

    def should_speak_proactively(self, scene_changed: bool) -> bool:
        """
        决定是否主动开口。
        场景变化 → 说；每FORCE_SPEAK_EVERY次强制说一次兜底。
        """
        self._scene_count += 1
        forced = (self._scene_count % config.FORCE_SPEAK_EVERY == 0)
        return scene_changed or forced

    def generate_proactive(self, scene_desc: str, intent: str) -> str:
        """
        生成主动发言。
        融合：当前场景 + 行为序列 + 推断意图 + 最近说过的话（去重）
        """
        behavior_summary = self.memory.format_behavior_summary()
        recent_replies   = self.memory.get_recent_assistant_replies(3)
        avoid_text = " / ".join(recent_replies) if recent_replies else "无"

        user_msg = (
            f"当前场景：{scene_desc}\n"
            f"用户最近行为：{behavior_summary}\n"
            f"推断意图：{intent if intent else '暂不明确'}\n"
            f"你最近说过：{avoid_text}，不要重复这些内容\n"
            f"请说一句话。"
        )

        try:
            resp = self.client.chat.completions.create(
                model="glm-4-flash",
                messages=[
                    {"role": "system", "content": config.PROACTIVE_PROMPT},
                    {"role": "user",   "content": user_msg}
                ],
                max_tokens=50,
                temperature=0.92
            )
            result = resp.choices[0].message.content.strip()
            # 过滤掉模型偶尔输出的前缀标签
            for prefix in ["小智：", "小智:", "助手：", "[小智]"]:
                if result.startswith(prefix):
                    result = result[len(prefix):].strip()
            return result
        except Exception as e:
            print(f"[Dialogue] 主动发言生成失败: {e}")
            return ""

    # -------------------- 被动回应 --------------------

    def generate_response(self, user_text: str, scene_desc: str) -> str:
        """
        回应用户说的话。
        把当前场景和对话历史一起送给模型。
        """
        history = self.memory.get_dialogue_history()

        msgs = [{"role": "system", "content": config.SYSTEM_PROMPT}]
        msgs += history

        # 拼接场景上下文
        content = user_text
        if scene_desc:
            content = f"[当前场景: {scene_desc}] 用户说: {user_text}"
        msgs.append({"role": "user", "content": content})

        try:
            resp = self.client.chat.completions.create(
                model="glm-4-flash",
                messages=msgs,
                max_tokens=100,
                temperature=0.75
            )
            reply = resp.choices[0].message.content.strip()
            return reply
        except Exception as e:
            print(f"[Dialogue] 回应生成失败: {e}")
            return "抱歉，我刚才没听清"
