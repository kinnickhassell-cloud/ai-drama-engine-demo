# AI 自动化短剧引擎 Demo

## 项目简介

这是一个用于演示 AI 自动化短剧生成链路的 Demo / 内部试投版本，不是平台可直接发布的成片系统。

当前版本已跑通以下能力：

- LLM 生成 60 秒 / 12 镜头中文现实短剧剧本
- ComfyUI + SDXL / Juggernaut XL 本地生成角色参考图
- InsightFace 验证角色脸部一致性
- Kling image2video 生成镜头
- 自动组装最终视频
- `market_acceptance_v4` 质量报告

## Demo 成果

- 样片：`AIDramaEngine/assets/video/real_test_drama_60s_v1.mp4`
- 剧本：`AIDramaEngine/assets/reports/latest_script.json`
- 报告：`AIDramaEngine/assets/reports/latest_report.json`
- 交付说明：`AIDramaEngine/docs/DELIVERY_SUMMARY.md`

当前样片质量等级为“内部试投”，不是“平台可发”。

## 项目结构

- `AIDramaEngine/core`
- `AIDramaEngine/modules`
- `AIDramaEngine/workflows`
- `AIDramaEngine/assets`
- `AIDramaEngine/docs`

## 环境要求

运行本 Demo 需要准备以下环境或依赖：

- Python 3.10+ 或项目实际兼容版本
- ComfyUI
- SDXL / Juggernaut XL checkpoint，需自行放入 `ComfyUI/models/checkpoints`
- DeepSeek API key
- Kling API key
- 可选：InsightFace / onnxruntime / opencv-python

项目内提供了 `AIDramaEngine/requirements.txt` 作为基础 Python 依赖参考。

## 配置方法

1. 复制 `AIDramaEngine/.env.example` 为 `AIDramaEngine/.env`
2. 填入你自己的 DeepSeek / Kling key
3. 不要提交 `.env`

## 运行方式

建议先进入项目目录：

```powershell
cd AIDramaEngine
```

1. 安装依赖

```powershell
python -m pip install -r requirements.txt
```

2. 生成角色图

```powershell
python prepare_characters.py --roles hero,heroine,villain --outline "现代都市爽文：普通女职员苏晚在新品发布会被总裁未婚夫顾承和闺蜜林薇当众羞辱，她反手公开证据，揭穿背叛，夺回核心项目，并获得投资人支持完成逆袭。"
```

3. 运行主流程

```powershell
python main.py "现代都市爽文：普通女职员苏晚在新品发布会被总裁未婚夫顾承和闺蜜林薇当众羞辱，被诬陷偷走核心项目。她先忍耐收集证据，随后当众公开合同、录音和真实研发记录，揭穿两人的背叛。关键时刻，投资人男主陆沉出面支持她，宣布项目真正负责人是苏晚。顾承和林薇崩溃失势，苏晚带团队离场，完成从被羞辱到掌控全局的逆袭。要求12个镜头，约60秒，节奏快，强冲突，强反转，中文现实短剧风格。" "assets/video/output.mp4" --mode drama
```

4. 离线验证

```powershell
python verify_comfyui_character_pipeline.py
python verify_one_minute_drama_config.py
python verify_drama_manga_isolation.py
python verify_pipeline_consistency.py
```

说明：

- `prepare_characters.py` 调用本地 ComfyUI
- `main.py` 会调用 DeepSeek / Kling 外部 API，可能产生费用
- verifier 脚本是离线检查

## 当前限制

- 当前样片是内部试投，不是平台可发版本
- `#002` similarity=`0.592`，角色一致性仍需优化
- `#007` 达到最大重试次数
- 字幕断句偏长
- 剧情连贯性 `weak`
- Wav2Lip 当前禁用

## 安全说明

- 本仓库不包含真实 API key
- 不包含 `.env`
- 不包含虚拟环境
- 不包含大模型文件
- 不包含 ComfyUI 安装目录
