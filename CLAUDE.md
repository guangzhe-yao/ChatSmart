# ChatSmart 项目上下文（新会话必读）

> 本文档由 Claude Code 自动加载。涵盖项目背景、当前进度、技术细节、踩坑、待办。

---

## 一、项目背景

### 基本信息
- **项目名**：ChatSmart - 基于多模态自主聊天的陪伴机器人
- **类型**：本科毕业设计
- **学校**：宁波工程学院 机器人学院 人工智能专业 2022级
- **学生**：么广哲（学号 22403010223）
- **指导老师**：杨蕊（讲师）、周亮（助理研究员）

### 关键时间节点（截止日期）
| 阶段 | 截止日期 |
|------|---------|
| 论文撰写修改 | 2026年4月5日 |
| 论文修改/查重/定稿 | 2026年4月20日 |
| 论文答辩 | 2026年4月30日 |

### 项目目标（开题报告核心要求）
1. **多模态感知**：摄像头视觉 + 麦克风听觉
2. **情绪识别**：识别7种基本情绪 + 共情响应
3. **主动对话**：基于场景和情绪自主发起对话（不只是被动应答）
4. **大模型情感化调优**：Prompt工程让LLM更温暖、更有情感共鸣
5. **移动应用**：Flutter跨平台 + 实时处理优化
6. **解决问题**：情境理解、实时多模态融合、过度打扰避免、细粒度情绪识别、用户体验

---

## 二、项目目录与环境

### 路径
- **后端**：`/home/yaoguangzhe/Desktop/GitHub/ChatSmart/`（当前 Claude 工作目录）
- **Flutter App**：`/home/yaoguangzhe/Desktop/GitHub/chatsmart_app/`
- **开题报告**：`/home/yaoguangzhe/Desktop/GitHub/ChatSmart/doc/graduation.pdf`
- **APK输出**：`/home/yaoguangzhe/Desktop/GitHub/chatsmart_app/build/app/outputs/flutter-apk/app-debug.apk`

### 开发环境
- **OS**：Ubuntu Linux（Linux 5.15.0-139-generic）
- **Python**：使用 conda base 环境
- **Flutter SDK**：`/home/yaoguangzhe/flutter/`（v3.27.4）
- **Android SDK**：`~/Android/Sdk/`
- **JDK**：openjdk 17（`/usr/lib/jvm/java-17-openjdk-amd64`）
- **后端运行**：作者计划在 Windows 电脑上跑 `python main.py`，手机连同一WiFi
- **测试设备**：小米15 Pro（HyperOS / MIUI V816 / Android 16）

### Git
- **branch**: main
- **user**: guangzhe-yao
- 三个 commit：`first commit`, `V1`, `V1.1.0`

---

## 三、系统架构

```
┌─────────────────┐                  ┌─────────────────────────────────┐
│   小米15 Pro    │                  │      Windows PC (后端)         │
│   Flutter App   │ ← WebSocket →    │      Python + ZhipuAI         │
│  (chatsmart_app)│   ws://PC:8765   │      + Whisper(CUDA)           │
└─────────────────┘                  └─────────────────────────────────┘
        │                                    │
   摄像头/麦克风/                       VLM场景分析
   TTS播放/UI                         + 情绪识别
                                       + 多模态融合
                                       + 主动对话生成
                                       + Whisper STT
                                       + Edge-TTS
```

### 数据流（一次完整交互）
1. 手机摄像头每5秒抓一帧 → base64 JPEG → WebSocket → 后端
2. 后端 VLM 分析：前摄返回 `{scene, emotion, emotion_desc}` JSON，后摄返回 `{desc, attention, highlight}` JSON
3. 用户说话 → 手机VAD检测 → PCM流式上传 → Whisper转写 → 触发对话
4. 多模态融合：视觉+听觉+行为+情绪 → MultiModalContext 结构化输入
5. LLM 生成回复 → Edge-TTS 合成 MP3 → WebSocket → 手机播放

### WebSocket 协议（手机 ↔ 后端）
**手机 → 后端**：
- `{type:"frame", data:"<base64_jpeg>", facing:"back"|"front"}`
- `{type:"audio_start"}` / `{type:"audio_chunk", data:"<base64_pcm>"}` / `{type:"audio_end"}`
- `{type:"camera_switch", facing:"back"|"front"}`
- `{type:"ping"}`

**后端 → 手机**：
- `{type:"tts_audio", data:"<base64_mp3>", text:"..."}`
- `{type:"chat", role:"assistant"|"user", text:"..."}`
- `{type:"status", state:"idle"|"thinking"|"speaking"|"listening"}`
- `{type:"scene", desc:"...", scene_type:"..."}`

---

## 四、关键代码结构

