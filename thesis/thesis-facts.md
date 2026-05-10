# ChatSmart 论文事实底稿（冻结）

> 正文仅基于此底稿扩写。任务书/源码/CLAUDE.md 三方一致者直接采用；冲突时以源码为准。

## 项目元信息

- 标题：基于多模态自主聊天的陪伴机器人设计与开发
- 学校：宁波工程学院 机器人学院 人工智能专业 2022 级
- 作者：么广哲（22403010223）
- 指导：杨蕊（讲师）、周亮（助理研究员）
- 代码仓库：ChatSmart（后端 Python，约 2200 行）/ chatsmart_app（Flutter App）

## 系统总体

- 运行形态：手机（小米 15 Pro / HyperOS V816 / Android 16）挂胸前作为感知端；局域网内 PC 运行后端；两端 WebSocket 通信
- 通信地址：ws://<PC>:8765/ws/mobile（测试 IP 10.231.20.62）
- 网络依赖：手机与后端同一 WiFi；LLM/TTS 需要外网（TTS 可通过 HTTPS_PROXY）

## 手机端（Flutter）

- 语言/框架：Flutter 3.27.4 + Dart + Android SDK
- 关键包：camera、record、audioplayers、web_socket_channel
- 文件结构：
  - lib/main.dart
  - lib/screens/main_screen.dart（主界面：相机预览 + AI 头像 + 聊天气泡 + 麦克风）
  - lib/screens/settings_screen.dart（IP/端口配置 + 连接测试）
  - lib/services/ws_service.dart（WebSocket 客户端 + 自动重连）
  - lib/services/camera_service.dart（每 5 秒抓一帧，分辨率 high=1080p）
  - lib/services/audio_service.dart（单 stream 录音 + 自适应 VAD + 自动/手动双模式 + Busy 状态抑制）
- UI 特征：真人头像（assets/avatars/avatar.webp）+ 状态外圈渐变 + 毛玻璃聊天气泡 + 麦克风 GestureDetector 单击/长按

## 后端（Python）

- 语言：Python（conda 环境）
- 入口：main.py → 启动 AgentCore + FastAPI server（server.py）
- WebSocket 端点：/ws（浏览器监控）、/ws/mobile（手机）
- 核心模块（agent/）：
  - vision.py（268 行）：调用 GLM-4V-Flash 做 VLM 分析；前摄 JSON 返回 `{scene, emotion, emotion_desc}`，后摄返回 `{desc, attention, highlight}`；\_parse\_vlm\_json 共用解析
  - audio.py（366 行）：Silero VAD 预过滤 + Whisper small (CUDA→CPU 降级) STT + Edge-TTS (zh-CN-YunxiNeural) 合成；\_infer\_lock 串行化防 SIGSEGV；TTS 失败回落文字
  - dialogue.py（153 行）：Prompt 构建 + \_call\_llm 调 GLM-4-Flash；带前缀剥离正则；风格自适应（brief/normal/talkative 三档）
  - memory.py（208 行）：行为序列 deque(20) + 情绪队列 deque(10) + 对话历史 deque(8)；record\_emotion / get\_emotion\_trend / get\_recent\_negative\_count / get\_user\_style
  - context.py（121 行）：MultiModalContext dataclass，format\_for\_proactive / format\_for\_response
  - core.py（265 行）：AgentCore 协调；scene\_loop 每 6 秒循环；on\_user\_speech 异步处理；四重主动触发
- 关键模型：
  - VLM：GLM-4V-Flash
  - 对话/意图：GLM-4-Flash
  - STT：Whisper small
  - VAD：Silero-VAD
  - TTS：Edge-TTS zh-CN-YunxiNeural

## 通信协议（WebSocket）

**手机 → 后端**
- `{type:"frame", data:"<base64_jpeg>", facing:"back"|"front"}`
- `{type:"audio_start"}` / `{type:"audio_chunk", data:"<base64_pcm>"}` / `{type:"audio_end"}`
- `{type:"camera_switch", facing:"back"|"front"}`
- `{type:"interrupt"}` 打断 TTS
- `{type:"ping"}`

**后端 → 手机**
- `{type:"tts_audio", data:"<base64_mp3>", text:"..."}`（空 mp3 时降级为 chat）
- `{type:"chat", role:"assistant"|"user", text:"..."}`
- `{type:"status", state:"idle"|"thinking"|"speaking"|"listening"}`
- `{type:"scene", desc:"...", scene_type:"..."}`
- `{type:"stop_audio"}`（用户开口或打断时下发，手机端立即停止旧 TTS）
- `{type:"behavior", summary:"..."}` / `{type:"pong"}` / `{type:"error", msg:"..."}`

## 数据结构（MultiModalContext）

视觉：scene\_desc, scene\_type, facing
情绪：emotion（7 类：happy/sad/angry/neutral/surprise/fear/disgust）, emotion\_desc, emotion\_trend
听觉：user\_text, speech\_duration, speech\_energy, audio\_environment
行为：behavior\_summary, intent
注意力：attention\_level (0-2), attention\_hint
对话：style (brief/normal/talkative), scene\_changed

