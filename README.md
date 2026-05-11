# ChatSmart

ChatSmart 是一个基于手机摄像头和麦克风的多模态陪伴聊天系统。手机端 App 负责采集画面与语音，PC 端后端负责视觉理解、语音识别、对话生成、语音合成，并通过 WebSocket 把状态、聊天内容和 TTS 音频回传给手机。

当前主线已经从早期 `V1/` 的本机摄像头 + 桌面窗口版本，演进为 `main.py` + `server.py` + `agent/` 的移动端 WebSocket 架构。

完整项目由两部分组成：

- PC 后端：`/home/yaoguangzhe/Desktop/GitHub/ChatSmart`
- 手机端 App：`/home/yaoguangzhe/Desktop/GitHub/chatsmart_app`

## 项目定位

- 名称：ChatSmart / 小智
- 类型：多模态自主聊天与陪伴机器人后端
- 核心能力：场景理解、语音转写、主动发言、被动对话、TTS 回传、情绪与行为记忆
- 运行方式：PC 启动 FastAPI 服务，手机通过局域网连接 `ws://<PC_IP>:8765/ws/mobile`
- 监控界面：浏览器打开 `http://127.0.0.1:8765/`
- 手机端：Flutter Android App，编译 APK 后可通过 USB 安装到手机

## 目录结构

```text
.
├── main.py                 # 主入口：初始化 AgentCore，启动后端服务
├── server.py               # FastAPI + WebSocket + MJPEG 监控流
├── config.py               # 全局配置、模型参数、Prompt、场景策略
├── agent/
│   ├── core.py             # 智能体协调器：连接视觉、音频、记忆、对话
│   ├── vision.py           # 手机帧注入、VLM 场景分析、场景分类、情绪识别
│   ├── audio.py            # 手机音频注入、Silero VAD、Whisper STT、edge-tts
│   ├── dialogue.py         # 主动发言与被动回应生成
│   ├── memory.py           # 行为序列、情绪趋势、对话历史、意图推断
│   └── context.py          # 多模态上下文数据结构
├── ui/static/index.html    # 浏览器监控界面，包含 VRM 形象与状态展示
├── test_mobile_ws.py       # 模拟手机客户端的 WebSocket 端到端测试
├── V1/                     # 早期桌面版原型与依赖说明
└── thesis/                 # 论文、实验、答辩材料
```

手机端 App 目录：

```text
/home/yaoguangzhe/Desktop/GitHub/chatsmart_app
├── lib/main.dart
├── lib/screens/main_screen.dart       # 手机主界面：相机预览、聊天气泡、麦克风按钮
├── lib/screens/settings_screen.dart   # 后端 IP/端口配置与连接测试
├── lib/services/ws_service.dart       # WebSocket 连接、重连、收发消息
├── lib/services/camera_service.dart   # CameraX/Flutter camera、低频分析帧、base64 JPEG 上传
├── lib/services/audio_service.dart    # PCM 录音、VAD、TTS 播放、打断控制
├── lib/models/chat_message.dart       # 聊天消息模型
├── assets/avatars/avatar.webp         # 手机端头像资源
└── android/                           # Android 构建与权限配置
```

## 核心流程

1. `main.py` 创建 `AgentCore`，注入 `server.py`，启动视觉、音频和场景分析线程。
2. 手机连接 `/ws/mobile`，持续发送 JPEG 帧、PCM 音频块和控制消息。
3. `VisionModule` 接收手机帧，调用 `glm-4v-flash` 分析画面。
4. `AudioModule` 接收 PCM 音频，先用 Silero VAD 过滤非人声，再用 Whisper 转写。
5. `MemoryModule` 记录行为序列、情绪趋势和对话历史，并在场景变化时推断用户意图。
6. `DialogueModule` 使用多模态上下文调用 `glm-4-flash` 生成回应或主动发言。
7. `AudioModule` 通过 edge-tts 生成 MP3，`server.py` 将文本和音频回传给手机。
8. 浏览器监控页通过 `/ws` 和 `/video_feed` 展示状态、场景、行为和对话。

## 手机端 App

手机端位于：

```text
/home/yaoguangzhe/Desktop/GitHub/chatsmart_app
```

手机端目录内也已补充独立 `README.md`，可单独说明 App 的运行、构建、USB 安装和关键模块。

技术栈：

- Flutter / Dart
- `camera`：Flutter camera 兜底链路
- Android CameraX：原生预览 `PreviewView` + `ImageAnalysis` 分流
- `record`：16kHz 单声道 PCM 录音流
- `audioplayers`：播放后端返回的 MP3 TTS
- `web_socket_channel`：连接后端 `/ws/mobile`
- `permission_handler`：申请摄像头、麦克风等权限
- `shared_preferences`：保存电脑 IP 和端口

App 侧主要职责：

- 输入电脑 IP 和端口，连接 `ws://<PC_IP>:8765/ws/mobile`
- 屏幕预览和后端分析帧分流：手机界面保持清晰，后端只收低频压缩 JPEG
- 支持前后摄切换，并通知后端清空旧场景上下文
- 支持自动 VAD 和手动按住说话两种语音输入方式
- 把用户语音以 PCM int16 / 16kHz / mono 的音频块发送给后端
- 接收后端 `tts_audio` 并播放，同时显示聊天气泡
- 接收 `stop_audio` 后停止旧语音，支持更自然的打断体验
- 接收 `capture_now` 后立即补发一帧最新画面，支持视觉问答即时刷新
- TTS 播放结束后发送 `tts_done` 回执，后端据此避免主动发言插入仍在播放的语音

Android 权限：

