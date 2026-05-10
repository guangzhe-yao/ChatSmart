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
import ipaddress
import socket
import subprocess

from agent.core import AgentCore
from server     import app, set_agent, start_push_loop

HOST = "0.0.0.0"   # 允许手机通过局域网连接
PORT = 8765


def _get_lan_ip() -> str:
    """返回手机同 WiFi 可访问的局域网 IPv4，避开代理/TUN/Docker 虚拟网卡。"""
    skip_prefixes = ("lo", "docker", "br-", "veth", "virbr", "mihomo", "tun")
    preferred_prefixes = ("wl", "wlan", "en", "eth")

    try:
        out = subprocess.check_output(
            ["ip", "-4", "-o", "addr", "show", "scope", "global", "up"],
            text=True,
            timeout=2,
        )
        candidates = []
        for line in out.splitlines():
            parts = line.split()
            if len(parts) < 4:
                continue
            iface = parts[1]
            addr = parts[3].split("/", 1)[0]
            iface_l = iface.lower()
            if iface_l.startswith(skip_prefixes):
                continue
            ip = ipaddress.ip_address(addr)
            if ip in ipaddress.ip_network("198.18.0.0/15"):
                continue
            if not ip.is_private:
                continue
            score = 0 if iface_l.startswith(preferred_prefixes) else 1
            candidates.append((score, addr))
        if candidates:
            candidates.sort()
            return candidates[0][1]
    except Exception:
        pass

    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("223.5.5.5", 80))
        local_ip = s.getsockname()[0]
        s.close()
        if not ipaddress.ip_address(local_ip) in ipaddress.ip_network("198.18.0.0/15"):
            return local_ip
    except Exception:
        pass

    return "未知"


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
    local_ip = _get_lan_ip()
    print(f"[Main] 手机App填写IP：{local_ip}:{PORT}")
    print(f"[Main] 手机WS地址：ws://{local_ip}:{PORT}/ws/mobile")

    # 6. 启动 FastAPI（阻塞主线程）
    print(f"[Main] 服务器启动: http://0.0.0.0:{PORT}")
    uvicorn.run(app, host=HOST, port=PORT, log_level="warning")


if __name__ == "__main__":
    main()
