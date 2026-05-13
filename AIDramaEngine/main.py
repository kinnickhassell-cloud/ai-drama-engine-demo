import gc
import json
import os
import sys
from dataclasses import asdict
from pathlib import Path
from typing import List, Optional

import torch
from dotenv import load_dotenv

from core.schema import Script, Shot, normalize_engine_mode
from modules.consistency_checker import (
    check_video,
    load_character_roster,
    load_reference_encoding,
)
from modules.lip_sync_node import LocalLipSyncAgent
from modules.quality_reporter import (
    ShotQualityRecord,
    build_quality_report,
    write_quality_report,
)
from modules.script_agent import generate_script
from modules.style_presets import DEFAULT_VISUAL_STYLE
from modules.tts_controller import ChatTTSAgent
from modules.video_agent import build_video_prompt, request_video


class EngineOrchestrator:
    def __init__(self, mode: str = "drama") -> None:
        load_dotenv()
        env_mode = os.getenv("ENGINE_MODE", "drama")
        self.mode = normalize_engine_mode(mode if mode in {"drama", "manga"} else env_mode)
        os.environ["ENGINE_MODE"] = self.mode
        self.characters_dir = "assets/characters"
        self.roster: dict = {}
        if Path(self.characters_dir).exists():
            self.roster = load_character_roster(self.characters_dir)
        self.tts_agent = ChatTTSAgent()

        self.enable_lip_sync = os.getenv("ENABLE_LIP_SYNC", "false").lower() == "true"
        self.disable_lip_sync = os.getenv("DISABLE_LIP_SYNC", "false").lower() == "true"
        if self.enable_lip_sync:
            self.lip_sync_agent = LocalLipSyncAgent()
        else:
            self.lip_sync_agent = None
            print("[Pipeline] Lip-sync disabled, will use direct audio-video merge")

        self.character_reference_image = os.getenv("CHARACTER_REFERENCE_IMAGE", "")
        self.hero_reference_image = os.getenv("HERO_REFERENCE_IMAGE", "").strip()
        self.heroine_reference_image = os.getenv("HEROINE_REFERENCE_IMAGE", "").strip()
        self.villain_reference_image = os.getenv("VILLAIN_REFERENCE_IMAGE", "").strip()
        self.bgm_path = os.getenv("BGM_PATH", "").strip() or None
        self.video_aspect_ratio = os.getenv("VIDEO_ASPECT_RATIO", "9:16").strip() or "9:16"
        self.visual_style = os.getenv("VISUAL_STYLE", DEFAULT_VISUAL_STYLE).strip() or DEFAULT_VISUAL_STYLE
        self.max_retries = int(os.getenv("MAX_RETRIES", "3"))
        self.script_genre = os.getenv("SCRIPT_GENRE", "现代都市")
        self.resume_pipeline = os.getenv("RESUME_PIPELINE", "false").lower() == "true"
        self.ref_encoding: Optional[object] = None
        self.quality_records: dict[int, dict] = {}
        self.reference_images = self._build_reference_image_map()
        self.ref_encodings = self._build_reference_encoding_map()

        if self.character_reference_image and Path(self.character_reference_image).exists():
            self.ref_encoding = self.ref_encodings.get("main")
        self._merge_explicit_character_roster()

    def _build_reference_image_map(self) -> dict[str, str]:
        return {
            "main": self.character_reference_image.strip(),
            "hero": self.hero_reference_image or self.character_reference_image.strip(),
            "heroine": self.heroine_reference_image,
            "villain": self.villain_reference_image,
        }

    def _build_reference_encoding_map(self) -> dict[str, object]:
        encodings: dict[str, object] = {}
        for role, ref_path in self._build_reference_image_map().items():
            if not ref_path:
                continue
            path_obj = Path(ref_path)
            if not path_obj.exists():
                continue
            try:
                encodings[role] = load_reference_encoding(str(path_obj))
            except ValueError:
                print(
                    f"[Warning] No face detected in {role} reference image: {path_obj}. "
                    "That role encoding will be skipped."
                )
        return encodings

    def _merge_explicit_character_roster(self) -> None:
        for role, ref_path in self.reference_images.items():
            if role == "main" or not ref_path:
                continue
            path_obj = Path(ref_path)
            if path_obj.exists():
                try:
                    self.roster[role] = load_reference_encoding(str(path_obj))
                except ValueError:
                    print(
                        f"[Warning] No face detected in {role} reference image: {path_obj}. "
                        "That role will fall back to single-reference behavior."
                    )

    def _select_reference_role_for_shot(self, shot: Shot) -> str:
        for role in shot.has_characters:
            ref_path = self.reference_images.get(role, "").strip()
            if ref_path and Path(ref_path).exists():
                return role
        if shot.has_characters:
            return ""
        return "main" if self.reference_images.get("main", "").strip() else ""

    def _select_reference_image_for_shot(self, shot: Shot) -> str:
        selected_role = self._select_reference_role_for_shot(shot)
        return self.reference_images.get(selected_role, "") if selected_role else ""

    def _select_reference_encoding_for_shot(self, shot: Shot):
        for role in shot.has_characters:
            encoding = self.ref_encodings.get(role)
            if encoding is not None:
                return encoding
        if shot.has_characters:
            return None
        return self.ref_encodings.get("main")

    def run(self, outline: str, output_path: str, genre: str | None = None) -> str:
        if genre:
            self.script_genre = genre
        script = self._generate_script(outline)
        if not self.resume_pipeline:
            self._write_script_snapshot(script)

        if self.mode == "manga":
            return self._run_manga(script, output_path)

        rendered_shots: List[dict] = []

        for shot in script.shots:
            audio_path = self._generate_audio_with_cleanup(shot)
            video_path = self._request_video_with_cleanup(shot)
            self._ensure_vram_clear()

            if self.disable_lip_sync:
                print(f"[Pipeline] lip sync disabled for shot #{shot.id:03d}")
                synced_video_path = video_path
            elif self.enable_lip_sync and self.lip_sync_agent:
                synced_video_path = self._apply_lip_sync(shot, video_path, audio_path)
            else:
                synced_video_path = video_path

            rendered_shots.append(
                {
                    "shot": shot,
                    "audio_path": audio_path,
                    "video_path": synced_video_path,
                }
            )

        return self._assemble(rendered_shots, output_path)

    def _run_manga(self, script: Script, output_path: str) -> str:
        from modules.manga_pipeline import render_manga_video

        print(f"[Pipeline] manga mode -> {output_path}")
        audio_paths: dict[int, str] = {}
        for shot in script.shots:
            audio_paths[shot.id] = self._generate_audio_with_cleanup(shot)
            self._ensure_vram_clear()
        final_path = render_manga_video(script, audio_paths, output_path)
        shot_records = []
        for shot in script.shots:
            record_meta = self.quality_records.get(shot.id, {})
            shot_records.append(
                ShotQualityRecord(
                    shot_id=shot.id,
                    dialogue=shot.dialogue,
                    audio_path=audio_paths.get(shot.id, ""),
                    video_path=str(Path("assets") / "manga" / "shots" / f"shot_{shot.id:03d}.mp4"),
                    storyboard_path=str(
                        Path("assets") / "manga" / "storyboards" / f"shot_{shot.id:03d}.png"
                    ),
                    similarity=record_meta.get("similarity"),
                    attempts=record_meta.get("attempts", 0),
                    reference_image=record_meta.get("reference_image", ""),
                    role=record_meta.get("role", ""),
                    mode=shot.mode,
                    location=shot.location,
                    character_goal=shot.character_goal,
                    conflict=shot.conflict,
                    causal_link=shot.causal_link,
                    max_retries_reached=record_meta.get("max_retries_reached", False),
                )
            )
        self._write_quality_report(final_path, shot_records)
        return final_path

    def _generate_script(self, outline: str) -> Script:
        if self.resume_pipeline:
            snapshot_path = Path("assets") / "reports" / "latest_script.json"
            if snapshot_path.exists():
                print(f"[Resume] reuse script snapshot: {snapshot_path}")
                try:
                    payload = json.loads(snapshot_path.read_text(encoding="utf-8"))
                    shots = []
                    for item in payload.get("shots", []):
                        shot = Shot(
                            **{
                                **item,
                                "mode": normalize_engine_mode(
                                    str(item.get("mode", self.mode)),
                                    default=self.mode,
                                ),
                            }
                        )
                        if shot.mode != self.mode:
                            raise ValueError(
                                f"shot #{shot.id:03d} mode={shot.mode} 与当前 mode={self.mode} 不一致"
                            )
                        shots.append(shot)
                    return Script(title=str(payload["title"]), shots=shots)
                except Exception as exc:
                    raise RuntimeError(
                        f"RESUME_PIPELINE=true 但 latest_script.json 读取失败：{snapshot_path}。"
                        "修复建议：请修复或删除该快照后再重试 resume。"
                    ) from exc
        print(f"[Pipeline] load_script from outline: {outline} | genre={self.script_genre}")
        return generate_script(outline, genre=self.script_genre)

    def _generate_audio_with_cleanup(self, shot: Shot) -> str:
        audio_path = Path("assets") / "audio" / f"shot_{shot.id:03d}.wav"
        if self.resume_pipeline and audio_path.exists() and audio_path.stat().st_size > 0:
            print(f"[Resume] reuse audio for shot #{shot.id:03d}: {audio_path}")
            return str(audio_path)

        print(f"[Pipeline] generate_audio_local for shot #{shot.id}")
        result = self.tts_agent.generate_audio(
            text=shot.dialogue,
            emotion=shot.emotion_tag,
            output_path=str(audio_path),
        )
        del self.tts_agent._model
        self.tts_agent._model = None
        gc.collect()
        if torch.cuda.is_available():
            torch.cuda.empty_cache()
        print(f"[Pipeline] TTS cleanup done for shot #{shot.id}")
        return result

    def _request_video_with_cleanup(self, shot: Shot) -> str:
        stable_video_path = Path("assets") / "video" / f"shot_{shot.id:03d}.mp4"
        if self.resume_pipeline and stable_video_path.exists() and stable_video_path.stat().st_size > 0:
            print(f"[Resume] reuse video for shot #{shot.id:03d}: {stable_video_path}")
            selected_reference_image = self._select_reference_image_for_shot(shot)
            selected_reference_role = self._select_reference_role_for_shot(shot)
            current_ref_encoding = self._select_reference_encoding_for_shot(shot)
            if current_ref_encoding is None:
                print(
                    f"[Resume] consistency skipped for shot #{shot.id:03d}: "
                    "no matching reference encoding"
                )
                self.quality_records[shot.id] = {
                    "similarity": None,
                    "attempts": 0,
                    "reference_image": selected_reference_image,
                    "role": selected_reference_role,
                    "max_retries_reached": False,
                }
                return str(stable_video_path)

            is_consistent, avg_similarity = check_video(
                str(stable_video_path),
                current_ref_encoding,
                shot.has_characters,
                roster=self.roster,
                shot_type=shot.shot_type,
            )
            self.quality_records[shot.id] = {
                "similarity": avg_similarity,
                "attempts": 0,
                "reference_image": selected_reference_image,
                "role": selected_reference_role,
                "max_retries_reached": False,
            }
            if not is_consistent:
                print(
                    f"[Resume] reused video failed consistency for shot #{shot.id:03d} "
                    f"similarity={avg_similarity:.3f}"
                )
            return str(stable_video_path)

        print(f"[Pipeline] request_video_cloud for shot #{shot.id}")
        last_video_path = ""
        last_similarity = 0.0
        selected_reference_image = self._select_reference_image_for_shot(shot)
        selected_reference_role = self._select_reference_role_for_shot(shot)

        for attempt in range(1, self.max_retries + 1):
            video_path = request_video(
                visual_prompt=build_video_prompt(shot, self.visual_style),
                reference_image_path=selected_reference_image,
                duration_sec=shot.duration_sec,
                aspect_ratio=self.video_aspect_ratio,
                stable_output_path=str(stable_video_path),
            )
            last_video_path = video_path

            current_ref_encoding = self._select_reference_encoding_for_shot(shot)
            if current_ref_encoding is None:
                print(
                    f"[Pipeline] consistency skipped for shot #{shot.id}: "
                    "no matching reference encoding"
                )
                self.quality_records[shot.id] = {
                    "similarity": None,
                    "attempts": attempt,
                    "reference_image": selected_reference_image,
                    "role": selected_reference_role,
                    "max_retries_reached": False,
                }
                return video_path

            is_consistent, avg_similarity = check_video(
                video_path,
                current_ref_encoding,
                shot.has_characters,
                roster=self.roster,
                shot_type=shot.shot_type,
            )
            last_similarity = avg_similarity

            if is_consistent:
                self.quality_records[shot.id] = {
                    "similarity": avg_similarity,
                    "attempts": attempt,
                    "reference_image": selected_reference_image,
                    "role": selected_reference_role,
                    "max_retries_reached": False,
                }
                print(
                    f"[Pipeline] consistency accepted for shot #{shot.id} "
                    f"similarity={avg_similarity:.3f}, attempt {attempt}/{self.max_retries}"
                )
                return video_path

            print(
                f"[Retry] shot #{shot.id} similarity={avg_similarity:.3f}, "
                f"attempt {attempt}/{self.max_retries}"
            )

        print(
            f"[Warning] Max retries reached for shot #{shot.id}, "
            f"using last result with similarity={last_similarity:.3f}"
        )
        self.quality_records[shot.id] = {
            "similarity": last_similarity,
            "attempts": self.max_retries,
            "reference_image": selected_reference_image,
            "role": selected_reference_role,
            "max_retries_reached": True,
        }
        return last_video_path

    def _ensure_vram_clear(self) -> None:
        gc.collect()
        if torch.cuda.is_available():
            torch.cuda.empty_cache()
            mem_allocated = torch.cuda.memory_allocated() / 1024**2
            print(f"[Pipeline] VRAM check: {mem_allocated:.2f} MB allocated")

    def _apply_lip_sync(self, shot: Shot, video_path: str, audio_path: str) -> str:
        print(f"[Pipeline] apply_lip_sync for shot #{shot.id}")
        synced_output = Path("assets") / "synced" / f"shot_{shot.id:03d}_synced.mp4"
        return self.lip_sync_agent.process_video(video_path, audio_path, str(synced_output))

    def _check_consistency(self, video_path: str) -> None:
        if self.ref_encoding is None:
            print("[Pipeline] check_face_consistency skipped: no reference encoding")
            return

        _, avg_similarity = check_video(video_path, self.ref_encoding)
        print(
            f"[Pipeline] check_face_consistency for {video_path} "
            f"avg_similarity={avg_similarity:.3f}"
        )

    def _assemble(self, shots: List[dict], output_path: str) -> str:
        from modules.video_assembler import assemble_shot, concatenate_shots

        print(f"[Pipeline] assemble_video -> {output_path}")
        assembled_paths: List[str] = []

        for item in shots:
            shot = item["shot"]
            shot_output = Path("assets") / "assembled" / f"shot_{shot.id:03d}.mp4"
            assembled_paths.append(
                assemble_shot(
                    video_path=item["video_path"],
                    audio_path=item["audio_path"],
                    output_path=str(shot_output),
                    shot=shot,
                    bgm_path=self.bgm_path,
                )
            )

        final_path = concatenate_shots(assembled_paths, output_path)
        shot_records = []
        for item in shots:
            shot = item["shot"]
            record_meta = self.quality_records.get(shot.id, {})
            shot_records.append(
                ShotQualityRecord(
                    shot_id=shot.id,
                    dialogue=shot.dialogue,
                    audio_path=item["audio_path"],
                    video_path=item["video_path"],
                    similarity=record_meta.get("similarity"),
                    attempts=record_meta.get("attempts", 0),
                    reference_image=record_meta.get("reference_image", ""),
                    role=record_meta.get("role", ""),
                    mode=shot.mode,
                    location=shot.location,
                    character_goal=shot.character_goal,
                    conflict=shot.conflict,
                    causal_link=shot.causal_link,
                    max_retries_reached=record_meta.get("max_retries_reached", False),
                )
            )
        self._write_quality_report(final_path, shot_records)
        return final_path

    def _write_quality_report(
        self,
        final_output_path: str,
        shot_records: List[ShotQualityRecord],
    ) -> None:
        report = build_quality_report(
            mode=self.mode,
            output_path=final_output_path,
            shot_records=shot_records,
        )
        json_path, _, _ = write_quality_report(report, output_dir="assets/reports")
        print(f"[Quality] Report written to {json_path}")
        print(f"[Quality] Status: {report.status} | Score: {report.publish_score}")

    def _write_script_snapshot(self, script: Script) -> None:
        snapshot_path = Path("assets") / "reports" / "latest_script.json"
        snapshot_path.parent.mkdir(parents=True, exist_ok=True)
        snapshot_path.write_text(
            json.dumps(asdict(script), ensure_ascii=False, indent=2),
            encoding="utf-8",
        )


if __name__ == "__main__":
    if len(sys.argv) < 2:
        raise SystemExit(
            "缺少剧情大纲参数。修复建议：使用 "
            'python main.py "剧情大纲" [output_path] [--mode drama|manga]'
        )

    outline = sys.argv[1]
    output = sys.argv[2] if len(sys.argv) > 2 else "assets/final_output.mp4"
    mode = "drama"
    if "--mode" in sys.argv:
        mode_index = sys.argv.index("--mode")
        if mode_index + 1 < len(sys.argv):
            mode = sys.argv[mode_index + 1]
    orchestrator = EngineOrchestrator(mode=mode)
    final_path = orchestrator.run(outline, output)
    print(f"Pipeline finished: {final_path}")
