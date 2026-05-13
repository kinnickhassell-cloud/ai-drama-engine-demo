import os
from pathlib import Path

from moviepy import AudioFileClip, CompositeAudioClip, ImageClip

from core.schema import Script, Shot
from modules.image_agent import generate_character_image
from modules.style_presets import DEFAULT_VISUAL_STYLE, get_style_preset
from modules.video_assembler import (
    _build_subtitle_clip,
    _clip_with_audio,
    _clip_with_duration,
    _clip_multiply_volume,
    _loop_audio_clip,
    concatenate_shots,
)


MANGA_STYLE_PROMPT = (
    "manga storyboard style, black and white comic rendering, screentone shading, "
    "clean panel composition, dramatic panel borders, expressive speed lines, "
    "cinematic framing, speech bubble space reserved, high contrast inked illustration"
)


def build_manga_prompt(shot: Shot) -> str:
    visual_style = os.getenv("VISUAL_STYLE", DEFAULT_VISUAL_STYLE).strip() or DEFAULT_VISUAL_STYLE
    preset = get_style_preset(visual_style)
    character_text = ", ".join(shot.has_characters) if shot.has_characters else "no named characters"
    manga_style_prompt = str(preset["manga_style"]).strip() or MANGA_STYLE_PROMPT
    return (
        f"{shot.visual_prompt}. "
        f"Shot type: {shot.shot_type}. "
        f"Characters present: {character_text}. "
        f"Emotion: {shot.emotion_tag}. "
        f"Render as {manga_style_prompt}. "
        f"Base style reference: {MANGA_STYLE_PROMPT}."
    )


def generate_storyboard_image(shot: Shot, output_path: str) -> str:
    output = Path(output_path)
    output.parent.mkdir(parents=True, exist_ok=True)
    return generate_character_image(build_manga_prompt(shot), str(output))


def _get_motion_ratio() -> float:
    intensity = os.getenv("MANGA_MOTION_INTENSITY", "subtle").strip().lower() or "subtle"
    return {
        "none": 0.0,
        "subtle": 0.05,
        "dynamic": 0.12,
    }.get(intensity, 0.05)


def _apply_motion_effect(image_clip: ImageClip, motion_effect: str, duration: float):
    motion_ratio = _get_motion_ratio()
    if motion_ratio <= 0 or motion_effect == "none":
        return image_clip

    width = int(image_clip.w)
    height = int(image_clip.h)
    scale_factor = 1 + motion_ratio
    enlarged_clip = image_clip.resize(scale_factor)
    enlarged_width = int(enlarged_clip.w)
    enlarged_height = int(enlarged_clip.h)
    max_offset_x = max(0, enlarged_width - width)
    max_offset_y = max(0, enlarged_height - height)
    center_x = -max_offset_x / 2
    center_y = -max_offset_y / 2

    def _compose_within_frame(position_fn):
        from moviepy import CompositeVideoClip

        moving_clip = enlarged_clip.set_position(position_fn)
        composed_clip = CompositeVideoClip([moving_clip], size=(width, height))
        return _clip_with_duration(composed_clip, duration)

    if motion_effect == "slow_zoom_in":
        return _compose_within_frame(
            lambda t: (
                -(int(width * motion_ratio * (t / max(duration, 0.001)))) / 2,
                -(int(height * motion_ratio * (t / max(duration, 0.001)))) / 2,
            )
        )
    if motion_effect == "slow_zoom_out":
        shrinking_clip = image_clip.resize(
            lambda t: 1 + motion_ratio * (1 - t / max(duration, 0.001))
        )
        from moviepy import CompositeVideoClip

        moving_clip = shrinking_clip.set_position(
            lambda t: (
                -(int(width * motion_ratio * (1 - t / max(duration, 0.001)))) / 2,
                -(int(height * motion_ratio * (1 - t / max(duration, 0.001)))) / 2,
            )
        )
        composed_clip = CompositeVideoClip([moving_clip], size=(width, height))
        return _clip_with_duration(composed_clip, duration)

    def position(t: float):
        progress = t / max(duration, 0.001)
        if motion_effect == "pan_left":
            return (center_x - max_offset_x * progress, center_y)
        if motion_effect == "pan_right":
            return (center_x + max_offset_x * progress, center_y)
        if motion_effect == "tilt_up":
            return (center_x, center_y - max_offset_y * progress)
        if motion_effect == "tilt_down":
            return (center_x, center_y + max_offset_y * progress)
        return (center_x, center_y)

    return _compose_within_frame(position)


