import json
import os
from dataclasses import asdict
from pathlib import Path

from core.schema import Shot
from main import EngineOrchestrator
from modules.quality_reporter import ShotQualityRecord, build_quality_report
from modules.video_agent import build_video_prompt
import modules.quality_reporter as quality_reporter
from execute_regeneration_task import _build_shot, _validate_mode


REPO_ROOT = Path(__file__).resolve().parent
REPORTS_DIR = REPO_ROOT / "assets" / "reports"
SCRIPT_PATH = REPORTS_DIR / "latest_script.json"


def _write_script_snapshot(title: str, shots: list[Shot]) -> str:
    REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    original = SCRIPT_PATH.read_text(encoding="utf-8") if SCRIPT_PATH.exists() else None
    payload = {"title": title, "shots": [asdict(shot) for shot in shots]}
    SCRIPT_PATH.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return original


def _restore_script_snapshot(original: str | None) -> None:
    if original is None:
        if SCRIPT_PATH.exists():
            SCRIPT_PATH.unlink()
        return
    SCRIPT_PATH.write_text(original, encoding="utf-8")


def _prepare_dummy_media(shots: list[Shot], output_path: str) -> None:
    Path(output_path).parent.mkdir(parents=True, exist_ok=True)
    Path(output_path).write_bytes(b"dummy")
    for shot in shots:
        audio_path = REPO_ROOT / "assets" / "audio" / f"shot_{shot.id:03d}.wav"
        video_path = REPO_ROOT / "assets" / "video" / f"shot_{shot.id:03d}.mp4"
        audio_path.parent.mkdir(parents=True, exist_ok=True)
        video_path.parent.mkdir(parents=True, exist_ok=True)
        audio_path.write_bytes(b"dummy")
        video_path.write_bytes(b"dummy")


def _build_records(shots: list[Shot], role_map: dict[int, str] | None = None) -> list[ShotQualityRecord]:
    role_map = role_map or {}
    records = []
    for shot in shots:
        role = role_map.get(shot.id, ",".join(shot.has_characters))
        reference_image = f"assets/characters/{role}.jpg" if role else ""
        records.append(
            ShotQualityRecord(
                shot_id=shot.id,
                dialogue=shot.dialogue,
                audio_path=f"assets/audio/shot_{shot.id:03d}.wav",
                video_path=f"assets/video/shot_{shot.id:03d}.mp4",
                similarity=0.86 if reference_image else None,
                attempts=1,
                reference_image=reference_image,
                role=role,
                mode=shot.mode,
                location=shot.location,
                character_goal=shot.character_goal,
                conflict=shot.conflict,
                causal_link=shot.causal_link,
            )
        )
    return records


def _dimension(report, name: str) -> dict:
    for item in report.market_baseline.get("dimensions", []):
        if item.get("name") == name:
            return item
    raise AssertionError(f"Missing dimension: {name}")


def _assert_no_terms(text: str, terms: list[str]) -> None:
    lowered = text.lower()
    for term in terms:
        assert term.lower() not in lowered, f"Unexpected term in prompt: {term}"


def _assert_shot_evidence(report) -> None:
    for shot in report.shots:
        assert shot.mode
        assert shot.role
        assert shot.location
        assert shot.character_goal
        assert shot.conflict
        assert shot.causal_link


def _drama_shots() -> list[Shot]:
    return [
        Shot(
            id=1,
            mode="drama",
            visual_prompt="公司发布会舞台上，女主被总裁和闺蜜当众羞辱，她攥紧证据冷眼反击",
            dialogue="苏晚：你们以为我没有证据吗？",
            emotion_tag="angry",
            duration_sec=5,
            has_characters=["heroine", "villain"],
            shot_type="two_shot",
            beat="opening_hook",
            camera_movement="快速推进到女主表情",
            lighting="现实短剧高反差灯光",
            composition="女主前景居中，反派在背景",
            character_action="女主举起项目文件，当众打断总裁发言",
            location="公司发布会舞台",
            character_goal="女主要揭穿背叛并夺回核心项目",
            conflict="总裁和闺蜜公开羞辱女主，女主准备反击",
            causal_link="因为总裁宣布背叛女主，所以女主拿出证据反击",
            negative_prompt="画面模糊、脸部扭曲、多余手指、肢体错误、低质量",
            manga_panel_layout="",
            speech_bubble_text="",
            sfx="none",
            motion_effect="none",
        ),
        Shot(
            id=2,
            mode="drama",
            visual_prompt="女主把核心项目合同投到大屏，现场观众震惊，闺蜜脸色发白",
            dialogue="苏晚：真正的负责人，是我。",
            emotion_tag="determined",
            duration_sec=5,
            has_characters=["heroine", "villain"],
            shot_type="medium_shot",
            beat="conflict",
            camera_movement="从大屏摇到女主",
            lighting="发布会冷白灯压住反派表情",
            composition="大屏证据和女主同框",
            character_action="女主按下遥控器公开合同",
            location="公司发布会舞台",
            character_goal="女主要证明项目所有权",
            conflict="反派试图否认，证据让局势逆转",
            causal_link="因为证据公开，所以反派失去话语权",
            negative_prompt="画面模糊、脸部扭曲、多余手指、肢体错误、低质量",
            manga_panel_layout="",
            speech_bubble_text="",
            sfx="none",
            motion_effect="none",
        ),
        Shot(
            id=3,
            mode="drama",
            visual_prompt="女主转身离开发布会，董事们起身追随她，反派被留在聚光灯外",
            dialogue="苏晚：从今天起，我自己做主。",
            emotion_tag="confident",
            duration_sec=5,
            has_characters=["heroine"],
            shot_type="wide_shot",
            beat="reversal",
            camera_movement="跟拍女主走下舞台",
            lighting="女主走入明亮通道",
            composition="女主背影和失控现场形成对比",
            character_action="女主带着项目团队离场",
            location="发布会出口",
            character_goal="女主要完成当场逆袭并掌握项目",
            conflict="反派失势，女主夺回主导权",
            causal_link="因为项目归属被证明，所以女主完成逆袭离场",
            negative_prompt="画面模糊、脸部扭曲、多余手指、肢体错误、低质量",
            manga_panel_layout="",
            speech_bubble_text="",
            sfx="none",
            motion_effect="none",
        ),
    ]


