# -*- coding: utf-8 -*-
"""
server.py - FastAPI + WebSocket

两个WebSocket端点：
  /ws        → 浏览器监控端（原有，PC端查看日志用）
  /ws/mobile → 手机客户端专用端点（新增）

/ws/mobile 协议：
  手机 → 电脑：
    {type:"frame",       data:"<base64_jpeg>", facing:"back"|"front", seq:1, client_ts:...}
    {type:"audio_start"}
    {type:"audio_chunk", data:"<base64_pcm_int16>"}
    {type:"audio_end"}
    {type:"camera_switch", facing:"back"|"front"}
    {type:"interrupt"}               # Barge-in：用户打断AI说话
    {type:"ping"}

  电脑 → 手机：
    {type:"tts_audio",  data:"<base64_mp3>", text:"..."}
    {type:"chat",       role:"assistant"|"user"|"system", text:"..."}
    {type:"status",     state:"idle"|"thinking"|"speaking"|"listening"}
    {type:"capture_now"}                         # 请求手机立即发一帧最新画面
    {type:"frame_ack",  seq:1, client_ts:..., server_ts:...}
    {type:"scene",      desc:"...", scene_type:"..."}
    {type:"pong"}
    {type:"error",      msg:"..."}
"""

import asyncio
import base64
import threading
import time
import json
import cv2
from pathlib import Path
from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.responses import HTMLResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from agent.core import AgentCore

app = FastAPI()
STATIC_DIR = Path(__file__).parent / "ui" / "static"
if STATIC_DIR.exists():
    app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

_agent: AgentCore = None
_event_loop = None

# ── 消息队列：线程→协程通信 ──────────────────────────────
_msg_queue: asyncio.Queue = None        # 浏览器端广播队列
_mobile_msg_queue: asyncio.Queue = None # 手机端消息队列

# 已连接的浏览器WS客户端集合
_ws_clients: set = set()


def set_agent(agent: AgentCore):
    global _agent
    _agent = agent
    if agent:
        agent.set_mobile_capture_callback(
            lambda: send_to_mobile({"type": "capture_now"})
        )


@app.on_event("startup")
async def _startup():
    global _event_loop, _msg_queue, _mobile_msg_queue
    _event_loop       = asyncio.get_running_loop()
    _msg_queue        = asyncio.Queue()
    _mobile_msg_queue = asyncio.Queue()
    asyncio.create_task(_broadcaster())
    asyncio.create_task(_mobile_sender())
    print("[Server] 启动完成 ✓ (broadcaster + mobile_sender 已启动)")


# ── 浏览器广播任务 ──────────────────────────────────────
async def _broadcaster():
    """持续从队列取消息，广播给所有浏览器WS客户端"""
    while True:
        data = await _msg_queue.get()
        if not _ws_clients:
            continue
        msg  = json.dumps(data, ensure_ascii=False)
        dead = set()
        for ws in set(_ws_clients):
            try:
                await ws.send_text(msg)
            except Exception:
                dead.add(ws)
        _ws_clients.difference_update(dead)


# ── 手机消息发送任务 ─────────────────────────────────────
_mobile_ws: WebSocket = None

async def _mobile_sender():
    """持续从队列取消息，发给当前连接的手机客户端"""
    while True:
        data = await _mobile_msg_queue.get()
        ws = _mobile_ws
        if ws is None:
            continue
        try:
            msg = json.dumps(data, ensure_ascii=False)
            await ws.send_text(msg)
        except Exception as e:
            print(f"[Server] 发送到手机失败: {e}")


def broadcast(data: dict):
    """从任意线程安全地广播到浏览器端"""
    if _msg_queue is None or _event_loop is None:
        return
    _event_loop.call_soon_threadsafe(_msg_queue.put_nowait, data)


def send_to_mobile(data: dict):
    """从任意线程安全地发消息到手机"""
    if _mobile_msg_queue is None or _event_loop is None:
        return
    _event_loop.call_soon_threadsafe(_mobile_msg_queue.put_nowait, data)


# ── 路由 ─────────────────────────────────────────────────

@app.get("/")
async def index():
    html_path = STATIC_DIR / "index.html"
    if html_path.exists():
        return HTMLResponse(html_path.read_text(encoding="utf-8"))
    return HTMLResponse("<h1>ChatSmart Backend Running</h1><p>Connect with the mobile app.</p>")