- `CAMERA`
- `RECORD_AUDIO`
- `INTERNET`
- `WAKE_LOCK`
- `FOREGROUND_SERVICE`
- `MODIFY_AUDIO_SETTINGS`

`AndroidManifest.xml` 中已设置 `usesCleartextTraffic="true"`，允许 App 使用局域网 `ws://` 明文 WebSocket 连接 PC 后端。

## 运行准备

建议使用 Python 3.10。

```bash
conda create -n chatsmart python=3.10 -y
conda activate chatsmart
conda install -c conda-forge ffmpeg -y
```

安装 PyTorch 时按本机 CUDA 版本选择对应命令，例如 CUDA 12.1：

```bash
pip install torch torchvision torchaudio --index-url https://download.pytorch.org/whl/cu121
```

安装项目依赖：

```bash
pip install -r requirements.txt
```

配置智谱 API Key：

```bash
export ZHIPU_API_KEY="你的智谱API Key"
```

也可以在仓库根目录创建本机 `.env`，避免每次手动 export。`.env` 已被 `.gitignore` 忽略，不会进入仓库：

```bash
cp .env.example .env
```

安全说明：源码中不再保留任何 API Key 回退值。启动时会从环境变量或仓库根目录 `.env` 读取密钥；如果未配置，会直接报出明确错误，避免误把密钥提交到仓库。

如果要切换到小米 MiMo Token Plan：

```text
LLM_PROVIDER=mimo
MIMO_API_KEY=你的MiMo API Key
MIMO_BASE_URL=https://token-plan-cn.xiaomimimo.com/v1
MIMO_TEXT_MODEL=mimo-v2.5-pro
MIMO_VISION_MODEL=mimo-v2.5
MIMO_DISABLE_THINKING=1
MIMO_MIN_MAX_TOKENS=768
MIMO_EMPTY_RETRY_TOKENS=1536
```

当前推荐配置是：文本对话使用 `mimo-v2.5-pro`，视觉分析使用 `mimo-v2.5`。测试中 `mimo-v2.5-pro` 不支持图片输入，因此不要把视觉模型也设成 `mimo-v2.5-pro`。

可选：如果 edge-tts 网络不稳定，可以配置代理：

```bash
export TTS_PROXY="http://127.0.0.1:7890"
```

TTS 当前默认做了轻量自然化处理：`TTS_RATE=-8%`、`TTS_PITCH=-2Hz`，并在标点后保留轻微停顿。若觉得说话太慢或太低，可以在 `.env` 中覆盖：

```text
TTS_RATE=-5%
TTS_PITCH=+0Hz
```

## 启动

```bash
python main.py
```

启动后控制台会打印局域网地址：

```text
[Main] 手机App填写IP：<PC_IP>:8765
[Main] 手机WS地址：ws://<PC_IP>:8765/ws/mobile
```

浏览器监控页：

```text
http://127.0.0.1:8765/
```

手机端连接步骤：

1. 确保手机和电脑在同一个 Wi-Fi。
2. 电脑运行 `python main.py`。
3. 终端会打印 `ws://<PC_IP>:8765/ws/mobile`。
4. 打开手机 App，在设置页填写电脑 IP 和端口 `8765`。
5. 点击测试连接，成功后返回主界面开始交互。

## App 编译与 USB 安装

进入手机端项目：

```bash
cd /home/yaoguangzhe/Desktop/GitHub/chatsmart_app
flutter pub get
```

调试运行到 USB 连接的手机：

```bash
flutter devices
flutter run
```

构建 APK：

```bash
flutter build apk --release
```

通过 USB 安装到手机：

```bash
adb devices
adb install -r build/app/outputs/flutter-apk/app-release.apk
```

如果使用 debug 包：

```bash
flutter build apk --debug
adb install -r build/app/outputs/flutter-apk/app-debug.apk
```

已知本机 Flutter 路径：

```bash
/home/yaoguangzhe/flutter/bin/flutter
/home/yaoguangzhe/flutter/bin/dart
```

如果当前终端直接执行 `flutter` 提示 `command not found`，使用上面的完整路径即可。

## USB 更新手机端 App

当手机通过 USB 连接到本电脑后，按以下步骤把最新 App 覆盖安装到手机：

```bash
cd /home/yaoguangzhe/Desktop/GitHub/chatsmart_app
adb devices
/home/yaoguangzhe/flutter/bin/flutter pub get
/home/yaoguangzhe/flutter/bin/flutter build apk --debug
adb install -r build/app/outputs/flutter-apk/app-debug.apk
```

如果要安装 release 包：

```bash
cd /home/yaoguangzhe/Desktop/GitHub/chatsmart_app
/home/yaoguangzhe/flutter/bin/flutter build apk --release
adb install -r build/app/outputs/flutter-apk/app-release.apk
```

检查点：

- `adb devices` 能看到设备序列号，且状态是 `device`。
- 如果显示 `unauthorized`，需要在手机上同意 USB 调试授权。
- 如果列表为空，检查 USB 数据线、手机 USB 调试开关，以及是否选择了数据传输模式。
- `adb install -r` 表示覆盖安装，不会改变当前包名。

## 手机 WebSocket 协议

手机发送：

```json
{"type":"frame","data":"<base64_jpeg>","facing":"back","seq":1,"client_ts":1710000000000,"native":true}
{"type":"audio_start"}
{"type":"audio_chunk","data":"<base64_pcm_int16_16k_mono>"}
{"type":"audio_end"}
{"type":"audio_utterance","source":"auto","data":"<base64_pcm_int16_16k_mono>"}
{"type":"camera_switch","facing":"front"}
{"type":"interrupt"}
{"type":"tts_done"}
{"type":"ping"}
```