## 主动对话四重触发

1. 场景变化（scene\_changed=True）
2. 时间间隔（\_last\_spoke\_time + speak\_interval，按场景 12-30 秒）
3. **情绪关怀**（前摄 + 近 3 分钟负面情绪 ≥ 3 次）★创新
4. **注意力引导**（attention\_level ≥ 2）★创新

## 场景策略 SCENE_STRATEGIES

5 种：shopping / outdoor / dining / indoor / transport，每种含 speak\_interval、style、confirm\_count

## 情绪样式 EMOTION_STYLE

7 种情绪对应 7 套对话风格 hint 模板。

## 关键参数

- SCENE_INTERVAL = 6 秒（主循环分析间隔）
- SCENE_CHANGE_THRESHOLD = 0.45（基于顺序相似度判断场景变化，降低手持画面轻微改写误触）
- PROACTIVE_MIN_INTERVAL = 12 秒
- EMOTION_CARE_INTERVAL = 45 秒
- USER_TURN_COOLDOWN = 18 秒（用户说话后暂停主动发言，避免被动回答和主动话术抢队列）
- MEMORY_MAX_BEHAVIORS = 20
- MEMORY_WINDOW_MINUTES = 3（Phase 3.5 前是 10，缩短以配合摄像头切换）
- DIALOGUE_HISTORY_MAX = 8
- VAD_SAMPLE_RATE = 16 kHz
- 手机抓帧周期 = 5 秒

## 主要创新点（6 条）

1. 多模态结构化融合（视觉+听觉+行为+情绪 → MultiModalContext → 文本化融合 Prompt）
2. 四重主动对话触发（场景变化 / 时间间隔 / 情绪关怀 / 注意力引导）
3. **用户回合优先调度**（listening/thinking/speaking 抑制、生成后二次检查、stop\_audio 打断）
4. **两级人声识别**（手机端能量+ZCR+自适应底线初筛 + 后端 Silero VAD 神经网络二次确认）
5. 对话风格三档自适应（brief/normal/talkative，按用户输入长度分档）
6. Flutter 真机闭环（摄像头、流式录音、TTS 播放、USB 覆盖安装）

## Phase 3.5 工程优化

- Silero VAD 集成 + 串行化推理锁（解决 Whisper CUDA 多线程 SIGSEGV）
- 摄像头切换时清空帧/场景/记忆/待播 TTS（避免 AI 说旧场景）
- setBusy 抑制 TTS 期 VAD 误触（修复 52 次/32min 回声自反馈）
- 用户回合优先调度：用户开始说话时下发 stop\_audio，识别完成后 interrupt\_tts 清空旧队列，并用 USER\_TURN\_COOLDOWN 抑制刚回答后的主动插话
- 手机端自适应 VAD：EMA 噪声底线 + ZCR 零交叉率 + 启动校准期
- 双模式：自动（默认）/ 手动（嘈杂环境）
- 自定义 CartoonFacePainter 表情动画（面部状态联动）

## 与商业产品对比维度

| 维度 | 小爱同学 | Siri | 豆包 | ChatSmart |
|------|---------|------|------|-----------|
| 多模态融合 | 单模态为主 | 单模态 | 有限 | ★四模态统一 |
| 主动对话 | 无 | 无 | 被动 | ★四重触发 |
| 情绪感知 | 无 | 无 | 文本情绪 | ★视觉+听觉+历史 |
| 个性化 | 固定人设 | 固定 | 有限 | ★风格自适应 |

## 暴露事实（论文需说明的不足）

- GLM-4V-Flash 作为 VLM 在复杂表情上仍有误识别
- 端到端延迟依赖网络（TTS 需外网）
- 当前未做本地 TTS 兜底
- 未做多轮对话 >8 轮的压测
- 无 iOS 端（Flutter 项目在 Linux 环境无法直接构建 iOS）

## 与开题报告的口径差异（需在论文中统一）

| 项 | 开题设想 | 实际实现 | 论文口径 |
|----|---------|---------|---------|
| VLM 路径 | 本地 MTCNN/FER2013/MobileNet-V3 等多模型 | 云端 GLM-4V-Flash 统一处理 | 采用实际实现，在 2.2 节说明简化理由 |
| 部署 | 边缘+云端混合 | 手机感知 + PC 后端（云端 LLM） | 采用实际实现 |
| 跨平台 | Android + iOS | 仅 Android（Flutter） | 采用实际实现，说明 Flutter 预留 iOS 能力 |
| 情绪类别 | 细粒度（焦虑/失落/感动/兴奋） | 7 种基本情绪（Ekman） | 采用实际实现，5 章展望补细粒度 |
| STT | Whisper 或 WeNet | Whisper small + Silero VAD | 采用实际实现 |
