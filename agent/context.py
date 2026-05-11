# -*- coding: utf-8 -*-
"""
context.py - 多模态融合上下文数据结构

将视觉、听觉、行为、情绪信息统一为结构化数据，
供 core.py 组装、dialogue.py 消费。
独立模块，避免循环导入。

对应论文第3.2.3节"多模态信息融合"。
"""

from dataclasses import dataclass


@dataclass
class MultiModalContext:
    """
    多模态融合上下文——将视觉、听觉、行为、情绪信息统一为结构化数据。
    """
    # 视觉模态
    scene_desc: str = ""          # VLM场景描述
    scene_type: str = "indoor"    # 场景分类
    facing: str = "back"          # 摄像头方向

    # 情绪模态（前摄时有效）
    emotion: str = "neutral"      # 当前情绪标签
    emotion_desc: str = ""        # 情绪文字描述
    emotion_trend: str = ""       # 情绪趋势

    # 听觉模态
    user_text: str = ""           # 用户语音转写文本（被动回应时）
    speech_duration: float = 0.0  # 用户说话时长
    speech_energy: float = 0.0    # 语音能量（音量/情绪强度）
    audio_environment: str = ""   # 环境声音推断

    # 行为模态
    behavior_summary: str = ""    # 行为序列摘要
    intent: str = ""              # 推断意图

    # 注意力引导（后摄时有效）
    attention_level: int = 0      # 0=普通 1=有趣 2=非常值得关注
    attention_hint: str = ""      # 值得关注的具体内容

    # 对话上下文
    style: str = ""               # 场景互动风格
    scene_changed: bool = False   # 场景是否变化

    def format_for_proactive(self) -> str:
        """
        格式化为主动发言的结构化prompt输入。
        [用户状态] 表情:..., 趋势:...
        [环境信息] 场景:..., 画面:...
        [行为序列] ...
        [推断意图] ...
        """
        parts = []

        # 用户状态（前摄时只关注用户本人，避免拿背景物体主动搭话）
        if self.facing == "front":
            status = f"表情:{self.emotion_desc or self.emotion or 'neutral'}"
            if self.scene_desc:
                status += f", 状态:{self.scene_desc}"
            if self.emotion_trend:
                status += f", 趋势:{self.emotion_trend}"
            parts.append(f"[用户状态] {status}")
        else:
            # 环境信息
            env = f"场景:{self.scene_type}, 画面:{self.scene_desc}"
            if self.audio_environment:
                env += f", 环境声:{self.audio_environment}"
            parts.append(f"[环境信息] {env}")

        # 行为序列
        parts.append(f"[行为序列] {self.behavior_summary}")

        # 推断意图
        parts.append(f"[推断意图] {self.intent or '暂不明确'}")

        # 注意力引导（后摄有新奇事物时）
        if self.attention_level >= 2 and self.attention_hint:
            parts.append(f"[注意力引导] 画面中有非常值得关注的事物：{self.attention_hint}，主动提醒用户")
        elif self.attention_level >= 1 and self.attention_hint:
            parts.append(f"[注意力引导] 画面中有趣的事物：{self.attention_hint}")

        return "\n".join(parts)

    def format_for_response(self) -> str:
        """
        格式化为被动回应的结构化prompt前缀。
        在用户文本前附加多模态上下文。
        """
        parts = []

        # 视觉上下文
        if self.scene_desc and self.facing != "front":
            parts.append(f"画面:{self.scene_desc}")
        if self.intent:
            parts.append(f"用户意图:{self.intent}")

        # 情绪上下文（前摄时）
        if self.facing == "front" and self.emotion != "neutral":
            parts.append(f"用户情绪:{self.emotion}")
            if self.emotion_trend:
                parts.append(f"趋势:{self.emotion_trend}")

        # 听觉上下文
        audio_hints = []
        if self.speech_energy > 0.08:
            audio_hints.append("语气激动")
        elif self.speech_energy > 0 and self.speech_energy < 0.02:
            audio_hints.append("语气低沉")
        if self.speech_duration > 10:
            audio_hints.append("说了很多话")
        elif 0 < self.speech_duration < 2:
            audio_hints.append("说话简短")
        if self.audio_environment:
            audio_hints.append(f"环境:{self.audio_environment}")
        if audio_hints:
            parts.append(f"听觉特征:{','.join(audio_hints)}")

        if parts:
            ctx = " | ".join(parts)
            # 上下文作为"系统备注"放在前面，user 内容明确标出，避免 LLM 把上下文复述到回答里
            return f"（系统备注，不要在回答中复述：{ctx}）\n用户：{self.user_text}"
        return self.user_text