def _resolve_transition(transition: str) -> str:
    if transition in {"cut", "fade"}:
        return transition
    if transition == "flash":
        return "fade"
    if transition == "wipe":
        return "fade"
    return "fade"


def assemble_manga_shot(
    image_path: str,
    audio_path: str,
    output_path: str,
    shot: Shot,
    bgm_path: str | None = None,
) -> str:
    output = Path(output_path)
    output.parent.mkdir(parents=True, exist_ok=True)

    audio_clip = AudioFileClip(audio_path)
    bgm_clip = None
    looped_bgm_clip = None
    mixed_audio_clip = None
    image_clip = None
    subtitle_clip = None
    final_clip = None

    try:
        duration = max(float(shot.duration_sec), float(audio_clip.duration))
        image_clip = ImageClip(image_path)
        image_clip = _clip_with_duration(image_clip, duration)
        image_clip = _apply_motion_effect(image_clip, shot.motion_effect, duration)

        final_audio = audio_clip
        if bgm_path:
            bgm_file = Path(bgm_path)
            if bgm_file.exists():
                bgm_clip = AudioFileClip(str(bgm_file))
                looped_bgm_clip = _loop_audio_clip(bgm_clip, duration)
                quiet_bgm_clip = _clip_multiply_volume(looped_bgm_clip, 0.3)
                mixed_audio_clip = CompositeAudioClip([quiet_bgm_clip, audio_clip])
                final_audio = _clip_with_duration(mixed_audio_clip, duration)

        image_clip = _clip_with_audio(image_clip, final_audio)
        subtitle_text = shot.speech_bubble_text.strip() or shot.dialogue
        subtitle_clip = _build_subtitle_clip(
            subtitle_text,
            int(image_clip.w),
            int(image_clip.h),
            duration,
        )

        if shot.sfx != "none":
            print(f"[Manga] sfx marker for shot #{shot.id}: {shot.sfx}")

        if subtitle_clip is not None:
            from moviepy import CompositeVideoClip

            final_clip = CompositeVideoClip([image_clip, subtitle_clip], size=image_clip.size)
            final_clip = _clip_with_duration(final_clip, duration)
            final_clip = _clip_with_audio(final_clip, final_audio)
        else:
            final_clip = image_clip

        final_clip.write_videofile(str(output))
        return str(output)
    finally:
        if subtitle_clip is not None:
            subtitle_clip.close()
        if final_clip is not None:
            final_clip.close()
        if image_clip is not None and image_clip is not final_clip:
            image_clip.close()
        if mixed_audio_clip is not None:
            mixed_audio_clip.close()
        if looped_bgm_clip is not None:
            looped_bgm_clip.close()
        if bgm_clip is not None:
            bgm_clip.close()
        audio_clip.close()


def render_manga_video(
    script: Script,
    audio_paths: dict[int, str],
    output_path: str,
) -> str:
    storyboard_dir = Path("assets") / "manga" / "storyboards"
    shot_video_dir = Path("assets") / "manga" / "shots"
    storyboard_dir.mkdir(parents=True, exist_ok=True)
    shot_video_dir.mkdir(parents=True, exist_ok=True)
    bgm_path = os.getenv("BGM_PATH", "").strip() or None

    rendered_paths: list[str] = []
    for shot in script.shots:
        image_path = generate_storyboard_image(
            shot,
            storyboard_dir / f"shot_{shot.id:03d}.png",
        )
        video_path = assemble_manga_shot(
            image_path=image_path,
            audio_path=audio_paths[shot.id],
            output_path=shot_video_dir / f"shot_{shot.id:03d}.mp4",
            shot=shot,
            bgm_path=bgm_path,
        )
        resolved_transition = _resolve_transition(shot.transition)
        if shot.transition in {"flash", "wipe"}:
            print(
                f"[Manga] transition '{shot.transition}' for shot #{shot.id} "
                f"fallback to '{resolved_transition}'"
            )
        rendered_paths.append(video_path)

    final_output = Path(output_path)
    final_output.parent.mkdir(parents=True, exist_ok=True)
    return concatenate_shots(rendered_paths, str(final_output))