后端返回：

```json
{"type":"tts_audio","data":"<base64_mp3>","text":"..."}
{"type":"capture_now"}
{"type":"frame_ack","seq":1,"client_ts":1710000000000,"server_ts":1710000000100,"facing":"back"}
{"type":"stop_audio"}
{"type":"chat","role":"assistant","text":"..."}
{"type":"status","state":"idle"}
{"type":"scene","desc":"...","scene_type":"indoor"}
{"type":"behavior","summary":"..."}
{"type":"pong","client_ts":1710000000000,"server_ts":1710000000100}
{"type":"error","message":"..."}
```

说明：

- 自动语音模式使用 `audio_utterance` 一次性提交完整语音段，不再用 `audio_start` 长时间占住后端 listening 状态。
- 手动长按说话仍使用 `audio_start` / `audio_chunk` / `audio_end`。
- 后端识别到“现在看到什么 / 可以看到什么 / 你现在可以看”等视觉问题后，会下发 `capture_now`，手机端立即抓取一帧并上传，后端最多等待 `VISUAL_REFRESH_WAIT_SECONDS` 秒。
- `frame.native=true` 表示来自 Android 原生 CameraX 分流；没有该字段时仍按普通 JPEG 帧处理。

## 2026-05-11 调优交接记录

这一节用于开启新对话时快速恢复上下文，记录最近一次真机调优的关键状态、坑和验证方式。

### 当前总体状态

- 后端主线：`ChatSmart/main.py` + `server.py` + `agent/`。
- 手机端主线：`/home/yaoguangzhe/Desktop/GitHub/chatsmart_app`。
- 当前模型配置：文本 `mimo-v2.5-pro`，视觉 `mimo-v2.5`。不要把视觉模型改成 `mimo-v2.5-pro`，测试中该模型不支持图片输入。
- 手机端已通过 USB 覆盖安装到设备 `a88645fc`，最近确认安装时间为 `2026-05-11 21:06:04`。
- 最新几处后端 TTS、视觉关键词、配置调优不需要重装 App，重启 `python3 main.py` 即可生效。

### 已完成的关键改动

- 手机端 CameraX 原生分流：
  - Android 原生 `PreviewView` 负责界面预览。
  - `ImageAnalysis` 负责后端分析帧，当前展示质量模式约 `960x720`、JPEG quality `75`。
  - 使用 `STRATEGY_KEEP_ONLY_LATEST`，避免分析帧堆积造成延迟。
  - CameraX 报错时 Dart 侧会 fallback 到 Flutter camera。
- UI 覆盖层修复：
  - `PreviewView.PERFORMANCE` 更省电但可能用 `SurfaceView` 盖住 Flutter 按钮和聊天层。
  - 当前使用 `PreviewView.COMPATIBLE`，保证按钮、状态栏、聊天气泡正常显示。
  - 代价是比 `PERFORMANCE` 更吃 GPU，发热会高一些。
- 发热缓解：
  - 预览目标降到 `1280x960`。
  - Camera2 FPS 约束为 `15-24fps`。
  - 当前为展示质量优先：分析帧约 `960x720`、JPEG quality `75`；常规约 `3s`，提问/启动加速约 `0.9s`，画面明显变化时会提前补帧。
  - 仍可能比普通聊天 App 更热，因为相机预览持续运行且 `COMPATIBLE` 走 TextureView；拍视频展示时优先保证识别质量。
- 通用日常陪伴策略：
  - 场景已扩展为 `shopping/work/reading/leisure/home_life/exercise/outdoor/dining/transport/self`。
  - 后摄可识别购物、工作、读书学习、休闲、居家、运动等日常状态。
  - 工作或读书画面稳定一段时间后，会低频提醒喝水、眨眼、放松眼睛或短休息。
  - 前摄使用 `self` 面对面策略，重点分析用户表情、视线、姿态、疲惫/低落/开心/无聊等状态。
  - 前摄负面情绪连续出现或明显疲惫时，会温柔关怀，但不做医疗/心理诊断。
- 视觉问答即时刷新：
  - 后端识别视觉问题后通过 `capture_now` 请求手机立即补帧。
  - 期望日志：`[Core] 视觉即时刷新: 收到手机即时帧 seq=... 帧龄=0.0s`。
  - 视觉问题关键词已扩展到 `现在可以看`、`可以看`、`看到啥`、`能看见`、`看得到` 等半句识别结果。
- 后台视觉主动搭话：
  - 首帧若明显模糊，会暂缓主动 VLM 分析。
  - `VISION_BLUR_THRESHOLD=15.0`，最多等待 `VISION_BLUR_WAIT_MAX_SECONDS=8.0`。
  - 后台 VLM 结果最大处理耗时放宽到 `VISUAL_RESULT_MAX_AGE=15.0`，避免 MiMo 稍慢时整轮主动分析被丢弃。
- MiMo 调用策略：
  - 文本仍按 `MIMO_TIMEOUT=40`、`MIMO_MAX_RETRY=3` 保稳。
  - 后台视觉使用 `MIMO_VISION_TIMEOUT=12`、`MIMO_VISION_MAX_RETRY=1`。
  - 视觉问答使用 `MIMO_VISION_QUESTION_TIMEOUT=10`，展示阶段优先保证成功率和画面理解质量。
  - 视觉 token 预算已提高：`MIMO_VISION_MIN_MAX_TOKENS=512`、`MIMO_VISION_EMPTY_RETRY_TOKENS=2048`、`VISION_QUESTION_MAX_TOKENS=512`，降低正文被 reasoning/token 预算吃掉的问题。这里是单次输出上限，不是账号总额度；不会按上限固定消耗。
  - 若日志频繁出现 `MiMo API 重试失败 ... read timeout`，优先怀疑 MiMo 视觉服务或网络，而不是本地 CameraX 链路。
  - 若手机即时帧已到但 MiMo 失败，后端会区分“手机没传帧”和“视觉模型失败”，不会再把模型超时误说成画面没刷新。
  - 视觉模型失败不会阻断语音输出：用户视觉问题会先尝试最新帧 VLM；失败后走文本 LLM 兜底，并通过 `audio.speak()` 正常 TTS 播放，只是回答会基于旧上下文或明确说明暂时无法识别最新画面。
