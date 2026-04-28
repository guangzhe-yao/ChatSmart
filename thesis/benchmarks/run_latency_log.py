"""
端到端响应延迟分阶段统计脚本（在线打点版）

集成到现有后端：将本脚本中的 stage_timer 装饰器贴到 agent/audio.py 的 transcribe、
agent/dialogue.py 的 generate_response_fused、agent/audio.py 的 synthesize 与
server.py 中 ws.send_json('tts_audio') 处即可自动收集 100 次会话的分阶段耗时。
完成后调用 dump_stats() 生成 result_latency.json，可直接用作论文表 4-4。

使用步骤：
  from benchmarks.run_latency_log import stage_timer, dump_stats
  @stage_timer("whisper")
  def transcribe(...): ...
  ...
  dump_stats("result_latency.json")
"""
import time
import json
import threading
from collections import defaultdict
from pathlib import Path

_lock = threading.Lock()
_records = defaultdict(list)


def stage_timer(stage_name: str):
    def deco(fn):
        def wrapper(*args, **kwargs):
            t0 = time.time()
            try:
                return fn(*args, **kwargs)
            finally:
                cost = (time.time() - t0) * 1000
                with _lock:
                    _records[stage_name].append(cost)
        return wrapper
    return deco


def record_stage(stage_name: str, cost_ms: float):
    with _lock:
        _records[stage_name].append(cost_ms)


def _percentile(arr, p):
    if not arr: return 0.0
    a = sorted(arr); k = int(len(a) * p / 100)
    return a[min(k, len(a)-1)]


def dump_stats(out_path="result_latency.json"):
    with _lock:
        snap = {k: list(v) for k, v in _records.items()}
    summary = {}
    for k, v in snap.items():
        summary[k] = {
            "n": len(v),
            "mean_ms": sum(v)/max(1,len(v)),
            "p50_ms": _percentile(v, 50),
            "p95_ms": _percentile(v, 95),
            "min_ms": min(v) if v else 0,
            "max_ms": max(v) if v else 0,
        }
    end_to_end = sum(summary.get(s, {}).get("mean_ms", 0)
                     for s in ["audio_upload", "vad", "whisper",
                               "llm", "tts", "ws_dispatch"])
    summary["end_to_end_mean_ms"] = end_to_end
    Path(out_path).write_text(json.dumps(summary, indent=2, ensure_ascii=False))
    print(json.dumps(summary, indent=2, ensure_ascii=False))
    return summary
