# -*- coding: utf-8 -*-
"""
audio.py - 语音识别(STT) + 语音合成(TTS)

移动版改造说明：
- 删除 sounddevice 麦克风录音（改为接收手机通过WebSocket发来的音频）
- 删除 pygame 播放（改为把TTS音频bytes发回手机）
- 新增 feed_audio_start / feed_audio_chunk / feed_audio_end 接口
- 新增 set_tts_callback：TTS生成后通过回调发回手机
- 保留 Whisper STT（在PC上跑，CUDA加速）
- 保留 edge-tts TTS（生成mp3 bytes，由回调发回手机）
"""

import io
import asyncio
import threading
import queue
import time
import numpy as np
import whisper
import edge_tts
import config

try:
    import torch
    from silero_vad import load_silero_vad, get_speech_timestamps
    _SILERO_AVAILABLE = True
except ImportError:
    _SILERO_AVAILABLE = False


class AudioModule:
    def __init__(self):
        self.is_speaking  = False   # TTS正在发送中
        self.is_listening = False   # 正在接收用户音频

        self._speak_queue: queue.Queue = queue.Queue()
        self._on_user_speech = None   # 识别完成回调 → core._on_user_speech
        self._tts_callback   = None   # TTS完成回调 → server发回手机

        # 接收手机音频块的缓冲（int16 bytes列表）
        self._audio_buffer: list = []
        self._audio_lock = threading.Lock()

        # Whisper/Silero VAD 在 CUDA 上多线程不安全，推理必须串行
        self._infer_lock = threading.Lock()

        # 听觉感知特征（每次Whisper转写后更新）
        self.last_audio_duration = 0.0   # 上次用户说话时长（秒）
        self.last_no_speech_prob = 0.0   # Whisper无语音概率（高=环境噪音）
        self.last_speech_energy  = 0.0   # 音频RMS能量（反映说话音量/情绪强度）

        self._running = False

        # Whisper 加载（CUDA 失败自动降级 CPU，保证可用）
        self._whisper_device = config.WHISPER_DEVICE
        print(f"[Audio] 加载 Whisper {config.WHISPER_MODEL_SIZE} ({self._whisper_device})...")
        try:
            self.whisper_model = whisper.load_model(
                config.WHISPER_MODEL_SIZE,
                device=self._whisper_device,
            )
        except Exception as e:
            if self._whisper_device == "cuda":
                print(f"[Audio] CUDA 加载 Whisper 失败({e})，降级到 CPU")
                self._whisper_device = "cpu"
                self.whisper_model = whisper.load_model(
                    config.WHISPER_MODEL_SIZE,
                    device="cpu",
                )
            else:
                raise
        print(f"[Audio] Whisper 加载完成 ✓ ({self._whisper_device})")

        # Silero VAD（人声预过滤）
        self.vad_model = None
        self.last_vad_speech_ratio = 0.0  # 最近一次人声段占比（诊断+论文实验用）
        if config.VAD_ENABLED and _SILERO_AVAILABLE:
            try:
                print("[Audio] 加载 Silero VAD ...")
                self.vad_model = load_silero_vad()
                print("[Audio] Silero VAD 加载完成 ✓")
            except Exception as e:
                print(f"[Audio] Silero VAD 加载失败({e})，跳过人声预过滤")
                self.vad_model = None
        elif config.VAD_ENABLED and not _SILERO_AVAILABLE:
            print("[Audio] 未安装 silero-vad，跳过人声预过滤（pip install silero-vad 启用）")

    # -------------------- 回调注册 --------------------

    def set_speech_callback(self, callback):
        """注册用户语音识别完成回调，由 core.py 设置"""
        self._on_user_speech = callback

    def set_tts_callback(self, callback):
        """
        注册TTS音频发回手机的回调。
        callback 签名：callback(mp3_bytes: bytes, text: str)
        由 server.py 在手机连接后注册。
        """
        self._tts_callback = callback

    # -------------------- 手机音频注入接口（移动版核心） --------------------

    def feed_audio_start(self):
        """
        手机通知：用户开始说话（VAD触发）。
        清空缓冲区，标记录音开始。
        """
        if self.is_speaking:
            print("[Audio] TTS期间收到 audio_start，忽略")
            return
        with self._audio_lock:
            self._audio_buffer = []
        self.is_listening = True
        print("[Audio] 收到 audio_start，开始缓冲音频")

    def feed_audio_chunk(self, pcm_int16_bytes: bytes):
        """
        手机传来的音频块（int16, 16kHz, 单声道）。
        TTS播放期间忽略，防止回采。
        """
        if self.is_speaking:
            return
        if not self.is_listening:
            return
        with self._audio_lock:
            self._audio_buffer.append(pcm_int16_bytes)

    def feed_audio_end(self):
        """
        手机通知：用户说完了（连续静音触发）。
        取出缓冲区音频，在独立线程里跑 Whisper。
        """
        if not self.is_listening:
            return
        self.is_listening = False

        with self._audio_lock:
            buffer_copy = list(self._audio_buffer)
            self._audio_buffer = []

        if not buffer_copy:
            return  # 缓冲为空，静默跳过（用户可能点太短）

        # 粗估时长，音频 < 0.5s 直接不走 Whisper（用户只是触碰到按钮）
        total_bytes = sum(len(b) for b in buffer_copy)
        approx_samples = total_bytes // 2   # int16 = 2B
        approx_duration = approx_samples / config.SAMPLE_RATE
        if approx_duration < 0.5:
            return  # 静默跳过，避免日志噪声

        threading.Thread(
            target=self._transcribe_buffer,
            args=(buffer_copy,),
            daemon=True,
            name="whisper"
        ).start()

    # -------------------- STT：Whisper 转写 --------------------

    def _transcribe_buffer(self, buffer: list):
        """将缓冲的 PCM int16 bytes 列表拼接后送 Whisper 转写，同时提取听觉特征。

        流程：
          1. PCM → float32 样本
          2. 【Silero VAD 预过滤】非人声 → 直接丢弃，不走 Whisper
          3. Whisper 转写 + 幻觉过滤

        注意：整个推理流程都在 _infer_lock 里串行化，防止用户快速连按
              时多个 Whisper/VAD 调用在 CUDA 上并发导致 SIGSEGV。
        """
        with self._infer_lock:
            self._transcribe_buffer_locked(buffer)

    def _transcribe_buffer_locked(self, buffer: list):
        try:
            # 拼接所有音频块
            all_bytes = b"".join(buffer)
            # int16 → float32（Whisper 需要 float32，范围 -1~1）
            samples = np.frombuffer(all_bytes, dtype=np.int16).astype(np.float32) / 32768.0

            # 计算听觉特征
            duration = len(samples) / config.SAMPLE_RATE
            self.last_audio_duration = duration
            self.last_speech_energy = float(np.sqrt(np.mean(samples ** 2)))  # RMS

            # 太短的音频（<1秒）不处理
            if duration < 1.0:
                print("[Audio] 音频太短，跳过")
                return

            # ── Silero VAD 人声预过滤（创新点：两级识别）──────────────
            if self.vad_model is not None:
                if not self._is_speech_by_vad(samples):
                    print(f"[Audio] VAD判定为非人声（人声占比={self.last_vad_speech_ratio:.2f}），"
                          f"丢弃不走 Whisper")
                    return

            print(f"[Audio] 开始 Whisper 转写，时长={duration:.1f}s，"
                  f"能量={self.last_speech_energy:.4f}，"
                  f"VAD人声比={self.last_vad_speech_ratio:.2f}")
            result = self.whisper_model.transcribe(
                samples,
                language='zh',
                fp16=(self._whisper_device == "cuda"),
                condition_on_previous_text=False,
                no_speech_threshold=0.6,
                logprob_threshold=-1.0,
            )
            text = result['text'].strip()

            # 提取Whisper的no_speech_prob（环境噪音指标）
            segments = result.get('segments', [])
            if segments:
                self.last_no_speech_prob = max(s.get('no_speech_prob', 0) for s in segments)
            print(f"[Audio] 听觉特征: no_speech={self.last_no_speech_prob:.2f} energy={self.last_speech_energy:.4f}")

            if self._is_valid_speech(text):
                print(f"[Audio] 识别到: {text}")
                if self._on_user_speech:
                    self._on_user_speech(text)
            else:
                print(f"[Audio] 过滤幻觉/无效: {text!r}")

        except Exception as e:
            print(f"[Audio] Whisper 转写失败: {e}")

    def _is_speech_by_vad(self, samples: np.ndarray) -> bool:
        """
        用 Silero VAD 判断音频是否含足够的人声段。
        返回 True = 含人声；False = 纯环境噪音，应丢弃。

        论文对应：3.2.2 听觉感知 - 两级人声识别架构
        """
        try:
            audio_tensor = torch.from_numpy(samples)
            # Silero VAD 要求 16kHz，与 config.SAMPLE_RATE 一致
            speech_segments = get_speech_timestamps(
                audio_tensor,
                self.vad_model,
                sampling_rate=config.SAMPLE_RATE,
                threshold=config.VAD_SPEECH_THRESHOLD,
                min_speech_duration_ms=config.VAD_MIN_SPEECH_MS,
            )
            total_speech = sum(seg["end"] - seg["start"] for seg in speech_segments)
            ratio = total_speech / max(len(samples), 1)
            self.last_vad_speech_ratio = float(ratio)
            return ratio >= config.VAD_MIN_SPEECH_RATIO
        except Exception as e:
            # VAD 异常时降级为"通过"（保证系统可用性）
            print(f"[Audio] VAD 判定异常({e})，跳过 VAD 过滤")
            self.last_vad_speech_ratio = 0.0
            return True

    def _is_valid_speech(self, text: str) -> bool:
        if not text or len(text) <= 3:
            return False
        return not any(h in text for h in config.WHISPER_HALLUCINATIONS)

    # -------------------- TTS：生成 mp3 发回手机 --------------------

    def speak(self, text: str):
        """主动发言入队（由 core.py 调用）"""
        self._speak_queue.put(text)

    def interrupt_tts(self):
        """
        Barge-in：用户在 AI 说话期间开口，打断当前 TTS 并清空待播队列。
        对应论文：3.3.2 主动对话策略 - 中断机制
        """
        cleared = self._drain_speak_queue()
        was_speaking = self.is_speaking
        self.is_speaking = False
        if was_speaking or cleared:
            print(f"[Audio] TTS 被中断（原播放中={was_speaking}，清空队列={cleared}条）")

    def clear_pending_tts(self):
        """只清空待播队列，不打断当前正在播的 TTS（场景切换用）"""
        cleared = self._drain_speak_queue()
        if cleared:
            print(f"[Audio] 清空待播 TTS 队列 {cleared} 条（保留正在播的）")

    def _drain_speak_queue(self) -> int:
        cleared = 0
        while not self._speak_queue.empty():
            try:
                self._speak_queue.get_nowait()
                cleared += 1
            except queue.Empty:
                break
        return cleared

    def _tts_worker(self):
        while self._running:
            try:
                text = self._speak_queue.get(timeout=1)
                self._speak(text)
            except queue.Empty:
                continue

    def _speak(self, text: str):
        self.is_speaking = True
        try:
            mp3_bytes = self._generate_tts(text)
            if mp3_bytes is None:
                # TTS 失败时也要把文字送回手机，避免 UI 假死
                print("[Audio] TTS生成失败，仅推送文字")
                if self._tts_callback:
                    self._tts_callback(b"", text)
                return
            print(f"[Audio] TTS生成完成 ({len(mp3_bytes)//1024}KB)，发回手机")
            if self._tts_callback:
                self._tts_callback(mp3_bytes, text)
            else:
                print("[Audio] 警告：_tts_callback 未注册，TTS丢弃")
        except Exception as e:
            print(f"[Audio] TTS流程异常: {e}")
        finally:
            self.is_speaking = False

    def _generate_tts(self, text: str, max_retry: int = 3) -> bytes | None:
        """调用 edge-tts 生成语音，返回 mp3 bytes。带重试，最多3次。"""
        if not text or not text.strip():
            return None
        for attempt in range(max_retry):
            try:
                buf = io.BytesIO()

                async def _do():
                    kwargs = {"voice": config.TTS_VOICE}
                    if config.TTS_PROXY:
                        kwargs["proxy"] = config.TTS_PROXY
                    comm = edge_tts.Communicate(text, **kwargs)
                    async for chunk in comm.stream():
                        if chunk["type"] == "audio":
                            buf.write(chunk["data"])

                asyncio.run(_do())
                buf.seek(0)
                data = buf.read()
                if data:
                    if attempt > 0:
                        print(f"[Audio] TTS 第{attempt+1}次重试成功")
                    return data
                else:
                    print(f"[Audio] TTS 音频为空，重试 {attempt+1}/{max_retry}")

            except Exception as e:
                wait = attempt + 1
                print(f"[Audio] TTS 失败({attempt+1}/{max_retry}): {e}")
                if attempt < max_retry - 1:
                    print(f"[Audio] {wait}秒后重试...")
                    time.sleep(wait)

        return None

    # -------------------- 启动 / 停止 --------------------

    def start(self):
        self._running = True
        threading.Thread(target=self._tts_worker, daemon=True, name="tts").start()
        print("[Audio] 音频模块已启动（移动版，等待手机音频输入）✓")

    def stop(self):
        self._running = False
