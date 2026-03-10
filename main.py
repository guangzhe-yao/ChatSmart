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

HOST = "127.0.0.1"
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

    # 5. 延迟1.5秒后打开浏览器
    def open_browser():
        time.sleep(1.5)
        webbrowser.open(f"http://{HOST}:{PORT}")
        print(f"[Main] 浏览器已打开: http://{HOST}:{PORT}")

    threading.Thread(target=open_browser, daemon=True).start()

    # 6. 启动 FastAPI（阻塞主线程）
    print(f"[Main] 服务器启动: http://{HOST}:{PORT}")
    uvicorn.run(app, host=HOST, port=PORT, log_level="warning")


if __name__ == "__main__":
    main()