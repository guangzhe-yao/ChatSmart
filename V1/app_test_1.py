#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
超市陪购智能体 - 基于VLM的多模态主动对话系统
模型: GLM-4V-Flash (视觉) + GLM-4-Flash (对话) + Whisper (STT) + edge-tts (TTS)
"""

import threading
import time
import cv2
import base64
import asyncio
import queue
import io
import os
import numpy as np
import sounddevice as sd
import whisper
import edge_tts
import pygame
from PIL import Image, ImageTk
import tkinter as tk
from tkinter import scrolledtext, ttk
from zhipuai import ZhipuAI
from datetime import datetime

# ==================== 配置区 ====================
API_KEY = "7b071859975b45109ff3e1b550c4b2f8.EEr5KNazGHioPBJW"

CAMERA_INDEX        = 0       # 摄像头编号，如果默认摄像头不对改成 1
SCENE_INTERVAL      = 12      # 主动分析场景的间隔（秒），太短会频繁调API
WHISPER_MODEL_SIZE  = "small" # 模型大小: tiny / base / small，small平衡速度与准确率
TTS_VOICE           = "zh-CN-YunxiNeural"     # 男声更自然；女声用 zh-CN-XiaoxiaoNeural

SAMPLE_RATE         = 16000
SILENCE_THRESHOLD   = 0.012   # 麦克风静音阈值，环境噪音大可适当调高
SILENCE_CHUNKS      = 4       # 连续N个0.5s静音后认为用户停止说话

# 场景描述 - 告诉VLM当前是什么场景，影响主动对话的内容
SCENE_CONTEXT = "超市卖场"

SYSTEM_PROMPT = f"""你是一个{SCENE_CONTEXT}里的智能陪购助手，名叫小智。
你性格活泼，爱观察，爱搭话，像身边的朋友一样自然。

说话规则：
- 口语化，简短，15字以内
- 不用"您"，用"你"
- 不说"我注意到""我观察到"这类机器人用语，直接说
- 不重复上一句说过的内容

收到用户说话时正常回应，可以稍长，但不超过40字。
"""

# 主动发言专用 prompt
PROACTIVE_PROMPT = f"""你是{SCENE_CONTEXT}里的陪购助手小智。
摄像头前的人就是你正在陪伴的用户，你直接和他说话。

