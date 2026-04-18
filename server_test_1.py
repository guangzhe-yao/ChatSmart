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

def set_agent(agent: AgentCore):
    global _agent; _agent = agent

@app.on_event("startup")
async def _startup():
    global _event_loop
    _event_loop = asyncio.get_running_loop()
    print("[Server] Event loop 已捕获 ✓")


@app.get("/", response_class=HTMLResponse)
async def index():
    return HTMLResponse((STATIC_DIR / "index.html").read_text(encoding="utf-8"))

@app.get("/video_feed")
async def video_feed():
    def gen():
        while True:
            f = _agent.current_frame if _agent else None
            if f is not None:
                _, buf = cv2.imencode('.jpg', f, [cv2.IMWRITE_JPEG_QUALITY, 70])
                yield b"--frame\r\nContent-Type: image/jpeg\r\n\r\n" + buf.tobytes() + b"\r\n"
            time.sleep(0.05)
    return StreamingResponse(gen(), media_type="multipart/x-mixed-replace; boundary=frame")

@app.websocket("/ws")
async def ws_ep(ws: WebSocket):
    await ws.accept()
    _ws_clients.add(ws)
    print(f"[Server] 前端连接，共 {len(_ws_clients)} 个")
    try:
        while True: await ws.receive_text()
    except WebSocketDisconnect:
        pass
    finally:
        _ws_clients.discard(ws)
        print(f"[Server] 前端断开，共 {len(_ws_clients)} 个")

async def _bcast(data: dict):
    if not _ws_clients: return
    msg = json.dumps(data, ensure_ascii=False)
    dead = set()
    for ws in set(_ws_clients):
        try: await ws.send_text(msg)
        except: dead.add(ws)
    _ws_clients -= dead

def broadcast(data: dict):
    if not _event_loop or not _event_loop.is_running():
        return
    if not _ws_clients:
        return
    future = asyncio.run_coroutine_threadsafe(_bcast(data), _event_loop)
    # 调试：只打印chat消息，避免日志刷屏
    if data.get("type") == "chat":
        print(f"[Server] 广播 chat -> {data.get('role')}: {data.get('text','')[:30]}")

def start_push_loop(agent: AgentCore):
    def _loop():
        last_state = last_scene = last_behavior = ""
        tick = 0
        while True:
            # 状态
            s = "speaking" if agent.is_speaking else "listening" if agent.is_listening else "idle"
            if s != last_state:
                broadcast({"type":"status","state":s}); last_state = s

            # 场景
            sc = agent.current_scene
            if sc and sc != last_scene:
                broadcast({"type":"scene","desc":sc}); last_scene = sc

            # 行为
            bh = agent.memory.format_behavior_summary()
            if bh != last_behavior:
                broadcast({"type":"behavior","summary":bh}); last_behavior = bh

            # 对话消息
            while not agent.chat_queue.empty():
                role, text = agent.chat_queue.get()
                broadcast({"type":"chat","role":role,"text":text})

            # 人脸
            tick += 1
            if tick % 2 == 0:
                frame = agent.current_frame
                if frame is not None:
                    pos = agent.vision.detect_face_position(frame)
                    if pos: broadcast({"type":"face","x":pos["x"],"y":pos["y"]})

            time.sleep(0.1)

    threading.Thread(target=_loop, daemon=True, name="push").start()