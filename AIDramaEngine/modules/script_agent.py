import json
import os
from typing import Any, Dict, List

import requests

from core.schema import Script, Shot, normalize_engine_mode
from modules.style_presets import DEFAULT_VISUAL_STYLE, get_style_preset


BASE_SYSTEM_PROMPT = """
你是短剧/漫剧导演分镜生成引擎。
必须只输出纯 JSON。
所有 JSON 字段值必须使用中文，除固定枚举值外不得输出英文风格短语。
固定枚举值只允许保留这些英文 enum：mode、has_characters、shot_type、beat、transition、motion_effect、sfx 的合法枚举值。
JSON 格式必须严格遵循：
{"title":"剧名","shots":[{"id":1,"mode":"drama","visual_prompt":"镜头画面描述","dialogue":"台词","emotion_tag":"neutral","duration_sec":5,"has_characters":["hero"],"shot_type":"close_up","beat":"opening_hook","camera_movement":"镜头运动","lighting":"灯光设计","composition":"构图","character_action":"角色动作","location":"地点","character_goal":"人物目标","conflict":"冲突或情绪","causal_link":"与前后镜头的因果推进","negative_prompt":"画面模糊、脸部扭曲、多余手指、肢体错误、低质量"}]}
shot_type 只能使用："establishing_shot", "wide_shot", "close_up", "medium_shot", "two_shot", "standard"
has_characters 只能使用："hero", "heroine", "villain"。合法示例：["hero"], ["heroine"], ["villain"], ["hero","heroine"], ["hero","villain"]，无角色则 []。
beat 只能使用："opening_hook", "conflict", "emotional_turn", "reversal", "cliffhanger", "standard"。
每个镜头必须包含：mode, beat, camera_movement, lighting, composition, character_action, negative_prompt。
每个镜头必须包含：location, character_goal, conflict, causal_link。
每个镜头也必须包含：manga_panel_layout, speech_bubble_text, sfx, transition, motion_effect。
结构规则：
- 前 1-2 个镜头必须是 opening_hook。
- 中段必须包含 conflict 或 emotional_turn。
- 后段必须包含 reversal 或 cliffhanger。
dialogue 必须中文。
negative_prompt 必须使用中文质量控制词，例如：画面模糊、脸部扭曲、多余手指、肢体错误、低质量。
transition 只能使用：cut, fade, flash, wipe。
motion_effect 只能使用：slow_zoom_in, slow_zoom_out, pan_left, pan_right, tilt_up, tilt_down, none。
sfx 只能使用：none, heartbeat, whoosh, impact, suspense_hit, soft_chime。
不要包含 markdown 代码块、解释或任何额外文本。
""".strip()

DRAMA_MODE_INSTRUCTION = """
drama 模式要求：
- 只输出现实短剧镜头，不输出漫画、漫剧、分格、气泡、拟声等画面内容。
- visual_prompt、camera_movement、lighting、composition、character_action、location、character_goal、conflict、causal_link 必须中文。
- dialogue 和字幕相关内容必须中文。
- drama 模式不得输出英文场景描述，不得输出英文风格短语。
- drama 模式不得把漫画/漫剧字段内容填入 visual_prompt、composition、character_action 等画面字段。
- manga_panel_layout 必须是 ""。
- speech_bubble_text 必须是 ""。
- sfx 必须是 "none"。
- transition 只能使用 cut 或 fade。
- motion_effect 必须是 "none"。
- 每个镜头必须明确：谁出现、在哪里、做什么、冲突/情绪是什么、人物目标是什么、该镜头如何承接或推动下一镜头。
- 全片必须形成连续因果链，不能是互不相干的视觉描述。
""".strip()

MANGA_MODE_INSTRUCTION = """
manga 模式要求：
- 允许使用漫画/漫剧术语，但视觉描述仍必须中文化，不得中英混杂。
- manga_panel_layout、speech_bubble_text、sfx、transition、motion_effect 应提供有意义的漫画分镜、气泡、拟声、转场和动态效果。
- visual_prompt、character_action、location、character_goal、conflict、causal_link 仍需保留人物、地点、动作、目标、冲突和因果推进。
""".strip()

GENRE_STYLES = {
    "爽文": (
        "建立高爽感逆袭基调：强反转、强打脸、主角自信、回报迅速，对白要短促有压迫感。"
    ),
    "甜宠": (
        "建立甜宠恋爱基调：暧昧拉扯、温柔互动、轻松亲密，对白要柔和、甜而不腻。"
    ),
    "悬疑": (
        "建立悬疑基调：秘密、误导、视觉紧张、细节不安和悬念收束，对白要克制、有层次。"
    ),
    "古风": (
        "建立古风基调：典雅画面、古典氛围、克制情绪和诗性张力，对白要精炼、有古意。"
    ),
    "现代都市": (
        "建立现代都市基调：现代生活、时尚场景、现实关系冲突和有情绪抓力的中文对白。"
    ),
}