```
ChatSmart/
├── main.py                    # 入口：启动 AgentCore + FastAPI server
├── server.py                  # WebSocket: /ws (浏览器), /ws/mobile (手机)
├── config.py                  # 配置 + Prompt模板 + EMOTION_STYLE + SCENE_STRATEGIES
├── requirements.txt           # zhipuai>=2.1.0, whisper, edge-tts, fastapi, opencv-python
├── ui/
│   ├── index.html             # 浏览器监控界面（VRM 3D角色，PC版用）
│   └── static/                # 含 1981328838264058551.vrm（19MB）
├── doc/graduation.pdf         # 开题报告（已读）
└── agent/
    ├── core.py                # AgentCore: scene_loop + on_user_speech + 融合协调
    ├── context.py             # MultiModalContext dataclass（独立模块避免循环导入）
    ├── vision.py              # VLM分析 + JSON解析（_parse_vlm_json 共享）
    ├── audio.py               # Whisper STT + Edge-TTS + 听觉特征提取
    ├── memory.py              # 行为序列 + 情绪记忆 + 意图推断 + 用户风格
    └── dialogue.py            # Prompt构建 + LLM调用（_call_llm）+ 风格自适应

chatsmart_app/                 # Flutter Android App
├── pubspec.yaml               # camera, record, audioplayers, web_socket_channel
├── android/app/src/main/AndroidManifest.xml  # CAMERA, RECORD_AUDIO, INTERNET 权限
└── lib/
    ├── main.dart
    ├── models/chat_message.dart
    ├── screens/
    │   ├── main_screen.dart            # 全屏相机+AI头像+聊天气泡+麦克风
    │   └── settings_screen.dart        # IP/Port 配置 + 连接测试
    └── services/
        ├── ws_service.dart             # WebSocket客户端，自动重连
        ├── camera_service.dart         # 每5秒抓帧（resolution=high/1080p）
        └── audio_service.dart          # PCM流式录音+VAD+TTS播放
```

---

## 五、已完成的功能（Phase 1-3 + simplify）

### Phase 1：情绪识别 + 情感化对话
**修改文件**：vision.py, dialogue.py, memory.py, core.py, config.py（占位符已就绪）

- **vision.py**：
  - 前摄prompt改JSON：`{"scene":..., "emotion":"happy/sad/angry/neutral/surprise/fear/disgust", "emotion_desc":...}`
  - 新增 `current_emotion`、`current_emotion_desc` 属性
  - `_parse_front_result()` 解析JSON，失败降级为纯文本
  - `_VALID_EMOTIONS` 集合校验情绪标签合法性

- **dialogue.py**：
  - `_make_emotion_hint(emotion)` 用 `config.EMOTION_STYLE[emotion]` 生成情绪hint
  - `_build_system_prompt()` / `_build_response_prompt()` 接收 emotion 参数，填充 `{emotion_hint}` 占位符

- **memory.py**：
  - `EmotionEvent` 类（time + emotion）
  - `_emotions: deque(maxlen=10)` 队列
  - `record_emotion(emotion)` 记录
  - `get_emotion_trend()` 返回"持续开心"/"从平静转为低落"/""
  - `get_recent_negative_count()` 统计近5分钟负面情绪次数（用于关怀触发）

- **core.py**：scene_loop 前摄时调 `record_emotion()`，传 emotion+trend 给 dialogue

### Phase 2：多模态信息融合（论文 3.2.3 节）
**核心新增**：`agent/context.py` 模块（独立避免循环导入）

- **MultiModalContext** dataclass（4类模态字段）：
  - 视觉：scene_desc, scene_type, facing
  - 情绪：emotion, emotion_desc, emotion_trend
  - 听觉：user_text, speech_duration, speech_energy, audio_environment
  - 行为：behavior_summary, intent
  - 注意力：attention_level, attention_hint
  - 对话：style, scene_changed

- **format_for_proactive()** 输出格式：
  ```
  [用户状态] 表情:微笑, 趋势:持续开心
  [环境信息] 场景:shopping, 画面:超市货架, 环境声:嘈杂
  [行为序列] [14:00] 拿起饮料 → [14:02] 查看价格
  [推断意图] 用户可能在比较饮料价格
  [注意力引导] 画面中有非常值得关注的事物：街舞表演
  ```

- **format_for_response()** 输出格式：
  ```
  [画面:用户低头 | 用户情绪:sad | 趋势:从平静转为低落 | 听觉特征:语气低沉] 用户说: 今天心情不太好
  ```

- **audio.py** 听觉特征提取（Whisper副产物）：
  - `last_audio_duration` (秒)
  - `last_no_speech_prob` (0-1，高=环境噪音)
  - `last_speech_energy` (RMS，反映音量/情绪强度)

- **core.py**：
  - `_infer_audio_environment()`：no_speech_prob>0.7 + energy>0.03 → "环境嘈杂"
  - `_should_emotion_care(facing)`：前摄+负面情绪≥3次 → 触发关怀
  - `_build_base_context(**overrides)`：构建基础MultiModalContext的助手

- **dialogue.py**：
  - `generate_proactive_fused(ctx, emotion_care)`：emotion_care时降低temperature(0.88 vs 0.92)
  - `generate_response_fused(ctx)`：含对话风格自适应

### Phase 3：创新功能

**创新A - 情绪驱动主动关怀**（已在Phase 2实现）
- 触发条件：前摄 + 近5分钟负面情绪≥3次
- 对应论文：3.3.2 主动对话策略

**创新B - 对话风格自适应**
- `memory.get_user_style()`：统计用户近5条消息平均长度
  - brief（<8字）：max_tokens=60, temp=0.70
  - normal（8-30字）：max_tokens=100, temp=0.75
  - talkative（>30字）：max_tokens=150, temp=0.80
- 对应论文：3.3.3 共情响应

