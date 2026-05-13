from pathlib import Path

import numpy as np
from moviepy import (
    AudioFileClip,
    CompositeAudioClip,
    CompositeVideoClip,
    ImageClip,
    VideoFileClip,
    concatenate_videoclips,
)
from PIL import Image, ImageDraw, ImageFont

from core.schema import Shot


def _clip_subsection(clip, start: float, end: float):
    if hasattr(clip, "subclipped"):
        return clip.subclipped(start, end)
    return clip.subclip(start, end)


def _clip_with_audio(video_clip, audio_clip):
    if hasattr(video_clip, "with_audio"):
        return video_clip.with_audio(audio_clip)
    return video_clip.set_audio(audio_clip)


def _clip_with_duration(clip, duration: float):
    if hasattr(clip, "with_duration"):
        return clip.with_duration(duration)
    return clip.set_duration(duration)


def _clip_multiply_volume(clip, factor: float):
    if hasattr(clip, "with_volume_scaled"):
        return clip.with_volume_scaled(factor)
    if hasattr(clip, "volumex"):
        return clip.volumex(factor)
    return clip


def _loop_audio_clip(audio_clip, duration: float):
    if duration <= 0:
        return _clip_with_duration(audio_clip, 0)

    clips = []
    remaining = duration
    while remaining > 0:
        segment_duration = min(audio_clip.duration, remaining)
        clips.append(_clip_subsection(audio_clip, 0, segment_duration))
        remaining -= segment_duration

    if len(clips) == 1:
        return _clip_with_duration(clips[0], duration)

    from moviepy import concatenate_audioclips

    looped = concatenate_audioclips(clips)
    return _clip_with_duration(looped, duration)


def _find_chinese_font(font_size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    font_candidates = [
        Path("C:/Windows/Fonts/msyh.ttc"),
        Path("C:/Windows/Fonts/msyhbd.ttc"),
        Path("C:/Windows/Fonts/simhei.ttf"),
        Path("C:/Windows/Fonts/simsun.ttc"),
    ]
    for font_path in font_candidates:
        if font_path.exists():
            try:
                return ImageFont.truetype(str(font_path), font_size)
            except OSError:
                continue
    return ImageFont.load_default()


def _build_subtitle_clip(
    text: str,
    video_width: int,
    video_height: int,
    duration: float,
) -> ImageClip | None:
    subtitle = (text or "").strip()
    if not subtitle:
        return None

    font_size = max(24, int(video_height * 0.05))
    font = _find_chinese_font(font_size)
    max_text_width = int(video_width * 0.86)
    stroke_width = 2

    temp_image = Image.new("RGBA", (video_width, video_height), (0, 0, 0, 0))
    temp_draw = ImageDraw.Draw(temp_image)

    lines: list[str] = []
    current_line = ""
    for char in subtitle:
        test_line = current_line + char
        bbox = temp_draw.textbbox((0, 0), test_line, font=font, stroke_width=stroke_width)
        line_width = bbox[2] - bbox[0]
        if current_line and line_width > max_text_width:
            lines.append(current_line)
            current_line = char
        else:
            current_line = test_line
    if current_line:
        lines.append(current_line)

    line_heights = []
    line_widths = []
    for line in lines:
        bbox = temp_draw.textbbox((0, 0), line, font=font, stroke_width=stroke_width)
        line_widths.append(bbox[2] - bbox[0])
        line_heights.append(bbox[3] - bbox[1])

    line_spacing = max(8, font_size // 5)
    text_block_height = sum(line_heights) + line_spacing * max(0, len(lines) - 1)
    start_y = int(video_height * 0.9 - text_block_height)

    image = Image.new("RGBA", (video_width, video_height), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)

    y = start_y
    for line, line_width, line_height in zip(lines, line_widths, line_heights):
        x = (video_width - line_width) // 2
        draw.text(
            (x, y),
            line,
            font=font,
            fill="white",
            stroke_width=stroke_width,
            stroke_fill="black",
        )
        y += line_height + line_spacing

    subtitle_array = np.array(image)
    subtitle_clip = ImageClip(subtitle_array, transparent=True)
    return _clip_with_duration(subtitle_clip, duration)


def assemble_shot(
    video_path: str,
    audio_path: str,
    output_path: str,
    shot: Shot,
    bgm_path: str | None = None,
) -> str:
    output = Path(output_path)
    output.parent.mkdir(parents=True, exist_ok=True)

    video_clip = VideoFileClip(video_path)
    audio_clip = AudioFileClip(audio_path)
    bgm_clip = None
    looped_bgm_clip = None
    mixed_audio_clip = None
    trimmed_video = None
    trimmed_audio = None
    base_clip = None
    final_clip = None
    subtitle_clip = None

    try:
        target_duration = min(video_clip.duration, audio_clip.duration)
        trimmed_video = _clip_subsection(video_clip, 0, target_duration)
        trimmed_audio = _clip_subsection(audio_clip, 0, target_duration)
        final_audio = trimmed_audio

        if bgm_path:
            bgm_file = Path(bgm_path)
            if bgm_file.exists():
                bgm_clip = AudioFileClip(str(bgm_file))
                looped_bgm_clip = _loop_audio_clip(bgm_clip, target_duration)
                quiet_bgm_clip = _clip_multiply_volume(looped_bgm_clip, 0.3)
                mixed_audio_clip = CompositeAudioClip([quiet_bgm_clip, trimmed_audio])
                final_audio = _clip_with_duration(mixed_audio_clip, target_duration)

        base_clip = _clip_with_audio(trimmed_video, final_audio)
        subtitle_clip = _build_subtitle_clip(
            shot.dialogue,
            int(trimmed_video.w),
            int(trimmed_video.h),
            target_duration,
        )
        if subtitle_clip is not None:
            final_clip = CompositeVideoClip([base_clip, subtitle_clip], size=trimmed_video.size)
            final_clip = _clip_with_duration(final_clip, target_duration)
            final_clip = _clip_with_audio(final_clip, final_audio)
        else:
            final_clip = base_clip
        final_clip.write_videofile(str(output))
        return str(output)
    finally:
        if subtitle_clip is not None:
            subtitle_clip.close()
        if final_clip is not None:
            final_clip.close()
        if base_clip is not None and base_clip is not final_clip:
            base_clip.close()
        if trimmed_audio is not None:
            trimmed_audio.close()
        if trimmed_video is not None:
            trimmed_video.close()
        if mixed_audio_clip is not None:
            mixed_audio_clip.close()
        if looped_bgm_clip is not None:
            looped_bgm_clip.close()
        if bgm_clip is not None:
            bgm_clip.close()
        audio_clip.close()
        video_clip.close()


def concatenate_shots(shot_paths: list[str], output_path: str) -> str:
    output = Path(output_path)
    output.parent.mkdir(parents=True, exist_ok=True)

    clips = [VideoFileClip(path) for path in shot_paths]
    final_clip = None
    transition_duration = 0.5

    try:
        if not clips:
            raise ValueError("No shot videos were provided for concatenation.")

        prepared_clips = []
        for index, clip in enumerate(clips):
            if index == 0:
                prepared_clips.append(clip)
                continue

            if hasattr(clip, "crossfadein"):
                prepared_clips.append(clip.crossfadein(transition_duration))
            else:
                prepared_clips.append(clip)

        final_clip = concatenate_videoclips(
            prepared_clips,
            method="compose",
            padding=-transition_duration,
        )
        final_clip.write_videofile(str(output))
        return str(output)
    finally:
        if final_clip is not None:
            final_clip.close()
        for clip in clips:
            clip.close()
