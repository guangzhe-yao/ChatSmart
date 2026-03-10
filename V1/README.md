# 超市陪购智能体 · 安装说明

## 第一步：创建 conda 环境

```bash
conda create -n agent python=3.10 -y
conda activate agent
```

## 第二步：安装 ffmpeg（Whisper必须依赖）

```bash
conda install -c conda-forge ffmpeg -y
```

## 第三步：安装 PyTorch（CUDA 12.1 版，匹配你的 RTX 3060）

```bash
pip install torch torchvision torchaudio --index-url https://download.pytorch.org/whl/cu121
```

## 第四步：安装其余依赖

```bash
pip install -r requirements.txt
```

## 第五步：运行

```bash
python app.py
```

---

## 首次运行说明

- 启动后 Whisper 会自动下载 small 模型（约 240MB），只下载一次
- 等控制台打印"初始化完成 ✓"后 UI 窗口才会弹出
- 初次场景分析大约在启动后 5 秒触发

---

## 参数调整（在 app.py 顶部配置区）

| 参数 | 默认值 | 说明 |
|---|---|---|
| CAMERA_INDEX | 0 | 摄像头编号，如果画面不对改成 1 |
| SCENE_INTERVAL | 12 | 主动说话间隔（秒），觉得太频繁可以调大 |
| SILENCE_THRESHOLD | 0.012 | 麦克风触发阈值，噪音大就调高到 0.02 |
| SCENE_CONTEXT | 超市卖场 | 场景描述，换成其他场景直接改这里 |
| WHISPER_MODEL_SIZE | small | 改成 base 更快，改成 medium 更准 |

---

## 常见问题

**Q: 启动报错 `No module named 'sounddevice'`**  
A: 检查是否在 agent 环境下，`conda activate agent`

**Q: 摄像头打不开**  
A: 改 CAMERA_INDEX = 1 试试

**Q: Whisper 一直识别到奇怪的字**  
A: 这是 Whisper 的幻觉问题，调高 SILENCE_THRESHOLD 减少噪音误触发

**Q: API 报错 `invalid api key`**  
A: 智谱 API key 有时需要在官网激活，登录 open.bigmodel.cn 确认账号状态
