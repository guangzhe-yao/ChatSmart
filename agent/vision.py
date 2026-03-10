# -*- coding: utf-8 -*-
"""
vision.py - 摄像头采集 + VLM场景分析 + 场景变化检测 + 情绪检测 + 人脸朝向

创新点1：变化驱动的主动对话
创新点扩展：情绪感知 + 场景自动分类
"""

import threading
import time
import cv2
import base64
import numpy as np
from zhipuai import ZhipuAI
import config

# DeepFace 懒加载
_deepface = None
def _get_deepface():
    global _deepface
    if _deepface is None:
        try:
            from deepface import DeepFace
            _deepface = DeepFace
            print("[Vision] DeepFace 加载成功 ✓")
        except ImportError:
            print("[Vision] DeepFace 未安装，情绪检测不可用")
            _deepface = False
        except Exception as e:
            print(f"[Vision] DeepFace 加载异常: {e}")
            _deepface = False
    return _deepface if _deepface else None


def warmup_deepface():
    """
    程序启动时预热 DeepFace：触发权重下载，避免第一次检测时才下载。
    在独立线程里跑，不阻塞启动。
    """
    import numpy as np
    DeepFace = _get_deepface()
    if DeepFace is None:
        return
    try:
        print("[Vision] DeepFace 预热中（首次运行会下载权重，请稍等）...")
        # 用一张纯黑图触发模型加载，enforce_detection=False 不要求检测到人脸
        dummy = np.zeros((100, 100, 3), dtype=np.uint8)
        DeepFace.analyze(dummy, actions=["emotion"], enforce_detection=False, silent=True)
        print("[Vision] DeepFace 预热完成 ✓")
    except Exception as e:
        print(f"[Vision] DeepFace 预热失败（不影响运行）: {e}")