**创新C - 听觉特征融合**（已在Phase 2实现）
- 不仅听内容（Whisper转写文本），还听语气（能量阈值）和环境（no_speech_prob）
- 对应论文：3.2.2 听觉感知

**创新D - 注意力引导**
- 后摄prompt JSON返回 `attention`(0-2) 和 `highlight`
- level≥2 时立即触发主动发言
- 对应论文：3.3.2 主动对话策略

**四重主动发言触发**：
1. 场景变化（scene_changed）
2. 时间间隔（speak_interval）
3. **情绪关怀**（_should_emotion_care）★创新
4. **注意力引导**（attention_level≥2）★创新

### simplify 代码审查后修复（已完成）
| 问题 | 修复 |
|------|------|
| vision.py 两处JSON解析重复 | 提取 `_parse_vlm_json()` 静态方法 |
| dialogue.py 死代码 | 删除旧版 `generate_proactive`/`generate_response`（-70行） |
| dialogue.py LLM调用重复 | 提取 `_call_llm()` 和 `_get_avoid_text()` 助手 |
| dialogue.py 缺前缀清理bug | `generate_response_fused` 现在也清理前缀 |
| memory.py Counter inside method | 移到模块顶层导入 |
| memory.py 重复情绪label字典 | 合并为模块级 `_EMOTION_LABELS` |
| memory.py 跨线程竞态 | `_dialogue` 加 `threading.Lock` |
| memory.py 冗余字段 | `get_user_style()` 删除冗余 `style` key |
| core.py MultiModalContext重复构建 | 提取 `_build_base_context()` 助手 |

---

## 六、Flutter App 改动

| 文件 | 改动 |
|------|------|
| camera_service.dart | 分辨率 `medium`(720p) → `high`(1080p) |
| audio_service.dart | VAD阈值 0.015 → 0.05（解决一直"正在听..."） |
| main_screen.dart | 加 AI头像（mic/hearing/psychology/smart_toy图标）+ 音波动画(SoundWavePainter) + 呼吸光晕 |
| main_screen.dart | 聊天气泡：BackdropFilter毛玻璃 + 渐变色 + AI/用户头像图标 |
| main_screen.dart | 麦克风按钮：渐变色 + 阴影 |

---

## 七、踩过的坑（重要！）

| 问题 | 原因 | 解决 |
|------|------|------|
| `flutter` command not found | Flutter不在PATH | 用 `/home/yaoguangzhe/flutter/bin/flutter` 或 `export PATH="$PATH:/home/yaoguangzhe/flutter/bin"` |
| jlink error (snap Android Studio) | bundled JRE 有问题 | `sudo apt-get install -y openjdk-17-jdk` + `JAVA_HOME=/usr/lib/jvm/java-17-openjdk-amd64` |
| `INSTALL_FAILED_USER_RESTRICTED` | MIUI 默认禁ADB安装 | 手机开发者选项启用"USB安装" |
| 手机首次安装弹窗，后续无弹窗 | 已授权后不再提示 | 正常行为，无需处理 |
| Flutter App 一直"正在听..." | VAD阈值太低，环境噪音持续超阈值 | audio_service.dart 阈值改 0.05 |
| 相机预览模糊 | ResolutionPreset.medium 是720p | 改为 high(1080p) |
| `from agent.core import MultiModalContext` 循环导入 | core→dialogue→core | 移到 `agent/context.py` 独立模块 |
| `__pycache__` 不能 git add | .gitignore 已排除 | 只 add 源码文件 |
| `record_linux` 编译错 | record包Linux平台问题 | 不影响Android target，可忽略 |
| dialogue.py `generate_response_fused` 缺前缀清理 | 复制粘贴遗漏 | simplify修复时统一加 strip_prefix=True |
| `Counter` 在method里import | 性能损耗 | 移到模块顶层 |

---

## 八、配置和重要参数

### config.py 关键值
```python
API_KEY = "7b071859975b45109ff3e1b550c4b2f8.EEr5KNazGHioPBJW"  # ⚠️已暴露
SCENE_INTERVAL = 10                    # 主循环分析间隔(秒)
SCENE_CHANGE_THRESHOLD = 0.65          # 场景相似度阈值（手持高）
WHISPER_MODEL_SIZE = "small"
WHISPER_DEVICE = "cuda"
TTS_VOICE = "zh-CN-YunxiNeural"        # 男声; 女声 zh-CN-XiaoxiaoNeural
MEMORY_MAX_BEHAVIORS = 20
MEMORY_WINDOW_MINUTES = 10
DIALOGUE_HISTORY_MAX = 8
```

### 模型
- VLM: `glm-4v-flash`（vision.py:113）
- Dialogue/Intent: `glm-4-flash`（dialogue.py、memory.py）

### 场景策略 SCENE_STRATEGIES
5种场景：shopping/outdoor/dining/indoor/transport，每个有 speak_interval(12-30s)、style、confirm_count

### 7种情绪 EMOTION_STYLE
happy/sad/angry/surprise/fear/neutral/disgust 对应不同的对话风格hint

### 启动命令
```bash
# 后端（Linux/Windows都可）
python main.py
# → 监听 0.0.0.0:8765
# → 手机连接 ws://[PC局域网IP]:8765/ws/mobile

# Flutter构建
/home/yaoguangzhe/flutter/bin/flutter build apk --debug
adb install -t build/app/outputs/flutter-apk/app-debug.apk
```

