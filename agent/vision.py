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
        self.current_sharpness = 0.0
        self._has_clear_frame = False
        self._clear_wait_started = 0.0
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
        self.last_visual_error = ""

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
        sharp_gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        sharpness = float(cv2.Laplacian(sharp_gray, cv2.CV_64F).var())
        with self.frame_lock:
            if self._last_motion_gray is None or self.current_facing != facing:
                self.current_motion_level = 1.0
                self.stable_since = 0.0
                self._has_clear_frame = False
                self._clear_wait_started = now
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
            self.current_sharpness = sharpness
            if sharpness >= config.VISION_BLUR_THRESHOLD:
                self._has_clear_frame = True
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

    def should_wait_for_clear_frame(self) -> bool:
        """切摄像头/首帧时如果仍明显模糊，先不触发后台主动分析。"""
        with self.frame_lock:
            wait_started = self._clear_wait_started or self.current_frame_time
            waited = time.time() - wait_started if wait_started else 0.0
            return (
                not self._has_clear_frame
                and self.current_sharpness < config.VISION_BLUR_THRESHOLD
                and waited < config.VISION_BLUR_WAIT_MAX_SECONDS
            )

    def is_current_snapshot(self, seq: int, facing: str,
                            snapshot_time: float | None = None,
                            max_seq_lag: int = 1,
                            max_age: float | None = None) -> bool:
        with self.frame_lock:
            if self.current_facing != facing:
                return False
            if self.current_frame_seq - seq > max_seq_lag:
                return False
            age_time = snapshot_time or self.current_frame_time
            if max_age is not None and time.time() - age_time > max_age:
                return False
            return True

    def analyze_scene(self, frame, facing: str = "back", blocking: bool = True,
                      priority: bool = False) -> str:
        """
        调用 ZhipuAI VLM 分析当前帧，返回场景描述文字。
        前摄时额外提取用户情绪（JSON格式），后摄只返回场景描述。
        """
        acquired = priority or self.analysis_lock.acquire(blocking=blocking)
        if not acquired:
            return ""
        try:
            self.last_visual_error = ""
            return self._analyze_scene_locked(frame, facing)
        except Exception as e:
            self.last_visual_error = str(e)
            print(f"[Vision] 场景分析失败: {e}")
            return ""
        finally:
            if not priority:
                self.analysis_lock.release()

    def answer_visual_question(self, frame, facing: str, question: str) -> tuple[str, str]:
        """
        用户问当前画面时走低延迟路径：直接让视觉模型基于最新帧回答，
        避免 VLM 描述后再额外调用一次文本 LLM。
        """
        try:
            self.last_visual_error = ""
            return self._answer_visual_question_locked(frame, facing, question)
        except Exception as e:
            self.last_visual_error = str(e)
            print(f"[Vision] 视觉问答失败: {e}")
            return "", ""

    def _answer_visual_question_locked(self, frame, facing: str, question: str) -> tuple[str, str]:
        b64 = self._encode_frame(frame)
        if facing == "front":
            prompt_text = (
                f"用户刚问：{question}\n"
                "这是前摄自拍画面。只依据画面回答用户，重点说用户本人状态，"
                "语气像面对面聊天，可以自然打招呼、接住情绪或提醒休息，"
                "不要猜背景物品。请用JSON返回："
                '{"desc":"画面简述(35字以内)","answer":"直接回答用户(60字以内)",'
                '"emotion":"happy/sad/angry/neutral/surprise/fear之一",'
                '"emotion_desc":"状态(10字以内)"}。只输出JSON。'
            )
        else:
            prompt_text = (
                f"用户刚问：{question}\n"
                "这是手机后摄的当前画面。只依据这张图直接回答用户；"
                "优先识别画面中心、手指附近、用户正在对准的物体或最明显的文字/商品/屏幕内容；"
                "如果在超市、货架或商品前提问，像一起逛超市的朋友一样给建议，"
                "可结合可见的品牌、品类、口味、容量、价格标签、促销、健康程度和替代选择；"
                "如果在工作、读书、居家或路上，就结合当前场景给自然陪伴式回答；"
                "看不清价格、品牌、配料或文字时要明确说看不清，不要编造。"
                '请用JSON返回：{"desc":"画面简述(35字以内)",'
                '"answer":"直接回答用户(75字以内)",'
                '"attention":0到2,"highlight":"关注物(10字以内)"}。只输出JSON。'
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
            max_tokens=config.VISION_QUESTION_MAX_TOKENS,
            _request_timeout=config.MIMO_VISION_QUESTION_TIMEOUT,
            _request_max_retry=1,
        )
        raw = resp.choices[0].message.content.strip()
        data = self._parse_vlm_json(raw)
        if data is None:
            if self._looks_like_json_fragment(raw):
                self.last_visual_error = "视觉模型返回了截断JSON"
                return "", ""
            desc = self._clean_vlm_text(raw)
            answer = desc
        else:
            desc = self._clean_vlm_text(data.get("desc") or "")
            answer = self._clean_vlm_text(data.get("answer") or "")
        if desc and self._looks_like_json_fragment(desc):
            self.last_visual_error = "视觉模型返回了无效画面描述"
            return "", ""
        if answer and self._looks_like_json_fragment(answer):
            self.last_visual_error = "视觉模型返回了无效回答"
            return "", ""
        if not desc:
            self.last_visual_error = "视觉模型未返回有效画面描述"
            return "", ""
        if not answer and desc:
            answer = f"看到{desc}。"

        if facing == "front":
            emotion = self._clean_vlm_text(data.get("emotion") or "neutral").lower()
            if emotion not in _VALID_EMOTIONS:
                emotion = "neutral"
            self.current_emotion = emotion
            self.current_emotion_desc = self._clean_vlm_text(data.get("emotion_desc", ""))
        else:
            attention = data.get("attention", 0)
            try:
                attention = int(attention)
            except (TypeError, ValueError):
                attention = 0
            highlight = self._clean_vlm_text(data.get("highlight", ""))
            self.current_attention_level = attention if attention in (0, 1, 2) else 0
            self.current_attention_hint = highlight if self.current_attention_level > 0 else ""
            self.current_emotion = "neutral"
            self.current_emotion_desc = ""

        self.current_scene_desc = desc
        self.current_scene_time = time.time()
        return desc, answer

    def _analyze_scene_locked(self, frame, facing: str = "back") -> str:
        b64 = self._encode_frame(frame)

        if facing == "front":
            prompt_text = (
                "这是用户的前摄自拍画面，核心任务是判断用户本人状态，不要主动描述背景物品。"
                "请用JSON格式返回分析结果：\n"
                '{"user_state":"用户表情、视线、姿态或疲惫程度(25字以内)",'
                '"emotion":"从happy/sad/angry/neutral/surprise/fear中选一个",'
                '"emotion_desc":"用户表情和状态(10字以内)"}\n'
                "如果用户看起来疲惫、低落、开心、无聊、专注或在打招呼，请体现在user_state里。"
                "如果背景里有不确定物体，不要猜测成机器人、手办或模型。只输出JSON，不要其他文字。"
            )
        else:
            prompt_text = (
                "这是用户手机后摄拍到的画面。请用JSON格式返回：\n"
                '{"desc":"画面中最值得注意的内容(35字以内)",'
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

        if desc:
            self.current_scene_desc = desc
            self.current_scene_time = time.time()
        return desc

    @staticmethod
    def _parse_vlm_json(raw: str) -> dict | None:
        """清理VLM返回的markdown代码块标记并解析JSON，失败返回None。"""
        text = VisionModule._clean_vlm_text(raw)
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

    @staticmethod
    def _clean_vlm_text(value) -> str:
        """把模型返回值整理成单行短文本，避免None/非字符串污染上下文。"""
        if value is None:
            return ""
        text = str(value).strip()
        if text.startswith("```"):
            text = text.split("\n", 1)[-1]
        if text.endswith("```"):
            text = text.rsplit("```", 1)[0]
        return " ".join(text.strip().split())

    @staticmethod
    def _looks_like_json_fragment(text: str) -> bool:
        stripped = (text or "").strip()
        if not stripped:
            return False
        return (
            stripped.startswith("{")
            or stripped.startswith("[")
            or '"desc"' in stripped
            or "'desc'" in stripped
            or '"answer"' in stripped
            or "'answer'" in stripped
        )

    def _parse_front_result(self, raw: str) -> str:
        """解析前摄VLM的JSON，提取emotion。失败时降级为纯文本。"""
        data = self._parse_vlm_json(raw)
        if data is None:
            if self._looks_like_json_fragment(raw):
                print("[Vision] 前摄JSON解析失败，丢弃截断JSON片段")
                self.current_emotion = "neutral"
                self.current_emotion_desc = ""
                return ""
            print("[Vision] 前摄JSON解析失败，降级为文本模式")
            self.current_emotion = "neutral"
            self.current_emotion_desc = ""
            return self._clean_vlm_text(raw)

        emotion = self._clean_vlm_text(data.get("emotion", "neutral")).lower()
        emotion_desc = self._clean_vlm_text(data.get("emotion_desc", ""))
        user_state = self._clean_vlm_text(data.get("user_state") or data.get("scene", ""))

        if emotion not in _VALID_EMOTIONS:
            emotion = "neutral"

        self.current_emotion = emotion
        self.current_emotion_desc = emotion_desc
        print(f"[Vision] 情绪识别: {emotion} ({emotion_desc})")

        if emotion_desc and user_state and user_state != emotion_desc:
            return f"{emotion_desc}，{user_state}"
        return emotion_desc or user_state

    def _parse_back_result(self, raw: str) -> str:
        """解析后摄VLM的JSON，提取注意力评分。失败时降级为纯文本。"""
        data = self._parse_vlm_json(raw)
        if data is None:
            if self._looks_like_json_fragment(raw):
                print("[Vision] 后摄JSON解析失败，丢弃截断JSON片段")
                return ""
            print("[Vision] 后摄JSON解析失败，降级为文本模式")
            self.current_attention_level = 0
            self.current_attention_hint = ""
            return self._clean_vlm_text(raw)

        desc = self._clean_vlm_text(data.get("desc", ""))
        attention = data.get("attention", 0)
        highlight = self._clean_vlm_text(data.get("highlight", ""))
        if not desc or self._looks_like_json_fragment(desc):
            print("[Vision] 后摄JSON缺少有效desc，丢弃本轮结果")
            return ""

        try:
            attention = int(attention)
        except (TypeError, ValueError):
            attention = 0
        if attention not in (0, 1, 2):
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
        self._adjust_scene_scores(desc, scores)
        best = max(scores, key=scores.get)
        if scores[best] == 0:
            return self.current_scene_type   # 无命中，保持现状
        return best

    @staticmethod
    def _adjust_scene_scores(desc: str, scores: dict):
        """
        避免“桌上一瓶饮料”这类居家/用餐画面因为命中饮料而误进购物。
        购物需要货架、价格、包装、促销等零售线索支撑。
        """
        if scores.get("shopping", 0) <= 1:
            retail_cues = (
                "超市", "货架", "商品", "购物", "商店", "收银",
                "卖场", "价格", "品牌", "标签", "促销", "包装",
            )
            if not any(cue in desc for cue in retail_cues):
                scores["shopping"] = 0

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
