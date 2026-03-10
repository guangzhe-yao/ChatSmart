# -*- coding: utf-8 -*-
"""
core.py - 主智能体协调器

负责：
1. 初始化所有子模块
2. 驱动场景分析循环（变化检测 → 意图推断 → 主动发言）
3. 处理用户语音输入
4. 向UI推送事件（通过chat_queue）
"""

import threading
import time
import queue
from zhipuai import ZhipuAI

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
        核心循环：
        1. 获取当前帧
        2. VLM分析场景
        3. 变化检测（创新点1）
        4. 意图推断（创新点2）
        5. 决策是否主动发言
        6. 发言内容融合行为序列（创新点3）
        """
        time.sleep(5)  # 等摄像头初始化
        print("[Core] 场景分析循环已启动 ✓")

        while self.running:
            # 说话中或正在听用户说话时，跳过分析
            if self.audio.is_speaking or self.audio.is_listening:
                time.sleep(2)
                continue

            frame = self.vision.get_frame()
            if frame is None:
                time.sleep(1)
                continue

            # Step1: VLM场景分析
            scene_desc = self.vision.analyze_scene(frame)
            if not scene_desc:
                time.sleep(config.SCENE_INTERVAL)
                continue

            print(f"[Core] 场景: {scene_desc}")

            # Step2: 变化检测（创新点1）
            scene_changed = self.vision.has_scene_changed(scene_desc)
            self.vision.update_last_scene(scene_desc)

            # Step3: 记录行为（先记录，后推断）
            # 意图推断在记录后做，用上新行为
            self.memory.record_behavior(scene_desc)

            # Step4: 意图推断（创新点2），仅在场景变化时推断节省API
            intent = ""
            if scene_changed:
                intent = self.memory.infer_intent()
                # 把推断意图补充到最新行为里
                if self.memory._behaviors:
                    self.memory._behaviors[-1].intent = intent

            # Step5: 决策是否主动发言
            if not self.dialogue.should_speak_proactively(scene_changed):
                time.sleep(config.SCENE_INTERVAL)
                continue

            # Step6: 生成主动发言（融合行为序列 + 意图，创新点3）
            response = self.dialogue.generate_proactive(scene_desc, intent)
            if not response:
                time.sleep(config.SCENE_INTERVAL)
                continue

            print(f"[Core] 小智主动: {response}")

            # 推送到UI + TTS
            self.chat_queue.put(("assistant", response))
            self.audio.speak(response)
            self.memory.add_dialogue("assistant", response)

            time.sleep(config.SCENE_INTERVAL)

    # -------------------- 用户语音回调 --------------------

    def _on_user_speech(self, user_text: str):
        """AudioModule识别到用户说话后调用此回调"""
        # 推送用户文字到UI
        self.chat_queue.put(("user", user_text))

        # 生成回应
        scene_desc = self.vision.current_scene_desc
        response   = self.dialogue.generate_response(user_text, scene_desc)

        print(f"[Core] 小智回应: {response}")

        # 更新记忆
        self.memory.add_dialogue("user",      user_text)
        self.memory.add_dialogue("assistant", response)

        # 推送到UI + TTS（不用thinking事件，直接推结果更稳定）
        self.chat_queue.put(("assistant", response))
        self.audio.speak(response)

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