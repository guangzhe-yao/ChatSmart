# -*- coding: utf-8 -*-
"""
audio.py - 语音识别(STT) + 语音合成(TTS)

STT：本地 Whisper，CUDA加速
TTS：edge-tts 流式合成，直接写内存，无磁盘IO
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
        # TTS状态
        self.is_speaking  = False
        self.is_listening = False

        # TTS播放队列（text → 播放）
        self._speak_queue: queue.Queue = queue.Queue()

        # STT识别结果回调（由core注册）
        self._on_user_speech = None

        self._running = False

        # 初始化pygame mixer
        pygame.mixer.init(frequency=24000, size=-16, channels=1, buffer=1024)

        # 加载Whisper
        print(f"[Audio] 加载 Whisper {config.WHISPER_MODEL_SIZE} ({config.WHISPER_DEVICE})...")
        self.whisper_model = whisper.load_model(
            config.WHISPER_MODEL_SIZE,
            device=config.WHISPER_DEVICE
        )
        print("[Audio] Whisper 加载完成 ✓")

    # -------------------- 公开接口 --------------------

    def set_speech_callback(self, callback):
        """注册用户说话完成后的回调函数，参数为识别出的文字"""
        self._on_user_speech = callback

    def speak(self, text: str):
        """将文字放入TTS队列，异步播放"""
        self._speak_queue.put(text)

    def start(self):
        self._running = True
        threading.Thread(target=self._tts_worker, daemon=True, name="tts").start()
        threading.Thread(target=self._stt_loop,   daemon=True, name="stt").start()
        print("[Audio] 语音模块已启动 ✓")

    def stop(self):
        self._running = False

    # -------------------- TTS --------------------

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
            loop = asyncio.new_event_loop()
            asyncio.set_event_loop(loop)

            audio_buf = io.BytesIO()

            async def _do_tts():
                comm = edge_tts.Communicate(text, voice=config.TTS_VOICE)
                async for chunk in comm.stream():
                    if chunk["type"] == "audio":
                        audio_buf.write(chunk["data"])

            loop.run_until_complete(_do_tts())
            loop.close()

            audio_buf.seek(0)
            if audio_buf.getbuffer().nbytes == 0:
                print("[Audio] TTS音频为空，跳过")
                return

            pygame.mixer.music.load(audio_buf, "mp3")
            pygame.mixer.music.play()
            while pygame.mixer.music.get_busy() and self._running:
                time.sleep(0.05)
            pygame.mixer.music.unload()

        except Exception as e:
            print(f"[Audio] TTS失败: {e}")
        finally:
            self.is_speaking = False

    # -------------------- STT --------------------

    def _stt_loop(self):
        print("[Audio] 语音识别线程已启动，开始监听 ✓")
        while self._running:
            try:
                # 每0.5秒采集一次，检测是否有声音
                chunk = sd.rec(
                    int(0.5 * config.SAMPLE_RATE),
                    samplerate=config.SAMPLE_RATE,
                    channels=1,
                    dtype='float32'
                )
                sd.wait()

                rms = float(np.sqrt(np.mean(chunk ** 2)))

                if rms > config.SILENCE_THRESHOLD and not self.is_speaking:
                    self._record_and_transcribe(chunk)

            except Exception as e:
                print(f"[Audio] STT循环错误: {e}")
                time.sleep(1)

    def _record_and_transcribe(self, first_chunk: np.ndarray):
        """检测到声音后，继续录制直到静音，再送Whisper识别"""
        self.is_listening = True
        print("[Audio] 检测到语音，录制中...")

        audio_chunks   = [first_chunk]
        silence_count  = 0

        while silence_count < config.SILENCE_CHUNKS and self._running:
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

        if len(full_audio) < config.SAMPLE_RATE * 1.5:
            return  # 太短，跳过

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
