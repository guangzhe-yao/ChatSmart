# -*- coding: utf-8 -*-
"""
vision.py - 摄像头采集 + VLM场景分析 + 场景变化检测

创新点1：变化驱动的主动对话
  不用定时器盲触发，而是对比当前和上一次场景描述的语义差异，
  只有场景真正变化时才触发主动发言，更自然更像真人。
"""

import threading
import time
import cv2
import base64
import numpy as np
from zhipuai import ZhipuAI
import config


def _simple_similarity(a: str, b: str) -> float:
    """
    字符级 Jaccard 相似度，不需要额外模型。
    用于判断两次场景描述是否相似，避免重复触发。
    返回 0~1，越高越相似。
    """
    if not a or not b:
        return 0.0
    set_a = set(a)
    set_b = set(b)
    intersection = len(set_a & set_b)
    union = len(set_a | set_b)
    return intersection / union if union > 0 else 0.0


class VisionModule:
    def __init__(self, client: ZhipuAI):
        self.client = client

        self.current_frame = None
        self.frame_lock    = threading.Lock()

        self.last_scene_desc    = ""   # 上一次分析的场景描述
        self.current_scene_desc = ""   # 最新的场景描述（供其他模块读取）

        self._running = False

    # -------------------- 公开接口 --------------------

    def get_frame(self):
        """线程安全地获取当前帧"""
        with self.frame_lock:
            return self.current_frame.copy() if self.current_frame is not None else None

    def analyze_scene(self, frame) -> str:
        """
        调用 GLM-4V-Flash 描述当前场景。
        返回场景描述字符串，失败返回空字符串。
        """
        try:
            b64 = self._encode_frame(frame)
            resp = self.client.chat.completions.create(
                model="glm-4v-flash",
                messages=[{
                    "role": "user",
                    "content": [
                        {
                            "type": "image_url",
                            "image_url": {"url": f"data:image/jpeg;base64,{b64}"}
                        },
                        {
                            "type": "text",
                            "text": (
                                f"这是{config.SCENE_CONTEXT}的摄像头画面，"
                                "用一句话客观描述画面中最值得注意的内容，"
                                "重点描述人物动作和手持物品（30字以内）"
                            )
                        }
                    ]
                }],
                max_tokens=80
            )
            desc = resp.choices[0].message.content.strip()
            self.current_scene_desc = desc
            return desc
        except Exception as e:
            print(f"[Vision] 场景分析失败: {e}")
            return ""

    def has_scene_changed(self, new_desc: str) -> bool:
        """
        判断新场景描述与上一次是否存在显著变化。
        相似度低于阈值 → 变化了 → 值得说话。
        """
        if not self.last_scene_desc:
            return True  # 第一次，直接触发
        sim = _simple_similarity(self.last_scene_desc, new_desc)
        changed = sim < config.SCENE_CHANGE_THRESHOLD
        print(f"[Vision] 场景相似度={sim:.2f} 变化={'是' if changed else '否'}")
        return changed

    def update_last_scene(self, desc: str):
        self.last_scene_desc = desc

    def detect_face_position(self, frame) -> dict | None:
        """
        用 OpenCV Haar 检测人脸，返回归一化中心坐标 {x:0~1, y:0~1}
        找不到人脸返回 None，不依赖额外模型
        """
        if not hasattr(self, '_face_cascade'):
            import cv2 as _cv2
            self._face_cascade = _cv2.CascadeClassifier(
                _cv2.data.haarcascades + 'haarcascade_frontalface_default.xml'
            )
        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        h, w  = gray.shape
        faces = self._face_cascade.detectMultiScale(
            gray, scaleFactor=1.1, minNeighbors=5, minSize=(60, 60)
        )
        if len(faces) == 0:
            return None
        # 取最大的脸
        x, y, fw, fh = max(faces, key=lambda f: f[2] * f[3])
        cx = (x + fw / 2) / w   # 归一化 0~1
        cy = (y + fh / 2) / h
        return {"x": round(cx, 3), "y": round(cy, 3)}

    # -------------------- 摄像头线程 --------------------

    def start(self):
        self._running = True
        t = threading.Thread(target=self._camera_loop, daemon=True, name="camera")
        t.start()

    def stop(self):
        self._running = False

    def _camera_loop(self):
        cap = cv2.VideoCapture(config.CAMERA_INDEX)
        cap.set(cv2.CAP_PROP_FRAME_WIDTH,  640)
        cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 480)

        if not cap.isOpened():
            print(f"[Vision] 错误：无法打开摄像头 {config.CAMERA_INDEX}")
            return

        print(f"[Vision] 摄像头 {config.CAMERA_INDEX} 已启动 ✓")

        while self._running:
            ret, frame = cap.read()
            if ret:
                with self.frame_lock:
                    self.current_frame = frame.copy()
            time.sleep(0.033)  # ~30fps

        cap.release()

    # -------------------- 工具 --------------------

    def _encode_frame(self, frame) -> str:
        """OpenCV BGR帧 → base64 JPEG字符串"""
        _, buf = cv2.imencode(
            '.jpg', frame,
            [cv2.IMWRITE_JPEG_QUALITY, config.FRAME_QUALITY]
        )
        return base64.b64encode(buf).decode('utf-8')