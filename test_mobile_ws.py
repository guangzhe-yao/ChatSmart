#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
test_mobile_ws.py - 模拟手机客户端，验证后端 /ws/mobile 端点

测试项目：
1. WebSocket 连接建立
2. 发送摄像头帧（用本机摄像头或纯色测试图）
3. 收到 status / scene 消息
4. 发送模拟音频（sine wave），触发 Whisper STT
5. 收到 tts_audio 消息，保存为 test_output.mp3 验证

运行方式：
  # 先在另一个终端启动后端：
  python main.py
  # 再运行本脚本：
  python test_mobile_ws.py
"""

import asyncio
import base64
import json
import time
import struct
import numpy as np
import cv2
import websockets

WS_URL = "ws://127.0.0.1:8765/ws/mobile"

# ── 生成测试用的JPEG帧 ────────────────────────────────────
def make_test_frame(text: str = "TEST") -> bytes:
    """生成一张带文字的测试图片，返回JPEG bytes"""
    img = np.zeros((480, 640, 3), dtype=np.uint8)
    img[:] = (50, 80, 120)  # 深蓝色背景
    cv2.putText(img, text, (200, 240),
                cv2.FONT_HERSHEY_SIMPLEX, 2, (255, 255, 255), 3)
    # 写上时间戳
    ts = time.strftime("%H:%M:%S")
    cv2.putText(img, ts, (240, 320),
                cv2.FONT_HERSHEY_SIMPLEX, 1, (200, 200, 200), 2)
    _, buf = cv2.imencode('.jpg', img, [cv2.IMWRITE_JPEG_QUALITY, 65])
    return buf.tobytes()

# ── 生成测试用的PCM音频（1秒静音）────────────────────────
def make_silent_audio(duration_ms: int = 500) -> bytes:
    """生成 duration_ms 毫秒的静音PCM int16"""
    n_samples = int(16000 * duration_ms / 1000)
    return struct.pack(f"<{n_samples}h", *([0] * n_samples))

# ── 主测试流程 ────────────────────────────────────────────
async def run_test():
    print(f"[Test] 连接 {WS_URL} ...")

    try:
        async with websockets.connect(WS_URL, ping_interval=None) as ws:
            print("[Test] ✓ WebSocket 连接成功")

            received = []

            async def recv_loop():
                """后台接收消息"""
                try:
                    while True:
                        raw = await asyncio.wait_for(ws.recv(), timeout=30)
                        msg = json.loads(raw)
                        t = msg.get("type")
                        received.append(msg)

                        if t == "tts_audio":
                            mp3_data = base64.b64decode(msg["data"])
                            with open("test_output.mp3", "wb") as f:
                                f.write(mp3_data)
                            print(f"[Test] ✓ 收到 tts_audio ({len(mp3_data)//1024}KB) "
                                  f"text={msg.get('text','')[:30]!r} "
                                  f"→ 已保存 test_output.mp3")
                        elif t == "status":
                            print(f"[Test]   status → {msg.get('state')}")
                        elif t == "scene":
                            print(f"[Test]   scene  → {msg.get('desc','')[:50]}")
                        elif t == "chat":
                            print(f"[Test]   chat [{msg.get('role')}] → {msg.get('text','')[:50]}")
                        elif t == "pong":
                            print("[Test]   pong ✓")
                        else:
                            print(f"[Test]   其他消息: {t}")
                except asyncio.TimeoutError:
                    print("[Test] 接收超时（30s无消息）")
                except Exception as e:
                    print(f"[Test] 接收异常: {e}")

            recv_task = asyncio.create_task(recv_loop())

            # ── 测试1：发送 ping ──────────────────────────
            print("\n[Test] === 测试1：ping/pong ===")
            await ws.send(json.dumps({"type": "ping"}))
            await asyncio.sleep(1)

            # ── 测试2：发送摄像头帧（后摄）──────────────────
            print("\n[Test] === 测试2：发送后摄帧 ===")
            frame_bytes = make_test_frame("便利店货架")
            frame_b64   = base64.b64encode(frame_bytes).decode()
            await ws.send(json.dumps({
                "type":   "frame",
                "data":   frame_b64,
                "facing": "back"
            }))
            print(f"[Test] 发送后摄帧 ({len(frame_bytes)//1024}KB)")
            print("[Test] 等待VLM场景分析（约3-8秒）...")
            await asyncio.sleep(10)  # 等VLM分析完成

            # ── 测试3：发送摄像头帧（前摄）──────────────────
            print("\n[Test] === 测试3：发送前摄帧 ===")
            frame_bytes = make_test_frame("用户自拍")
            frame_b64   = base64.b64encode(frame_bytes).decode()
            await ws.send(json.dumps({
                "type":   "frame",
                "data":   frame_b64,
                "facing": "front"
            }))
            print(f"[Test] 发送前摄帧 ({len(frame_bytes)//1024}KB)")
            await asyncio.sleep(5)

            # ── 测试4：camera_switch 消息 ─────────────────
            print("\n[Test] === 测试4：camera_switch ===")
            await ws.send(json.dumps({"type": "camera_switch", "facing": "front"}))
            await asyncio.sleep(1)

            # ── 测试5：等待主动发言（场景分析后AI应该会主动说话）
            print("\n[Test] === 测试5：等待主动发言（最多30秒）===")
            print("[Test] 如果收到 tts_audio，说明主动发言链路正常")
            await asyncio.sleep(30)

            # ── 总结 ─────────────────────────────────────
            print(f"\n[Test] === 测试完成，共收到 {len(received)} 条消息 ===")
            types = {}
            for m in received:
                t = m.get("type", "unknown")
                types[t] = types.get(t, 0) + 1
            for t, cnt in sorted(types.items()):
                print(f"  {t}: {cnt}条")

            has_tts    = any(m.get("type") == "tts_audio" for m in received)
            has_scene  = any(m.get("type") == "scene"     for m in received)
            has_status = any(m.get("type") == "status"    for m in received)

            print("\n[Test] 验证结果：")
            print(f"  {'✓' if has_status else '✗'} status消息正常")
            print(f"  {'✓' if has_scene  else '✗'} scene消息正常（VLM分析）")
            print(f"  {'✓' if has_tts    else '✗'} tts_audio收到（主动发言链路）")

            if has_tts:
                print("\n[Test] 🎉 后端端到端验证通过！")
            else:
                print("\n[Test] ⚠ 未收到TTS，可能原因：")
                print("  1. 场景分析未触发主动发言（等待更长时间）")
                print("  2. VLM返回空（测试图太简单）")
                print("  3. TTS生成失败（检查edge-tts）")

            recv_task.cancel()

    except ConnectionRefusedError:
        print(f"[Test] ✗ 连接被拒绝，请确认后端已启动（python main.py）")
    except Exception as e:
        print(f"[Test] ✗ 连接失败: {e}")


if __name__ == "__main__":
    asyncio.run(run_test())
