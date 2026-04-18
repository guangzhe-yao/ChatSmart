#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
main.py - 入口
启动 AgentCore + FastAPI服务器 + 自动打开浏览器
"""

import threading
import time
import webbrowser
import uvicorn

from agent.core import AgentCore
from server     import app, set_agent, start_push_loop

HOST = "0.0.0.0"   # 允许手机通过局域网连接
PORT = 8765


def main():
    # 1. 初始化 Agent
    agent = AgentCore()

    # 2. 把 agent 注入 server
    set_agent(agent)

    # 3. 启动 agent 所有子线程
    agent.start()

    # 4. 启动事件推送循环（agent → WebSocket → 前端）
    start_push_loop(agent)

    # 5. 打印局域网IP，方便手机填写
    import socket
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        local_ip = s.getsockname()[0]
        s.close()
    except Exception:
        local_ip = "未知"
    print(f"[Main] 手机App填写IP：{local_ip}:{PORT}")
    print(f"[Main] 手机WS地址：ws://{local_ip}:{PORT}/ws/mobile")

    # 6. 启动 FastAPI（阻塞主线程）
    print(f"[Main] 服务器启动: http://0.0.0.0:{PORT}")
    uvicorn.run(app, host=HOST, port=PORT, log_level="warning")


if __name__ == "__main__":
    main()