# -*- coding: utf-8 -*-
"""
audio.py - 语音识别(STT) + 语音合成(TTS)

修复：
- TTS播放期间静音麦克风（防回声）
- TTS结束后300ms保护期（防尾音）
- 用户说话时打断TTS，听完再回应
- STT录制过程中若小智开口立刻丢弃录音
"""

import io
import asyncio
import threading
import queue
import time
import numpy as np
import sounddevice as sd
import whisper
import edge_tts
import pygame
import config


class AudioModule:
    def __init__(self):
        self.is_speaking  = False
        self.is_listening = False

        self._speak_queue: queue.Queue = queue.Queue()
        self._on_user_speech = None
        self._running = False

        # TTS结束后的静音保护期截止时间（防尾音回采）
        self._mute_until = 0.0

        # 打断标志：用户说话时设为True，TTS检测到后停止播放
        self._interrupted = False

        pygame.mixer.init(frequency=24000, size=-16, channels=1, buffer=1024)

        print(f"[Audio] 加载 Whisper {config.WHISPER_MODEL_SIZE} ({config.WHISPER_DEVICE})...")
        self.whisper_model = whisper.load_model(
            config.WHISPER_MODEL_SIZE,
            device=config.WHISPER_DEVICE
        )
        print("[Audio] Whisper 加载完成 ✓")

    def set_speech_callback(self, callback):
        self._on_user_speech = callback

    def speak(self, text: str):
        self._speak_queue.put(text)

    def interrupt(self):
        """打断当前TTS播放"""
        if self.is_speaking:
            self._interrupted = True
            pygame.mixer.music.stop()

    def start(self):
        self._running = True
        threading.Thread(target=self._tts_worker, daemon=True, name="tts").start()
        threading.Thread(target=self._stt_loop,   daemon=True, name="stt").start()
        print("[Audio] 语音模块已启动 ✓")

    def stop(self):
        self._running = False

    # ── TTS ───────────────────────────────────────────

    def _tts_worker(self):
        while self._running:
            try:
                text = self._speak_queue.get(timeout=1)
                self._speak(text)
            except queue.Empty:
                continue

    def _speak(self, text: str):
        self.is_speaking  = True
        self._interrupted = False
        try:
            audio_buf = self._tts_with_retry(text)
            if audio_buf is None:
                print("[Audio] TTS全部重试失败，跳过本次播放")
                return

            pygame.mixer.music.load(audio_buf, "mp3")
            pygame.mixer.music.play()

            while pygame.mixer.music.get_busy() and self._running:
                if self._interrupted:
                    pygame.mixer.music.stop()
                    print("[Audio] TTS被用户打断")
                    break
                time.sleep(0.05)

            pygame.mixer.music.unload()

        except Exception as e:
            print(f"[Audio] TTS播放异常: {e}")
        finally:
            self.is_speaking  = False
            self._interrupted = False
            self._mute_until  = time.time() + 0.3

    def _tts_with_retry(self, text: str, max_retry: int = 3) -> io.BytesIO | None:
        """
        带重试的 edge-tts 合成。
        503/连接失败时最多重试3次，间隔 1s / 2s / 3s 递增。
        全部失败返回 None。
        """
        for attempt in range(max_retry):
            try:
                loop = asyncio.new_event_loop()
                asyncio.set_event_loop(loop)
                audio_buf = io.BytesIO()

                async def _do():
                    comm = edge_tts.Communicate(text, voice=config.TTS_VOICE)
                    async for chunk in comm.stream():
                        if chunk["type"] == "audio":
                            audio_buf.write(chunk["data"])

                loop.run_until_complete(_do())
                loop.close()

                audio_buf.seek(0)
                if audio_buf.getbuffer().nbytes > 0:
                    if attempt > 0:
                        print(f"[Audio] TTS 第{attempt+1}次重试成功")
                    return audio_buf
                else:
                    print(f"[Audio] TTS 音频为空，重试 {attempt+1}/{max_retry}")

            except Exception as e:
                wait = attempt + 1
                print(f"[Audio] TTS 失败({attempt+1}/{max_retry}): {e}")
                if attempt < max_retry - 1:
                    print(f"[Audio] {wait}秒后重试...")
                    time.sleep(wait)

        return None

    # ── STT ───────────────────────────────────────────

    def _stt_loop(self):
        print("[Audio] 语音识别线程已启动，开始监听 ✓")
        while self._running:
            try:
                # 在保护期内或小智正在说话，静音等待
                if self.is_speaking or time.time() < self._mute_until:
                    time.sleep(0.1)
                    continue

                chunk = sd.rec(
                    int(0.5 * config.SAMPLE_RATE),
                    samplerate=config.SAMPLE_RATE,
                    channels=1,
                    dtype='float32'
                )
                sd.wait()
                rms = float(np.sqrt(np.mean(chunk ** 2)))

                if rms > config.SILENCE_THRESHOLD:
                    # 检测到用户说话：先打断TTS，再录制
                    if self.is_speaking:
                        print("[Audio] 用户打断小智，停止TTS")
                        self.interrupt()
                        time.sleep(0.2)  # 等扬声器停下来

                    self._record_and_transcribe(chunk)

            except Exception as e:
                print(f"[Audio] STT循环错误: {e}")
                time.sleep(1)

    def _record_and_transcribe(self, first_chunk: np.ndarray):
        self.is_listening = True
        print("[Audio] 检测到语音，录制中...")

        audio_chunks  = [first_chunk]
        silence_count = 0

        while silence_count < config.SILENCE_CHUNKS and self._running:
            # 关键：录制过程中若小智开口，立刻丢弃
            if self.is_speaking:
                print("[Audio] 录制中小智开口，丢弃本次录音")
                self.is_listening = False
                return

            c = sd.rec(
                int(0.5 * config.SAMPLE_RATE),
                samplerate=config.SAMPLE_RATE,
                channels=1,
                dtype='float32'
            )
            sd.wait()
            audio_chunks.append(c)
            r = float(np.sqrt(np.mean(c ** 2)))
            silence_count = silence_count + 1 if r < config.SILENCE_THRESHOLD else 0

        self.is_listening = False

        full_audio = np.concatenate(audio_chunks, axis=0).flatten()
        if len(full_audio) < config.SAMPLE_RATE * 1.0:
            return

        try:
            result = self.whisper_model.transcribe(
                full_audio,
                language='zh',
                fp16=(config.WHISPER_DEVICE == "cuda"),
                condition_on_previous_text=False,
                no_speech_threshold=0.6,
                logprob_threshold=-1.0,
            )
            text = result['text'].strip()

            if self._is_valid_speech(text):
                print(f"[Audio] 识别到: {text}")
                if self._on_user_speech:
                    self._on_user_speech(text)
            else:
                print(f"[Audio] 过滤幻觉: {text}")

        except Exception as e:
            print(f"[Audio] Whisper识别失败: {e}")

    def _is_valid_speech(self, text: str) -> bool:
        if not text or len(text) <= 3:
            return False
        return not any(h in text for h in config.WHISPER_HALLUCINATIONS)