ALLOWED_CHARACTER_TAGS = {"hero", "heroine", "villain"}
ALLOWED_BEATS = {
    "opening_hook",
    "conflict",
    "emotional_turn",
    "reversal",
    "cliffhanger",
    "standard",
}
ALLOWED_TRANSITIONS = {"cut", "fade", "flash", "wipe"}
ALLOWED_MOTION_EFFECTS = {
    "slow_zoom_in",
    "slow_zoom_out",
    "pan_left",
    "pan_right",
    "tilt_up",
    "tilt_down",
    "none",
}
ALLOWED_SFX = {"none", "heartbeat", "whoosh", "impact", "suspense_hit", "soft_chime"}


def _get_system_proxy() -> dict:
    proxy = os.getenv("HTTPS_PROXY") or os.getenv("HTTP_PROXY")
    if not proxy:
        try:
            import winreg

            key = winreg.OpenKey(
                winreg.HKEY_CURRENT_USER,
                r"Software\Microsoft\Windows\CurrentVersion\Internet Settings",
            )
            server, _ = winreg.QueryValueEx(key, "ProxyServer")
            enabled, _ = winreg.QueryValueEx(key, "ProxyEnable")
            if enabled and server:
                proxy = f"http://{server}"
        except Exception:
            pass
    return {"http": proxy, "https": proxy} if proxy else {}


def _strip_code_fences(content: str) -> str:
    cleaned = content.strip()

    if cleaned.startswith("```json"):
        cleaned = cleaned[len("```json") :].strip()
    elif cleaned.startswith("```"):
        cleaned = cleaned[len("```") :].strip()

    if cleaned.endswith("```"):
        cleaned = cleaned[:-3].strip()

    return cleaned


def _build_chat_completions_endpoint(base_url: str) -> str:
    normalized = (base_url or "").strip().rstrip("/")
    return f"{normalized}/chat/completions"


def _read_positive_int_env(name: str, default: int) -> int:
    raw_value = os.getenv(name, "").strip()
    if not raw_value:
        return default
    try:
        value = int(raw_value)
    except ValueError:
        return default
    return value if value > 0 else default


def _build_script(payload: Dict[str, Any]) -> Script:
    engine_mode = normalize_engine_mode(os.getenv("ENGINE_MODE", "drama"))
    shots_payload: List[Dict[str, Any]] = payload.get("shots", [])
    shots = [
        Shot(
            id=int(item["id"]),
            mode=normalize_engine_mode(str(item.get("mode", engine_mode)), default=engine_mode),
            visual_prompt=str(item["visual_prompt"]),
            dialogue=str(item["dialogue"]),
            emotion_tag=str(item["emotion_tag"]),
            duration_sec=float(item["duration_sec"]),
            has_characters=[
                str(role).strip().lower()
                for role in item.get("has_characters", [])
                if str(role).strip().lower() in ALLOWED_CHARACTER_TAGS
            ],
            shot_type=str(item.get("shot_type", "standard")),
            beat=(
                str(item.get("beat", "standard")).strip()
                if str(item.get("beat", "standard")).strip() in ALLOWED_BEATS
                else "standard"
            ),
            camera_movement=str(item.get("camera_movement", "")),
            lighting=str(item.get("lighting", "")),
            composition=str(item.get("composition", "")),
            character_action=str(item.get("character_action", "")),
            location=str(item.get("location", "")),
            character_goal=str(item.get("character_goal", "")),
            conflict=str(item.get("conflict", "")),
            causal_link=str(item.get("causal_link", "")),
            negative_prompt=str(item.get("negative_prompt", "")),
            manga_panel_layout=str(item.get("manga_panel_layout", "")),
            speech_bubble_text=str(item.get("speech_bubble_text", "")),
            sfx=(
                str(item.get("sfx", "none")).strip()
                if str(item.get("sfx", "none")).strip() in ALLOWED_SFX
                else "none"
            ),
            transition=(
                str(item.get("transition", "fade")).strip()
                if str(item.get("transition", "fade")).strip() in ALLOWED_TRANSITIONS
                else "fade"
            ),
            motion_effect=(
                str(item.get("motion_effect", "slow_zoom_in")).strip()
                if str(item.get("motion_effect", "slow_zoom_in")).strip() in ALLOWED_MOTION_EFFECTS
                else "slow_zoom_in"
            ),
        )
        for item in shots_payload
    ]
    return Script(title=str(payload["title"]), shots=shots)