def _simple_similarity(a: str, b: str) -> float:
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

        self.last_scene_desc    = ""
        self.current_scene_desc = ""

        # 情绪检测
        self.current_emotion     = "neutral"   # 当前情绪
        self.emotion_confidence  = 0.0
        self._emotion_tick       = 0           # 控制检测频率
        self._emotion_lock       = threading.Lock()

        # 人脸朝向：is_facing_camera = True 表示用户正在看摄像头
        self.is_facing_camera    = False
        self._facing_tick        = 0

        # 防止DeepFace多线程堆积：同时只跑一个情绪检测
        self._emotion_running    = False

        self._running = False

    # -------------------- 公开接口 --------------------

    def get_frame(self):
        with self.frame_lock:
            return self.current_frame.copy() if self.current_frame is not None else None

    def analyze_scene(self, frame) -> str:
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
        if not self.last_scene_desc:
            return True
        sim = _simple_similarity(self.last_scene_desc, new_desc)
        changed = sim < config.SCENE_CHANGE_THRESHOLD
        print(f"[Vision] 场景相似度={sim:.2f} 变化={'是' if changed else '否'}")
        return changed

    def update_last_scene(self, desc: str):
        self.last_scene_desc = desc

    def _run_emotion(self, frame):
        """包装detect_emotion，确保_emotion_running标志一定被清除"""
        try:
            self.detect_emotion(frame)
        finally:
            self._emotion_running = False

    def detect_emotion(self, frame) -> dict:
        """
        用 DeepFace 检测人脸情绪，每 EMOTION_INTERVAL 秒调用一次。
        返回 {"emotion": str, "confidence": float}
        """
        DeepFace = _get_deepface()
        if DeepFace is None:
            return {"emotion": "neutral", "confidence": 0.0}

        try:
            result = DeepFace.analyze(
                frame,
                actions=["emotion"],
                enforce_detection=False,
                silent=True
            )
            if isinstance(result, list):
                result = result[0]

            emotions = result.get("emotion", {})
            dominant = result.get("dominant_emotion", "neutral")
            confidence = float(emotions.get(dominant, 0.0))

            with self._emotion_lock:
                self.current_emotion    = dominant
                self.emotion_confidence = confidence

            print(f"[Vision] 情绪: {dominant} ({confidence:.1f}%)")
            return {"emotion": dominant, "confidence": confidence}

        except Exception as e:
            # 不再静默吞掉，打印完整错误帮助排查
            print(f"[Vision] 情绪检测异常: {type(e).__name__}: {e}")
            return {"emotion": "neutral", "confidence": 0.0}

    def get_emotion(self) -> dict:
        with self._emotion_lock:
            return {
                "emotion":    self.current_emotion,
                "confidence": self.emotion_confidence
            }

    def detect_face_position(self, frame) -> dict | None:
        """
        OpenCV Haar 检测人脸位置，返回归一化坐标 {x, y}
        同时更新 is_facing_camera（人脸面积占比大且居中视为正对）
        """
        if not hasattr(self, '_face_cascade'):
            self._face_cascade = cv2.CascadeClassifier(
                cv2.data.haarcascades + 'haarcascade_frontalface_default.xml'
            )
        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        h, w = gray.shape
        faces = self._face_cascade.detectMultiScale(
            gray, scaleFactor=1.1, minNeighbors=5, minSize=(60, 60)
        )
        if len(faces) == 0:
            self.is_facing_camera = False
            return None

        x, y, fw, fh = max(faces, key=lambda f: f[2] * f[3])
        cx = (x + fw / 2) / w
        cy = (y + fh / 2) / h

        # 判断是否正对摄像头：
        # 条件1：人脸面积占画面 > 2%（不太远）
        # 条件2：人脸中心 x 在 0.2~0.8 之间（大致居中，没有侧过头）
        face_area_ratio = (fw * fh) / (w * h)
        facing = face_area_ratio > 0.02 and 0.2 < cx < 0.8

        # 防抖：连续2次都是facing才切换状态
        if facing:
            self._facing_tick = min(self._facing_tick + 1, 3)
        else:
            self._facing_tick = max(self._facing_tick - 1, 0)
        self.is_facing_camera = self._facing_tick >= 2

        return {"x": round(cx, 3), "y": round(cy, 3)}

    # -------------------- 摄像头线程 --------------------

    def start(self):
        self._running = True
        threading.Thread(target=self._camera_loop, daemon=True, name="camera").start()
        # 预热 DeepFace（异步，不阻塞摄像头启动）
        threading.Thread(target=warmup_deepface, daemon=True, name="df_warmup").start()

    def stop(self):
        self._running = False

    def _camera_loop(self):
        try:
            self._camera_loop_inner()
        except Exception as e:
            import traceback
            print(f"[Vision] 摄像头线程崩溃: {e}")
            traceback.print_exc()

    def _camera_loop_inner(self):
        cap = cv2.VideoCapture(config.CAMERA_INDEX)
        cap.set(cv2.CAP_PROP_FRAME_WIDTH,  640)
        cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 480)

        if not cap.isOpened():
            print(f"[Vision] 错误：无法打开摄像头 {config.CAMERA_INDEX}")
            return

        print(f"[Vision] 摄像头 {config.CAMERA_INDEX} 已启动 ✓")
        emotion_timer = 0

        fail_count = 0
        while self._running:
            ret, frame = cap.read()
            if ret:
                fail_count = 0
                with self.frame_lock:
                    self.current_frame = frame.copy()

                # 情绪检测：每 EMOTION_INTERVAL 秒跑一次，且上次跑完才起下一次
                emotion_timer += 0.033
                _ei = getattr(config, 'EMOTION_INTERVAL', 3)
                if emotion_timer >= _ei and not self._emotion_running:
                    emotion_timer = 0
                    self._emotion_running = True
                    threading.Thread(
                        target=self._run_emotion,
                        args=(frame.copy(),),
                        daemon=True
                    ).start()
            else:
                fail_count += 1
                if fail_count % 30 == 1:
                    print(f"[Vision] 摄像头读取失败 {fail_count} 次，尝试重连...")
                if fail_count > 90:   # 连续3秒失败，重开摄像头
                    print("[Vision] 摄像头重连中...")
                    cap.release()
                    time.sleep(1)
                    cap = cv2.VideoCapture(config.CAMERA_INDEX)
                    cap.set(cv2.CAP_PROP_FRAME_WIDTH, 640)
                    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 480)
                    fail_count = 0

            time.sleep(0.033)  # ~30fps

        cap.release()

    # -------------------- 工具 --------------------

    def _encode_frame(self, frame) -> str:
        _, buf = cv2.imencode(
            '.jpg', frame,
            [cv2.IMWRITE_JPEG_QUALITY, config.FRAME_QUALITY]
        )
        return base64.b64encode(buf).decode('utf-8')