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
import csv
from pathlib import Path

from agent.context  import MultiModalContext
from agent.vision   import VisionModule
from agent.audio    import AudioModule
from agent.memory   import MemoryModule
from agent.dialogue import DialogueModule
from agent.llm_client import create_llm_client
import config


class AgentCore:
    def __init__(self):
        print("[Core] 初始化智能体...")

        self.client  = create_llm_client()
        self.running = False

        # 子模块
        self.vision   = VisionModule(self.client)
        self.memory   = MemoryModule(self.client)
        self.audio    = AudioModule()
        self.dialogue = DialogueModule(self.client, self.memory)
        self._last_user_turn_time = 0.0
        self._metric_lock = threading.Lock()
        self._metrics_path = Path("logs/interaction_metrics.csv")
        self._mobile_capture_callback = None
        self._last_visual_refresh_error = ""

        # UI事件队列：(role, text)
        # role: "user" | "assistant" | "system"
        self.chat_queue: queue.Queue = queue.Queue()

        # 注册语音回调
        self.audio.set_speech_callback(self._on_user_speech)

        print("[Core] 初始化完成 ✓")

    def set_mobile_capture_callback(self, callback):
        """注册一个线程安全回调，用于请求手机客户端立即抓取最新视觉帧。"""
        self._mobile_capture_callback = callback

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
        if (self.audio.is_speaking
                or self.audio.is_listening
                or self.audio.is_processing_speech):
            time.sleep(2)
            return

        frame, facing, frame_seq, frame_time = self.vision.get_frame_snapshot()
        if frame is None:
            time.sleep(2)
            return
        if self.vision.should_wait_for_clear_frame():
            print(f"[Core] 首帧仍在对焦/模糊，暂缓主动VLM分析 sharpness={self.vision.current_sharpness:.1f}")
            time.sleep(1)
            return
        motion, stable_seconds = self.vision.get_motion_state()
        analysis_age = time.time() - self.vision.current_scene_time if self.vision.current_scene_time else 999.0
        if (not self.vision.is_frame_stable_enough()
                and analysis_age < config.VISION_MIN_ANALYSIS_GAP):
            print(f"[Core] 画面仍在移动/对焦中，暂缓VLM分析 motion={motion:.3f} stable={stable_seconds:.1f}s")
            time.sleep(1)
            return

        # Step1: VLM场景分析
        scene_desc = self.vision.analyze_scene(frame, facing, blocking=False)
        if not scene_desc:
            print("[Core] 后台VLM繁忙或失败，本轮主动分析跳过")
            time.sleep(config.SCENE_INTERVAL_ACTIVE)
            return
        if not self.vision.is_current_snapshot(
                frame_seq,
                facing,
                snapshot_time=frame_time,
                max_seq_lag=10,
                max_age=config.VISUAL_RESULT_MAX_AGE):
            print("[Core] 场景分析结果已过期或摄像头已切换，丢弃本轮上下文")
            time.sleep(1)
            return

        # Step2: 场景分类 + 防抖
        if facing == "back":
            self.vision.update_scene_type(scene_desc)
            scene_type = self.vision.current_scene_type
            strategy = config.SCENE_STRATEGIES.get(
                scene_type, config.SCENE_STRATEGIES["indoor"])
        else:
            strategy = config.SCENE_STRATEGIES["self"]
            scene_type = "self"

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

        lifestyle_care = self._get_lifestyle_care(facing, scene_type, stable_seconds)
        if lifestyle_care:
            intent = self._merge_intent(intent, lifestyle_care)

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
              f"情绪={emotion} 类型={strategy['name']} "
              f"帧龄={time.time() - frame_time:.1f}s "
              f"motion={motion:.3f} stable={stable_seconds:.1f}s")

        # Step7: 决策是否主动发言
        #   四重触发：场景变化 / 时间间隔 / 情绪驱动关怀 / 注意力引导
        if self._in_user_turn_cooldown():
            time.sleep(self._adaptive_scene_sleep(scene_changed))
            return

        emotion_care = self._should_emotion_care(facing)
        attention_trigger = (facing == "back"
                            and self.vision.current_attention_level >= 2
                            and self.dialogue.seconds_since_last_spoke()
                            >= config.PROACTIVE_MIN_INTERVAL)
        should_speak = (
            self.dialogue.should_speak_proactively(strategy, scene_changed)
            or emotion_care
            or attention_trigger
            or bool(lifestyle_care)
        )

        if not should_speak:
            time.sleep(self._adaptive_scene_sleep(scene_changed))
            return

        # Step8: 生成主动发言
        response = self.dialogue.generate_proactive_fused(ctx, emotion_care)
        if not response:
            time.sleep(self._adaptive_scene_sleep(scene_changed))
            return
        if (self.audio.is_listening
                or self.audio.is_processing_speech
                or self._in_user_turn_cooldown()):
            print("[Core] 主动发言生成后检测到用户回合，丢弃本次主动话术")
            time.sleep(self._adaptive_scene_sleep(scene_changed))
            return

        print(f"[Core] 小智主动({facing}{'·关怀' if emotion_care else ''}): {response}")

        # 注意：不再往 chat_queue 放 assistant，文字通过 tts_callback 直接随 tts_audio 一起发给手机，
        # 避免手机端同一句话收两次（tts_audio + chat）导致气泡重复
        self.audio.speak(response)
        self.memory.add_dialogue("assistant", response)

        time.sleep(self._adaptive_scene_sleep(scene_changed))

    # -------------------- 用户语音回调 --------------------

    def _on_user_speech(self, user_text: str):
        """AudioModule识别到用户说话后调用此回调（多模态融合版）"""
        turn_start = time.time()
        self._last_user_turn_time = time.time()
        self.audio.interrupt_tts()
        self.chat_queue.put(("user", user_text))
        self.memory.add_dialogue("user", user_text)

        visual_question = self._is_visual_question(user_text)
        vision_start = time.time()
        direct_visual_answer = self._refresh_visual_context_if_needed(user_text)
        refreshed_visual = bool(direct_visual_answer)
        vision_ms = int((time.time() - vision_start) * 1000) if visual_question else 0

        intent = ""
        if visual_question:
            if refreshed_visual:
                intent = "用户正在询问当前画面，请直接基于最新画面回答，不要寒暄，不要沿用旧场景。"
            else:
                reason = self._last_visual_refresh_error or "最新画面暂时没有识别成功"
                intent = (
                    f"用户正在询问当前画面，但{reason}。"
                    "请说明暂时只能根据已有画面判断，不要说手机画面没刷新，除非确实没拿到新帧。"
                )

        # 组装被动回应的多模态上下文
        strategy = config.SCENE_STRATEGIES.get(
            self.vision.current_scene_type,
            config.SCENE_STRATEGIES["indoor"],
        )
        if self.vision.current_facing == "front":
            strategy = config.SCENE_STRATEGIES["self"]
        ctx = self._build_base_context(
            user_text=user_text,
            speech_duration=self.audio.last_audio_duration,
            speech_energy=self.audio.last_speech_energy,
            intent=intent,
            style=strategy["style"],
        )

        if visual_question and direct_visual_answer:
            response = direct_visual_answer
            llm_ms = 0
        else:
            try:
                llm_start = time.time()
                response = self.dialogue.generate_response_fused(ctx)
                llm_ms = int((time.time() - llm_start) * 1000)
            except Exception as e:
                print(f"[Core] 回应生成异常: {e}")
                response = ""
                llm_ms = 0

        if not response:
            response = "嗯？再说一遍好吗？"  # 兜底话术，避免静默

        print(f"[Core] 小智回应: {response}")
        self.memory.add_dialogue("assistant", response)
        # 不再 chat_queue.put assistant，避免手机端 tts_audio + chat 同一句收两次
        self.audio.speak(response)
        self._last_user_turn_time = time.time()
        self._log_interaction_metric({
            "type": "user_turn",
            "visual_question": visual_question,
            "vision_refreshed": refreshed_visual,
            "speech_duration": f"{self.audio.last_audio_duration:.2f}",
            "speech_energy": f"{self.audio.last_speech_energy:.4f}",
            "vision_ms": vision_ms,
            "llm_ms": llm_ms,
            "core_ms": int((time.time() - turn_start) * 1000),
            "scene": self.vision.current_scene_desc[:80],
            "user_text": user_text[:80],
            "assistant_text": response[:120],
        })

    # -------------------- 辅助：融合上下文构建 --------------------

    @staticmethod
    def _is_visual_question(text: str) -> bool:
        """判断用户是否在询问当前画面，需要即时刷新视觉上下文。"""
        text = (text or "").lower().replace(" ", "")
        keywords = (
            "看到什么", "看见什么", "能看到", "可以看到", "你看到",
            "可以看", "现在可以看", "能看见", "看得到", "看到啥",
            "画面", "镜头", "摄像头", "我在哪", "这是什么", "有什么",
            "前面是什么", "周围是什么", "现在看到", "现在看见",
            "这个商品", "这款商品", "这个东西", "这个怎么样", "这款怎么样",
            "要不要买", "值不值得买", "值得买吗", "能买吗", "可以买",
            "好不好", "怎么样", "买哪个", "选哪个", "推荐哪个",
            "这个贵吗", "划算吗", "便宜吗",
        )
        return any(k in text for k in keywords)

    def _refresh_visual_context_if_needed(self, user_text: str):
        """
        用户问“现在看到什么”时，不能只用后台 scene_loop 的旧结果。
        这里同步消费最新手机帧，保证被动回答基于提问时刻附近的画面。
        """
        self._last_visual_refresh_error = ""
        if not self._is_visual_question(user_text):
            return False

        frame, facing, frame_seq, frame_time = self.vision.get_frame_snapshot()
        initial_seq = frame_seq
        self._request_mobile_capture_now()
        fresh = self._wait_for_fresh_visual_frame(initial_seq)
        if fresh is not None:
            frame, facing, frame_seq, frame_time = fresh

        if frame is None:
            self._last_visual_refresh_error = "暂时没有收到手机画面"
            print("[Core] 视觉即时刷新: 暂无手机帧，沿用旧上下文")
            return False

        age = time.time() - frame_time if frame_time else 999.0
        if age > config.VISUAL_QUESTION_MAX_FRAME_AGE:
            self._last_visual_refresh_error = "手机新帧没有及时返回"
            print(f"[Core] 视觉即时刷新: 最新帧过旧({age:.1f}s)，已请求手机抓帧但未及时返回")
            return False
        print(f"[Core] 视觉即时刷新: 用户询问画面，使用最新帧 摄={facing} 帧龄={age:.1f}s")
        scene_desc, answer = self.vision.answer_visual_question(frame, facing, user_text)
        if not scene_desc or not answer:
            reason = self.vision.last_visual_error or "视觉模型未返回有效内容"
            self._last_visual_refresh_error = f"已拿到最新手机帧，但视觉模型暂时失败：{reason}"
            print(f"[Core] 视觉即时刷新失败({reason})，沿用旧上下文")
            return ""
        if facing == "back":
            self.vision.update_scene_type(scene_desc)
        else:
            self.memory.record_emotion(self.vision.current_emotion)

        scene_changed = self.vision.has_scene_changed(scene_desc)
        self.vision.update_last_scene(scene_desc)
        self.memory.record_behavior(scene_desc)
        print(f"[Core] 视觉即时刷新完成: 场景={scene_desc[:28]} 变化={'是' if scene_changed else '否'}")
        return answer

    def _request_mobile_capture_now(self):
        callback = self._mobile_capture_callback
        if callback is None:
            return
        try:
            callback()
        except Exception as e:
            print(f"[Core] 请求手机即时抓帧失败: {e}")

    def _wait_for_fresh_visual_frame(self, min_seq: int):
        deadline = time.time() + config.VISUAL_REFRESH_WAIT_SECONDS
        while time.time() < deadline:
            frame, facing, frame_seq, frame_time = self.vision.get_frame_snapshot()
            age = time.time() - frame_time if frame_time else 999.0
            if frame is not None and frame_seq > min_seq and age <= config.VISUAL_QUESTION_MAX_FRAME_AGE:
                print(f"[Core] 视觉即时刷新: 收到手机即时帧 seq={frame_seq} 帧龄={age:.1f}s")
                return frame, facing, frame_seq, frame_time
            time.sleep(0.05)
        return None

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

    def _adaptive_scene_sleep(self, scene_changed: bool = False) -> float:
        """动态视觉负载：切换/移动后积极分析，稳定后降频省资源。"""
        motion, stable_seconds = self.vision.get_motion_state()
        if scene_changed or motion >= config.VISION_MOTION_THRESHOLD:
            return config.SCENE_INTERVAL_ACTIVE
        if stable_seconds >= config.SCENE_STABLE_LOW_POWER_SECONDS:
            return config.SCENE_INTERVAL_STABLE
        return config.SCENE_INTERVAL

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

    # -------------------- 辅助：生活场景主动陪伴 --------------------

    def _get_lifestyle_care(self, facing: str, scene_type: str,
                            stable_seconds: float) -> str:
        """工作/阅读等长期稳定场景下，给低频、轻量的陪伴提醒。"""
        if facing != "back":
            return ""
        if self.dialogue.seconds_since_last_spoke() < config.LIFESTYLE_CARE_INTERVAL:
            return ""
        if scene_type == "work" and stable_seconds >= config.WORK_REST_STABLE_SECONDS:
            return "用户已经持续工作一会儿，轻轻提醒喝水、眨眼或休息一下，不要催促。"
        if scene_type == "reading" and stable_seconds >= config.READING_REST_STABLE_SECONDS:
            return "用户已经持续读书学习一会儿，像自习搭子一样提醒放松眼睛或换个姿势。"
        if scene_type == "exercise" and stable_seconds >= 45:
            return "用户可能正在运动，轻快提醒补水、注意安全、量力而行。"
        return ""

    @staticmethod
    def _merge_intent(intent: str, hint: str) -> str:
        if not intent:
            return hint
        return f"{intent}；{hint}"

    # -------------------- 辅助：情绪驱动关怀 --------------------

    def _should_emotion_care(self, facing: str) -> bool:
        """
        情绪驱动的主动关怀策略（创新点）：
        前摄时，若连续检测到3次以上负面情绪，主动发起关怀对话。
        """
        if facing != "front":
            return False
        if self.dialogue.seconds_since_last_spoke() < config.EMOTION_CARE_INTERVAL:
            return False
        if self.memory.get_recent_negative_count() >= config.EMOTION_CARE_NEGATIVE_COUNT:
            return True
        tired_words = ("累", "疲惫", "困", "倦", "没精神", "皱眉", "低头", "发呆")
        state_text = f"{self.vision.current_scene_desc}{self.vision.current_emotion_desc}"
        return any(word in state_text for word in tired_words)

    def _in_user_turn_cooldown(self) -> bool:
        if self._last_user_turn_time <= 0:
            return False
        return (time.time() - self._last_user_turn_time) < config.USER_TURN_COOLDOWN

    def _log_interaction_metric(self, row: dict):
        """追加一行交互指标，方便后续按数据继续调优。"""
        fields = [
            "time", "type", "visual_question", "vision_refreshed",
            "speech_duration", "speech_energy", "vision_ms", "llm_ms",
            "core_ms", "scene", "user_text", "assistant_text",
        ]
        row = {"time": time.strftime("%Y-%m-%d %H:%M:%S"), **row}
        with self._metric_lock:
            self._metrics_path.parent.mkdir(parents=True, exist_ok=True)
            exists = self._metrics_path.exists()
            with self._metrics_path.open("a", encoding="utf-8", newline="") as f:
                writer = csv.DictWriter(f, fieldnames=fields)
                if not exists:
                    writer.writeheader()
                writer.writerow({field: row.get(field, "") for field in fields})

    # -------------------- 状态暴露（供UI读取）--------------------

    @property
    def is_speaking(self) -> bool:
        return self.audio.is_speaking or self.audio.is_mobile_tts_playing

    @property
    def is_listening(self) -> bool:
        return self.audio.is_listening

    @property
    def is_thinking(self) -> bool:
        return self.audio.is_processing_speech

    @property
    def current_scene(self) -> str:
        return self.vision.current_scene_desc

    @property
    def current_frame(self):
        return self.vision.get_frame()
