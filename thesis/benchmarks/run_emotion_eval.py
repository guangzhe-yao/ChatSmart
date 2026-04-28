"""
情绪识别评测脚本：基于 RAF-DB（或 FER-2013）测试 GLM-4V-Flash 准确率

使用方法：
1. 下载 RAF-DB basic 子集到 ./data/raf-db/test/<emotion>/*.jpg
   （emotion 文件夹名需为：surprise, fear, disgust, happy, sad, angry, neutral）
2. 在 .env 或环境变量中设置 ZHIPU_API_KEY
3. python run_emotion_eval.py --per_class 100 --out result_emotion.json

输出：每类准确率 + 总准确率 + 混淆矩阵 + 失败样本日志
"""
import os
import sys
import json
import time
import base64
import random
import argparse
from collections import defaultdict, Counter
from pathlib import Path

try:
    from zhipuai import ZhipuAI
except ImportError:
    print("请先安装依赖： pip install zhipuai", file=sys.stderr)
    sys.exit(1)

EMOTIONS = ["happy", "sad", "angry", "neutral", "surprise", "fear", "disgust"]

PROMPT = (
    "请观察图片中人物的面部表情，从以下七类基本情绪中选择最匹配的一项："
    "happy, sad, angry, neutral, surprise, fear, disgust。"
    "只回答这一个英文单词，不要解释。"
)


def encode_image(path: Path) -> str:
    return base64.b64encode(path.read_bytes()).decode("ascii")


def parse_label(text: str) -> str:
    if not text:
        return "neutral"
    text = text.strip().lower()
    for e in EMOTIONS:
        if e in text:
            return e
    return "neutral"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data_dir", default="./data/raf-db/test")
    ap.add_argument("--per_class", type=int, default=100)
    ap.add_argument("--out", default="result_emotion.json")
    ap.add_argument("--model", default="glm-4v-flash")
    ap.add_argument("--sleep", type=float, default=0.2, help="API 调用间隔秒数")
    args = ap.parse_args()

    api_key = os.environ.get("ZHIPU_API_KEY")
    if not api_key:
        print("环境变量 ZHIPU_API_KEY 未设置", file=sys.stderr)
        sys.exit(1)
    client = ZhipuAI(api_key=api_key)

    data_dir = Path(args.data_dir)
    samples = []
    for emo in EMOTIONS:
        d = data_dir / emo
        if not d.exists():
            print(f"[警告] 缺少 {d}，跳过该类", file=sys.stderr)
            continue
        files = list(d.glob("*.jpg")) + list(d.glob("*.png"))
        random.seed(42)
        random.shuffle(files)
        files = files[: args.per_class]
        samples.extend((p, emo) for p in files)

    print(f"共采样 {len(samples)} 张图片，开始评测…")

    confusion = defaultdict(Counter)  # confusion[gt][pred]
    correct = 0
    failures = []

    for i, (path, gt) in enumerate(samples, 1):
        try:
            b64 = encode_image(path)
            resp = client.chat.completions.create(
                model=args.model,
                messages=[
                    {
                        "role": "user",
                        "content": [
                            {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{b64}"}},
                            {"type": "text", "text": PROMPT},
                        ],
                    }
                ],
                max_tokens=10,
            )
            raw = resp.choices[0].message.content
            pred = parse_label(raw)
        except Exception as e:
            pred = "neutral"
            failures.append({"path": str(path), "gt": gt, "error": str(e)})

        confusion[gt][pred] += 1
        if pred == gt:
            correct += 1
        if i % 50 == 0:
            print(f"  [{i}/{len(samples)}] running acc = {correct/i:.3f}")
        time.sleep(args.sleep)

    per_class = {
        emo: {
            "total": sum(confusion[emo].values()),
            "correct": confusion[emo][emo],
            "accuracy": confusion[emo][emo] / max(1, sum(confusion[emo].values())),
        }
        for emo in EMOTIONS if emo in confusion
    }

    overall = {
        "model": args.model,
        "dataset": str(data_dir),
        "samples": len(samples),
        "correct": correct,
        "accuracy": correct / max(1, len(samples)),
        "per_class": per_class,
        "confusion_matrix": {gt: dict(c) for gt, c in confusion.items()},
        "failures": failures[:50],
    }

    Path(args.out).write_text(json.dumps(overall, indent=2, ensure_ascii=False))
    print(json.dumps(overall, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
