# -*- coding: utf-8 -*-
"""
dialogue.py - 对话管理（多模态融合版）

职责：
- 构建 system prompt（注入情绪+风格）
- 主动发言（generate_proactive_fused）：接收 MultiModalContext
- 被动回应（generate_response_fused）：接收 MultiModalContext + 对话风格自适应
"""

import re as _re
import time as _time

from zhipuai import ZhipuAI
from agent.context import MultiModalContext
from agent.memory import MemoryModule
import config

# 主动发言结果中常见的前缀（LLM有时会自行添加）
_BOT_PREFIXES = ("小智：", "小智:", "助手：", "[小智]")

# LLM 偶尔会把上下文前缀（如 "[画面:... | 情绪:...] 用户说:..."）原样复述到回答开头，
# 这里用正则一次性剥离掉。
_CONTEXT_PREFIX_RE = _re.compile(r"^\s*\[[^\]]{0,80}\]\s*(用户说[:：])?\s*")


class DialogueModule:
    def __init__(self, client: ZhipuAI, memory: MemoryModule):
        self.client = client
        self.memory = memory
        self._last_spoke_time = 0.0

    # -------------------- 决策 --------------------

    def should_speak_proactively(self, strategy: dict, scene_changed: bool) -> bool:
        """场景变化 → 立即说；否则看距上次发言是否超过 speak_interval。"""
        speak_interval = strategy.get("speak_interval", config.SCENE_INTERVAL)
        elapsed = _time.time() - self._last_spoke_time
        return scene_changed or (elapsed >= speak_interval)

    # -------------------- Prompt 构建 --------------------

    @staticmethod
    def _make_emotion_hint(emotion: str) -> str:
        hint = config.EMOTION_STYLE.get(emotion, "")
        return f"\n当前用户情绪：{hint}" if hint else ""

    def _build_system_prompt(self, facing: str, style_hint: str = "",
                             emotion: str = "neutral") -> str:
        emotion_hint = self._make_emotion_hint(emotion)
        if facing == "front":
            return config.FRONT_PROACTIVE_PROMPT.format(
                style_hint=style_hint, emotion_hint=emotion_hint)
        return config.PROACTIVE_PROMPT.format(
            scene_context=config.SCENE_CONTEXT,
            style_hint=style_hint, emotion_hint=emotion_hint)

    def _build_response_prompt(self, facing: str,
                               emotion: str = "neutral") -> str:
        emotion_hint = self._make_emotion_hint(emotion)
        if facing == "front":
            return config.FRONT_SYSTEM_PROMPT.format(
                style_hint="", emotion_hint=emotion_hint)
        return config.SYSTEM_PROMPT.format(
            scene_context=config.SCENE_CONTEXT,
            style_hint="", emotion_hint=emotion_hint)

    # -------------------- LLM 调用助手 --------------------

    def _call_llm(self, messages: list, max_tokens: int,
                  temperature: float, strip_prefix: bool = False) -> str:
        """统一的 LLM 调用 + 可选前缀清理。"""
        resp = self.client.chat.completions.create(
            model="glm-4-flash",
            messages=messages,
            max_tokens=max_tokens,
            temperature=temperature,
        )
        result = resp.choices[0].message.content.strip()
        if strip_prefix:
            # 先剥离 LLM 复述的上下文前缀，如 "[画面:... | 情绪:...] 用户说:"
            result = _CONTEXT_PREFIX_RE.sub("", result, count=1).strip()
            for prefix in _BOT_PREFIXES:
                if result.startswith(prefix):
                    result = result[len(prefix):].strip()
        return result

    def _get_avoid_text(self) -> str:
        recent = self.memory.get_recent_assistant_replies(3)
        return " / ".join(recent) if recent else "无"

    # -------------------- 主动发言 --------------------

    def generate_proactive_fused(self, ctx: MultiModalContext,
                                 emotion_care: bool = False) -> str:
        """多模态融合版主动发言。"""
        self._last_spoke_time = _time.time()

        user_msg = ctx.format_for_proactive()
        user_msg += f"\n你最近说过：{self._get_avoid_text()}，不要重复这些内容\n"

        if emotion_care:
            user_msg += "用户情绪持续低落，请主动关心用户，语气温暖。\n"

        user_msg += "请说一句话。"

        style_hint = f"\n当前互动风格：{ctx.style}" if ctx.style else ""
        system_prompt = self._build_system_prompt(ctx.facing, style_hint, ctx.emotion)

        try:
            return self._call_llm(
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user",   "content": user_msg},
                ],
                max_tokens=50,
                temperature=0.88 if emotion_care else 0.92,
                strip_prefix=True,
            )
        except Exception as e:
            print(f"[Dialogue] 主动发言生成失败: {e}")
            return ""

    # -------------------- 被动回应 --------------------

    def generate_response_fused(self, ctx: MultiModalContext) -> str:
        """多模态融合版被动回应（含对话风格自适应）。"""
        history = self.memory.get_dialogue_history()
        system_prompt = self._build_response_prompt(ctx.facing, ctx.emotion)

        # 对话风格自适应
        talkativeness = self.memory.get_user_style()["talkativeness"]
        if talkativeness == "brief":
            max_tokens, temperature = 60, 0.70
        elif talkativeness == "talkative":
            max_tokens, temperature = 150, 0.80
        else:
            max_tokens, temperature = 100, 0.75

        msgs = [{"role": "system", "content": system_prompt}]
        msgs += history
        msgs.append({"role": "user", "content": ctx.format_for_response()})

        try:
            return self._call_llm(
                messages=msgs,
                max_tokens=max_tokens,
                temperature=temperature,
                strip_prefix=True,
            )
        except Exception as e:
            print(f"[Dialogue] 回应生成失败: {e}")
            return "抱歉，我刚才没听清"
