import os
import re

from core.schema import Shot
from modules.script_agent import _build_system_prompt
from modules.video_agent import build_video_prompt


def _latin_ratio(text: str) -> float:
    if not text:
        return 0.0
    latin_count = len(re.findall(r"[A-Za-z]", text))
    return latin_count / max(1, len(text))


def _assert_no_english_style_terms(text: str) -> None:
    banned_terms = [
        "cinematic",
        "realistic",
        "modern urban",
        "comic style",
        "polished color grading",
        "idol romance",
        "suspense comic",
        "manga style",
    ]
    lowered = text.lower()
    for term in banned_terms:
        assert term not in lowered, f"System prompt contains English style term: {term}"


def main() -> None:
    previous_mode = os.getenv("ENGINE_MODE")
    try:
        os.environ["ENGINE_MODE"] = "drama"
        drama_prompt = _build_system_prompt("现代都市")
        assert "visual_prompt" in drama_prompt
        assert "character_action" in drama_prompt
        assert "location" in drama_prompt
        assert "character_goal" in drama_prompt
        assert "conflict" in drama_prompt
        assert "causal_link" in drama_prompt
        assert "所有 JSON 字段值必须使用中文" in drama_prompt
        assert "固定枚举值只允许保留这些英文 enum" in drama_prompt
        assert "不得输出英文场景描述" in drama_prompt
        assert "全片必须形成连续因果链" in drama_prompt
        assert 'manga_panel_layout 必须是 ""' in drama_prompt
        assert 'sfx 必须是 "none"' in drama_prompt
        assert 'motion_effect 必须是 "none"' in drama_prompt
        _assert_no_english_style_terms(drama_prompt)

        shot = Shot(
            id=1,
            visual_prompt="现实发布会现场，女主站在聚光灯下",
            dialogue="苏晚：我今天要揭穿真相。",
            emotion_tag="angry",
            duration_sec=5,
            has_characters=["heroine"],
            character_action="女主举起证据反击",
            location="公司发布会舞台",
            character_goal="女主要当众证明自己被背叛并夺回项目主导权",
            conflict="总裁和闺蜜公开羞辱女主，女主反击",
            causal_link="因为总裁宣布订婚羞辱女主，所以女主拿出证据反击",
            camera_movement="缓慢推进",
            lighting="现实短剧高反差灯光",
            composition="女主居中，反派在背景",
            manga_panel_layout="dramatic_full_page",
            speech_bubble_text="气泡文本",
            sfx="impact",
            motion_effect="slow_zoom_in",
        )
        drama_video_prompt = build_video_prompt(shot, "modern_city")
        assert "dramatic_full_page" not in drama_video_prompt
        assert "slow_zoom_in" not in drama_video_prompt
        assert "气泡文本" not in drama_video_prompt
        assert "人物目标：女主要当众证明自己被背叛并夺回项目主导权" in drama_video_prompt
        assert "地点：公司发布会舞台" in drama_video_prompt
        assert "冲突情绪：总裁和闺蜜公开羞辱女主，女主反击" in drama_video_prompt
        assert "因果推进：因为总裁宣布订婚羞辱女主，所以女主拿出证据反击" in drama_video_prompt
        assert "现实短剧实拍质感" in drama_video_prompt
        assert "保持同一角色外貌一致" in drama_video_prompt
        assert _latin_ratio(drama_video_prompt) < 0.08
        drama_pollution_terms = [
            "manga_panel",
            "speech bubble",
            "sfx",
            "motion effect",
            "comic",
            "panel",
            "漫画分镜",
            "气泡",
            "拟声",
            "动态漫画",
        ]
        for term in drama_pollution_terms:
            assert term not in drama_video_prompt, f"Drama prompt contains manga term: {term}"

        os.environ["ENGINE_MODE"] = "manga"
        manga_prompt = _build_system_prompt("现代都市")
        assert "manga 模式要求" in manga_prompt
        assert "允许使用漫画/漫剧术语" in manga_prompt
        assert "视觉描述仍必须中文化" in manga_prompt
        _assert_no_english_style_terms(manga_prompt)
        manga_shot = Shot(
            id=1,
            mode="manga",
            visual_prompt="现实发布会现场，漫画女主在舞台中央揭开秘密，realistic city atmosphere",
            dialogue="苏晚：真相就在这里。",
            emotion_tag="angry",
            duration_sec=5,
            has_characters=["heroine"],
            character_action="漫画女主举起证据，表情震惊，真实人物表演转为漫画角色表演",
            location="漫画发布会舞台",
            character_goal="女主要揭穿背叛并夺回项目",
            conflict="背叛者围攻女主，女主当场反击",
            causal_link="因为证据被公开，所以众人态度逆转",
            camera_movement="漫画镜头推进",
            lighting="抛光调色，dramatic comic lighting",
            composition="漫画分镜大特写",
            manga_panel_layout="dramatic_full_page manga panel layout",
            speech_bubble_text="气泡：真相就在这里",
            sfx="拟声：砰！",
            motion_effect="motion effect speed lines",
        )
        manga_video_prompt = build_video_prompt(manga_shot, "modern_city")
        assert "整页强戏剧分镜" in manga_video_prompt
        assert "速度线动态效果" in manga_video_prompt

        manga_pollution_terms = [
            "reality",
            "live-action",
            "cinematic",
            "realistic",
            "真实人物表演",
            "实拍",
            "现实短剧",
            "抛光调色",
            "polished color grading",
            "realistic city atmosphere",
            "modern urban cinematic style",
        ]
        lower_manga_prompt = manga_video_prompt.lower()
        for term in manga_pollution_terms:
            assert term.lower() not in lower_manga_prompt, (
                f"Manga prompt contains live-action term: {term}"
            )

        manga_positive_terms = ["漫剧", "漫画", "分镜", "气泡", "拟声", "动态漫画"]
        positive_hits = [term for term in manga_positive_terms if term in manga_video_prompt]
        assert len(positive_hits) >= 4, f"Manga prompt lacks positive manga signals: {positive_hits}"

        print("Drama prompt example:")
        print(drama_video_prompt)
        print("Manga prompt example:")
        print(manga_video_prompt)

        print("Drama/manga isolation verification passed")
    finally:
        if previous_mode is None:
            os.environ.pop("ENGINE_MODE", None)
        else:
            os.environ["ENGINE_MODE"] = previous_mode


if __name__ == "__main__":
    main()
