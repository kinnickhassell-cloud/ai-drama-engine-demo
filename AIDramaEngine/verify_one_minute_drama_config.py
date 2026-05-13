import os

from modules.script_agent import _build_system_prompt
from prepare_characters import build_character_cards


def _with_env(updates: dict[str, str | None]):
    previous = {key: os.getenv(key) for key in updates}
    for key, value in updates.items():
        if value is None:
            os.environ.pop(key, None)
        else:
            os.environ[key] = value
    return previous


def _restore_env(previous: dict[str, str | None]) -> None:
    for key, value in previous.items():
        if value is None:
            os.environ.pop(key, None)
        else:
            os.environ[key] = value


def _assert_default_prompt() -> None:
    previous = _with_env(
        {
            "ENGINE_MODE": "drama",
            "TARGET_DURATION_SEC": None,
            "TARGET_SHOT_COUNT": None,
        }
    )
    try:
        prompt = _build_system_prompt("爽文")
        assert "目标总时长：约 30 秒" in prompt
        assert "目标镜头数：必须生成 exactly 6 个 shots" in prompt
        assert "12 个连续因果镜头" not in prompt
        assert "six-shot story" not in prompt
    finally:
        _restore_env(previous)


def _assert_one_minute_prompt() -> None:
    previous = _with_env(
        {
            "ENGINE_MODE": "drama",
            "TARGET_DURATION_SEC": "60",
            "TARGET_SHOT_COUNT": "12",
        }
    )
    try:
        prompt = _build_system_prompt("爽文")
        assert "目标总时长：约 60 秒" in prompt
        assert "目标镜头数：必须生成 exactly 12 个 shots" in prompt
        assert "每个 shot 的 duration_sec 建议为 5 秒" in prompt
        assert "12 个连续因果镜头" in prompt
        assert "羞辱、反击、证据公开、局势逆转、情绪爆发和结尾钩子" in prompt
        assert "manga_panel_layout 必须是 \"\"" in prompt
        assert "drama 模式不得输出英文场景描述" in prompt
    finally:
        _restore_env(previous)


def _assert_character_cards() -> None:
    cards = build_character_cards(
        ["hero", "heroine", "villain"],
        "现代都市爽文：女主在发布会被羞辱后逆袭。",
        "assets/characters",
        seed=500,
    )
    by_role = {card["role"]: card for card in cards}
    assert "被羞辱后逆袭的女主" in by_role["heroine"]["temperament"]
    assert "坚韧、清醒、锋利感" in by_role["heroine"]["temperament"]
    assert "正派男性支持者或投资人" in by_role["hero"]["temperament"]
    assert "总裁未婚夫或背叛者" in by_role["villain"]["temperament"]

    positive_terms = [
        "真人短剧风格",
        "单人",
        "正脸",
        "半身像",
        "清晰五官",
        "干净背景",
        "均匀光线",
        "适合人脸识别",
    ]
    negative_terms = ["漫画", "二次元", "多人", "侧脸", "遮挡脸", "墨镜", "帽子", "脸部扭曲"]
    for card in cards:
        for term in positive_terms:
            assert term in card["image_prompt"], f"{card['role']} missing positive term: {term}"
        for term in negative_terms:
            assert term in card["negative_prompt"], f"{card['role']} missing negative term: {term}"
        assert card["output_path"].endswith(f"{card['role']}.jpg")


def main() -> None:
    _assert_default_prompt()
    _assert_one_minute_prompt()
    _assert_character_cards()
    print("One-minute drama configuration verification passed")


if __name__ == "__main__":
    main()