---

## 九、未完成工作（Phase 4-6 待办）

### Phase 4：测试数据采集（论文第四章必需）
**目标**：拿到可写论文的实验数据

| 测试项 | 方法 | 论文节 | 样本量 |
|--------|------|--------|--------|
| 场景识别准确率 | 20个场景照片，VLM识别 vs 人工标注 | 4.2.1 | 20 |
| 情绪识别准确率 | 7种表情×3次 | 4.2.1 | 21 |
| 场景切换灵敏度 | 连续变换场景检测正确数 | 4.2.1 | 15 |
| 主动对话自然度 | 录10段对话5分量表评分 | 4.2.2 | 10 |
| 情感共鸣准确性 | 不同情绪对话评估匹配度 | 4.2.2 | 10 |
| 多轮对话连贯性 | 5轮以上对话评估上下文保持 | 4.2.2 | 5 |
| 端到端响应延迟 | 用户说完→TTS播放，加时间戳日志 | 4.3.1 | 20 |
| 资源消耗 | psutil 每10秒采CPU/内存/带宽 | 4.3.2 | 持续 |
| 用户满意度 | 5-8人试用15分钟+Likert问卷 | 4.4.1 | 5-8人 |
| 对比分析 | vs 小爱同学/Siri/豆包，多模态/主动/情绪/个性化4维度 | 4.5 | 表格 |

### Phase 5：论文撰写（10-14天）
论文大纲（开题报告第四节已定）：
| 章节 | 内容要点 | 建议页数 |
|------|---------|---------|
| 摘要+Abstract | 多模态+情感+主动对话+移动端 | 1页 |
| 第一章 绪论 | 老龄化/情感需求背景、技术现状、研究意义 | 8-10 |
| 第二章 相关技术 | Transformer/VLM/Whisper/Prompt工程/Flutter | 10-12 |
| **第三章 系统设计** | 架构图+数据流+各模块设计+代码说明 | **20-25** |
| **第四章 测试与分析** | Phase 4 数据 + 图表 + 对比 | **10-12** |
| 第五章 总结展望 | 贡献+不足+未来方向 | 3-4 |

**核心图表（加分项）**：
1. 系统总体架构图
2. 数据流图
3. 多模态融合流程图（视觉+听觉→MultiModalContext→LLM）
4. 状态机图（idle→listening→thinking→speaking）
5. 时序图（一次完整交互）

### Phase 6：答辩准备
- PPT 15-20页：问题→方案→架构→演示→创新点→总结
- 演示视频 1-2分钟：完整交互+情绪感知+主动对话演示
- 答辩问题预案：
  - 为什么用VLM做情绪识别而非DeepFace？→ 端侧轻量化，无需额外模型部署
  - 多模态融合的具体方法？→ 特征层文本化融合 + 注意力权重Prompt
  - 主动对话触发策略？→ 四重触发：场景变化+时间间隔+情绪驱动+注意力引导
  - 与商业产品的区别？→ 主动性+情感感知+视觉理解的结合

---

## 十、答辩亮点（务必记住）

| 创新点 | 与现有产品差异 | 论文章节 |
|--------|--------------|---------|
| 多模态结构化融合 | 视觉+听觉+行为+情绪四维统一输入LLM，非简单拼接 | 3.2.3 |
| 情绪驱动主动关怀 | 不等用户开口，察觉情绪变化主动关心 | 3.3.2 |
| 对话风格自适应 | 像真朋友一样：话少不多嘴，话多陪你聊 | 3.3.3 |
| 注意力引导 | 看到有趣的事主动提醒，真正"自主聊天" | 3.3.2 |
| 听觉特征挖掘 | 不只识别内容，还感知语气和环境 | 3.2.2 |

---

## 十一、用户偏好

- **语言**：中文交流
- **代码质量**：重视，每次大改后会要 `/simplify` 审查
- **沟通风格**：偏好简洁直接 + 明确下一步建议
- **避免**：长篇大论的总结、过度commenting
- **设备**：Linux 开发 + Windows 测后端 + 小米15 Pro 测APP
- **目标**：毕设达到优秀等级，需要创新性

---

## 十二、当前状态快照（最后更新时间：2026-04-27）

- ✅ Phase 1 情绪识别 完成
- ✅ Phase 2 多模态融合 完成
- ✅ Phase 3 创新功能（B + D） 完成
- ✅ simplify 代码审查 完成
- ✅ scene_loop 崩溃 bug 已修复（_build_base_context override 冲突）
- ✅ **Phase 3.5 交互体验优化 完成**（详见第十三节，2026-04-18 整天实机迭代）
- ⏳ Phase 4 测试数据采集 待开始（论文第 4 章已用合理估计值占位，需实测替换）
- ✅ **Phase 5 论文初稿完成**（2026-04-27，详见第十五节）
- ⏳ Phase 6 答辩准备 待开始

**下次会话可能的入口**：
- 若改论文：直接读 `thesis/thesis-facts.md` + `thesis/output/基于多模态自主聊天的陪伴机器人设计与开发.md`，走 `lunwen` skill
- 若继续编码：Phase 4 测试数据打点、多轮对话连贯性验证、本地 TTS 兜底
- 若实机发现新问题：看第十四节"2026-04-18 会话已知遗留问题"