def _manga_shots() -> list[Shot]:
    return [
        Shot(
            id=1,
            mode="manga",
            visual_prompt="漫画发布会舞台上，女主举起证据，反派震惊后退",
            dialogue="苏晚：真相就在这里！",
            emotion_tag="angry",
            duration_sec=5,
            has_characters=["heroine", "villain"],
            shot_type="two_shot",
            beat="opening_hook",
            camera_movement="漫画镜头推进",
            lighting="漫画强情绪光影",
            composition="女主大特写与反派小格对照",
            character_action="漫画女主举起证据反击",
            location="漫画发布会舞台",
            character_goal="女主要揭穿背叛",
            conflict="反派围攻女主，女主当场反击",
            causal_link="因为反派羞辱女主，所以女主公开证据",
            negative_prompt="画面模糊、脸部扭曲、多余手指、肢体错误、低质量",
            manga_panel_layout="整页强戏剧分镜",
            speech_bubble_text="气泡：真相就在这里！",
            sfx="冲击拟声",
            motion_effect="速度线动态效果",
        )
    ]


def _bad_shots() -> list[Shot]:
    return [
        Shot(
            id=1,
            mode="manga",
            visual_prompt="炫酷光影和漂亮构图",
            dialogue="",
            emotion_tag="neutral",
            duration_sec=5,
            has_characters=["villain"],
            shot_type="standard",
            beat="standard",
            camera_movement="",
            lighting="cinematic lighting",
            composition="beautiful composition",
            character_action="",
            location="",
            character_goal="",
            conflict="",
            causal_link="",
            manga_panel_layout="整页分镜",
            speech_bubble_text="",
            sfx="none",
            motion_effect="none",
        ),
        Shot(
            id=2,
            mode="drama",
            visual_prompt="漂亮灯光和高级构图",
            dialogue="",
            emotion_tag="neutral",
            duration_sec=5,
            has_characters=[],
            shot_type="standard",
            beat="standard",
            camera_movement="",
            lighting="cinematic lighting",
            composition="beautiful composition",
            character_action="",
            location="",
            character_goal="",
            conflict="",
            causal_link="",
            sfx="none",
            motion_effect="none",
        ),
        Shot(
            id=3,
            mode="drama",
            visual_prompt="氛围感画面和情绪光影",
            dialogue="",
            emotion_tag="neutral",
            duration_sec=5,
            has_characters=[],
            shot_type="standard",
            beat="standard",
            camera_movement="",
            lighting="cinematic lighting",
            composition="beautiful composition",
            character_action="",
            location="",
            character_goal="",
            conflict="",
            causal_link="",
            sfx="none",
            motion_effect="none",
        ),
    ]


