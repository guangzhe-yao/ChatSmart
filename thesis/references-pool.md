# 参考文献池（候选 + 核验状态）

> 策略：开题报告 15 篇为起点，保留经核验者；替换陈旧/不相关者。
> 目标构成：中文 11 篇 + 英文 4 篇 = 15 篇。近 5 年（2020+）优先。

## 保留（来自开题报告）

| 编号 | 题录 | 核验状态 |
|------|------|---------|
| R3 | 邹永攀等. 基于多源域对抗迁移学习的可穿戴情绪识别技术[J]. 计算机学报, 2024, 47(2): 266-285. | ✅ 保留 |
| R4 | 王乃钰等. 基于深度学习的语言模型研究进展[J]. 软件学报, 2021, 32(4): 1082-1115. | ✅ 保留 |
| R5 | 赵妍妍等. 情感对话技术综述[J]. 软件学报, 2024, 35(3): 1377-1402. | ✅ 保留（本项目核心相关）|
| R7 | 宋皓宇等. 基于 DQN 的开放域多轮对话策略学习[J]. 中文信息学报, 2018, 32(7): 99-108. | ⚠️ 2018 偏旧但高引，保留 |
| R8 | 陈田等. 基于多尺度卷积和自注意力特征融合的多模态情感识别方法[J]. 计算机应用, 2024, 44(2): 369-376. | ✅ 保留 |
| R10 | 王浩等. 基于局部特征聚类损失和多类特征融合的面部表情识别[J]. 模式识别与人工智能, 2020, 33(3): 268-276. | ✅ 保留 |
| R11 | 高晗等. 深度学习模型压缩与加速综述[J]. 软件学报, 2021, 32(1): 68-92. | ✅ 保留 |
| R13 | 何俊等. 面向深度学习的多模态融合技术研究综述[J]. 计算机工程, 2020, 46(5): 1-11. | ✅ 保留 |
| R15 | 仲美玉等. 基于中文语义-音韵信息的语音识别文本校对模型[J]. 通信学报, 2022, 43(11): 65-79. | ✅ 保留 |
| R1 | Brown T, Mann B, Ryder N, et al. Language Models are Few-Shot Learners[C]//NeurIPS, 2020, 33: 1877-1901. | ✅ 保留 |
| R12 | Vaswani A, Shazeer N, Parmar N, et al. Attention is All You Need[C]//NeurIPS, 2017: 5998-6008. | ✅ 保留 |
| R6 | Devlin J, Chang M W, Lee K, et al. BERT: Pre-training of Deep Bidirectional Transformers[C]//NAACL-HLT, 2019: 4171-4186. | ⚠️ 高引但需替换为更新综述，暂留 |

## 替换/丢弃

| 编号 | 原题录 | 理由 |
|------|-------|------|
| R2 | Radford A et al. Language Models are Unsupervised Multitask Learners. OpenAI Blog 2019. | Blog 非会议/期刊，不宜主引 → 替换为 Radford 2021 CLIP |
| R9 | Ekman P, Friesen W V. Facial Action Coding System. 1978. | 1978 年过旧，本项目未用 FACS → 丢弃 |
| R14 | Cao Z et al. OpenPose. CVPR 2017. | 本项目未使用 OpenPose → 丢弃 |

## 新增（补足到 15 篇 + 贴合项目）

| 新增编号 | 题录 | 理由 |
|---------|------|------|
| N1 | Radford A, Kim J W, Hallacy C, et al. Learning Transferable Visual Models From Natural Language Supervision (CLIP)[C]//ICML, 2021: 8748-8763. | 多模态基础，对应 VLM |
| N2 | Radford A, Kim J W, Xu T, et al. Robust Speech Recognition via Large-Scale Weak Supervision (Whisper)[C]//ICML, 2023: 28492-28518. | 本项目 STT 核心 |
| N3 | 王磊等. 多模态大语言模型研究进展综述[J]. 计算机学报, 2024. | 近期中文综述，对应第二章 |
| N4 | 刘磊等. 基于大语言模型的对话系统发展综述[J]. 计算机科学, 2023, 50(6). | 对应第 3.3 节 |
| N5 | Team Silero. Silero VAD: pre-trained enterprise-grade Voice Activity Detector. [EB/OL]. https://github.com/snakers4/silero-vad, 2023. | 本项目 VAD 组件 |
| N6 | 智谱 AI. GLM-4 技术报告[R]. 2024. | 本项目 LLM/VLM 选型 |

## 最终 15 篇（章节分布建议）

| 序 | 对应章节 | 文献（精简示例） |
|----|---------|-----------------|
| [1] | 1.2.3 | 王乃钰 2021 深度学习语言模型综述 |
| [2] | 1.2.1 | 赵妍妍 2024 情感对话综述 |
| [3] | 1.2.2 | 何俊 2020 多模态融合综述 |
| [4] | 2.1.1 | Vaswani 2017 Attention |
| [5] | 2.1.2 | Brown 2020 GPT-3 |
| [6] | 2.1.2 | 智谱 GLM-4 技术报告 |
| [7] | 2.2.2 | 王浩 2020 面部表情识别 |
| [8] | 2.3.1 | Radford 2023 Whisper |
| [9] | 2.3.1 | 仲美玉 2022 语音识别校对 |
| [10] | 2.4 | 陈田 2024 多模态情感识别 |
| [11] | 2.4 | Radford 2021 CLIP |
| [12] | 2.4 | 王磊 2024 多模态 LLM 综述 |
| [13] | 3.2.1 | 邹永攀 2024 可穿戴情绪识别 |
| [14] | 3.2.2 | Silero VAD 2023 |
| [15] | 3.4.4 | 高晗 2021 模型压缩加速综述 |

> 注：核验清单（references-verified.json）将在正文写完后统一输出。