@app.get("/video_feed")
async def video_feed():
    """MJPEG流，供PC端浏览器监控用（手机发来的帧）"""
    async def gen():
        while True:
            f = _agent.current_frame if _agent else None
            if f is not None and _ws_clients:
                _, buf = cv2.imencode('.jpg', f, [cv2.IMWRITE_JPEG_QUALITY, 70])
                yield b"--frame\r\nContent-Type: image/jpeg\r\n\r\n" + buf.tobytes() + b"\r\n"
            await asyncio.sleep(0.1)
    return StreamingResponse(gen(), media_type="multipart/x-mixed-replace; boundary=frame")


# ── 浏览器 WebSocket（原有，监控用）────────────────────────
@app.websocket("/ws")
async def ws_ep(ws: WebSocket):
    await ws.accept()
    _ws_clients.add(ws)
    print(f"[Server] 浏览器连接，共 {len(_ws_clients)} 个")
    try:
        while True:
            await ws.receive_text()
    except WebSocketDisconnect:
        pass
    finally:
        _ws_clients.discard(ws)


# ── 手机专用 WebSocket（新增核心端点）──────────────────────
@app.websocket("/ws/mobile")
async def mobile_ws_ep(ws: WebSocket):
    global _mobile_ws
    await ws.accept()
    _mobile_ws = ws
    print("[Server] 手机客户端已连接 ✓")

    # 注册TTS回调：TTS生成后通过此回调把mp3 bytes发回手机
    # mp3_bytes 为空时（TTS失败），只推送文字，让UI仍能显示气泡，不假死
    def tts_callback(mp3_bytes: bytes, text: str):
        if _mobile_ws is not ws:
            return
        if mp3_bytes:
            send_to_mobile({
                "type": "tts_audio",
                "data": base64.b64encode(mp3_bytes).decode("ascii"),
                "text": text,
            })
        else:
            send_to_mobile({"type": "chat", "role": "assistant", "text": text})
        # 同步广播给浏览器端（显示文字）
        broadcast({"type": "chat", "role": "assistant", "text": text})

    if _agent:
        _agent.audio.set_tts_callback(tts_callback)
        send_to_mobile({"type": "status", "state": "idle"})

    try:
        while True:
            raw = await ws.receive_text()
            await _handle_mobile_message(raw)

    except WebSocketDisconnect:
        pass
    except Exception as e:
        print(f"[Server] 手机WS异常: {e}")
    finally:
        if _mobile_ws is ws:
            _mobile_ws = None
        if _agent and _mobile_ws is None:
            _agent.audio.set_tts_callback(None)
        print("[Server] 手机客户端已断开")


