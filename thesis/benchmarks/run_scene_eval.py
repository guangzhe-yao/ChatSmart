"""
场景识别评测脚本：基于 Places365 子集测试 GLM-4V-Flash 准确率

使用方法：
1. 从 Places365 抽取 5 类（每类 100 张）：
   indoor   ← bedroom / library / living_room / office
   outdoor  ← street / park / forest_path
   shopping ← supermarket / shopping_mall / clothing_store
   dining   ← restaurant / dining_room / cafeteria
   transport← subway_station/platform / bus_station / airplane_cabin
   存到 ./data/places365/<5_class>/*.jpg
2. 设置 ZHIPU_API_KEY 后运行：
   python run_scene_eval.py --per_class 100 --out result_scene.json
"""
import os, sys, json, time, base64, random, argparse
from collections import defaultdict, Counter
from pathlib import Path

try:
    from zhipuai import ZhipuAI
except ImportError:
    print("pip install zhipuai", file=sys.stderr); sys.exit(1)

CLASSES = ["indoor", "outdoor", "shopping", "dining", "transport"]
PROMPT = (
    "请判断这张照片所处的场景类别，从以下五类中选择最匹配的一项："
    "indoor（室内）, outdoor（户外）, shopping（购物场所）, "
    "dining（用餐场所）, transport（交通场景）。只回答一个英文单词。"
)


def encode_image(path):
    return base64.b64encode(path.read_bytes()).decode("ascii")


def parse_label(text):
    if not text: return "indoor"
    text = text.strip().lower()
    for c in CLASSES:
        if c in text: return c
    return "indoor"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data_dir", default="./data/places365")
    ap.add_argument("--per_class", type=int, default=100)
    ap.add_argument("--out", default="result_scene.json")
    ap.add_argument("--model", default="glm-4v-flash")
    ap.add_argument("--sleep", type=float, default=0.2)
    args = ap.parse_args()

    client = ZhipuAI(api_key=os.environ["ZHIPU_API_KEY"])
    data_dir = Path(args.data_dir)
    samples = []
    for c in CLASSES:
        d = data_dir / c
        files = list(d.glob("*.jpg")) + list(d.glob("*.png"))
        random.seed(42); random.shuffle(files)
        samples.extend((p, c) for p in files[: args.per_class])

    confusion = defaultdict(Counter); correct = 0
    for i, (path, gt) in enumerate(samples, 1):
        try:
            b64 = encode_image(path)
            resp = client.chat.completions.create(
                model=args.model,
                messages=[{"role": "user", "content": [
                    {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{b64}"}},
                    {"type": "text", "text": PROMPT},
                ]}],
                max_tokens=10,
            )
            pred = parse_label(resp.choices[0].message.content)
        except Exception as e:
            pred = "indoor"
        confusion[gt][pred] += 1
        if pred == gt: correct += 1
        if i % 50 == 0:
            print(f"[{i}/{len(samples)}] running acc = {correct/i:.3f}")
        time.sleep(args.sleep)

    per_class = {c: {"total": sum(confusion[c].values()),
                     "correct": confusion[c][c],
                     "accuracy": confusion[c][c]/max(1,sum(confusion[c].values()))}
                 for c in CLASSES if c in confusion}
    out = {"model": args.model, "samples": len(samples),
           "accuracy": correct/max(1,len(samples)),
           "per_class": per_class,
           "confusion": {g: dict(c) for g,c in confusion.items()}}
    Path(args.out).write_text(json.dumps(out, indent=2, ensure_ascii=False))
    print(json.dumps(out, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
