# -*- coding: utf-8 -*-
"""
window.py - tkinter UI

左侧：实时摄像头画面 + 场景描述 + 行为序列
右侧：对话记录
顶部：状态栏
"""

import tkinter as tk
from tkinter import scrolledtext
from datetime import datetime
import cv2
from PIL import Image, ImageTk

from agent.core import AgentCore


class MainWindow:
    def __init__(self, agent: AgentCore):
        self.agent = agent

        self.root = tk.Tk()
        self.root.title("超市陪购智能体 · 小智")
        self.root.geometry("1060x620")
        self.root.configure(bg="#0f0f1a")
        self.root.resizable(True, True)

        self._build_ui()
        self._schedule_updates()

    # -------------------- 构建UI --------------------

    def _build_ui(self):
        # 顶部状态栏
        header = tk.Frame(self.root, bg="#0d0d1f", height=44)
        header.pack(fill=tk.X)
        header.pack_propagate(False)

        tk.Label(
            header, text="🛒  超市陪购智能体 · 小智",
            bg="#0d0d1f", fg="#00d4ff",
            font=("Microsoft YaHei", 13, "bold")
        ).pack(side=tk.LEFT, padx=16)

        self.status_var = tk.StringVar(value="启动中...")
        tk.Label(
            header, textvariable=self.status_var,
            bg="#0d0d1f", fg="#666",
            font=("Microsoft YaHei", 10)
        ).pack(side=tk.RIGHT, padx=16)

        # 主体
        body = tk.Frame(self.root, bg="#0f0f1a")
        body.pack(fill=tk.BOTH, expand=True, padx=12, pady=8)

        self._build_left(body)
        self._build_right(body)

    def _build_left(self, parent):
        left = tk.Frame(parent, bg="#0f0f1a")
        left.pack(side=tk.LEFT, fill=tk.Y)

        # 摄像头
        tk.Label(left, text="实时视觉", bg="#0f0f1a", fg="#00d4ff",
                 font=("Microsoft YaHei", 9, "bold")).pack(anchor=tk.W, pady=(0, 3))

        cam_border = tk.Frame(left, bg="#1a3a4a", padx=2, pady=2)
        cam_border.pack()
        self.camera_label = tk.Label(cam_border, bg="#000", width=480, height=360)
        self.camera_label.pack()

        # 当前场景
        tk.Label(left, text="当前场景", bg="#0f0f1a", fg="#555",
                 font=("Microsoft YaHei", 9)).pack(anchor=tk.W, pady=(8, 2))

        self.scene_var = tk.StringVar(value="等待分析...")
        tk.Label(
            left, textvariable=self.scene_var,
            bg="#0d1520", fg="#7cb8d4",
            font=("Microsoft YaHei", 9),
            wraplength=466, justify=tk.LEFT,
            padx=8, pady=5
        ).pack(fill=tk.X)

        # 行为序列
        tk.Label(left, text="行为序列", bg="#0f0f1a", fg="#555",
                 font=("Microsoft YaHei", 9)).pack(anchor=tk.W, pady=(6, 2))

        self.behavior_var = tk.StringVar(value="暂无记录")
        tk.Label(
            left, textvariable=self.behavior_var,
            bg="#0d1520", fg="#6a9a6a",
            font=("Microsoft YaHei", 8),
            wraplength=466, justify=tk.LEFT,
            padx=8, pady=5
        ).pack(fill=tk.X)

    def _build_right(self, parent):
        right = tk.Frame(parent, bg="#0f0f1a")
        right.pack(side=tk.RIGHT, fill=tk.BOTH, expand=True, padx=(12, 0))

        tk.Label(right, text="对话记录", bg="#0f0f1a", fg="#00d4ff",
                 font=("Microsoft YaHei", 9, "bold")).pack(anchor=tk.W, pady=(0, 3))

        self.chat_text = scrolledtext.ScrolledText(
            right,
            bg="#080816", fg="#ccc",
            font=("Microsoft YaHei", 11),
            wrap=tk.WORD,
            state=tk.DISABLED,
            relief=tk.FLAT,
            borderwidth=0,
        )
        self.chat_text.pack(fill=tk.BOTH, expand=True)

        self.chat_text.tag_configure("user",   foreground="#4fc3f7", font=("Microsoft YaHei", 11, "bold"))
        self.chat_text.tag_configure("bot",    foreground="#81c784", font=("Microsoft YaHei", 11))
        self.chat_text.tag_configure("meta",   foreground="#3a3a5a", font=("Microsoft YaHei", 8))
        self.chat_text.tag_configure("label",  foreground="#555",    font=("Microsoft YaHei", 8, "bold"))
        self.chat_text.tag_configure("system", foreground="#445",    font=("Microsoft YaHei", 9, "italic"))

        self._append_system("小智已上线，正在观察周围环境...")

    # -------------------- 定时更新 --------------------

    def _schedule_updates(self):
        self.root.after(66,  self._update_camera)
        self.root.after(150, self._poll_chat)
        self.root.after(500, self._update_sidebar)

    def _update_camera(self):
        frame = self.agent.current_frame
        if frame is not None:
            rgb   = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
            img   = Image.fromarray(rgb).resize((476, 356))
            photo = ImageTk.PhotoImage(img)
            self.camera_label.configure(image=photo)
            self.camera_label.image = photo

        # 状态
        if self.agent.is_speaking:
            self.status_var.set("🔊  小智说话中...")
        elif self.agent.is_listening:
            self.status_var.set("🎤  正在听你说话...")
        else:
            self.status_var.set("👁  观察中  |  随时可以说话")

        self.root.after(66, self._update_camera)

    def _poll_chat(self):
        while not self.agent.chat_queue.empty():
            role, text = self.agent.chat_queue.get()
            self._append_message(role, text)
        self.root.after(150, self._poll_chat)

    def _update_sidebar(self):
        # 场景描述
        scene = self.agent.current_scene
        if scene:
            self.scene_var.set(scene)

        # 行为序列
        summary = self.agent.memory.format_behavior_summary()
        # 行为序列可能很长，截断显示
        if len(summary) > 120:
            summary = "..." + summary[-120:]
        self.behavior_var.set(summary)

        self.root.after(500, self._update_sidebar)

    # -------------------- 消息追加 --------------------

    def _append_message(self, role: str, text: str):
        self.chat_text.configure(state=tk.NORMAL)
        now = datetime.now().strftime("%H:%M:%S")

        if role == "user":
            self.chat_text.insert(tk.END, f" {now}  ", "meta")
            self.chat_text.insert(tk.END, "你\n", "label")
            self.chat_text.insert(tk.END, f"  {text}\n\n", "user")
        else:
            self.chat_text.insert(tk.END, f" {now}  ", "meta")
            self.chat_text.insert(tk.END, "小智\n", "label")
            self.chat_text.insert(tk.END, f"  {text}\n\n", "bot")

        self.chat_text.configure(state=tk.DISABLED)
        self.chat_text.see(tk.END)

    def _append_system(self, text: str):
        self.chat_text.configure(state=tk.NORMAL)
        self.chat_text.insert(tk.END, f"  {text}\n\n", "system")
        self.chat_text.configure(state=tk.DISABLED)

    # -------------------- 启动 --------------------

    def run(self):
        self.agent.start()
        try:
            self.root.mainloop()
        finally:
            self.agent.stop()
            print("程序已退出")
