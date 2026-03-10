# -*- coding: utf-8 -*-
"""server.py - FastAPI + WebSocket + MJPEG"""

import asyncio, threading, time, json, cv2
from pathlib import Path
from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.responses import HTMLResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from agent.core import AgentCore

app = FastAPI()
STATIC_DIR = Path(__file__).parent / "ui" / "static"
app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

_agent: AgentCore = None
_event_loop = None
_ws_clients: set = set()

# ── 核心：用 asyncio.Queue 做线程→协程通信 ──────────────
# 后台线程只往 queue 放数据，不直接调协程
# 事件循环里的 _broadcaster 任务持续消费 queue 并发送
_msg_queue: asyncio.Queue = None

def set_agent(agent: AgentCore):
    global _agent
    _agent = agent

@app.on_event("startup")
async def _startup():
    global _event_loop, _msg_queue
    _event_loop = asyncio.get_running_loop()
    _msg_queue   = asyncio.Queue()
    # 启动广播任务，永远跑在事件循环里
    asyncio.create_task(_broadcaster())
    print("[Server] 启动完成，broadcaster 已启动 ✓")

async def _broadcaster():
    """持续从队列取消息，广播给所有WS客户端"""
    while True:
        data = await _msg_queue.get()          # 阻塞等待，不占CPU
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
        if data.get("type") == "chat":
            print(f"[Server] 已发送 chat -> {data.get('role')}: {data.get('text','')[:30]}")

def broadcast(data: dict):
    """从任意线程安全地投递消息（线程安全）"""
    if _msg_queue is None or _event_loop is None:
        return
    # call_soon_threadsafe 是线程安全的，把 put_nowait 调度到事件循环里执行
    _event_loop.call_soon_threadsafe(_msg_queue.put_nowait, data)

# ── 路由 ──────────────────────────────────────────────
@app.get("/", response_class=HTMLResponse)
async def index():
    return HTMLResponse((STATIC_DIR / "index.html").read_text(encoding="utf-8"))

@app.get("/video_feed")
async def video_feed():
    async def gen():
        while True:
            f = _agent.current_frame if _agent else None
            if f is not None:
                _, buf = cv2.imencode('.jpg', f, [cv2.IMWRITE_JPEG_QUALITY, 70])
                yield b"--frame\r\nContent-Type: image/jpeg\r\n\r\n" + buf.tobytes() + b"\r\n"
            await asyncio.sleep(0.05)
    return StreamingResponse(gen(), media_type="multipart/x-mixed-replace; boundary=frame")

@app.websocket("/ws")
async def ws_ep(ws: WebSocket):
    await ws.accept()
    _ws_clients.add(ws)
    print(f"[Server] 前端连接，共 {len(_ws_clients)} 个")
    try:
        while True:
            await ws.receive_text()
    except WebSocketDisconnect:
        pass
    finally:
        _ws_clients.discard(ws)
        print(f"[Server] 前端断开，共 {len(_ws_clients)} 个")

# ── 推送循环（后台线程，只调 broadcast） ─────────────────
def start_push_loop(agent: AgentCore):
    def _loop():
        last_state = last_scene = last_behavior = ""
        tick = 0
        while True:
            # 状态
            s = "speaking" if agent.is_speaking else "listening" if agent.is_listening else "idle"
            if s != last_state:
                broadcast({"type": "status", "state": s})
                last_state = s

            # 场景
            sc = agent.current_scene
            if sc and sc != last_scene:
                broadcast({"type": "scene", "desc": sc})
                last_scene = sc

            # 行为序列
            bh = agent.memory.format_behavior_summary()
            if bh != last_behavior:
                broadcast({"type": "behavior", "summary": bh})
                last_behavior = bh

            # 对话消息
            while not agent.chat_queue.empty():
                role, text = agent.chat_queue.get()
                broadcast({"type": "chat", "role": role, "text": text})

            # 人脸位置
            tick += 1
            if tick % 2 == 0:
                frame = agent.current_frame
                if frame is not None:
                    pos = agent.vision.detect_face_position(frame)
                    if pos:
                        broadcast({"type": "face", "x": pos["x"], "y": pos["y"]})

            time.sleep(0.1)

    threading.Thread(target=_loop, daemon=True, name="push").start()