- 自动语音链路：
  - 手机端自动 VAD 本地确认后，用 `audio_utterance` 一次性提交完整语音。
  - 自动模式不会让 UI 反复显示 listening，也不会长期压住后端主动发言。
  - 手动长按仍保留流式 `audio_start/audio_chunk/audio_end`。
- Whisper 短句过滤：
  - 增加常见短问候白名单：`你好`、`上午好`、`下午好`、`晚上好`、`你好小智`、`小智` 等。
  - 白名单不是裸放行，仍要求 `no_speech` 低、VAD 比例达标，并保留幻觉过滤。
  - 视觉/商品类短句已扩展：`这个商品怎么样`、`要不要买`、`值不值得买`、`买哪个`、`推荐哪个`、`这个贵吗` 等会触发最新画面分析。
  - 低能量、`no_speech` 高的长幻觉仍会被过滤，例如字幕、片尾、乱码或远场背景声。
- 主说话人聚焦：
  - 后端用 Silero VAD 找人声段，再按段能量保留更接近麦克风的主说话人片段。
  - 日志中 `主说话人聚焦: 5.0s → 1.4s` 是预期行为，不代表丢失整段语音。
- TTS 节奏：
  - `edge-tts` 增加 `TTS_RATE`、`TTS_PITCH` 配置。
  - 默认 `TTS_RATE=-8%`、`TTS_PITCH=-2Hz`，并在标点后做轻微停顿整理。
  - 修改 TTS 参数只需重启后端，不需要重装手机端。

### 最近真机日志结论

- 主动搭话已经成功触发：

```text
[Core] 小智主动(back): 屏幕上的MiMo API代码挺清晰的，今天又要折腾代码啦？
```

- 视觉即时帧链路已经成功：

```text
[Core] 视觉即时刷新: 收到手机即时帧 seq=23 帧龄=0.0s
```

- 视觉识别整体可用：
  - 笔记本代码界面识别准确。
  - 机器人机械臂、仿人手、手掌手腕特写均能被 MiMo 识别。
- 仍有小瑕疵：
  - Whisper 可能把“小智”识别为“小吃”，对话层目前能纠正，但后续可加文本归一化。
  - Whisper 可能把半句话识别成“你现在可以看”，已通过视觉关键词兜底。
  - MiMo 视觉偶发 read timeout，会导致某一轮后台 VLM 跳过，或视觉问答先等到超时再兜底回复。
  - MiMo 偶发空正文或截断 JSON。后端已默认关闭 thinking、提高视觉 token 预算，并丢弃 `{"desc":"` 这类截断片段，避免污染当前场景。
  - `帧龄=9.7s` 这类日志可能出现在后台主动分析中，通常是 VLM 处理耗时，不代表手机端没有新帧；视觉问答要看 `收到手机即时帧`。

### 测试时重点观察

启动后端：

```bash
cd /home/yaoguangzhe/Desktop/GitHub/ChatSmart
python3 main.py
```

重点看这些日志：

```text
[Server] 手机客户端已连接 ✓
[Core] 融合上下文:
[Core] 小智主动
[Audio] 识别到: 下午好
[Core] 视觉即时刷新: 收到手机即时帧
[Vision] 场景分析失败: MiMo API 重试失败 ... read timeout=10
```

判断口径：

- 如果出现 `收到手机即时帧` 且 `帧龄=0.xs`，说明手机端 CameraX 到后端帧链路正常。
- 如果出现 `视觉即时刷新失败(已拿到最新手机帧，但视觉模型暂时失败...)`，说明画面已经到后端，失败点在云端视觉模型调用或返回内容。
- 如果视觉问答仍慢，优先看是否有 MiMo read timeout；这类问题主要影响“看图回答”的准确性和延迟，不会直接阻断 TTS 输出。
- 如果没有主动搭话，先看是否有有效 `融合上下文`，再看是否处于用户回合冷却、TTS 播放中或 VLM 超时。
- 如果真实短问候被过滤，看对应 `energy`、`VAD人声比`、`no_speech`，短句白名单要求能量和 VAD 达标。

### 视觉失败定位口径

当前日志可以按以下方式判断问题来源：

- `收到手机即时帧 seq=... 帧龄=0.0s/0.1s`：手机 CameraX、WebSocket、后端帧接收正常。
- `Read timed out (read timeout=10/12)`：HTTP 请求已经发往 MiMo，等待响应超时，常见原因是云端排队/推理慢、网络抖动、DNS/TLS 链路慢、图片请求体较大或服务端临时不稳定。
- `MiMo API 返回空正文`：接口有响应，但 `content` 为空，通常和 reasoning/token 预算或模型输出策略有关；当前已通过关闭 thinking 和提高 token 预算缓解。
- `JSON解析失败，丢弃截断JSON片段`：模型返回了不完整 JSON，后端会丢弃本轮结果，不再把半截 JSON 写入场景记忆。
- `视觉即时刷新失败(...视觉模型...)` 后仍有 `小智回应` 和 `TTS生成完成`：说明兜底文本回复与语音输出正常。

