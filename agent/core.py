# -*- coding: utf-8 -*-
"""
core.py - 主智能体协调器 + 多模态信息融合

核心职责：
- 协调视觉、听觉、记忆、对话四个子模块
- 将多模态信息（视觉特征+听觉特征+行为记忆+情绪状态）
  融合为结构化上下文，传递给对话模块生成有温度的回应
- 实现情绪驱动的主动关怀策略
"""

import threading
import time
import queue
from zhipuai import ZhipuAI

from agent.context  import MultiModalContext
from agent.vision   import VisionModule
from agent.audio    import AudioModule
from agent.memory   import MemoryModule
from agent.dialogue import DialogueModule
import config


class AgentCore:
    def __init__(self):
        print("[Core] 初始化智能体...")

        self.client  = ZhipuAI(api_key=config.API_KEY)
        self.running = False

        # 子模块
        self.vision   = VisionModule(self.client)
        self.memory   = MemoryModule(self.client)
        self.audio    = AudioModule()
        self.dialogue = DialogueModule(self.client, self.memory)

        # UI事件队列：(role, text)
        # role: "user" | "assistant" | "system"
        self.chat_queue: queue.Queue = queue.Queue()

        # 注册语音回调
        self.audio.set_speech_callback(self._on_user_speech)

        print("[Core] 初始化完成 ✓")

    # -------------------- 启动 / 停止 --------------------

    def start(self):
        self.running = True
        self.vision.start()
        self.audio.start()
        threading.Thread(
            target=self._scene_loop,
            daemon=True,
            name="scene_loop"
        ).start()

    def stop(self):
        self.running = False
        self.vision.stop()
        self.audio.stop()

    # -------------------- 场景分析主循环 --------------------

    def _scene_loop(self):
        """
        核心循环（多模态融合版）：
        1. 获取当前帧 → VLM场景分析（含前摄情绪识别）
        2. 场景分类 + 防抖 + 变化检测
        3. 行为记录 + 意图推断
        4. 多模态信息融合（视觉+听觉+行为+情绪 → MultiModalContext）
        5. 情绪驱动决策：负面情绪连续出现 → 主动关怀
        6. 生成主动发言
        """
        time.sleep(3)
        print("[Core] 场景分析循环已启动（多模态融合版）✓")

        while self.running:
            try:
                self._scene_loop_once()
            except Exception as e:
                import traceback
                print(f"[Core] 场景循环异常（已捕获，继续运行）: {e}")
                traceback.print_exc()
                time.sleep(config.SCENE_INTERVAL)

    def _scene_loop_once(self):
        """单次循环迭代（异常由外层捕获）"""
        if self.audio.is_speaking or self.audio.is_listening:
            time.sleep(2)
            return

        frame = self.vision.get_frame()
        if frame is None:
            time.sleep(2)
            return

        facing = self.vision.current_facing

        # Step1: VLM场景分析
        scene_desc = self.vision.analyze_scene(frame, facing)
        if not scene_desc:
            time.sleep(config.SCENE_INTERVAL)
            return

        # Step2: 场景分类 + 防抖
        if facing == "back":
            self.vision.update_scene_type(scene_desc)
            scene_type = self.vision.current_scene_type
            strategy = config.SCENE_STRATEGIES.get(
                scene_type, config.SCENE_STRATEGIES["indoor"])
        else:
            strategy = config.SCENE_STRATEGIES["indoor"]
            scene_type = "indoor"

        # Step3: 变化检测 + 行为记录
        scene_changed = self.vision.has_scene_changed(scene_desc)
        self.vision.update_last_scene(scene_desc)
        self.memory.record_behavior(scene_desc)

        # Step4: 意图推断
        intent = ""
        if scene_changed:
            intent = self.memory.infer_intent()
            if self.memory._behaviors:
                self.memory._behaviors[-1].intent = intent

        # Step5: 情绪记录（前摄时）
        emotion = self.vision.current_emotion
        if facing == "front":
            self.memory.record_emotion(emotion)

        # Step6: 多模态融合 → 组装 MultiModalContext
        ctx = self._build_base_context(
            scene_desc=scene_desc,
            scene_type=scene_type,
            behavior_summary=self.memory.format_behavior_summary(),
            intent=intent,
            attention_level=self.vision.current_attention_level,
            attention_hint=self.vision.current_attention_hint,
            style=strategy["style"],
            scene_changed=scene_changed,
        )

        print(f"[Core] 融合上下文: 摄={facing} 场景={scene_desc[:20]} "
              f"情绪={emotion} 类型={strategy['name']}")

        # Step7: 决策是否主动发言
        #   四重触发：场景变化 / 时间间隔 / 情绪驱动关怀 / 注意力引导
        emotion_care = self._should_emotion_care(facing)
        attention_trigger = (facing == "back"
                            and self.vision.current_attention_level >= 2)
        should_speak = (
            self.dialogue.should_speak_proactively(strategy, scene_changed)
            or emotion_care
            or attention_trigger
        )

        if not should_speak:
            time.sleep(config.SCENE_INTERVAL)
            return

        # Step8: 生成主动发言
        response = self.dialogue.generate_proactive_fused(ctx, emotion_care)
        if not response:
            time.sleep(config.SCENE_INTERVAL)
            return

        print(f"[Core] 小智主动({facing}{'·关怀' if emotion_care else ''}): {response}")

        # 注意：不再往 chat_queue 放 assistant，文字通过 tts_callback 直接随 tts_audio 一起发给手机，
        # 避免手机端同一句话收两次（tts_audio + chat）导致气泡重复
        self.audio.speak(response)
        self.memory.add_dialogue("assistant", response)

        time.sleep(config.SCENE_INTERVAL)

    # -------------------- 用户语音回调 --------------------

    def _on_user_speech(self, user_text: str):
        """AudioModule识别到用户说话后调用此回调（多模态融合版）"""
        self.chat_queue.put(("user", user_text))
        self.memory.add_dialogue("user", user_text)

        # 组装被动回应的多模态上下文
        ctx = self._build_base_context(
            user_text=user_text,
            speech_duration=self.audio.last_audio_duration,
            speech_energy=self.audio.last_speech_energy,
        )

        try:
            response = self.dialogue.generate_response_fused(ctx)
        except Exception as e:
            print(f"[Core] 回应生成异常: {e}")
            response = ""

        if not response:
            response = "嗯？再说一遍好吗？"  # 兜底话术，避免静默

        print(f"[Core] 小智回应: {response}")
        self.memory.add_dialogue("assistant", response)
        # 不再 chat_queue.put assistant，避免手机端 tts_audio + chat 同一句收两次
        self.audio.speak(response)

    # -------------------- 辅助：融合上下文构建 --------------------

    def _build_base_context(self, **overrides) -> MultiModalContext:
        """从子模块读取共有字段，构建基础 MultiModalContext。overrides 会覆盖默认值。"""
        defaults = {
            "scene_desc":        self.vision.current_scene_desc,
            "scene_type":        self.vision.current_scene_type,
            "facing":            self.vision.current_facing,
            "emotion":           self.vision.current_emotion,
            "emotion_desc":      self.vision.current_emotion_desc,
            "emotion_trend":     self.memory.get_emotion_trend(),
            "audio_environment": self._infer_audio_environment(),
        }
        defaults.update(overrides)
        return MultiModalContext(**defaults)

    # -------------------- 辅助：环境声推断 --------------------

    def _infer_audio_environment(self) -> str:
        """
        根据Whisper副产物推断环境声音类型。
        no_speech_prob高 + 有音频能量 = 环境噪音明显。
        """
        nsp = self.audio.last_no_speech_prob
        energy = self.audio.last_speech_energy
        if nsp > 0.7 and energy > 0.03:
            return "环境嘈杂"
        elif nsp > 0.5 and energy > 0.01:
            return "有背景声"
        return ""

    # -------------------- 辅助：情绪驱动关怀 --------------------

    def _should_emotion_care(self, facing: str) -> bool:
        """
        情绪驱动的主动关怀策略（创新点）：
        前摄时，若连续检测到3次以上负面情绪，主动发起关怀对话。
        """
        if facing != "front":
            return False
        return self.memory.get_recent_negative_count() >= 3

    # -------------------- 状态暴露（供UI读取）--------------------

    @property
    def is_speaking(self) -> bool:
        return self.audio.is_speaking

    @property
    def is_listening(self) -> bool:
        return self.audio.is_listening

    @property
    def current_scene(self) -> str:
        return self.vision.current_scene_desc

    @property
    def current_frame(self):
        return self.vision.get_frame()