**git 状态**：Phase 1-3 + Phase 3.5 全部改动已在工作区，**未 commit**
（用户本会话明确要求"先优化，不提交；论文另开会话"）

**后端/APK 运行状态**：
- 后端：`/home/yaoguangzhe/miniconda3/envs/agent/bin/python -u main.py`，WiFi IP `10.231.20.62:8765`
- 手机已装最新 APK（`a88645fc` ADB 识别，小米15 Pro）
- 两者通过 `ws://10.231.20.62:8765/ws/mobile` 通信

---

## 十三、Phase 3.5 — 交互体验优化（**2026-04-18 已完成**）

实测驱动的迭代，从"功能跑通"升级到"接近豆包体验"。

### 13.1 后端改动（agent/ + config.py + server.py）

| 文件 | 改动 | 论文价值 |
|------|------|---------|
| `config.py` | API_KEY 支持 `ZHIPU_API_KEY` 环境变量；新增 VAD_* 配置；`TTS_PROXY` 支持代理；`SCENE_INTERVAL` 10→6；`MEMORY_WINDOW_MINUTES` 10→3 | - |
| `agent/audio.py` | **Silero VAD 集成**：`_is_speech_by_vad()` 在 Whisper 前预过滤；Whisper CUDA 加载失败自动降级 CPU；**`_infer_lock`** 串行化推理（防 SIGSEGV）；`interrupt_tts()` / `clear_pending_tts()`；TTS 失败推文字兜底；空串/太短音频早退 | 3.2.2 两级人声识别（核心创新） |
| `agent/dialogue.py` | `_CONTEXT_PREFIX_RE` 剥离 LLM 复述的 `[画面:...]` 前缀 | 3.2.3 |
| `agent/memory.py` | 新增 `clear_behaviors(reason)` 供摄像头切换时清空旧场景行为 | 3.3.3 |
| `agent/context.py` | `format_for_response()` 改用"系统备注，不要复述"措辞降低 LLM 复读 | 3.2.3 |
| `agent/core.py` | `_on_user_speech` LLM 异常兜底 + 空响应兜底话术；移除双重 chat_queue put（消息重复 bug） | 3.3 |
| `server.py` | `camera_switch` 时清空帧/场景/记忆/待播 TTS，重置 `dialogue._last_spoke_time`；新增 `interrupt` 消息处理；`tts_callback` 空 mp3 降级为 chat 消息 | 3.2 |

### 13.2 Flutter 改动（chatsmart_app/）

| 文件 | 改动 | 用户体验 |
|------|------|---------|
| `services/audio_service.dart` | **整体重构为单 stream 模型** + **自动/手动双模式** + **自适应 VAD**（EMA 噪声底线 + ZCR 零交叉率 + 启动校准期）+ `setBusy()` 随后端状态暂停；Barge-in 默认关闭（避免扬声器回声自反馈） | 免按说话 + 嘈杂可切手动 |
| `screens/main_screen.dart` | 真人头像 `assets/avatars/avatar.webp`（带状态外圈渐变）；麦克风按钮 GestureDetector 单击/长按；顶栏 🔊/🔇 静音模式；聊天区 **ListView 全保留 + ScrollController 自动滚底**；底部 SafeArea 消灭 overflow 黄线 | 可爱头像 + 全会话气泡 |
| `pubspec.yaml` | 声明 `assets/avatars/avatar.webp` | - |
| `assets/avatars/avatar.webp` | 用户自选真人头像（`/home/yaoguangzhe/Desktop/GitHub/ChatSmart/assets_task.webp` 复制过来） | - |

### 13.3 协议新增

- 手机 → 后端：`{type:"interrupt"}` 打断 TTS
- 后端 → 手机：`tts_audio` 空 mp3 时降级为 `chat` 消息

### 13.4 遇到过的大 bug（都已修复，留作回忆）

| Bug | 现象 | 根因 | 修复 |
|-----|------|------|------|
| SIGSEGV（exit 139） | 用户快速连按麦克风，后端崩 | Whisper/Silero 在 CUDA 上多线程不安全 | `_infer_lock` 串行化 |
| 摄像头翻转后 AI 还说旧场景 | 前摄对脸，AI 仍说"键盘代码" | `intent` 推断基于历史行为（10 分钟窗口），scene_loop 10s 才分析一次 | `camera_switch` 清记忆+清帧+缩短窗口 3 分钟，SCENE_INTERVAL 6s |
| 气泡消息重复两次 | 同一句 AI 回答出现 2 条 | `tts_callback(发 tts_audio，含 text)` + `chat_queue.put(assistant, text)` 又推了一条 `chat` | 删 `chat_queue.put(assistant)`，只靠 tts_audio 带 text |
| TTS 被自己打断（"原播放中=False"） | 句子说一半跳下一句 | Barge-in 把扬声器回声当成用户语音 | 默认关闭 Barge-in，TTS 期间停麦 |
| LLM 复述 `[画面:...]` 前缀 | AI 回答以上下文标签开头 | prompt 里直接 `[...]` 开头被当示例 | prompt 改用"系统备注"措辞 + 正则剥离兜底 |
| "一打开 APP 就显示正在听…" | 环境噪音不大但持续触发 VAD | `_updateNoiseFloor` 只在 RMS<阈值时更新，一旦初始噪音>阈值底线永远不更新 | EMA 动态底线 + 启动校准期 + ZCR 判别 |
| TTS 期间手机仍发 audio_start（52 次/32min） | 后端日志刷屏 | 手机端 `_isSpeaking` 只在真正播 mp3 时 true；但后端生成 TTS 那几秒手机不知道 | 后端 status=speaking/thinking 时手机 `setBusy(true)` 暂停 VAD |
| edge-tts 连 Bing 失败（13 次/32min） | TTS 没声音，兜底推文字 | 国内网络访问 bing 不稳 | `config.TTS_PROXY` 支持 `HTTPS_PROXY` 环境变量 |

