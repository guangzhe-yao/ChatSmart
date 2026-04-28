# 评测脚本说明

本目录提供论文第 4 章用到的三类评测脚本，均可在 Windows 后端机器上离线运行。运行结果将直接对应论文表 4-1（情绪识别）、表 4-2（场景识别）、表 4-4（延迟）。

## 1. 情绪识别评测（表 4-1）

```bash
# 1. 下载 RAF-DB Basic（http://www.whdeng.cn/RAF/model1.html）
# 2. 解压后按 7 类整理到 data/raf-db/test/<emotion>/*.jpg
# 3. 设置 API Key
export ZHIPU_API_KEY=7b071859975b45109ff3e1b550c4b2f8.EEr5KNazGHioPBJW
# 4. 跑 7 类各 100 张（共 700 张，约 30 分钟）
python run_emotion_eval.py --per_class 100 --out result_emotion.json
```

输出 `result_emotion.json` 内含每类准确率、混淆矩阵、失败样本，可直接填入论文表 4-1。

## 2. 场景识别评测（表 4-2）

```bash
# 1. 从 Places365 验证集抽 5 大类各 100 张
python prepare_places365_subset.py  # 自行实现
# 2. 跑评测
python run_scene_eval.py --per_class 100 --out result_scene.json
```

## 3. 端到端延迟分阶段统计（表 4-4）

将 `run_latency_log.py` 中的 `stage_timer` 装饰器贴到下列入口点，运行 100 次完整会话后调用 `dump_stats()`：

| 阶段 | 装饰位置 |
|------|---------|
| audio_upload | server.py 中 `audio_chunk` 处理入口 |
| vad | agent/audio.py `_is_speech_by_vad` |
| whisper | agent/audio.py `transcribe` 中 `_whisper.transcribe` 调用 |
| llm | agent/dialogue.py `generate_response_fused` |
| tts | agent/audio.py `synthesize_tts` |
| ws_dispatch | server.py 发送 `tts_audio` 前后 |
