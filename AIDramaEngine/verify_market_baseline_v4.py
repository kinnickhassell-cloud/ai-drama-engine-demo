import json
import os
from pathlib import Path

from modules.quality_reporter import ShotQualityRecord, build_quality_report
import modules.quality_reporter as quality_reporter


REPO_ROOT = Path(__file__).resolve().parent
REPORTS_DIR = REPO_ROOT / "assets" / "reports"
LATEST_SCRIPT_PATH = REPORTS_DIR / "latest_script.json"
LATEST_REPORT_PATH = REPORTS_DIR / "latest_report.json"


def _load_json(path: Path) -> dict:
    if not path.exists():
        raise FileNotFoundError(f"未找到文件：{path}")
    return json.loads(path.read_text(encoding="utf-8"))


def _build_records(latest_report_payload: dict) -> list[ShotQualityRecord]:
    records: list[ShotQualityRecord] = []
    for item in latest_report_payload.get("shots", []):
        records.append(
            ShotQualityRecord(
                shot_id=int(item["shot_id"]),
                dialogue=str(item.get("dialogue", "")),
                audio_path=str(item.get("audio_path", "")),
                video_path=str(item.get("video_path", "")),
                storyboard_path=str(item.get("storyboard_path", "")),
                similarity=item.get("similarity"),
                attempts=int(item.get("attempts", 0) or 0),
                reference_image=str(item.get("reference_image", "")),
                max_retries_reached=bool(item.get("max_retries_reached", False)),
            )
        )
    return records


def _format_dimension_scores(report) -> str:
    score_map = {
        item.get("name"): item.get("score")
        for item in report.market_baseline.get("dimensions", [])
    }
    ordered_names = [
        "脚本",
        "分镜",
        "角色一致性",
        "音频",
        "字幕",
        "节奏",
        "字幕断句",
        "主角聚焦",
        "开头3秒",
        "语言纯度",
        "风格一致性",
        "剧情连贯性",
        "镜头可理解性",
        "发布包",
    ]
    return "，".join(f"{name}={score_map[name]}" for name in ordered_names if name in score_map)


def main() -> None:
    os.chdir(REPO_ROOT)
    original_read_video_duration = quality_reporter._read_video_duration
    original_read_audio_duration = quality_reporter._read_audio_duration
    quality_reporter._read_video_duration = lambda _path: 5.0
    quality_reporter._read_audio_duration = lambda _path: 5.0

    latest_script = _load_json(LATEST_SCRIPT_PATH)
    latest_report = _load_json(LATEST_REPORT_PATH)
    try:
        records = _build_records(latest_report)
        rebuilt_report = build_quality_report(
            mode=str(latest_report.get("mode", "drama")),
            output_path=str(latest_report.get("output_path", "")),
            shot_records=records,
        )

        baseline = rebuilt_report.market_baseline
        print(
            f"real_sample_v4: overall_status={baseline['overall_status']}, "
            f"can_publish={baseline['summary']['can_publish']}"
        )
        print(f"real_sample_v4维度分数: {_format_dimension_scores(rebuilt_report)}")
        print(f"strictness={baseline['strictness']}")
        print(f"title={latest_script.get('title', '')}")
        print(f"top_risks={baseline['summary'].get('top_risks', [])}")
        print(f"required_actions={baseline['summary'].get('required_actions', [])}")

        if baseline["overall_status"] == "平台可发":
            raise AssertionError("真实样片在 v4 下仍然是 平台可发，未达到本轮卡口升级目标。")
        if baseline["summary"]["can_publish"] is not False:
            raise AssertionError("真实样片在 v4 下 can_publish 仍为 True，未达到本轮卡口升级目标。")
        risks_and_actions = baseline["summary"].get("top_risks", []) + baseline["summary"].get("required_actions", [])
        if not any("镜头可理解性" in item for item in risks_and_actions):
            raise AssertionError("真实样片 v4 风险输出缺少 镜头可理解性。")

        print("Market baseline v4 verification passed")
    finally:
        quality_reporter._read_video_duration = original_read_video_duration
        quality_reporter._read_audio_duration = original_read_audio_duration


if __name__ == "__main__":
    main()