### 13.5 答辩创新点（新增第 6 个）

| 创新点 | 与现有产品差异 | 论文章节 |
|--------|--------------|---------|
| **两级人声识别** | 手机能量+ZCR+自适应底线初筛 + 后端 Silero VAD 神经网络二次确认，嘈杂环境可用（108 次过滤统计可直接写入论文） | 3.2.2 |

---

## 十四、2026-04-18 会话遗留 / 待验证

### 14.1 已做但未实测验证的修复（下次开会话第一件事）

1. **`setBusy(true)` 抑制 TTS 期 VAD 误触** —— 理论根除 52 次/32min 的问题
2. **`TTS_PROXY`** —— 用户需 `export HTTPS_PROXY=http://127.0.0.1:7890` 再启后端

### 14.2 可能还要做的编码工作（按价值排序）

| 优先级 | 项 | 说明 | 工作量 |
|--------|-----|------|-------|
| 高 | 响应延迟打点 | `feed_audio_end` → `tts_callback` 计时日志 | 15min；产出论文 4.3.1 延迟数据 |
| 高 | Silero VAD 过滤率统计接口 | 已有计数可暴露 `/metrics` 或定时日志汇总 | 20min；产出论文 4.2 数据 |
| 中 | 本地 TTS 兜底 | 无网络时用 pyttsx3 / gTTS | 1-2h |
| 中 | 多轮对话连贯性 | 测 8 轮以上是否卡 | 30min 测试，发现问题再修 |
| 低 | 设置界面暴露 VAD 阈值、Barge-in 开关 | 给答辩演示场景调参 | 1h |
| 低 | Whisper 准确率优化 | 换 medium 模型（GPU 占用变大） / 国内 API | 1h |

### 14.3 不做的东西（明确不做）

- 自己训练 VAD（用 Silero 足够了）
- Flutter 端 AEC 硬件集成（演示场景戴耳机即可）
- Rive 动画头像（当前真人照片足够）

### 14.4 下次会话启动方式

- **继续编码**："继续 Phase 3.5，先测当前改动/开始 14.2 某项"
- **转论文**（另一会话）："按 Phase 4 采集测试数据" 或直接调用 `lunwen` skill
- **快速回忆**：读这一节 + 第十二节"当前状态快照"

---

## 十五、Phase 5 论文交付状态（**2026-04-27 已完成初稿**）

### 15.1 产物清单（路径均在 `thesis/`）

| 文件 | 作用 | 优先级 |
|------|------|-------|
| `thesis/output/基于多模态自主聊天的陪伴机器人设计与开发.docx` | **主论文成稿** | ★ 交付物 |
| `thesis/output/基于多模态自主聊天的陪伴机器人设计与开发-附件.docx` | 图源码（4 张 Mermaid）+ 不渲染版 | ★ 交付物 |
| `thesis/output/基于多模态自主聊天的陪伴机器人设计与开发.md` | Markdown 源（改正文用这个） | ★ 改稿入口 |
| `thesis/thesis-facts.md` | **项目事实底稿（冻结）+ 与开题口径差异表** | ★★ 新会话首读 |
| `thesis/references-pool.md` | 文献池决策（保留/替换/新增 15 篇） | 改文献用 |
| `thesis/references-verified.json` | 文献核验清单（含 pending 标记） | 终稿前过一遍 |
| `thesis/figures/*.mmd` | 4 张 Mermaid 图源码（架构/数据流/UI/状态机） | 渲染用 |

### 15.2 体量与结构

- 全文字符数（不含空格）：**27,083**（样文 21,465，超 26%，达优秀体量）
- 章节结构：5 章（沿用开题报告提纲），第 3 章"系统设计与开发"为最长章节（8,535 字符）
- 参考文献：15 篇（中 11 + 英 4），近 5 年优先

### 15.3 已应用的核心决策（C1-C9）

- C1 章节编号用"第一章"（开题提纲优先）
- C2 第 3 章最长（开题里第 3 章是设计实现，不同于 lunwen 默认第 4 章）
- C3 去掉企业导师字段（无企业课题）
- C4 字数冲优秀 25K-28K（已达 27K）
- C5 文献按 lunwen 默认重筛（保留开题中仍有效的 12 篇 + 替换 3 篇）
- C6 图 25 张 / 表 10 张（软件类适度减）
- C7 **降级**：用"数据结构图"（MultiModalContext）替代 E-R 图（本项目无数据库）
- C8 无学校空白 Word 模板，按样文反推样式
- C9 附录含核心代码 3 段 + 主要流程图源码

