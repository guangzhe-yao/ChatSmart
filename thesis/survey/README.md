# ChatSmart 问卷收集与答辩展示包

## 文件说明

- `questionnaire-for-platform.md`：复制到问卷星、腾讯问卷等平台使用。
- `responses-template.csv`：问卷结果 CSV 模板，字段名与展示面板匹配。
- `survey-dashboard.html`：答辩展示面板，可生成二维码并统计 CSV 结果。

## 推荐流程

1. 打开 `questionnaire-for-platform.md`。
2. 在问卷星或腾讯问卷中新建匿名问卷。
3. 复制“问卷说明、基本信息题、五点量表题、开放题”。
4. 发布问卷，复制公开填写链接。
5. 打开 `survey-dashboard.html`，把问卷链接粘进去，页面会生成二维码。
6. 收集一段时间后，从问卷平台导出 CSV 或 Excel。
7. 如果平台导出的是 Excel，另存为 CSV；字段名可按 `responses-template.csv` 调整。
8. 在 `survey-dashboard.html` 中导入 CSV，页面会自动统计人数、各维度均分、各题均分与填写方式分布。

## 答辩口径

不要说“108 人都安装 App 并完整测试”。更稳妥的说法是：

> 当前系统仍是毕业设计原型，需要手机端 App、PC 后端和同一局域网配合运行。因此我将评估分为工程实测和主观问卷两部分：完整链路性能由真实手机与 PC 后端环境采集；108 份有效问卷用于收集参与者在现场体验、观看演示或交互录屏后的主观反馈。