async def _handle_mobile_message(raw: str):
    """处理手机发来的各类消息"""
    try:
        msg = json.loads(raw)
    except json.JSONDecodeError:
        print(f"[Server] 收到非法JSON: {raw[:50]}")
        return

    t = msg.get("type", "")

    if t == "frame":
        # 手机发来摄像头帧
        data   = msg.get("data", "")
        facing = msg.get("facing", "back")
        seq = msg.get("seq", 0)
        client_ts = msg.get("client_ts")
        if data and _agent:
            try:
                jpeg_bytes = base64.b64decode(data)
            except Exception:
                send_to_mobile({"type": "error", "message": "frame base64解码失败"})
                return
            _agent.vision.feed_frame(jpeg_bytes, facing)
            send_to_mobile({
                "type": "frame_ack",
                "seq": seq,
                "client_ts": client_ts,
                "server_ts": int(time.time() * 1000),
                "facing": facing,
            })
            # 同步场景描述到浏览器
            if _agent.vision.current_scene_desc:
                broadcast({"type": "scene",
                           "desc": _agent.vision.current_scene_desc,
                           "scene_type": _agent.vision.current_scene_type})

    elif t == "audio_start":
        source = msg.get("source", "auto")
        allow_interrupt = source == "manual" or bool(msg.get("barge_in"))
        was_speaking = bool(_agent and _agent.is_speaking)
        started = False
        if _agent:
            started = _agent.audio.feed_audio_start(allow_interrupt=allow_interrupt)
        if started and was_speaking and allow_interrupt:
            send_to_mobile({"type": "stop_audio"})
        if started:
            status = {"type": "status", "state": "listening", "source": source}
            send_to_mobile(status)
            broadcast(status)

    elif t == "audio_chunk":
        data = msg.get("data", "")
        if data and _agent:
            try:
                pcm_bytes = base64.b64decode(data)
            except Exception:
                send_to_mobile({"type": "error", "message": "audio_chunk base64解码失败"})
                return
            _agent.audio.feed_audio_chunk(pcm_bytes)

    elif t == "audio_utterance":
        data = msg.get("data", "")
        source = msg.get("source", "auto")
        started = False
        if data and _agent:
            try:
                pcm_bytes = base64.b64decode(data)
            except Exception:
                send_to_mobile({"type": "error", "message": "audio_utterance base64解码失败"})
                return
            started = _agent.audio.feed_audio_utterance(pcm_bytes, source=source)
        state = "thinking" if started else "idle"
        status = {"type": "status", "state": state, "source": source}
        send_to_mobile(status)
        broadcast(status)

    elif t == "audio_end":
        started = False
        if _agent:
            started = _agent.audio.feed_audio_end()
        state = "thinking" if started else "idle"
        send_to_mobile({"type": "status", "state": state})
        broadcast({"type": "status", "state": state})

    elif t == "audio_cancel":
        if _agent:
            _agent.audio.cancel_listening()
        send_to_mobile({"type": "status", "state": "idle"})
        broadcast({"type": "status", "state": "idle"})

    elif t == "camera_switch":
        facing = msg.get("facing", "back")
        print(f"[Server] 摄像头切换 → {facing}，清空旧场景+行为记忆+待播TTS")
        # 清空旧上下文，避免 LLM 还基于上一个镜头的场景/意图说话
        if _agent:
            with _agent.vision.frame_lock:
                _agent.vision.current_frame = None   # 强制等新帧，避免用旧帧分析
                _agent.vision.current_facing = facing
            _agent.vision.current_scene_desc = ""
            _agent.vision.last_scene_desc = ""
            _agent.vision.current_scene_type = "indoor"
            _agent.vision._pending_scene_type = "indoor"
            _agent.vision._scene_confirm_count = 0
            _agent.vision.current_attention_level = 0
            _agent.vision.current_attention_hint = ""
            _agent.vision.current_emotion = "neutral"
            _agent.vision.current_emotion_desc = ""
            _agent.memory.clear_behaviors(reason=f"camera→{facing}")
            # 清待播 TTS 队列（保留正在播的那句），避免继续播旧画面的话
            _agent.audio.clear_pending_tts()
            # 重置主动发言节流计时器，切换后第一次 scene 分析能立即说
            _agent.dialogue._last_spoke_time = 0.0

    elif t == "interrupt":
        # Barge-in：用户在 AI 说话期间开口打断
        if _agent:
            _agent.audio.interrupt_tts()
        send_to_mobile({"type": "status", "state": "idle"})
        broadcast({"type": "status", "state": "idle"})

    elif t == "tts_done":
        # 手机端真实播放完成回执：避免后端过早触发主动发言，造成语音混播。
        if _agent:
            _agent.audio.mark_mobile_tts_done()

    elif t == "ping":
        send_to_mobile({
            "type": "pong",
            "client_ts": msg.get("client_ts"),
            "server_ts": int(time.time() * 1000),
        })

    else:
        print(f"[Server] 未知消息类型: {t}")


# ── 推送循环（后台线程，把 agent 事件推给浏览器和手机）────────
def start_push_loop(agent: AgentCore):
    def _loop():
        last_state = last_scene = last_behavior = ""
        while True:
            # 状态变化
            if agent.is_speaking:
                s = "speaking"
            elif agent.is_listening:
                s = "listening"
            elif agent.is_thinking:
                s = "thinking"
            else:
                s = "idle"
            if s != last_state:
                broadcast({"type": "status", "state": s})
                send_to_mobile({"type": "status", "state": s})
                last_state = s

            # 场景描述变化
            sc = agent.current_scene
            if sc and sc != last_scene:
                broadcast({"type": "scene", "desc": sc,
                           "scene_type": agent.vision.current_scene_type})
                last_scene = sc

            # 行为序列变化
            bh = agent.memory.format_behavior_summary()
            if bh != last_behavior:
                broadcast({"type": "behavior", "summary": bh})
                last_behavior = bh

            # 对话消息（从 agent.chat_queue 取出，推给手机和浏览器）
            while not agent.chat_queue.empty():
                role, text = agent.chat_queue.get()
                send_to_mobile({"type": "chat", "role": role, "text": text})
                broadcast({"type": "chat", "role": role, "text": text})

            time.sleep(0.1)

    threading.Thread(target=_loop, daemon=True, name="push").start()