规则：
- 用"你"，绝对不用"他""她""这个人"，你是在跟他说话不是在描述他
- 10到20字，口语自然
- 可以问他问题、发表感受、给建议、聊聊看到的东西
- 不同次换不同角度，别重复
- 直接输出要说的话，不要任何前缀
"""

# ================================================


class SupermarketAgent:
    def __init__(self):
        print("初始化智能体...")
        self.client = ZhipuAI(api_key=API_KEY)

        # 运行状态
        self.running        = True
        self.is_speaking    = False   # TTS正在播放
        self.is_listening   = False   # 用户正在说话
        self.last_scene_desc = ""

        # 对话历史（最近保留6条）
        self.conversation_history = []

        # 主动发言控制
        self.scene_count = 0          # 已分析场景次数
        self.force_speak_every = 3    # 每N次强制说一次

        # 线程间通信队列
        self.chat_queue  = queue.Queue()   # (role, text) → UI显示
        self.speak_queue = queue.Queue()   # text → TTS播放

        # 摄像头帧
        self.current_frame = None
        self.frame_lock    = threading.Lock()

        # 加载Whisper（首次会下载模型，约240MB）
        print(f"加载 Whisper {WHISPER_MODEL_SIZE} 模型（首次运行需下载，请稍候）...")
        self.whisper_model = whisper.load_model(WHISPER_MODEL_SIZE, device='cuda')
        print("Whisper 加载完成 ✓")

        # pygame 音频
        pygame.mixer.init(frequency=24000, size=-16, channels=1, buffer=1024)
        print("初始化完成 ✓")

    # -------------------- VLM 调用 --------------------

    def _encode_frame(self, frame) -> str:
        """OpenCV帧 → base64 JPEG字符串"""
        _, buf = cv2.imencode('.jpg', frame, [cv2.IMWRITE_JPEG_QUALITY, 65])
        return base64.b64encode(buf).decode('utf-8')

    def analyze_scene(self, frame) -> str:
        """调用 GLM-4V-Flash 描述场景"""
        try:
            b64 = self._encode_frame(frame)
            resp = self.client.chat.completions.create(
                model="glm-4v-flash",
                messages=[
                    {
                        "role": "user",
                        "content": [
                            {
                                "type": "image_url",
                                "image_url": {"url": f"data:image/jpeg;base64,{b64}"}
                            },
                            {
                                "type": "text",
                                "text": f"这是{SCENE_CONTEXT}的摄像头画面，用一句话描述最值得注意的内容（30字以内，客观描述）"
                            }
                        ]
                    }
                ],
                max_tokens=80
            )
            return resp.choices[0].message.content.strip()
        except Exception as e:
            print(f"[场景分析失败] {e}")
            return ""

    def get_proactive_response(self, scene_desc: str) -> str:
        """根据场景生成主动发言，几乎总是说话"""
        try:
            self.scene_count += 1
            force = (self.scene_count % self.force_speak_every == 0)

            # 最近说过的内容，避免重复
            recent = ""
            if self.conversation_history:
                last_replies = [m["content"] for m in self.conversation_history[-4:] if m["role"] == "assistant"]
                if last_replies:
                    recent = "你最近说过：" + " / ".join(last_replies[-2:]) + "，不要重复这些内容。"

            user_msg = f"场景：{scene_desc}。{recent}请说一句话。"
            if force:
                user_msg += "（必须说，不能跳过）"

            msgs = [
                {"role": "system", "content": PROACTIVE_PROMPT},
                {"role": "user",   "content": user_msg}
            ]

            resp = self.client.chat.completions.create(
                model="glm-4-flash",
                messages=msgs,
                max_tokens=50,
                temperature=0.9
            )
            result = resp.choices[0].message.content.strip()
            print(f"[主动候选] {result} (force={force})")
            return result
        except Exception as e:
            print(f"[主动响应失败] {e}")
            return ""

    def get_chat_response(self, user_text: str) -> str:
        """回应用户说话"""
        try:
            msgs = [{"role": "system", "content": SYSTEM_PROMPT}]
            msgs += self.conversation_history[-6:]

            # 把当前场景也附上，让LLM有上下文
            content = user_text
            if self.last_scene_desc:
                content = f"[当前场景: {self.last_scene_desc}] 用户说: {user_text}"

            msgs.append({"role": "user", "content": content})

            resp = self.client.chat.completions.create(
                model="glm-4-flash",
                messages=msgs,
                max_tokens=100,
                temperature=0.7
            )
            reply = resp.choices[0].message.content.strip()

            # 更新对话历史
            self.conversation_history.append({"role": "user",      "content": user_text})
            self.conversation_history.append({"role": "assistant",  "content": reply})

            return reply
        except Exception as e:
            print(f"[对话响应失败] {e}")
            return "抱歉，我刚才没听清"

    # -------------------- TTS --------------------

    def _tts_worker(self):
        """TTS播放线程，从队列取文本播放"""
        while self.running:
            try:
                text = self.speak_queue.get(timeout=1)
                self._speak(text)
            except queue.Empty:
                continue

    def _speak(self, text: str):
        """edge-tts 流式合成，写入内存后直接播放，无磁盘IO"""
        self.is_speaking = True
        try:
            loop = asyncio.new_event_loop()
            asyncio.set_event_loop(loop)

            audio_buf = io.BytesIO()

            async def _do_tts():
                # stream() 逐块返回音频，直接写进内存
                comm = edge_tts.Communicate(text, voice=TTS_VOICE)
                async for chunk in comm.stream():
                    if chunk["type"] == "audio":
                        audio_buf.write(chunk["data"])

            loop.run_until_complete(_do_tts())
            loop.close()

            audio_buf.seek(0)
            if audio_buf.getbuffer().nbytes == 0:
                print("[TTS] 音频为空，跳过")
                return

            # music支持MP3，从BytesIO直接加载，无磁盘IO
            pygame.mixer.music.load(audio_buf, "mp3")
            pygame.mixer.music.play()
            while pygame.mixer.music.get_busy() and self.running:
                time.sleep(0.05)
            pygame.mixer.music.unload()

        except Exception as e:
            print(f"[TTS失败] {e}")
        finally:
            self.is_speaking = False

    # -------------------- 摄像头线程 --------------------

    def _camera_thread(self):
        cap = cv2.VideoCapture(CAMERA_INDEX)
        cap.set(cv2.CAP_PROP_FRAME_WIDTH,  640)
        cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 480)

        if not cap.isOpened():
            print(f"[错误] 无法打开摄像头 {CAMERA_INDEX}")
            return

        print(f"摄像头 {CAMERA_INDEX} 已启动 ✓")

        while self.running:
            ret, frame = cap.read()
            if ret:
                with self.frame_lock:
                    self.current_frame = frame.copy()
            time.sleep(0.033)

        cap.release()

    # -------------------- 场景分析线程 --------------------

    def _scene_thread(self):
        time.sleep(5)  # 等系统初始化
        print("场景分析线程已启动 ✓")

        while self.running:
            # 说话中或用户正在说话，跳过
            if not self.is_speaking and not self.is_listening:
                with self.frame_lock:
                    frame = self.current_frame.copy() if self.current_frame is not None else None

                if frame is not None:
                    scene_desc = self.analyze_scene(frame)

                    if scene_desc:
                        self.last_scene_desc = scene_desc
                        print(f"[场景] {scene_desc}")

                        response = self.get_proactive_response(scene_desc)

                        if response and "[静默]" not in response and len(response) > 2:
                            print(f"[小智主动] {response}")
                            self.chat_queue.put(("assistant", response))
                            self.speak_queue.put(response)
                            # 写入history，避免下次重复
                            self.conversation_history.append({"role": "assistant", "content": response})

            time.sleep(SCENE_INTERVAL)

    # -------------------- STT线程 --------------------

    def _stt_thread(self):
        print("语音识别线程已启动，开始监听 ✓")

        while self.running:
            try:
                # 采集0.5秒，检测是否有人说话
                chunk = sd.rec(
                    int(0.5 * SAMPLE_RATE),
                    samplerate=SAMPLE_RATE,
                    channels=1,
                    dtype='float32'
                )
                sd.wait()

                rms = float(np.sqrt(np.mean(chunk ** 2)))

                if rms > SILENCE_THRESHOLD and not self.is_speaking:
                    # 检测到声音，进入录制模式
                    self.is_listening = True
                    print("[STT] 检测到语音，录制中...")

                    audio_chunks = [chunk]
                    silence_count = 0

                    while silence_count < SILENCE_CHUNKS and self.running:
                        c = sd.rec(
                            int(0.5 * SAMPLE_RATE),
                            samplerate=SAMPLE_RATE,
                            channels=1,
                            dtype='float32'
                        )
                        sd.wait()
                        audio_chunks.append(c)

                        r = float(np.sqrt(np.mean(c ** 2)))
                        silence_count = silence_count + 1 if r < SILENCE_THRESHOLD else 0

                    self.is_listening = False

                    # 拼接音频，送Whisper识别
                    full_audio = np.concatenate(audio_chunks, axis=0).flatten()

                    HALLUCINATION = [
                        "字幕by索兰娅", "字幕", "索兰娅", "谢谢", "谢谢。",
                        ".", "。", "谢谢观看", "请订阅", "thank you",
                        "Thanks for watching", "字幕制作", "纯音乐", "片尾",
                    ]

                    if len(full_audio) > SAMPLE_RATE * 1.5:
                        result = self.whisper_model.transcribe(
                            full_audio,
                            language='zh',
                            fp16=False,
                            condition_on_previous_text=False,
                            no_speech_threshold=0.6,
                            logprob_threshold=-1.0,
                        )
                        user_text = result['text'].strip()

                        if (
                            user_text
                            and len(user_text) > 3
                            and not any(h in user_text for h in HALLUCINATION)
                        ):
                            print(f"[用户] {user_text}")
                            self.chat_queue.put(("user", user_text))

                            response = self.get_chat_response(user_text)
                            print(f"[小智回应] {response}")
                            self.chat_queue.put(("assistant", response))
                            self.speak_queue.put(response)
                        else:
                            print(f"[STT过滤] 幻觉或过短，已忽略: {user_text}")

            except Exception as e:
                print(f"[STT错误] {e}")
                time.sleep(1)

    # -------------------- 启动 --------------------

    def start(self):
        threads = [
            threading.Thread(target=self._camera_thread, daemon=True, name="camera"),
            threading.Thread(target=self._scene_thread,  daemon=True, name="scene"),
            threading.Thread(target=self._stt_thread,    daemon=True, name="stt"),
            threading.Thread(target=self._tts_worker,    daemon=True, name="tts"),
        ]
        for t in threads:
            t.start()


# ==================== UI ====================

class AgentUI:
    def __init__(self, agent: SupermarketAgent):
        self.agent = agent

        self.root = tk.Tk()
        self.root.title("超市陪购智能体 · 小智")
        self.root.geometry("960x580")
        self.root.configure(bg="#0f0f1a")
        self.root.resizable(True, True)

        self._build_ui()
        self._update_camera()
        self._poll_chat()

    def _build_ui(self):
        # ---- 顶部标题 ----
        header = tk.Frame(self.root, bg="#0f0f1a", height=40)
        header.pack(fill=tk.X, padx=15, pady=(10, 0))

        tk.Label(
            header, text="🛒 超市陪购智能体 · 小智",
            bg="#0f0f1a", fg="#00d4ff",
            font=("Microsoft YaHei", 14, "bold")
        ).pack(side=tk.LEFT)

        self.status_var = tk.StringVar(value="初始化中...")
        tk.Label(
            header, textvariable=self.status_var,
            bg="#0f0f1a", fg="#888",
            font=("Microsoft YaHei", 10)
        ).pack(side=tk.RIGHT)

        # ---- 主体区域 ----
        body = tk.Frame(self.root, bg="#0f0f1a")
        body.pack(fill=tk.BOTH, expand=True, padx=15, pady=10)

        # 左：摄像头
        left = tk.Frame(body, bg="#0f0f1a")
        left.pack(side=tk.LEFT, fill=tk.Y)

        tk.Label(
            left, text="实时视觉",
            bg="#0f0f1a", fg="#00d4ff",
            font=("Microsoft YaHei", 10)
        ).pack(anchor=tk.W, pady=(0, 4))

        cam_border = tk.Frame(left, bg="#00d4ff", padx=2, pady=2)
        cam_border.pack()
        self.camera_label = tk.Label(cam_border, bg="#000", width=480, height=360)
        self.camera_label.pack()

        # 场景描述
        tk.Label(
            left, text="当前场景",
            bg="#0f0f1a", fg="#666",
            font=("Microsoft YaHei", 9)
        ).pack(anchor=tk.W, pady=(8, 2))

        self.scene_var = tk.StringVar(value="等待分析...")
        self.scene_label = tk.Label(
            left, textvariable=self.scene_var,
            bg="#141428", fg="#aaa",
            font=("Microsoft YaHei", 9),
            wraplength=460, justify=tk.LEFT,
            padx=8, pady=6
        )
        self.scene_label.pack(fill=tk.X)

        # 右：对话区
        right = tk.Frame(body, bg="#0f0f1a")
        right.pack(side=tk.RIGHT, fill=tk.BOTH, expand=True, padx=(15, 0))

        tk.Label(
            right, text="对话记录",
            bg="#0f0f1a", fg="#00d4ff",
            font=("Microsoft YaHei", 10)
        ).pack(anchor=tk.W, pady=(0, 4))

        self.chat_text = scrolledtext.ScrolledText(
            right,
            bg="#0a0a18", fg="#ddd",
            font=("Microsoft YaHei", 11),
            wrap=tk.WORD,
            state=tk.DISABLED,
            relief=tk.FLAT,
            borderwidth=0,
            insertbackground="#fff"
        )
        self.chat_text.pack(fill=tk.BOTH, expand=True)

        # 颜色标签
        self.chat_text.tag_configure("user",      foreground="#4fc3f7", font=("Microsoft YaHei", 11, "bold"))
        self.chat_text.tag_configure("assistant", foreground="#81c784", font=("Microsoft YaHei", 11))
        self.chat_text.tag_configure("time",      foreground="#444",    font=("Microsoft YaHei", 9))
        self.chat_text.tag_configure("label",     foreground="#666",    font=("Microsoft YaHei", 9, "bold"))

        # 提示文字
        self._add_system_msg("小智已上线，正在观察周围环境...")

    def _update_camera(self):
        with self.agent.frame_lock:
            frame = self.agent.current_frame

        if frame is not None:
            rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
            img = Image.fromarray(rgb).resize((476, 356))
            photo = ImageTk.PhotoImage(img)
            self.camera_label.configure(image=photo)
            self.camera_label.image = photo  # 防止GC

        # 更新状态
        if self.agent.is_speaking:
            status = "🔊 小智说话中..."
            color  = "#ffb74d"
        elif self.agent.is_listening:
            status = "🎤 正在听你说话..."
            color  = "#ef5350"
        else:
            status = "👁 观察中  |  等待发言"
            color  = "#888"

        self.status_var.set(status)

        # 更新场景描述
        if self.agent.last_scene_desc:
            self.scene_var.set(self.agent.last_scene_desc)

        self.root.after(66, self._update_camera)

    def _poll_chat(self):
        while not self.agent.chat_queue.empty():
            role, text = self.agent.chat_queue.get()
            self._add_message(role, text)
        self.root.after(150, self._poll_chat)

    def _add_system_msg(self, text: str):
        self.chat_text.configure(state=tk.NORMAL)
        self.chat_text.insert(tk.END, f"  {text}\n\n", "time")
        self.chat_text.configure(state=tk.DISABLED)

    def _add_message(self, role: str, text: str):
        self.chat_text.configure(state=tk.NORMAL)
        now = datetime.now().strftime("%H:%M:%S")

        if role == "user":
            self.chat_text.insert(tk.END, f" {now}  ", "time")
            self.chat_text.insert(tk.END, "你\n", "label")
            self.chat_text.insert(tk.END, f"  {text}\n\n", "user")
        else:
            self.chat_text.insert(tk.END, f" {now}  ", "time")
            self.chat_text.insert(tk.END, "小智\n", "label")
            self.chat_text.insert(tk.END, f"  {text}\n\n", "assistant")

        self.chat_text.configure(state=tk.DISABLED)
        self.chat_text.see(tk.END)

    def run(self):
        self.agent.start()
        try:
            self.root.mainloop()
        finally:
            self.agent.running = False
            print("程序已退出")


# ==================== 入口 ====================

if __name__ == "__main__":
    agent = SupermarketAgent()
    ui    = AgentUI(agent)
    ui.run()