稳定性优化方向：

- 保持手机端低频传分析帧，只在用户问画面时用 `capture_now` 抢一帧，避免发热。
- 对 MiMo 视觉做熔断：连续超时后短时间内暂停后台 VLM，只保留用户主动视觉问答。
- 增加备用视觉 Provider 或本地轻量图像摘要模型，MiMo 超时时至少能给出粗粒度描述。
- 记录 `vision_ms`、`llm_ms`、`core_ms` 到 CSV，按真实日志判断是网络、视觉模型、文本模型还是 TTS 慢。

### PPT 大纲素材：当前功能总结

后续编写 PPT 时，可直接按以下结构展开：

1. 项目目标：构建一个运行在手机端采集、PC 后端推理的多模态日常陪伴助手，实现“能看、能听、会主动聊天”。
2. 总体架构：Flutter Android App + CameraX 原生预览/ImageAnalysis 分流 + FastAPI/WebSocket 后端 + MiMo/Whisper/Silero/edge-tts 多模型协同。
3. 视觉能力：后摄识别环境、商品、工作桌面、阅读学习、居家、运动等场景；前摄识别用户表情、视线、疲惫/低落/开心等状态。
4. 听觉能力：手机端本地 VAD 收完整段，后端 Silero VAD 二次确认，Whisper STT 转写，并过滤字幕、片尾、低能量幻觉。
5. 对话能力：用户问答优先、主动搭话、生活关怀、购物建议、学习工作提醒、面对面情绪陪伴。
6. 实时交互：视觉问题触发 `capture_now` 即时补帧，绕过后台轮询旧画面，尽量保证“问的时候看当前画面”。
7. 性能与功耗：原生预览和分析帧分离，手机界面保持清晰，后端只收低频压缩帧；稳定画面降频，移动/提问时加速。
8. 稳定性设计：TTS 播放状态回执、用户回合冷却、主动话术防抢话、视觉超时兜底、截断 JSON 防污染、延迟指标 CSV。
9. 当前效果：真机已能主动搭话、识别代码桌面/机器人/手掌等画面，语音短句和视觉问答链路可用。
10. 局限与改进：MiMo 视觉偶发超时、TTS 仍偏合成音、ASR 对短句/轻声仍有误识别；后续可加备用视觉模型、MiMo ASR、端到端延迟统计和更细的功耗评估。

### 已知坑

- `chatsmart_app` 目前不是 git 仓库，不能直接在该目录跑 CodeRabbit uncommitted review。
- CodeRabbit CLI 已安装在 `~/.local/bin/coderabbit`，但当前未登录；需要浏览器认证后才能跑：

```bash
cd /home/yaoguangzhe/Desktop/GitHub/ChatSmart
~/.local/bin/coderabbit auth login --agent
~/.local/bin/coderabbit review --agent -t uncommitted
```

- `py_compile` / `compileall` 可能生成 `__pycache__` 改动，检查后需要清理，避免污染 git 状态：

```bash
git checkout -- __pycache__ agent/__pycache__ 2>/dev/null || true
```

- `flutter` 不一定在 PATH，建议使用完整路径：

```bash
/home/yaoguangzhe/flutter/bin/flutter analyze
/home/yaoguangzhe/flutter/bin/flutter build apk --debug
```

- Android Gradle 可能提示 compileSdk 与 AGP 版本警告，目前只是 warning，`compileDebugKotlin` 能通过。

### 当前可直接使用的检查命令

```bash
cd /home/yaoguangzhe/Desktop/GitHub/ChatSmart
PYTHONDONTWRITEBYTECODE=1 python3 -m py_compile config.py server.py agent/audio.py agent/core.py agent/llm_client.py agent/vision.py

cd /home/yaoguangzhe/Desktop/GitHub/chatsmart_app
/home/yaoguangzhe/flutter/bin/flutter analyze

cd /home/yaoguangzhe/Desktop/GitHub/chatsmart_app/android
./gradlew :app:compileDebugKotlin

cd /home/yaoguangzhe/Desktop/GitHub/chatsmart_app
/home/yaoguangzhe/flutter/bin/flutter build apk --debug
adb install -r build/app/outputs/flutter-apk/app-debug.apk
```

### 新对话建议起手上下文

可以直接告诉新对话：

```text
请先阅读 README.md 的 “2026-05-11 调优交接记录”。当前系统是 ChatSmart 后端 + Flutter Android 手机端；手机端已接 CameraX 原生预览与 ImageAnalysis 分流，自动语音用 audio_utterance，视觉问答通过 capture_now 即时补帧。当前重点是继续真机日志分析、降低发热、减少 MiMo 视觉 timeout、优化 ASR 和 TTS 自然度。
```

## 验证

先启动后端：

```bash
python main.py
```

再运行模拟手机端测试：

```bash
python test_mobile_ws.py
```

测试脚本会检查 `/ws/mobile` 连接、`ping/pong`、帧发送、场景消息和主动发言链路。如果收到 TTS 音频，会保存为 `test_output.mp3`。

## 当前进度