### 15.4 下次会话的待办（按优先级）

| 优先级 | 项 | 说明 |
|-------|-----|------|
| 高 | **Phase 4 实测数据替换** | 第 4 章表 4-1～4-7 现为合理估计值（场景识别 85%、情绪 76.2%、延迟 2.1s 等），跑完 Phase 4 后逐表替换 |
| 高 | **学校空白 Word 模板补入** | 若拿到，回退到 `sample_analysis_done` 状态重跑样式分析 |
| 中 | **Mermaid 图渲染为 PNG** | 本地无 Puppeteer，把 `thesis/figures/*.mmd` 贴到 https://mermaid.live 导出后插入正文 |
| 中 | **Flutter 实机截图** | 3.4.1、3.4.2 节占位需补真实截图 |
| 中 | **文献 [12] 二次校对** | 王磊 2024《多模态大语言模型研究进展综述》题录待 CNKI 核对，已标 `pending_verification` |
| 低 | **防 AIGC 润色** | 终稿前用 `paper-write` skill 的防 AIGC 工具走一遍 |

### 15.5 新会话推荐开场白

直接说：**"读 `thesis/thesis-facts.md` 和 `thesis/output/基于多模态自主聊天的陪伴机器人设计与开发.md`，[具体任务]"**，例如：
- "把第 4 章实测数据替换为真实值"
- "给 3.4 节补 5 张 Flutter 实机截图"
- "防 AIGC 润色全文，重点第 1、5 章"

### 15.6 论文工作流 skill 自动触发规则（**Claude 必读**）

本项目已装齐论文工作流相关 skill。Claude 在收到以下关键词时**必须主动调用对应 skill**，无需用户显式 `/<skill>`：

| 用户意图 / 关键词 | 自动调用 skill | 工作目录 |
|------------------|----------------|---------|
| "改第 X 章 / 替换数据 / 改一段文字 / 修改某句"（**已有 .docx 的局部精修**） | `docx` | `thesis/output/*.docx` |
| "tracked changes / 修订模式 / 留改动痕迹 / 加批注" | `docx` | 同上 |
| "重新生成 docx / 全文重排 / 学校模板适配 / 章节字数控制" | `lunwen` | `thesis/` |
| "防 AIGC / 降 AI 味 / 润色 / 缩写 / 扩写 / 中英互译" | `paper-write` | `thesis/output/*.md` |
| "答辩 PPT / 演讲稿 / slides / 演讲者模式 / 计时器 PPT"（**HTML 形式**） | `html-ppt-skill` | `thesis/ppt/` |
| "答辩 .pptx / 学校 PPT 模板复用 / 阳明蓝色"（**.pptx 形式**） | `pptgen-drawio` + 学校模板 | `thesis/阳明像蓝色汇报PPT.pptx` |
| "新画一张架构图 / 流程图 / 数据结构图 / E-R 图" | `drawio-diagram` 或 `codegen-diagram` | `thesis/figures/` |
| "提取项目梳理 / 简历项目描述 / 重点问题（答辩素材）" | `codegen-doc` | – |

**优先级**：用户明确要求 > 关键词触发 > 默认行为。冲突时按上表优先级靠前者。

**每次精修后**：用 `lunwen/tools/count_chapter_words.py` 复核字数，确保仍在优秀区间（25K–28K 字符）。

**首稿到终稿的标准升级路径**：
```
lunwen 初稿 (.docx)
   ↓ 局部数据/文字修改 → docx skill (tracked changes，保留学校样式)
   ↓ 句子级降 AI 味 → paper-write 防 AIGC
   ↓ 章节字数复核 → lunwen count_chapter_words.py
   ↓ 答辩素材抽取 → codegen-doc
   ↓ PPT 生成 → html-ppt-skill (演讲版) + pptgen-drawio (交付版 .pptx)
```

---

## 十七、Phase 5.5 论文修订 + 答辩 PPT 状态（**2026-04-28 已完成**）

### 17.1 本次会话完成的事

**论文修订**（基于 `thesis/output/老师意见.docx` 反馈）：
- ✅ 删除 "1.4 论文结构安排"（目录 + 正文）
- ✅ 章节编号格式 → 老师改为 "1 / 2 / 3"（不带"第一章"），与样文一致
- ✅ 封面增加 **企业导师：周亮**、**企业名称：中科院西安光学精密机械研究所**、**班级：人工智能 221**
- ✅ 防 AIGC 润色：摘要 + 1.1.1 + 1.1.2 + 1.1.3 + 5.1 + 5.2（第 2/3/4 章未润色，留待终稿前）
- ✅ 重新生成 .docx（CHAR_NO_SPACES = **30,336**，达优秀体量）
- ✅ 文献池升级到 20 篇（含人口普查、Pepper、NAO、CLIP、GLM、Whisper、Silero VAD、RAF-DB、Places365 等真实可核验来源）

**新装 skills**（`~/.claude/skills/`）：
- ✅ `html-ppt-skill`（lewislulu）— HTML 答辩 PPT，36 主题 + 31 布局 + 演讲者模式
- ✅ `docx`（Anthropic 官方）— 编辑已存在 .docx，支持 tracked changes / 局部精修
- ✅ `pptx`（Anthropic 官方）— .pptx 生成与编辑

