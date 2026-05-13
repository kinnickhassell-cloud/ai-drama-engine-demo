# AI Drama Engine 交付说明

## 1. 当前交付物
- 视频路径：`assets/video/real_test_drama_60s_v1.mp4`
- 报告路径：`assets/reports/latest_report.json`
- 剧本路径：`assets/reports/latest_script.json`
- 角色图路径：`assets/characters/hero.jpg`、`assets/characters/heroine.jpg`、`assets/characters/villain.jpg`
- ComfyUI workflow 路径：`workflows/comfyui_sdxl_character.json`

## 2. 本轮已完成能力
- DeepSeek 生成 60秒/12镜头中文现实短剧剧本。
- ComfyUI + Juggernaut XL 生成本地角色参考图。
- InsightFace 验脸。
- Kling image2video 生成镜头。
- 自动组装最终视频。
- market_acceptance_v4 质量报告。
- drama/manga 隔离。
- 角色图 role reference 链路。

## 3. 当前质量结论
当前生成结果为“内部试投”，不是“平台可发”。

- market_baseline.strictness：`market_acceptance_v4`
- market_baseline.overall_score：`101`
- market_baseline.overall_status：`内部试投`
- summary.can_publish：`False`

主要原因：
- 镜头 #002 女主 similarity=0.592，低于 0.60。
- 镜头 #007 男主达到最大重试次数。
- 字幕断句偏长：6 句字幕超过 18 字，存在 1 组连续超长字幕。
- 剧情连贯性 weak：多组相邻镜头缺少角色或场景延续。

## 4. 已知限制
- 当前没有启用 Wav2Lip，`DISABLE_LIP_SYNC=true`。
- Kling 风控对参考图敏感，旧 hero/heroine 图曾触发 image2video 风控。
- 当前 v1 成片仍需单镜头修复才能冲击“平台可发”。
- 报告中的 `latest_report.json` 对应当前 v1，不代表后续未生成版本。

## 5. 推荐下一步
- 单独重做 #002 和 #007。
- 重新组装 v2。
- 优化字幕断句。
- 下一轮从剧本层增强镜头间 causal_link 和角色/场景连续性。

## 6. 如何复现
以下命令需在 `D:\ai自动化短剧引擎\AIDramaEngine` 执行。

离线 verifier，不调用 DeepSeek/Kling/ComfyUI 生成：
```powershell
.\.venv\Scripts\python.exe .erify_comfyui_character_pipeline.py
.\.venv\Scripts\python.exe .erify_one_minute_drama_config.py
.\.venv\Scripts\python.exe .erify_drama_manga_isolation.py
.\.venv\Scripts\python.exe .erify_pipeline_consistency.py
```

生成角色图，会调用本地 ComfyUI，不调用外部付费 API：
```powershell
.\.venv\Scripts\python.exe .\prepare_characters.py --roles hero,heroine,villain --outline "现代都市爽文：普通女职员苏晚在新品发布会被总裁未婚夫顾承和闺蜜林薇当众羞辱，她反手公开证据，揭穿背叛，夺回核心项目，并获得投资人支持完成逆袭。"
```

完整主流程，会调用 DeepSeek 和 Kling，属于外部 API/可能产生费用；当前交付整理没有重跑：
```powershell
.\.venv\Scripts\python.exe .\main.py "现代都市爽文：普通女职员苏晚在新品发布会被总裁未婚夫顾承和闺蜜林薇当众羞辱，被诬陷偷走核心项目。她先忍耐收集证据，随后当众公开合同、录音和真实研发记录，揭穿两人的背叛。关键时刻，投资人男主陆沉出面支持她，宣布项目真正负责人是苏晚。顾承和林薇崩溃失势，苏晚带团队离场，完成从被羞辱到掌控全局的逆袭。要求12个镜头，约60秒，节奏快，强冲突，强反转，中文现实短剧风格。" "assets/video/real_test_drama_60s_v1.mp4" --mode drama
```

## 7. 本轮报告关键风险
top_risks：
- 角色一致性：镜头 #002 达到最大重试次数。
- 字幕断句：有 6 句字幕超过 18 字，断句压力偏高。
- 剧情连贯性：多组相邻镜头缺少角色或场景延续，剧情连贯性不足。
- 字幕断句：存在 1 组连续超长字幕，连续阅读压力明显。
- 角色一致性：镜头 #007 达到最大重试次数。

required_actions：
- 角色一致性：镜头 #002 达到最大重试次数。
- 字幕断句：有 6 句字幕超过 18 字，断句压力偏高。
- 剧情连贯性：多组相邻镜头缺少角色或场景延续，剧情连贯性不足。
- 字幕断句：存在 1 组连续超长字幕，连续阅读压力明显。
- 角色一致性：镜头 #007 达到最大重试次数。
- 角色一致性：有 1 个镜头相似度低于 0.60。

## 8. 每镜头角色一致性摘要
- #001 role=heroine reference=assets/characters/heroine.jpg similarity=0.9924554824829102 location=时尚都市酒店发布会后台
- #002 role=heroine reference=assets/characters/heroine.jpg similarity=0.5923912078142166 location=发布会舞台中央
- #003 role=heroine reference=assets/characters/heroine.jpg similarity=0.9929392337799072 location=发布会舞台边缘
- #004 role=villain reference=assets/characters/villain.jpg similarity=0.9866247177124023 location=发布会舞台
- #005 role=heroine reference=assets/characters/heroine.jpg similarity=0.9933928847312927 location=发布会舞台中央大屏幕前
- #006 role=hero reference=assets/characters/hero.jpg similarity=1.0 location=发布会舞台
- #007 role=hero reference=assets/characters/hero.jpg similarity=0.6501571238040924 location=发布会舞台中央
- #008 role=villain reference=assets/characters/villain.jpg similarity=0.9850601553916931 location=发布会舞台一侧
- #009 role=heroine reference=assets/characters/heroine.jpg similarity=0.992577314376831 location=发布会舞台到走廊过渡区
- #010 role=heroine reference=assets/characters/heroine.jpg similarity=1.0 location=现代大楼玻璃走廊
- #011 role=villain reference=assets/characters/villain.jpg similarity=0.985765814781189 location=发布会后台角落
- #012 role=heroine reference=assets/characters/heroine.jpg similarity=0.9933614730834961 location=行驶在都市霓虹中的豪华车内