- 已完成：移动端 WebSocket 主链路，包含帧、音频、状态、聊天和 TTS 回传。
- 已完成：用户回合优先级控制，避免主动发言和用户问答抢占同一 TTS 队列。
- 已完成：Flutter Android 手机端 App，支持摄像头、麦克风、TTS 播放、IP 设置和 USB 安装。
- 已完成：后摄环境理解，支持购物、户外、用餐、室内、出行等场景分类。
- 已完成：前摄情绪识别，支持情绪趋势记录与负面情绪主动关怀。
- 已完成：Silero VAD + Whisper 两级语音识别，减少非人声和幻觉输入。
- 已完成：行为记忆、意图推断、对话历史和用户说话风格自适应。
- 已完成：浏览器监控界面，展示实时画面、场景、行为、对话、VRM 形象和状态。
- 已确认：真实手机端 App 位于同级目录 `chatsmart_app`，与本后端共同组成完整项目。
- 已完成：毕业设计答辩 HTML PPT 调优，突出主动对话、用户回合优先、两级 VAD、Flutter 真机闭环和实验数据。
- 已完成：论文事实底稿同步，保证 README、PPT、源码关键参数一致。
- 已完成：视觉问答实时性优化，用户问“现在看到什么”时会即时消费最新手机帧，不再只依赖后台 6 秒场景轮询结果。
- 已完成：手机端抓帧周期由 5 秒优化为 1.5 秒，摄像头切换后更快上传首帧，降低画面滞后感。
- 已完成：MiMo API 稳定性增强，针对 SSL EOF、超时、429、5xx 增加自动重试。
- 已完成：MiMo 视觉空正文修复，默认关闭 thinking 并在空正文时用更大 token 预算重试，降低 `reasoning_content` 消耗正文的问题。
- 已完成：交互延迟日志，用户回合会记录 `vision_ms`、`llm_ms`、`core_ms` 到 `logs/interaction_metrics.csv`，便于按数据继续调优。
- 已完成：手机端产品化优化，加入启动加载态、断线提示横幅、手动重连入口、断线时自动停止摄像头与录音、麦克风触感反馈和摄像头切换后清空旧场景标签。
- 已完成：手机端 TTS 播放完成回执，后端在手机真实播放期间保持 speaking 状态，降低主动发言插入与语音混播概率。
- 已完成：手机端连接质量可视化，基于 `ping/pong` 和 `frame_ack` 展示网络 RTT 与画面帧回执延迟，方便真机调优和答辩展示。
- 已完成：移除源码中的 API Key 回退值，密钥必须从环境变量或本机 `.env` 读取，降低泄漏风险。
- 已完成：新增顶层 `requirements.txt`，便于 PC 后端环境复现。
- 已完成：补充手机端独立 README，说明 App 功能、构建、安装和关键文件。
- 已完成：嘈杂环境语音端点优化，App 开启系统降噪/回声消除/自动增益，自动 VAD 增加峰值衰减收尾和最大收音窗口，后端加强低置信度 Whisper 过滤。
- 已完成：AI 播放中可被更强人声打断，App 会先本地停播并发送 `interrupt`，再上传新的用户语音。
- 已完成：主说话人优先策略，后端基于 Silero VAD 人声段和段能量，优先保留离麦克风更近、音量与清晰度更占优的语音片段再送 Whisper。
- 已完成：视觉动态负载策略，后端估计画面运动强度，快速移动/对焦中暂缓 VLM，稳定约 2 秒后分析；场景变化后积极分析，长期稳定后自动降频。
- 已完成：App 动态抓帧策略，启动或切换镜头后 7 秒内快速上传画面，稳定后降频上传以降低发热和功耗。
- 已完成：视觉问答强制最新帧策略，用户问“现在看到什么”时跳过后台稳定等待，直接使用最近手机帧做 VLM 分析。
- 已完成：噪声误触发取消机制，App 自动 VAD 若没有实际上传音频会发送 `audio_cancel`，后端清空缓冲并回到 idle，不再长期压住主动聊天。
- 已完成：视觉问答抢占后台分析，后台 VLM 改为非阻塞，用户问画面时不会被主动场景分析占住锁。
- 已完成：说话开始即补帧，App 在进入 listening 时立即抓拍并上传一帧，降低视觉问答使用旧画面的概率。
- 已完成：自动语音端点抗截断调优，App 至少保留约 1.1 秒语音并等待约 0.9 秒停顿后再结束，避免半句话就回复。
- 已完成：TTS 后录音恢复修复，播放完成、播放失败或打断后会复位 busy 状态并恢复录音，避免后续说话检测不到。
- 已完成：修复 `audio_start` 误停 TTS，后端只有在 AI 真实说话时才向手机发送 `stop_audio`，避免新 TTS 被启动噪声打断。
- 已完成：手机端收到新 TTS 前复位 busy 状态，降低“只有气泡没声音”和“播完后听不到用户”的状态机风险。
- 已完成：后端忽略重复 `audio_start`，避免自动 VAD 抖动时反复清空正在接收的语音缓冲。
- 已完成：默认关闭自动 barge-in，TTS 播放期间停麦，优先保证“有声播放”和“播完后继续识别”的稳定体验。
- 已完成：手机端两段式近场人声确认，疑似语音先在本地缓存确认，自动模式不再发送 `audio_start`，而是在本地收完整段后用 `audio_utterance` 一次性提交，降低环境噪声导致的“正在听”闪烁和主动聊天被压住问题。
- 已完成：自动语音端点进一步调稳，自动收音不再驱动“正在听”UI，最长收音窗口约 5 秒，停顿容忍约 1.5 秒，减少正常口语被拆成多段。
- 已完成：TTS 打断策略收紧，后端区分自动/手动 `audio_start`，自动噪声不能打断正在生成或播放的 TTS；同时修复手机重连时旧连接清空 TTS 回调导致“有气泡没声音”的风险。
- 已完成：手机端功耗优化，摄像头从高分辨率降到中等分辨率，快速抓帧间隔调整到约 1 秒、稳定后约 3 秒，降低长时间测试发热。
- 已完成：修复自动/手动语音来源写反的问题，自动模式彻底移除流式 `audio_start`，环境声即使误触发本地候选，也只会在完整段提交后由后端 VAD 丢弃，不再让后端和手机 UI 反复进入 listening。
- 已完成：CameraX 原生预览与分析帧分流，手机界面用原生预览，后端收低频压缩分析帧；异常时 fallback 到 Flutter camera。
- 已完成：视觉问答后端主动补帧，新增 `capture_now` 协议，用户问画面时手机立即上传最新帧。
- 已完成：TTS 自然度轻量优化，支持 `TTS_RATE`、`TTS_PITCH`，默认放慢并稍微压低音高。
- 已完成：通用日常陪伴场景扩展，支持购物、工作、阅读学习、休闲、居家、运动、前摄面对面等不同主动对话策略。
- 已完成：生活关怀触发，持续工作/读书/运动时低频提醒喝水、休息眼睛、换姿势或注意安全。
- 已完成：前摄情绪陪伴增强，能结合疲惫、低落、开心、无聊、打招呼等状态自然回应，且不做医疗/心理诊断。
- 已完成：视觉失败兜底与日志口径优化，手机帧已到但 MiMo 超时时不再误报为画面没刷新，文本回复与 TTS 仍可正常输出。
- 已完成：视觉 JSON 解析防污染，丢弃截断 JSON/空 desc，避免 `{"desc":"` 这类片段写入场景上下文。
- 已完成：PPT 大纲素材沉淀，README 已补充项目目标、架构、视觉/听觉/对话/实时性/功耗/稳定性与局限改进。
- 已完成：展示质量模式调优，提高手机端分析帧到约 `960x720/JPEG 75`，后端重编码 `FRAME_QUALITY=80`，MiMo 视觉输出预算和超时上限提高。
- 已完成：新对话交接记录，详见“2026-05-11 调优交接记录”。
- 已完成：新对话前最终检查与安装，后端 `py_compile`、Flutter `analyze`、Debug APK 构建均通过，并已通过 USB 覆盖安装到设备 `a88645fc`。