def _build_system_prompt(genre: str) -> str:
    style_instruction = GENRE_STYLES.get(genre, GENRE_STYLES["现代都市"])
    engine_mode = normalize_engine_mode(os.getenv("ENGINE_MODE", "drama"))
    target_duration_sec = _read_positive_int_env("TARGET_DURATION_SEC", 30)
    target_shot_count = _read_positive_int_env("TARGET_SHOT_COUNT", 6)
    shot_quality_style = os.getenv("SHOT_QUALITY_STYLE", "cinematic").strip().lower() or "cinematic"
    visual_style = os.getenv("VISUAL_STYLE", DEFAULT_VISUAL_STYLE).strip() or DEFAULT_VISUAL_STYLE
    preset = get_style_preset(visual_style)
    quality_style_label = {
        "standard": "标准清晰",
        "premium": "精致高级",
        "cinematic": "短剧化镜头",
    }.get(shot_quality_style, "短剧化镜头")
    quality_instruction = {
        "standard": (
            "镜头描述保持清楚直接，画面简单但可执行。"
        ),
        "premium": (
            "镜头需要更精致，包含服装细节、更丰富环境和更明确的光影设计。"
        ),
        "cinematic": (
            "镜头需要有明确运镜、景深层次、戏剧化构图和短剧化光影。"
        ),
    }.get(
        shot_quality_style,
        "镜头需要有明确运镜、景深层次、戏剧化构图和短剧化光影。",
    )
    one_minute_instruction = (
        "当 TARGET_DURATION_SEC=60 且 TARGET_SHOT_COUNT=12 时，必须生成 12 个连续因果镜头，"
        "覆盖羞辱、反击、证据公开、局势逆转、情绪爆发和结尾钩子。\n"
        if target_duration_sec == 60 and target_shot_count == 12
        else ""
    )
    return (
        f"{BASE_SYSTEM_PROMPT}\n"
        f'题材："{genre}"。\n'
        f'生成模式："{engine_mode}"。\n'
        f"目标总时长：约 {target_duration_sec} 秒。\n"
        f"目标镜头数：必须生成 exactly {target_shot_count} 个 shots。\n"
        "每个 shot 的 duration_sec 建议为 5 秒，并保持所有镜头连续因果推进。\n"
        f"{one_minute_instruction}"
        f'视觉风格键："{visual_style}"。\n'
        f'镜头质量："{quality_style_label}"。\n'
        f"{style_instruction}\n"
        f"{preset['script_instruction']}\n"
        f"{quality_instruction}\n"
        f"{DRAMA_MODE_INSTRUCTION if engine_mode == 'drama' else MANGA_MODE_INSTRUCTION}\n"
        "确保画面描述、节奏、冲突类型和对白都清楚体现该题材，并保持中文表达。"
    )


def generate_script(outline: str, genre: str = "现代都市") -> Script:
    api_key = os.getenv("LLM_API_KEY")
    base_url = os.getenv("LLM_API_URL", "https://api.deepseek.com")
    model = os.getenv("LLM_MODEL", "deepseek-v4-pro")

    if not api_key:
        raise RuntimeError(
            "未配置 LLM_API_KEY。修复建议：请在 .env 或启动器中填写可用的 LLM API Key。"
        )

    payload = {
        "model": model,
        "messages": [
            {"role": "system", "content": _build_system_prompt(genre)},
            {
                "role": "user",
                "content": f"Script genre: {genre}\nStory outline: {outline}",
            },
        ],
        "temperature": 0.7,
    }
    last_error: requests.RequestException | None = None
    for attempt in range(1, 4):
        try:
            response = requests.post(
                _build_chat_completions_endpoint(base_url),
                headers={
                    "Authorization": f"Bearer {api_key}",
                    "Content-Type": "application/json",
                },
                json=payload,
                proxies=_get_system_proxy(),
                timeout=120,
            )
            response.raise_for_status()
            break
        except requests.RequestException as exc:
            last_error = exc
            if attempt == 3:
                raise RuntimeError(
                    "剧本生成接口请求超时或网络失败。修复建议：请检查 DeepSeek 网络连接/API 状态，"
                    "稍后重试；如果频繁发生，可换用更稳定的 LLM_API_URL 或降低剧本复杂度。"
                ) from exc
            print(f"[Warning] Script generation request failed, retrying ({attempt}/3): {exc}")
    else:
        raise RuntimeError("剧本生成接口请求失败。") from last_error

    data = response.json()
    content = data["choices"][0]["message"]["content"]
    cleaned_content = _strip_code_fences(content)
    script_payload = json.loads(cleaned_content)
    return _build_script(script_payload)