def main() -> None:
    os.chdir(REPO_ROOT)
    previous_mode = os.getenv("ENGINE_MODE")
    original_script = SCRIPT_PATH.read_text(encoding="utf-8") if SCRIPT_PATH.exists() else None
    original_read_video_duration = quality_reporter._read_video_duration
    original_read_audio_duration = quality_reporter._read_audio_duration
    quality_reporter._read_video_duration = lambda _path: 5.0
    quality_reporter._read_audio_duration = lambda _path: 5.0

    try:
        os.environ["ENGINE_MODE"] = "drama"
        drama_shots = _drama_shots()
        _write_script_snapshot("drama一致性样例", drama_shots)
        drama_prompt = build_video_prompt(drama_shots[0], "modern_city")
        _assert_no_terms(
            drama_prompt,
            ["manga_panel", "speech bubble", "sfx", "motion effect", "漫画分镜", "气泡", "动态漫画"],
        )
        assert "现实短剧实拍质感" in drama_prompt
        assert "人物目标：" in drama_prompt
        assert "冲突情绪：" in drama_prompt
        assert "因果推进：" in drama_prompt

        orchestrator = object.__new__(EngineOrchestrator)
        orchestrator.reference_images = {
            "main": "assets/characters/main_character.jpg",
            "hero": "assets/characters/hero.jpg",
            "heroine": "assets/characters/heroine.jpg",
            "villain": "assets/characters/villain.jpg",
        }
        selected_ref = orchestrator._select_reference_image_for_shot(drama_shots[0])
        assert selected_ref == "assets/characters/heroine.jpg"

        _prepare_dummy_media(drama_shots, str(REPO_ROOT / "assets" / "video" / "drama_consistency.mp4"))
        drama_report = build_quality_report(
            mode="drama",
            output_path="assets/video/drama_consistency.mp4",
            shot_records=_build_records(drama_shots, {1: "heroine", 2: "heroine", 3: "heroine"}),
        )
        _assert_shot_evidence(drama_report)
        assert _dimension(drama_report, "风格一致性")["score"] >= 85
        print("drama_consistency=passed")

        os.environ["ENGINE_MODE"] = "manga"
        manga_shots = _manga_shots()
        _write_script_snapshot("manga一致性样例", manga_shots)
        manga_prompt = build_video_prompt(manga_shots[0], "modern_city")
        assert "漫剧风格" in manga_prompt
        assert "漫画分镜" in manga_prompt
        assert "气泡" in manga_prompt
        _assert_no_terms(
            manga_prompt,
            ["cinematic", "realistic", "live-action", "真实人物表演", "实拍", "现实短剧"],
        )
        _prepare_dummy_media(manga_shots, str(REPO_ROOT / "assets" / "video" / "manga_consistency.mp4"))
        manga_report = build_quality_report(
            mode="manga",
            output_path="assets/video/manga_consistency.mp4",
            shot_records=_build_records(manga_shots, {1: "heroine"}),
        )
        assert _dimension(manga_report, "风格一致性")["score"] >= 85
        print("manga_consistency=passed")

        os.environ["ENGINE_MODE"] = "drama"
        mismatch_shot = Shot(
            id=99,
            mode="manga",
            visual_prompt="漫画女主举起证据",
            dialogue="真相就在这里。",
            emotion_tag="angry",
            duration_sec=5,
            has_characters=["heroine"],
        )
        try:
            build_video_prompt(mismatch_shot, "modern_city")
            raise AssertionError("ENGINE_MODE 与 shot.mode 不一致时 build_video_prompt 未报错。")
        except ValueError as exc:
            assert "Shot mode mismatch" in str(exc)
        task_mode = _validate_mode("drama")
        task_shot = _build_shot({"shot": asdict(mismatch_shot)})
        assert task_shot.mode == "manga"
        assert task_shot.mode != task_mode
        print("mode_mismatch_guard=passed")

        bad_shots = _bad_shots()
        _write_script_snapshot("失败一致性样例", bad_shots)
        _prepare_dummy_media(bad_shots, str(REPO_ROOT / "assets" / "video" / "bad_consistency.mp4"))
        bad_report = build_quality_report(
            mode="drama",
            output_path="assets/video/bad_consistency.mp4",
            shot_records=[
                ShotQualityRecord(
                    shot_id=1,
                    dialogue="",
                    audio_path="assets/audio/shot_001.wav",
                    video_path="assets/video/shot_001.mp4",
                    similarity=None,
                    attempts=0,
                    reference_image="",
                    mode="manga",
                    role="villain",
                ),
                ShotQualityRecord(
                    shot_id=2,
                    dialogue="",
                    audio_path="assets/audio/shot_002.wav",
                    video_path="assets/video/shot_002.mp4",
                    similarity=None,
                    attempts=0,
                    reference_image="",
                    mode="drama",
                    role="",
                ),
                ShotQualityRecord(
                    shot_id=3,
                    dialogue="",
                    audio_path="assets/audio/shot_003.wav",
                    video_path="assets/video/shot_003.mp4",
                    similarity=None,
                    attempts=0,
                    reference_image="",
                    mode="drama",
                    role="",
                ),
            ],
        )
        risks = bad_report.market_baseline["summary"]["top_risks"] + bad_report.market_baseline["summary"]["required_actions"]
        assert bad_report.market_baseline["overall_status"] == "必须返工"
        assert any("mode 与报告 mode 不一致" in item for item in risks)
        assert any("缺少角色参考图" in item for item in risks)
        assert _dimension(bad_report, "剧情连贯性")["score"] < 85
        assert _dimension(bad_report, "镜头可理解性")["score"] < 85
        print(f"failure_guards=passed risks={risks[:4]}")
        print("Pipeline consistency verification passed")
    finally:
        quality_reporter._read_video_duration = original_read_video_duration
        quality_reporter._read_audio_duration = original_read_audio_duration
        _restore_script_snapshot(original_script)
        if previous_mode is None:
            os.environ.pop("ENGINE_MODE", None)
        else:
            os.environ["ENGINE_MODE"] = previous_mode


if __name__ == "__main__":
    main()