## 待优化清单

- 依赖：后续可进一步升级为 `pyproject.toml`，区分运行依赖、开发依赖和论文实验脚本依赖。
- 测试：补充单元测试，覆盖 VLM JSON 解析、场景分类防抖、Whisper 幻觉过滤、WebSocket 消息处理。
- 稳定性：`_mobile_ws` 当前只支持单个手机连接，后续可扩展为连接管理器。
- 性能：VLM、Whisper、TTS 都是耗时环节，可以记录端到端延迟并做节流策略。
- 前端：`ui/index.html` 与 `ui/static/index.html` 内容相近，建议确认主版本后合并，避免双份维护。
- App：后续可把连接质量指标写入本地 CSV 或后端日志，形成测试报告中的延迟统计表。
- 工程化：忽略并清理 `__pycache__`、测试音频等生成物，保持仓库干净。

## 进度记录

| 日期 | 事项 | 状态 | 备注 |
|---|---|---|---|
| 2026-05-06 | 梳理项目结构并重写 README | 已完成 | 建立项目说明、运行方式、协议、进度与优化清单 |
| 2026-05-06 | 确认主线架构 | 已完成 | 主线为移动端 WebSocket 架构，`V1/` 为旧桌面版 |
| 2026-05-06 | 合并手机端 App 说明 | 已完成 | `chatsmart_app` 为 Flutter Android 客户端，可通过 USB 安装到手机 |
| 2026-05-06 | 记录 USB 更新 App 步骤 | 已完成 | 手机连接电脑后可用 `flutter build apk` + `adb install -r` 覆盖安装 |
| 2026-05-06 | 安装 HTML PPT Skill | 已完成 | 已安装到 `~/.codex/skills/html-ppt-skill`，重启 Codex 后会自动出现在技能列表 |
| 2026-05-06 | 调优答辩 PPT | 已完成 | `thesis/ppt/defense.html` 强化创新点、实验数据、App 工程与 A/B 混播处理方案 |
| 2026-05-06 | 同步论文事实底稿 | 已完成 | `thesis/thesis-facts.md` 更新 stop_audio、USER_TURN_COOLDOWN、主动调度等真实工程口径 |
| 2026-05-08 | 接入小米 MiMo API | 已完成 | `LLM_PROVIDER=mimo` 时文本用 `mimo-v2.5-pro`，视觉用 `mimo-v2.5` |
| 2026-05-08 | 优化视觉问答实时性 | 已完成 | 视觉类问题即时刷新最新帧；App 抓帧周期缩短到 1.5 秒 |
| 2026-05-08 | 增强 API 稳定性与可观测性 | 已完成 | MiMo 调用增加重试；用户回合写入延迟指标 CSV |
| 2026-05-08 | 手机端产品化优化 | 已完成 | 增加启动加载态、断线横幅、手动重连、断线停采集、麦克风触感反馈和切摄清空旧场景 |
| 2026-05-08 | 增加 TTS 播放完成回执 | 已完成 | 手机端发送 `tts_done`，后端等待真实播放结束，减少主动发言插队和混播 |
| 2026-05-08 | 增加连接质量可视化 | 已完成 | App 展示 WebSocket RTT 与画面帧回执延迟，后端返回 `pong` 和 `frame_ack` 指标 |
| 2026-05-08 | 移除源码密钥回退值 | 已完成 | `config.py` 必须从环境变量或 `.env` 读取 API Key，避免密钥泄漏 |
| 2026-05-08 | 新增后端依赖清单 | 已完成 | 添加顶层 `requirements.txt`，README 安装命令改为 `pip install -r requirements.txt` |
| 2026-05-08 | 补充 App 独立文档 | 已完成 | `chatsmart_app/README.md` 说明功能、运行条件、构建、USB 安装和关键文件 |
| 2026-05-10 | 修复 MiMo 视觉空正文 | 已完成 | 默认关闭 thinking；空正文自动提升 token 预算重试；放宽 VLM 结果过期判定 |
| 2026-05-10 | 优化嘈杂环境语音端点 | 已完成 | App 启用降噪/回声消除/自动增益，VAD 加入峰值衰减收尾和更短最大窗口 |
| 2026-05-10 | 增强语音打断体验 | 已完成 | AI 播放中检测到更强人声时，本地停播并发送 `interrupt` 后继续收音 |
| 2026-05-10 | 增加主说话人优先 | 已完成 | Silero VAD 提取人声段后按段能量保留主说话人片段，降低远处背景人声干扰 |
| 2026-05-10 | 增加视觉动态负载 | 已完成 | 画面移动/对焦中暂缓分析，稳定 2 秒后识别；变化时积极分析，稳定后降频省资源 |
| 2026-05-10 | App 动态抓帧 | 已完成 | 启动/切镜头后 7 秒快速传帧，稳定后降到约 2.2 秒一帧 |
| 2026-05-10 | 修复视觉问答旧画面 | 已完成 | 视觉问答绕过后台稳定等待，直接分析最近帧；结果不再因新帧到达被误判过期 |
| 2026-05-10 | 增加噪声触发取消 | 已完成 | App 无实际音频块时发送 `audio_cancel`，后端清空收音状态，避免一直显示听 |
| 2026-05-10 | 提升视觉问答优先级 | 已完成 | 后台 VLM 非阻塞，用户视觉问答可优先拿锁分析 |
| 2026-05-10 | 说话开始即补帧 | 已完成 | App 进入 listening 时立即上传一帧，减少“第一问还是旧画面”的情况 |
| 2026-05-10 | 调稳自动语音端点 | 已完成 | 自动 VAD 至少保留约 1.1 秒，并等待约 0.9 秒停顿后收尾，减少半句截断 |
| 2026-05-10 | 修复 TTS 后录音恢复 | 已完成 | 播放完成/失败/停止后复位 busy 并恢复录音，避免后续检测不到用户说话 |
| 2026-05-10 | 修复误发 stop_audio | 已完成 | 后端仅在 AI 正在说话时响应 `audio_start` 发送 `stop_audio`，避免噪声触发打断 TTS |
| 2026-05-10 | 强化 TTS 状态复位 | 已完成 | App 收到 TTS 前复位 busy，播放完成/失败/停止后继续恢复录音 |
| 2026-05-10 | 忽略重复 audio_start | 已完成 | 后端 listening/processing 时不再清空语音缓冲，避免说话被自动 VAD 抖动冲掉 |
| 2026-05-10 | 稳定 TTS 播放链路 | 已完成 | 默认关闭自动 barge-in，播放期间停麦，避免 TTS 被回声/环境声误打断 |
| 2026-05-10 | 手机端两段式 VAD 确认 | 已完成 | 自动模式本地确认并收完整段，随后用 `audio_utterance` 一次性提交，不再用 `audio_start` 占住后端 |
| 2026-05-10 | 修复断句和误打断 | 已完成 | 自动收音窗口约 5 秒、停顿容忍约 1.5 秒；自动模式不再触发 listening 状态 |
| 2026-05-10 | 修复 TTS 回调丢失风险 | 已完成 | 手机重连时只允许当前连接清理回调，避免旧连接断开导致新连接收不到语音 |
| 2026-05-10 | 降低手机发热 | 已完成 | 摄像头改中等分辨率，抓帧从 0.7/2.2 秒调整到 1.0/3.0 秒 |
| 2026-05-10 | 重构自动语音协议 | 已完成 | 自动模式不再发 `audio_start`，改为 `audio_utterance` 一次性提交完整语音段；手动长按保留流式链路 |
| 2026-05-10 | 新对话前最终检查 | 已完成 | 后端编译、Flutter 分析和 APK 构建通过；已通过 `adb install -r` 覆盖安装到设备 `a88645fc` |
| 2026-05-11 | CameraX 原生分流 | 已完成 | Android 原生 `PreviewView` + `ImageAnalysis`；UI 改用 `COMPATIBLE` 避免 SurfaceView 盖住 Flutter 控件 |
| 2026-05-11 | 视觉问答即时补帧 | 已完成 | 新增后端 `capture_now` 消息，视觉问题会请求手机立即上传新帧 |
| 2026-05-11 | 语音和 TTS 体验微调 | 已完成 | 常见短问候白名单、视觉半句关键词、`TTS_RATE/TTS_PITCH` 自然化配置 |
| 2026-05-11 | 新对话交接文档 | 已完成 | README 增加“2026-05-11 调优交接记录”，汇总状态、坑、日志口径和检查命令 |
| 2026-05-11 | 通用日常陪伴策略 | 已完成 | 扩展工作、阅读、休闲、居家、运动、面对面等场景；加入喝水/休息/情绪陪伴触发 |
| 2026-05-11 | 视觉失败兜底与文档沉淀 | 已完成 | 区分手机帧未到和 MiMo 视觉失败；截断 JSON 不再污染上下文；README 补充 PPT 大纲素材 |
| 2026-05-11 | 展示质量模式调优 | 已完成 | 单次视觉 token 上限、超时、JPEG 质量和分析帧尺寸提高，优先保证拍视频展示识别效果 |

后续记录模板：

```text
日期：
目标：
完成：
问题：
下一步：
```

## 维护建议

每次优化后，在“进度记录”追加一行，并把新的风险或想法放进“待优化清单”。如果某项待优化完成，移动到“当前进度”或在表格中记录完成日期。