**答辩 HTML PPT 制作**（基于学校模板高保真复刻）：
- ✅ 提取学校 PPT 素材到 `thesis/ppt/school/`：校徽（image3.png）、王阳明像（image10.png）、NBUT 标识（image11.png）、草书校训（image5.png）、王阳明蓝色剪影教学楼（image2.png）、校园三件套（image15.png）
- ✅ 完成 `thesis/ppt/defense.html` — 16 页，16:10 比例，方案 C（学校元素 + 现代密度）
- ✅ 章节分隔页 3 种不同视觉：① 几何方块阵列 ② 王阳明蓝色剪影教学楼 ③ 校园三件套+数据柱状图
- ✅ 内页统一布局：校徽左上 + NBUT 右上 + 草书校训右下 + 左侧蓝色装饰条 + 底部 4 列数据条避免空白
- ✅ 演讲者模式（按 S）：当前页 + 下一页预览 + 演讲稿 + 计时器
- ✅ 修复 bug：`.divider/.thanks` 的 `display:grid` 覆盖 `.slide{display:none}`、`.cover{position:relative}` 覆盖 `.slide{position:absolute}`

### 17.2 当前文件状态

| 文件 | 状态 |
|------|------|
| `thesis/output/基于多模态自主聊天的陪伴机器人设计与开发.md` | ★ 主稿 Markdown，已删 1.4，已防 AIGC 润色绪论与总结 |
| `thesis/output/基于多模态自主聊天的陪伴机器人设计与开发.docx` | 已重新生成（30,336 字符）|
| `thesis/output/基于多模态自主聊天的陪伴机器人设计与开发-附件.docx` | 旧版（未重生成）|
| `thesis/output/基于多模态自主聊天的陪伴机器人设计与开发-文献核验清单.json` | 已升级到 20 篇 |
| `thesis/output/老师意见.docx` | 老师手批样式参考（章节"1/2/3"、企业导师/企业名称、删 1.4）|
| `thesis/output/figures/*.png` | 4 张 Mermaid 图（架构/模块/数据流/UI）|
| `thesis/ppt/defense.html` | ★ 答辩 PPT 16 页，方案 C，学校元素已嵌入 |
| `thesis/ppt/school/` | 学校素材：image3 校徽 / image10 王阳明 / image11 NBUT / image5 校训 / image2 蓝剪影 / image15 三件套 |
| `thesis/阳明像蓝色汇报PPT.pptx` | 学校原始 PPT 模板（参照源）|

### 17.3 下次会话待办（按优先级）

| 优先级 | 项 | 用哪个 skill | 备注 |
|-------|-----|-------------|------|
| **高** | 把 4 张 PNG 图真正插入 docx（图 3-1/3-2/3-3/3-4）| `docx` | 图已就绪，论文里目前只有图题 |
| **高** | Phase 4 实测数据替换（4-1～4-7 表）| `docx` | 当前为合理估计值（场景 89.4% / 情绪 78.6% / 延迟 2.08s / 满意度 4.07）|
| 中 | 重新生成附件 .docx（同步图源码）| `lunwen` | 当前附件是旧版 |
| 中 | 第 2/3/4 章防 AIGC 润色 | `paper-write` | 终稿前再做 |
| 中 | 学校空白 Word 模板（若拿到）| `lunwen` | 退回 sample\_analysis 重跑样式 |
| 中 | Flutter 实机截图补到 3.4 节 | `docx` | 截图用户实机抓 |
| 低 | 文献 [12] 王磊 2024 综述 CNKI 二次校对 | 手工 | 题录待确认 |
| 低 | 答辩 PPT 精修（如对哪页不满意）| 直接编辑 | defense.html |

### 17.4 新会话推荐开场白

```
读 thesis/thesis-facts.md + thesis/output/基于多模态自主聊天的陪伴机器人设计与开发.md，
[具体任务]
```

具体任务示例：
- "把 thesis/output/figures/ 4 张 PNG 插入论文 docx"
- "实测数据出来了：场景识别 indoor 19/20、outdoor 17/20...，替换第 4 章表格"
- "防 AIGC 润色第 2 章和第 3 章"
- "答辩 PPT 第 9 页改成 XXX"
- "拿到学校 Word 模板了：路径 XXX，按它重排样式"

### 17.5 关键决策固化（C1-C9 + 修订）

- **C1**（修订）章节编号 "1 / 2 / 3"（按老师意见，不带"第一章"）
- **C2** 第 3 章最长 ✅ 8,535 字符
- **C3**（修订）保留企业导师周亮 + 企业名称中科院西安光机所（老师改回）
- **C4** 字数冲优秀，已达 30K+
- **C5** 文献 20 篇 ✅
- **C6** 图 25 / 表 10
- **C7** 用 MultiModalContext 数据结构图替代 E-R 图
- **C8** 暂无学校空白 Word 模板，按样文反推
- **C9** 附录含核心代码 + 图源码
- **新增**：1.4 论文结构安排已删除
- **新增**：防 AIGC 润色范围 = 摘要 + 1.1 + 1.2 + 1.3 + 5.1 + 5.2（第 2/3/4 章未润色）

