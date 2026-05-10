# -*- coding: utf-8 -*-
"""
vision.py - 摄像头帧接收 + VLM场景分析 + 场景变化检测 + 场景分类

移动版改造说明：
- 删除 OpenCV VideoCapture 摄像头循环
- 删除 DeepFace 情绪检测（手机朝外，检测无意义）
- 删除 face_trigger / detect_face_position（手机朝外）
- 新增 feed_frame(jpeg_bytes, facing) 接口，由 server.py 的 WebSocket 调用注入帧
- 前摄(front) / 后摄(back) 使用不同的 VLM 描述 Prompt
"""

import threading
import base64
import json
import time
from difflib import SequenceMatcher
import cv2
import numpy as np
import config

# 合法情绪标签
_VALID_EMOTIONS = {"happy", "sad", "angry", "neutral", "surprise", "fear", "disgust"}


def _simple_similarity(a: str, b: str) -> float:
    if not a or not b:
        return 0.0
    return SequenceMatcher(None, a.strip(), b.strip()).ratio()


class VisionModule:
    def __init__(self, client):
        self.client = client

        self.current_frame = None
        self.frame_lock    = threading.Lock()
        self.analysis_lock = threading.Lock()
        self.current_frame_seq = 0
        self.current_frame_time = 0.0
        self.current_scene_time = 0.0
        self.current_motion_level = 0.0
        self.stable_since = 0.0
        self._last_motion_gray = None

        self.last_scene_desc    = ""
        self.current_scene_desc = ""

        # 当前摄像头方向："back"（后摄，对着环境）或 "front"（前摄，对着用户）
        self.current_facing = "back"

        # 情绪识别结果（前摄时由VLM提取）
        self.current_emotion = "neutral"
        self.current_emotion_desc = ""  # 情绪的文字描述

        # 注意力引导（后摄时由VLM判断）
        self.current_attention_level = 0  # 0=普通 1=有趣 2=非常值得关注
        self.current_attention_hint = ""  # 值得关注的具体内容

        # 场景分类（多场景支持）
        self.current_scene_type   = "indoor"   # 当前已确认的场景类型
        self._pending_scene_type  = "indoor"   # 候选场景（待防抖确认）
        self._scene_confirm_count = 0          # 候选场景连续命中次数

        self._running = False

    # -------------------- 外部帧注入接口（移动版核心） --------------------

    def feed_frame(self, jpeg_bytes: bytes, facing: str = "back"):
        """
        由 server.py 的 /ws/mobile WebSocket 调用。
        将手机传来的 JPEG 帧解码后存入 current_frame。
        facing: "back" 后摄（对着环境）| "front" 前摄（对着用户）
        """
        arr = np.frombuffer(jpeg_bytes, np.uint8)
        frame = cv2.imdecode(arr, cv2.IMREAD_COLOR)
        if frame is None:
            print("[Vision] feed_frame: 解码失败，忽略本帧")
            return
        now = time.time()
        motion_gray = cv2.resize(frame, (48, 36))
        motion_gray = cv2.cvtColor(motion_gray, cv2.COLOR_BGR2GRAY)
        with self.frame_lock:
            if self._last_motion_gray is None or self.current_facing != facing:
                self.current_motion_level = 1.0
                self.stable_since = 0.0
            else:
                diff = cv2.absdiff(motion_gray, self._last_motion_gray)
                self.current_motion_level = float(np.mean(diff) / 255.0)
                if self.current_motion_level >= config.VISION_MOTION_THRESHOLD:
                    self.stable_since = now
                elif self.stable_since <= 0:
                    self.stable_since = now
            self._last_motion_gray = motion_gray
            self.current_frame = frame
            self.current_facing = facing
            self.current_frame_seq += 1
            self.current_frame_time = now

    # -------------------- 公开接口 --------------------

    def get_frame(self):
        with self.frame_lock:
            return self.current_frame.copy() if self.current_frame is not None else None

    def get_frame_snapshot(self):
        """返回同一时刻的帧、摄像头方向、帧序号和帧时间。"""
        with self.frame_lock:
            frame = self.current_frame.copy() if self.current_frame is not None else None
            return frame, self.current_facing, self.current_frame_seq, self.current_frame_time

    def get_motion_state(self) -> tuple[float, float]:
        """返回当前画面运动强度和已稳定时长。"""
        with self.frame_lock:
            if self.stable_since <= 0:
                stable_seconds = 0.0
            else:
                stable_seconds = max(0.0, time.time() - self.stable_since)
            return self.current_motion_level, stable_seconds

    def is_frame_stable_enough(self) -> bool:
        motion, stable_seconds = self.get_motion_state()
        return (
            motion < config.VISION_MOTION_THRESHOLD
            and stable_seconds >= config.VISION_STABLE_SECONDS
        )

    def is_current_snapshot(self, seq: int, facing: str,
                            max_seq_lag: int = 1,
                            max_age: float | None = None) -> bool:
        with self.frame_lock:
            if self.current_facing != facing:
                return False
            if self.current_frame_seq - seq > max_seq_lag:
                return False
            if max_age is not None and time.time() - self.current_frame_time > max_age:
                return False
            return True

    def analyze_scene(self, frame, facing: str = "back", blocking: bool = True) -> str:
        """
        调用 ZhipuAI VLM 分析当前帧，返回场景描述文字。
        前摄时额外提取用户情绪（JSON格式），后摄只返回场景描述。
        """
        acquired = self.analysis_lock.acquire(blocking=blocking)
        if not acquired:
            return ""
        try:
            return self._analyze_scene_locked(frame, facing)
        except Exception as e:
            print(f"[Vision] 场景分析失败: {e}")
            return ""
        finally:
            self.analysis_lock.release()

    def _analyze_scene_locked(self, frame, facing: str = "back") -> str:
        b64 = self._encode_frame(frame)

        if facing == "front":
            prompt_text = (
                "这是用户的自拍画面。请用JSON格式返回分析结果：\n"
                '{"scene":"周围环境描述(15字以内)",'
                '"emotion":"从happy/sad/angry/neutral/surprise/fear中选一个",'
                '"emotion_desc":"用户表情和状态(10字以内)"}\n'
                "只输出JSON，不要其他文字。"
            )
        else:
            prompt_text = (
                "这是用户手机后摄拍到的画面。请用JSON格式返回：\n"
                '{"desc":"画面中最值得注意的内容(25字以内)",'
                '"attention":0到2的整数(0=普通日常,1=有趣值得一提,2=非常新奇或重要),'
                '"highlight":"最值得关注的具体事物(10字以内,普通场景留空)"}\n'
                "只输出JSON，不要其他文字。"
            )

        resp = self.client.chat.completions.create(
            model=config.VISION_MODEL,
            messages=[{
                "role": "user",
                "content": [
                    {
                        "type": "image_url",
                        "image_url": {"url": f"data:image/jpeg;base64,{b64}"}
                    },
                    {
                        "type": "text",
                        "text": prompt_text
                    }
                ]
            }],
            max_tokens=config.VISION_MAX_TOKENS
        )
        raw = resp.choices[0].message.content.strip()

        if facing == "front":
            desc = self._parse_front_result(raw)
        else:
            desc = self._parse_back_result(raw)
            # 后摄时情绪重置为neutral
            self.current_emotion = "neutral"
            self.current_emotion_desc = ""

        self.current_scene_desc = desc
        self.current_scene_time = time.time()
        return desc

    @staticmethod
    def _parse_vlm_json(raw: str) -> dict | None:
        """清理VLM返回的markdown代码块标记并解析JSON，失败返回None。"""
        text = raw.strip()
        if text.startswith("```"):
            text = text.split("\n", 1)[-1]
        if text.endswith("```"):
            text = text.rsplit("```", 1)[0]
        text = text.strip()
        try:
            return json.loads(text)
        except (json.JSONDecodeError, ValueError):
            start = text.find("{")
            end = text.rfind("}")
            if start != -1 and end != -1 and end > start:
                try:
                    return json.loads(text[start:end + 1])
                except (json.JSONDecodeError, ValueError):
                    return None
            return None

    def _parse_front_result(self, raw: str) -> str:
        """解析前摄VLM的JSON，提取emotion。失败时降级为纯文本。"""
        data = self._parse_vlm_json(raw)
        if data is None:
            print(f"[Vision] 前摄JSON解析失败，降级为文本模式")
            self.current_emotion = "neutral"
            self.current_emotion_desc = ""
            return raw

        emotion = data.get("emotion", "neutral").lower().strip()
        emotion_desc = data.get("emotion_desc", "")
        scene = data.get("scene", "")

        if emotion not in _VALID_EMOTIONS:
            emotion = "neutral"

        self.current_emotion = emotion
        self.current_emotion_desc = emotion_desc
        print(f"[Vision] 情绪识别: {emotion} ({emotion_desc})")

        return f"{emotion_desc}，{scene}" if scene else emotion_desc

    def _parse_back_result(self, raw: str) -> str:
        """解析后摄VLM的JSON，提取注意力评分。失败时降级为纯文本。"""
        data = self._parse_vlm_json(raw)
        if data is None:
            print(f"[Vision] 后摄JSON解析失败，降级为文本模式")
            self.current_attention_level = 0
            self.current_attention_hint = ""
            return raw

        desc = data.get("desc", "")
        attention = data.get("attention", 0)
        highlight = data.get("highlight", "")

        if not isinstance(attention, int) or attention not in (0, 1, 2):
            attention = 0

        self.current_attention_level = attention
        self.current_attention_hint = highlight if attention > 0 else ""

        if attention > 0:
            print(f"[Vision] 注意力引导: level={attention} highlight={highlight}")

        return desc

    def has_scene_changed(self, new_desc: str) -> bool:
        if not self.last_scene_desc:
            return True
        sim = _simple_similarity(self.last_scene_desc, new_desc)
        changed = sim < config.SCENE_CHANGE_THRESHOLD
        print(f"[Vision] 场景相似度={sim:.2f} 变化={'是' if changed else '否'}")
        return changed

    def update_last_scene(self, desc: str):
        self.last_scene_desc = desc

    def classify_scene(self, desc: str) -> str:
        """
        用关键词匹配将VLM描述文本归类到 SCENE_KEYWORDS 中的某个场景。
        无命中时保持当前场景类型不变。
        """
        scores = {scene: 0 for scene in config.SCENE_KEYWORDS}
        for scene, keywords in config.SCENE_KEYWORDS.items():
            scores[scene] = sum(1 for kw in keywords if kw in desc)
        best = max(scores, key=scores.get)
        if scores[best] == 0:
            return self.current_scene_type   # 无命中，保持现状
        return best

    def update_scene_type(self, desc: str):
        """
        用防抖逻辑更新 current_scene_type：
        候选场景连续命中 confirm_count 次才正式切换，避免误判。
        """
        candidate = self.classify_scene(desc)
        confirm_needed = config.SCENE_STRATEGIES.get(
            candidate, config.SCENE_STRATEGIES["indoor"]
        )["confirm_count"]

        if candidate == self._pending_scene_type:
            self._scene_confirm_count += 1
        else:
            self._pending_scene_type  = candidate
            self._scene_confirm_count = 1

        if (self._scene_confirm_count >= confirm_needed
                and candidate != self.current_scene_type):
            print(f"[Vision] 场景切换: {self.current_scene_type} → {candidate} "
                  f"({config.SCENE_STRATEGIES[candidate]['name']})")
            self.current_scene_type   = candidate
            self._scene_confirm_count = 0

    # -------------------- 启动 / 停止 --------------------

    def start(self):
        """移动版无需启动摄像头线程，帧由外部通过 feed_frame() 注入"""
        self._running = True
        print("[Vision] 视觉模块已启动（移动版，等待手机帧输入）✓")

    def stop(self):
        self._running = False

    # -------------------- 工具 --------------------

    def _encode_frame(self, frame) -> str:
        _, buf = cv2.imencode(
            '.jpg', frame,
            [cv2.IMWRITE_JPEG_QUALITY, config.FRAME_QUALITY]
        )
        return base64.b64encode(buf).decode('utf-8')
