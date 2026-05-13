import argparse
import gc
import json
import os
import shutil
from dataclasses import asdict
from pathlib import Path

from dotenv import load_dotenv

from core.schema import Shot, normalize_engine_mode
from modules.tts_controller import ChatTTSAgent
from modules.video_agent import build_video_prompt, request_video


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="执行单个 regeneration_task.json 的单镜头复生成。"
    )
    parser.add_argument("--task", required=True, help="regeneration_task.json 路径")
    parser.add_argument(
        "--force",
        action="store_true",
        help="允许覆盖当前任务目录下已有的 regenerated_result.json 和本次复生成结果",
    )
    return parser.parse_args()


def _load_task(task_path: Path) -> dict:
    if not task_path.exists():
        raise FileNotFoundError(
            f"未找到任务文件：{task_path}。修复建议：请先运行 regenerate_shots.py 生成任务清单。"
        )
    try:
        return json.loads(task_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ValueError(
            f"任务文件 JSON 格式错误：{task_path}。修复建议：请重新生成该任务文件后再执行。"
        ) from exc


def _build_shot(task_payload: dict) -> Shot:
    shot_payload = task_payload.get("shot")
    if not shot_payload:
        raise ValueError(
            "任务缺少 shot 分镜数据。修复建议：请先用当前 main.py 重新跑主流程生成 "
            "latest_script.json，再重新创建任务清单。"
        )
    try:
        return Shot(
            **{
                **shot_payload,
                "mode": normalize_engine_mode(str(shot_payload.get("mode", "drama"))),
            }
        )
    except TypeError as exc:
        raise ValueError(
            "任务中的 shot 字段无法构造 Shot。修复建议：请重新生成任务清单，确保分镜数据完整。"
        ) from exc


def _validate_mode(mode: str) -> str:
    normalized = (mode or "").strip().lower()
    if normalized not in {"drama", "manga"}:
        raise ValueError(
            f"不支持的 mode：{mode}。修复建议：当前只允许 drama 或 manga。"
        )
    return normalized


def _result_template(task_payload: dict, task_path: Path) -> dict:
    return {
        "shot_id": int(task_payload.get("shot_id", 0) or 0),
        "mode": str(task_payload.get("mode", "")),
        "status": "failed",
        "task_path": str(task_path),
        "outputs": {
            "audio_path": "",
            "raw_video_path": "",
            "assembled_video_path": "",
            "storyboard_path": "",
        },
        "original": dict(task_payload.get("original", {})),
        "reasons": list(task_payload.get("reasons", [])),
        "error": "",
    }


def _write_result(result_path: Path, payload: dict) -> None:
    result_path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def _clear_tts_resources(tts_agent: ChatTTSAgent | None) -> None:
    if tts_agent is not None:
        tts_agent._model = None
        tts_agent._spk_emb = None
    gc.collect()
    try:
        import torch

        if torch.cuda.is_available():
            torch.cuda.empty_cache()
    except Exception:
        pass


def _run_drama(
    shot: Shot,
    task_payload: dict,
    task_dir: Path,
    tts_agent: ChatTTSAgent,
) -> dict:
    from modules.video_assembler import assemble_shot

    audio_dir = task_dir / "audio"
    raw_video_dir = task_dir / "raw_video"
    assembled_dir = task_dir / "assembled"
    audio_dir.mkdir(parents=True, exist_ok=True)
    raw_video_dir.mkdir(parents=True, exist_ok=True)
    assembled_dir.mkdir(parents=True, exist_ok=True)

    audio_path = audio_dir / f"shot_{shot.id:03d}.wav"
    raw_video_path = raw_video_dir / f"shot_{shot.id:03d}.mp4"
    assembled_video_path = assembled_dir / f"shot_{shot.id:03d}.mp4"

    generated_audio_path = tts_agent.generate_audio(
        text=shot.dialogue,
        emotion=shot.emotion_tag,
        output_path=str(audio_path),
    )
    reference_image = str(task_payload.get("original", {}).get("reference_image", "") or "")
    generated_video_path = request_video(
        visual_prompt=build_video_prompt(shot),
        reference_image_path=reference_image,
        duration_sec=shot.duration_sec,
        aspect_ratio=os.getenv("VIDEO_ASPECT_RATIO", "9:16"),
    )
    shutil.copy2(generated_video_path, raw_video_path)
    final_video_path = assemble_shot(
        video_path=str(raw_video_path),
        audio_path=generated_audio_path,
        output_path=str(assembled_video_path),
        shot=shot,
        bgm_path=os.getenv("BGM_PATH", "").strip() or None,
    )
    return {
        "audio_path": generated_audio_path,
        "raw_video_path": str(raw_video_path),
        "assembled_video_path": final_video_path,
        "storyboard_path": "",
    }


def _run_manga(shot: Shot, task_dir: Path, tts_agent: ChatTTSAgent) -> dict:
    from modules.manga_pipeline import assemble_manga_shot, generate_storyboard_image

    audio_dir = task_dir / "audio"
    storyboard_dir = task_dir / "storyboards"
    shots_dir = task_dir / "shots"
    audio_dir.mkdir(parents=True, exist_ok=True)
    storyboard_dir.mkdir(parents=True, exist_ok=True)
    shots_dir.mkdir(parents=True, exist_ok=True)

    audio_path = audio_dir / f"shot_{shot.id:03d}.wav"
    storyboard_path = storyboard_dir / f"shot_{shot.id:03d}.png"
    shot_video_path = shots_dir / f"shot_{shot.id:03d}.mp4"

    generated_audio_path = tts_agent.generate_audio(
        text=shot.dialogue,
        emotion=shot.emotion_tag,
        output_path=str(audio_path),
    )
    generated_storyboard_path = generate_storyboard_image(shot, str(storyboard_path))
    final_video_path = assemble_manga_shot(
        image_path=generated_storyboard_path,
        audio_path=generated_audio_path,
        output_path=str(shot_video_path),
        shot=shot,
        bgm_path=os.getenv("BGM_PATH", "").strip() or None,
    )
    return {
        "audio_path": generated_audio_path,
        "raw_video_path": "",
        "assembled_video_path": final_video_path,
        "storyboard_path": generated_storyboard_path,
    }


def main() -> int:
    args = _parse_args()
    load_dotenv()
    previous_mode = os.getenv("ENGINE_MODE")

    task_path = Path(args.task).resolve()
    task_dir = task_path.parent
    result_path = task_dir / "regenerated_result.json"

    if result_path.exists() and not args.force:
        raise SystemExit(
            f"已存在结果文件：{result_path}。修复建议：如需覆盖当前任务目录内的复生成结果，请追加 --force。"
        )

    print(f"[Execute] task={task_path}")
    print("[Execute] 本脚本只复生成单镜头，不会替换最终成片。")

    task_payload = _load_task(task_path)
    result_payload = _result_template(task_payload, task_path)
    tts_agent: ChatTTSAgent | None = None

    try:
        mode = _validate_mode(str(task_payload.get("mode", "")))
        os.environ["ENGINE_MODE"] = mode
        shot = _build_shot(task_payload)
        if shot.mode != mode:
            raise ValueError(
                f"任务 mode={mode} 与 shot.mode={shot.mode} 不一致。"
                "修复建议：请重新生成 regeneration_task.json，避免跨模式复生成。"
            )
        result_payload["mode"] = mode
        result_payload["shot_id"] = shot.id

        print(f"[Execute] mode={mode} shot_id={shot.id}")
        tts_agent = ChatTTSAgent()

        if mode == "drama":
            outputs = _run_drama(shot, task_payload, task_dir, tts_agent)
        else:
            outputs = _run_manga(shot, task_dir, tts_agent)

        result_payload["status"] = "success"
        result_payload["outputs"] = outputs
        result_payload["error"] = ""
        _write_result(result_path, result_payload)
        print(f"[Execute] outputs={outputs}")
        print(f"[Execute] success -> {result_path}")
        return 0
    except Exception as exc:
        result_payload["status"] = "failed"
        result_payload["error"] = str(exc)
        _write_result(result_path, result_payload)
        print(f"[Execute] failed: {exc}")
        print(f"[Execute] failure result -> {result_path}")
        return 1
    finally:
        _clear_tts_resources(tts_agent)
        if previous_mode is None:
            os.environ.pop("ENGINE_MODE", None)
        else:
            os.environ["ENGINE_MODE"] = previous_mode


if __name__ == "__main__":
    raise SystemExit(main())
