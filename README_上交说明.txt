AIDramaEngine 上交说明

本交付包是脱敏版本。

当前样片路径：
AIDramaEngine/assets/video/real_test_drama_60s_v1.mp4

质量报告：
AIDramaEngine/assets/reports/latest_report.json

剧本：
AIDramaEngine/assets/reports/latest_script.json

交付说明：
AIDramaEngine/docs/DELIVERY_SUMMARY.md

当前质量等级：
内部试投 / 可运行 Demo，不是平台可发。

复现运行需要：
- Python 虚拟环境
- DeepSeek API key
- Kling API key
- 本地 ComfyUI
- Juggernaut XL checkpoint 放入 ComfyUI models/checkpoints

使用方式：
- 将 AIDramaEngine/.env.example 复制为 AIDramaEngine/.env
- 在 .env 中填入自己的 DeepSeek 和 Kling key
- 按 AIDramaEngine/docs/DELIVERY_SUMMARY.md 中的命令复现

本包不包含真实 API key、不包含虚拟环境、不包含大模型文件。
