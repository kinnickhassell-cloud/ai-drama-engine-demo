import json
import re
from dataclasses import asdict, dataclass, field
from pathlib import Path

SUBTITLE_PUNCTUATION = "，。！？；：,.!?;:"
HOOK_DIALOGUE_KEYWORDS = [
    "为什么",
    "你敢",
    "住手",
    "等等",
    "救命",
    "秘密",
    "背叛",
    "离婚",
    "复仇",
    "真相",
    "不能",
    "别走",
    "谁",
]
HOOK_VISUAL_KEYWORDS = [
    "shock",
    "danger",
    "secret",
    "betrayal",
    "confrontation",
    "crying",
    "chase",
    "reveal",
    "tense",
    "dramatic",
    "emergency",
]
VISUAL_DESCRIPTION_FIELDS = (
    "visual_prompt",
    "camera_movement",
    "lighting",
    "composition",
    "character_action",
)
MANGA_STYLE_FIELDS = (
    "manga_panel_layout",
    "speech_bubble_text",
    "sfx",
    "transition",
    "motion_effect",
)
LOCATION_KEYWORDS = [
    "发布会",
    "大厅",
    "舞台",
    "走廊",
    "门口",
    "办公室",
    "酒店",
    "press conference",
    "hall",
    "stage",
    "aisle",
    "office",
    "room",
    "exit",
]
ACTION_KEYWORDS = [
    "走",
    "拿",
    "按",
    "推",
    "揭穿",
    "宣布",
    "举起",
    "转身",
    "站",
    "步",
    "walk",
    "press",
    "push",
    "raise",
    "reveal",
    "hold",
    "point",
    "stride",
]
EMOTION_KEYWORDS = [
    "愤怒",
    "震惊",
    "害怕",
    "冷笑",
    "决绝",
    "泪",
    "哭",
    "怒",
    "shock",
    "anger",
    "tense",
    "dramatic",
    "crying",
    "horror",
    "disbelief",
]
GOAL_KEYWORDS = [
    "揭穿",
    "反击",
    "证明",
    "拿出",
    "公布",
    "离开",
    "逃",
    "复仇",
    "上市",
    "announce",
    "reveal",
    "prove",
    "confront",
    "expose",
    "escape",
    "walk away",
]
CONFLICT_KEYWORDS = [
    "羞辱",
    "背叛",
    "订婚",
    "证据",
    "真爱",
    "不仁",
    "不义",
    "怎么会",
    "chaos",
    "mock",
    "sneer",
    "evidence",
    "betrayal",
    "horror",
    "disbelief",
    "recoil",
]
CAUSAL_KEYWORDS = [
    "既然",
    "所以",
    "因此",
    "于是",
    "这就是",
    "从今天起",
    "现在",
    "再见",
    "because",
    "therefore",
    "then",
    "so",
]
GENERIC_VISUAL_TERMS = {
    "dramatic",
    "cinematic",
    "high contrast",
    "lighting",
    "composition",
    "medium shot",
    "wide shot",
    "close-up",
    "close up",
    "spotlight",
    "backlight",
}
STOPWORDS = {
    "the",
    "and",
    "with",
    "from",
    "that",
    "this",
    "while",
    "into",
    "behind",
    "their",
    "there",
    "have",
    "still",
    "then",
    "wide",
    "shot",
    "close",
    "medium",
    "lighting",
    "composition",
    "dramatic",
    "cinematic",
}


@dataclass
class QualityIssue:
    level: str
    scope: str
    message: str


@dataclass
class ShotQualityRecord:
    shot_id: int
    dialogue: str
    audio_path: str = ""
    video_path: str = ""
    storyboard_path: str = ""
    similarity: float | None = None
    attempts: int = 0
    reference_image: str = ""
    role: str = ""
    mode: str = ""
    location: str = ""
    character_goal: str = ""
    conflict: str = ""
    causal_link: str = ""
    max_retries_reached: bool = False
    issues: list[QualityIssue] = field(default_factory=list)


@dataclass
class QualityReport:
    status: str
    publish_score: int
    mode: str
    output_path: str
    duration_sec: float
    shots_total: int
    shots_passed: int
    shots_failed: int
    issues: list[QualityIssue] = field(default_factory=list)
    shots: list[ShotQualityRecord] = field(default_factory=list)
    market_baseline: dict = field(default_factory=dict)


def _status_label(status: str) -> str:
    return {
        "publishable": "可发布",
        "needs_review": "需复查",
        "failed": "不通过",
    }.get(status, status)


def _issue_label(level: str) -> str:
    return {
        "error": "错误",
        "warning": "警告",
        "info": "信息",
    }.get(level, level)


def _build_release_advice(report: QualityReport) -> list[str]:
    if report.status == "publishable":
        return [
            "可以直接进入发布流程。",
            "发布前建议快速抽看首尾镜头，确认字幕、转场和配乐符合预期。",
        ]
    if report.status == "needs_review":
        return [
            "建议先处理下方警告项，再决定是否发布。",
            "优先复查相似度偏低、达到重试上限或音视频时长差较大的镜头。",
        ]
    return [
        "当前不建议发布。",
        "请先修复错误项，再重新生成或重新验收对应镜头。",
    ]


def _dimension_status(score: int) -> str:
    if score >= 85:
        return "strong"
    if score >= 70:
        return "watch"
    return "weak"


def _baseline_status(overall_score: int, dimensions: list[dict]) -> str:
    content_dimensions = [item for item in dimensions if item.get("category") == "成片验收"]
    scores = [int(item.get("score", 0)) for item in content_dimensions]
    if not scores:
        return "必须返工"
    if any(score < 60 for score in scores):
        return "必须返工"
    if any(score < 75 for score in scores):
        return "内部试投"
    if all(score >= 85 for score in scores) and overall_score >= 88:
        return "平台可发"
    return "内部试投"


def _summarize_shot_result(shot: ShotQualityRecord) -> str:
    if any(issue.level == "error" for issue in shot.issues):
        return "不通过"
    if any(issue.level == "warning" for issue in shot.issues):
        return "需复查"
    return "通过"


def _issue_priority(issue: QualityIssue) -> tuple[int, int, str]:
    level_rank = 0 if issue.level == "error" else 1 if issue.level == "warning" else 2
    scope_rank = 0 if issue.scope == "final_output" else 1
    return (level_rank, scope_rank, issue.scope)


def _build_regeneration_reasons(shot: ShotQualityRecord) -> list[str]:
    reasons: list[str] = []
    if any(issue.level == "error" for issue in shot.issues):
        reasons.append("存在错误项")
    if shot.similarity is not None and shot.similarity < 0.55:
        reasons.append("相似度低于 0.55")
    if shot.max_retries_reached:
        reasons.append("已达到最大重试次数")
    if any(
        issue.level == "warning" and "Audio/video duration gap is large" in issue.message
        for issue in shot.issues
    ):
        reasons.append("音视频时长差过大")
    return reasons


def _collect_regeneration_candidates(
    shots: list[ShotQualityRecord],
) -> list[tuple[ShotQualityRecord, list[str]]]:
    candidates: list[tuple[ShotQualityRecord, list[str]]] = []
    for shot in shots:
        reasons = _build_regeneration_reasons(shot)
        if reasons:
            candidates.append((shot, reasons))
    return candidates


def _load_script_snapshot() -> dict | None:
    script_path = Path("assets") / "reports" / "latest_script.json"
    if not script_path.exists():
        return None
    try:
        return json.loads(script_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return None


def _build_shot_payload_map(script_payload: dict | None) -> dict[int, dict]:
    shot_map: dict[int, dict] = {}
    if not script_payload:
        return shot_map
    for shot in script_payload.get("shots", []):
        if isinstance(shot, dict):
            shot_map[int(shot.get("id", 0) or 0)] = shot
    return shot_map


def _extract_shot_roles(script_payload: dict | None) -> dict[int, list[str]]:
    shot_map = _build_shot_payload_map(script_payload)
    return {
        shot_id: list(shot.get("has_characters", []) or [])
        for shot_id, shot in shot_map.items()
    }


def _hydrate_report_shot_evidence(report: QualityReport, script_payload: dict | None) -> None:
    shot_map = _build_shot_payload_map(script_payload)
    for shot_record in report.shots:
        shot_payload = shot_map.get(shot_record.shot_id, {})
        if not shot_record.mode:
            shot_record.mode = str(shot_payload.get("mode", report.mode) or report.mode)
        if not shot_record.role:
            roles = list(shot_payload.get("has_characters", []) or [])
            shot_record.role = ",".join(str(role) for role in roles)
        if not shot_record.location:
            shot_record.location = str(shot_payload.get("location", "") or "")
        if not shot_record.character_goal:
            shot_record.character_goal = str(shot_payload.get("character_goal", "") or "")
        if not shot_record.conflict:
            shot_record.conflict = str(shot_payload.get("conflict", "") or "")
        if not shot_record.causal_link:
            shot_record.causal_link = str(shot_payload.get("causal_link", "") or "")


def _contains_latin(text: str) -> bool:
    return bool(re.search(r"[A-Za-z]", text or ""))


def _contains_cjk(text: str) -> bool:
    return bool(re.search(r"[\u4e00-\u9fff]", text or ""))


def _extract_tokens(text: str) -> set[str]:
    tokens = {
        token.lower()
        for token in re.findall(r"[A-Za-z]{4,}", text or "")
        if token.lower() not in STOPWORDS
    }
    return tokens


def _has_any_keyword(text: str, keywords: list[str]) -> bool:
    lowered = (text or "").lower()
    return any(keyword.lower() in lowered for keyword in keywords)


def _combined_shot_text(shot: dict) -> str:
    return " ".join(
        str(shot.get(field, "") or "")
        for field in (
            "visual_prompt",
            "dialogue",
            "composition",
            "character_action",
            "location",
            "character_goal",
            "conflict",
            "causal_link",
            "beat",
            "shot_type",
        )
    )


def _looks_generic_visual_text(text: str) -> bool:
    lowered = (text or "").lower()
    if len(text.strip()) < 18:
        return True
    generic_hits = sum(1 for term in GENERIC_VISUAL_TERMS if term in lowered)
    concrete_hits = sum(
        1
        for keywords in (LOCATION_KEYWORDS, ACTION_KEYWORDS, EMOTION_KEYWORDS, CONFLICT_KEYWORDS)
        if _has_any_keyword(text, keywords)
    )
    return generic_hits >= 2 and concrete_hits <= 1


def _score_script_dimension(report: QualityReport, script_payload: dict | None) -> dict:
    score = 100
    evidence: list[str] = []
    issues: list[str] = []
    shots_payload = script_payload.get("shots", []) if script_payload else []
    shot_count = len(shots_payload) if shots_payload else report.shots_total
    evidence.append(f"镜头数：{shot_count}")

    non_empty_dialogue = sum(1 for shot in report.shots if (shot.dialogue or "").strip())
    dialogue_ratio = non_empty_dialogue / max(1, len(report.shots))
    evidence.append(f"有效台词覆盖率：{dialogue_ratio:.0%}")
    if dialogue_ratio < 1.0:
        score -= 20
        issues.append("存在空台词镜头，脚本成片表达不完整。")

    if shot_count < 3:
        score -= 18
        issues.append("镜头数量偏少，短剧叙事层次不足。")
    if shot_count < 5:
        score -= 18
        issues.append("镜头数少于 5，明显低于短剧市场常见最低完成度。")
    elif shot_count < 6:
        score -= 8
        issues.append("镜头数少于 6，建议补足关键反转和收束镜头。")

    if script_payload:
        rich_shots = 0
        beat_coverage = set()
        opening_hook_in_first_two = False
        for shot in shots_payload:
            if not isinstance(shot, dict):
                continue
            filled = sum(
                1
                for key in ("visual_prompt", "camera_movement", "lighting", "composition", "character_action")
                if str(shot.get(key, "") or "").strip()
            )
            if filled >= 4:
                rich_shots += 1
            beat = str(shot.get("beat", "") or "").strip()
            if beat:
                beat_coverage.add(beat)
            shot_id = int(shot.get("id", 0) or 0)
            if shot_id in (1, 2) and beat == "opening_hook":
                opening_hook_in_first_two = True
        richness_ratio = rich_shots / max(1, shot_count)
        evidence.append(f"导演分镜信息完整镜头占比：{richness_ratio:.0%}")
        evidence.append(f"叙事节拍覆盖：{', '.join(sorted(beat_coverage)) or '无'}")
        if richness_ratio < 0.7:
            score -= 15
            issues.append("导演分镜字段不够完整，难以稳定驱动画面质量。")
        if len(beat_coverage) < 3:
            score -= 12
            issues.append("脚本节拍层次不足，容易影响爽点和留存。")
        if not opening_hook_in_first_two:
            score -= 20
            issues.append("前 2 镜头未建立 opening_hook，开场抓力不足。")
        if "conflict" not in beat_coverage:
            score -= 18
            issues.append("脚本缺少 conflict，核心冲突不成立。")
        if "reversal" not in beat_coverage and "cliffhanger" not in beat_coverage:
            score -= 18
            issues.append("脚本缺少 reversal 或 cliffhanger，结尾传播力不足。")
    else:
        score -= 12
        issues.append("缺少 latest_script.json，脚本维度只能做弱校验。")

    return {
        "name": "脚本",
        "category": "成片验收",
        "score": max(0, score),
        "status": _dimension_status(max(0, score)),
        "evidence": evidence,
        "issues": issues,
    }


def _score_storyboard_dimension(report: QualityReport, script_payload: dict | None) -> dict:
    score = 100
    evidence: list[str] = []
    issues: list[str] = []
    storyboard_count = sum(1 for shot in report.shots if shot.storyboard_path and Path(shot.storyboard_path).exists())
    evidence.append(f"有效分镜图数量：{storyboard_count}/{report.shots_total}")

    if report.mode == "manga":
        if storyboard_count < report.shots_total:
            score -= int(35 * (report.shots_total - storyboard_count) / max(1, report.shots_total))
            issues.append("漫剧存在缺失分镜图的镜头。")
    else:
        if script_payload:
            shots_payload = script_payload.get("shots", [])
            designed = 0
            for shot in shots_payload:
                if not isinstance(shot, dict):
                    continue
                if any(str(shot.get(key, "") or "").strip() for key in ("shot_type", "composition", "lighting")):
                    designed += 1
            design_ratio = designed / max(1, len(shots_payload) or report.shots_total)
            evidence.append(f"分镜设计字段覆盖率：{design_ratio:.0%}")
            if design_ratio < 0.8:
                score -= 22
                issues.append("分镜设计字段覆盖率偏低，画面调度不够稳定。")
        else:
            score -= 10
            issues.append("缺少脚本快照，分镜设计只能做弱校验。")

    if any(not shot.video_path for shot in report.shots):
        score -= 12
        issues.append("存在镜头视频缺失，分镜落地不完整。")

    return {
        "name": "分镜",
        "category": "成片验收",
        "score": max(0, score),
        "status": _dimension_status(max(0, score)),
        "evidence": evidence,
        "issues": issues,
    }


def _score_character_dimension(report: QualityReport, script_payload: dict | None) -> dict:
    score = 100
    evidence: list[str] = []
    issues: list[str] = []
    character_shots = 0
    scored_similarities: list[float] = []
    unverified_character_shots = 0
    unverified_multi_character_shots = 0
    missing_reference_roles: set[str] = set()

    shot_roles = _extract_shot_roles(script_payload)

    for shot in report.shots:
        roles = shot_roles.get(shot.shot_id, [])
        if roles:
            character_shots += 1
            if not (shot.reference_image or "").strip():
                missing_reference_roles.update(str(role) for role in roles)
            if shot.similarity is None:
                unverified_character_shots += 1
                if len(roles) >= 2:
                    unverified_multi_character_shots += 1
        if shot.similarity is not None:
            scored_similarities.append(float(shot.similarity))
        if shot.max_retries_reached:
            score -= 10
            issues.append(f"镜头 #{shot.shot_id:03d} 达到最大重试次数。")

    avg_similarity = round(sum(scored_similarities) / len(scored_similarities), 3) if scored_similarities else None
    evidence.append(f"角色镜头数：{character_shots}")
    evidence.append(f"平均相似度：{avg_similarity if avg_similarity is not None else '未校验'}")
    evidence.append(f"未校验角色镜头：{unverified_character_shots}")
    evidence.append(f"缺少参考图角色：{', '.join(sorted(missing_reference_roles)) or '无'}")
    if missing_reference_roles:
        score -= min(30, len(missing_reference_roles) * 12)
        issues.append(f"缺少角色参考图：{', '.join(sorted(missing_reference_roles))}。")
    if scored_similarities:
        low_count = sum(1 for sim in scored_similarities if sim < 0.6)
        if low_count:
            score -= min(35, low_count * 8)
            issues.append(f"有 {low_count} 个镜头相似度低于 0.60。")
    if character_shots and unverified_character_shots:
        score -= min(30, unverified_character_shots * 10)
        issues.append("存在角色镜头但没有有效一致性校验。")
        score = min(score, 60 if unverified_multi_character_shots else 70)
        if unverified_multi_character_shots:
            issues.append("存在多角色镜头未做一致性校验，角色风险显著。")

    return {
        "name": "角色一致性",
        "category": "成片验收",
        "score": max(0, score),
        "status": _dimension_status(max(0, score)),
        "evidence": evidence,
        "issues": issues,
    }


def _score_audio_dimension(report: QualityReport) -> dict:
    score = 100
    evidence: list[str] = []
    issues: list[str] = []
    valid_audio = 0
    duration_samples: list[float] = []

    for shot in report.shots:
        audio_path = Path(shot.audio_path) if shot.audio_path else None
        if not audio_path or not audio_path.exists():
            score -= 20
            issues.append(f"镜头 #{shot.shot_id:03d} 缺少音频文件。")
            continue
        valid_audio += 1
        duration = _read_audio_duration(str(audio_path))
        duration_samples.append(duration)
        if duration <= 0.3:
            score -= 12
            issues.append(f"镜头 #{shot.shot_id:03d} 音频过短。")

    evidence.append(f"有效音频镜头：{valid_audio}/{report.shots_total}")
    if duration_samples:
        avg_duration = sum(duration_samples) / len(duration_samples)
        evidence.append(f"平均单镜头音频时长：{avg_duration:.2f}s")

    return {
        "name": "音频",
        "category": "成片验收",
        "score": max(0, score),
        "status": _dimension_status(max(0, score)),
        "evidence": evidence,
        "issues": issues,
    }


def _score_subtitle_dimension(report: QualityReport, script_payload: dict | None) -> dict:
    score = 100
    evidence: list[str] = []
    issues: list[str] = []
    shot_roles = _extract_shot_roles(script_payload)

    dialogue_ready = sum(1 for shot in report.shots if (shot.dialogue or "").strip())
    evidence.append(f"可用于字幕的台词镜头：{dialogue_ready}/{report.shots_total}")
    if dialogue_ready < report.shots_total:
        score -= int(30 * (report.shots_total - dialogue_ready) / max(1, report.shots_total))
        issues.append("存在空台词镜头，字幕不可完整烧录。")

    assembled_video_count = sum(1 for shot in report.shots if shot.video_path and Path(shot.video_path).exists())
    evidence.append(f"可承载字幕的视频镜头：{assembled_video_count}/{report.shots_total}")
    if assembled_video_count < report.shots_total:
        score -= int(25 * (report.shots_total - assembled_video_count) / max(1, report.shots_total))
        issues.append("存在镜头视频缺失，字幕承载链路不完整。")

    high_density_count = 0
    long_line_count = 0
    silent_character_shots = 0
    total_chars = 0
    total_seconds = 0.0
    for shot in report.shots:
        dialogue = (shot.dialogue or "").strip()
        role_count = len(shot_roles.get(shot.shot_id, []))
        audio_duration = 0.0
        if shot.audio_path and Path(shot.audio_path).exists():
            audio_duration = _read_audio_duration(shot.audio_path)
        if dialogue:
            total_chars += len(dialogue)
            total_seconds += max(audio_duration, 0.1)
            if len(dialogue) > 28:
                long_line_count += 1
            if len(dialogue) / max(audio_duration, 0.1) > 7.0:
                high_density_count += 1
        elif role_count > 0:
            silent_character_shots += 1

    if total_seconds > 0:
        evidence.append(f"平均字幕字速：{(total_chars / total_seconds):.2f} 字/秒")
    evidence.append(f"超长字幕镜头：{long_line_count}")
    evidence.append(f"高字速字幕镜头：{high_density_count}")
    if long_line_count:
        score -= min(20, long_line_count * 5)
        issues.append(f"有 {long_line_count} 个镜头单句字幕过长，可读性不足。")
    if high_density_count:
        score -= min(25, high_density_count * 6)
        issues.append(f"有 {high_density_count} 个镜头字幕字速过高，观众难以跟上。")
    if silent_character_shots:
        score -= min(24, silent_character_shots * 8)
        issues.append(f"有 {silent_character_shots} 个有角色画面的镜头没有台词字幕。")

    return {
        "name": "字幕",
        "category": "成片验收",
        "score": max(0, score),
        "status": _dimension_status(max(0, score)),
        "evidence": evidence,
        "issues": issues,
    }


def _score_subtitle_break_dimension(report: QualityReport, script_payload: dict | None) -> dict:
    score = 100
    evidence: list[str] = []
    issues: list[str] = []
    long_line_count = 0
    no_punctuation_count = 0
    consecutive_groups = 0
    current_group = 0

    for shot in report.shots:
        dialogue = (shot.dialogue or "").strip()
        if not dialogue:
            current_group = 0
            continue
        is_long = len(dialogue) > 18
        if is_long:
            long_line_count += 1
            current_group += 1
        else:
            if current_group >= 2:
                consecutive_groups += 1
            current_group = 0
        if len(dialogue) > 20 and not any(mark in dialogue for mark in SUBTITLE_PUNCTUATION):
            no_punctuation_count += 1
    if current_group >= 2:
        consecutive_groups += 1

    evidence.append(f"超 18 字字幕句数：{long_line_count}")
    evidence.append(f"连续超长句组数：{consecutive_groups}")
    evidence.append(f"超长且缺标点句数：{no_punctuation_count}")

    if long_line_count:
        score -= min(24, long_line_count * 6)
        issues.append(f"有 {long_line_count} 句字幕超过 18 字，断句压力偏高。")
    if consecutive_groups:
        score -= min(20, consecutive_groups * 10)
        issues.append(f"存在 {consecutive_groups} 组连续超长字幕，连续阅读压力明显。")
    if no_punctuation_count:
        score -= min(28, no_punctuation_count * 9)
        issues.append(f"有 {no_punctuation_count} 句超长字幕缺少标点，不适合直接上屏。")

    return {
        "name": "字幕断句",
        "category": "成片验收",
        "score": max(0, score),
        "status": _dimension_status(max(0, score)),
        "evidence": evidence,
        "issues": issues,
    }


def _score_protagonist_focus_dimension(report: QualityReport, script_payload: dict | None) -> dict:
    score = 100
    evidence: list[str] = []
    issues: list[str] = []
    shots_payload = script_payload.get("shots", []) if script_payload else []
    shot_count = len(shots_payload) if shots_payload else report.shots_total
    if shot_count <= 0:
        return {
            "name": "主角聚焦",
            "category": "成片验收",
            "score": 0,
            "status": _dimension_status(0),
            "evidence": ["缺少可用镜头数据"],
            "issues": ["缺少可用脚本镜头，无法判断主角聚焦度。"],
        }

    hero_count = 0
    heroine_count = 0
    no_character_count = 0
    multi_character_count = 0
    role_shots = 0

    for shot in shots_payload:
        if not isinstance(shot, dict):
            continue
        roles = list(shot.get("has_characters", []) or [])
        if not roles:
            no_character_count += 1
        else:
            role_shots += 1
        if "hero" in roles:
            hero_count += 1
        if "heroine" in roles:
            heroine_count += 1
        if len(roles) >= 2:
            multi_character_count += 1

    hero_ratio = hero_count / max(1, shot_count)
    heroine_ratio = heroine_count / max(1, shot_count)
    protagonist_ratio = (hero_count + heroine_count) / max(1, shot_count)
    no_character_ratio = no_character_count / max(1, shot_count)
    multi_character_ratio = multi_character_count / max(1, shot_count)

    evidence.append(f"hero 镜头占比：{hero_ratio:.0%}")
    evidence.append(f"heroine 镜头占比：{heroine_ratio:.0%}")
    evidence.append(f"无角色镜头占比：{no_character_ratio:.0%}")
    evidence.append(f"多角色镜头占比：{multi_character_ratio:.0%}")

    if role_shots == 0:
        score -= 40
        score = min(score, 60)
        issues.append("所有镜头都没有角色信息，无法建立主角追踪。")
    if hero_count == 0 and heroine_count == 0:
        score -= 45
        score = min(score, 55)
        issues.append("全片没有 hero 或 heroine，主角聚焦严重缺失。")
    if protagonist_ratio < 0.5:
        score -= 22
        issues.append("hero 与 heroine 总覆盖率低于 50%，主线人物存在感不足。")
    if no_character_ratio > 0.4:
        score -= 18
        issues.append("无角色镜头占比高于 40%，容易削弱人物驱动。")

    return {
        "name": "主角聚焦",
        "category": "成片验收",
        "score": max(0, score),
        "status": _dimension_status(max(0, score)),
        "evidence": evidence,
        "issues": issues,
    }


def _score_opening_hook_dimension(report: QualityReport, script_payload: dict | None) -> dict:
    score = 100
    evidence: list[str] = []
    issues: list[str] = []
    covered_ids: list[int] = []
    matched_keywords: list[str] = []
    has_opening_hook = False
    has_characters = False
    cumulative = 0.0

    if not script_payload:
        return {
            "name": "开头3秒",
            "category": "成片验收",
            "score": 60,
            "status": _dimension_status(60),
            "evidence": ["缺少 latest_script.json，无法精确评估前 3 秒抓人度"],
            "issues": ["缺少脚本快照，开头 3 秒抓人度只能弱校验。"],
        }

    for shot in script_payload.get("shots", []):
        if not isinstance(shot, dict):
            continue
        try:
            duration = float(shot.get("duration_sec", 0) or 0)
        except (TypeError, ValueError):
            duration = 0.0
        if cumulative >= 3.0:
            break
        shot_id = int(shot.get("id", 0) or 0)
        covered_ids.append(shot_id)
        cumulative += max(duration, 0.0)
        beat = str(shot.get("beat", "") or "").strip()
        roles = list(shot.get("has_characters", []) or [])
        if beat == "opening_hook":
            has_opening_hook = True
        if roles:
            has_characters = True
        combined_text = " ".join(
            [
                str(shot.get("dialogue", "") or ""),
                str(shot.get("visual_prompt", "") or ""),
                str(shot.get("character_action", "") or ""),
            ]
        )
        for keyword in HOOK_DIALOGUE_KEYWORDS:
            if keyword in combined_text and keyword not in matched_keywords:
                matched_keywords.append(keyword)
        lower_text = combined_text.lower()
        for keyword in HOOK_VISUAL_KEYWORDS:
            if keyword in lower_text and keyword not in matched_keywords:
                matched_keywords.append(keyword)

    evidence.append(f"前 3 秒覆盖镜头 ID：{covered_ids or '无'}")
    evidence.append(f"是否包含 opening_hook：{'是' if has_opening_hook else '否'}")
    evidence.append(f"是否包含角色：{'是' if has_characters else '否'}")
    evidence.append(f"命中抓人关键词：{', '.join(matched_keywords) if matched_keywords else '无'}")

    if not covered_ids:
        score = 55
        issues.append("前 3 秒没有覆盖到任何有效镜头，开场抓力不足。")
    else:
        if not has_opening_hook:
            score -= 28
            issues.append("前 3 秒没有 opening_hook，缺少平台首屏抓力。")
        if not has_characters:
            score -= 15
            issues.append("前 3 秒没有角色出场，人物钩子偏弱。")
        if not matched_keywords:
            score -= 15
            issues.append("前 3 秒没有明显冲突、情绪或悬念关键词。")

    return {
        "name": "开头3秒",
        "category": "成片验收",
        "score": max(0, score),
        "status": _dimension_status(max(0, score)),
        "evidence": evidence,
        "issues": issues,
    }


def _score_language_purity_dimension(report: QualityReport, script_payload: dict | None) -> dict:
    score = 100
    evidence: list[str] = []
    issues: list[str] = []
    shots_payload = script_payload.get("shots", []) if script_payload else []
    shot_count = len(shots_payload) if shots_payload else report.shots_total
    english_scene_count = 0
    mixed_dialogue_count = 0
    mixed_subtitle_count = 0

    for shot in shots_payload:
        if not isinstance(shot, dict):
            continue
        visual_text = " ".join(str(shot.get(field, "") or "") for field in VISUAL_DESCRIPTION_FIELDS)
        if _contains_latin(visual_text):
            english_scene_count += 1
        dialogue_text = str(shot.get("dialogue", "") or "")
        bubble_text = str(shot.get("speech_bubble_text", "") or "")
        if _contains_latin(dialogue_text) and _contains_cjk(dialogue_text):
            mixed_dialogue_count += 1
        if _contains_latin(bubble_text) and _contains_cjk(bubble_text):
            mixed_subtitle_count += 1

    english_scene_ratio = english_scene_count / max(1, shot_count)
    evidence.append(f"英文场景描述镜头占比：{english_scene_ratio:.0%}")
    evidence.append(f"中英混杂对白镜头：{mixed_dialogue_count}")
    evidence.append(f"中英混杂字幕镜头：{mixed_subtitle_count}")

    if english_scene_ratio >= 0.8:
        score = min(score, 55)
        issues.append("场景描述大面积使用英文，成片语言纯度明显不足。")
    elif english_scene_ratio >= 0.4:
        score = min(score, 72)
        issues.append("场景描述中英文混用偏重，影响短剧市场统一语言体验。")
    elif english_scene_ratio > 0:
        score -= 12
        issues.append("存在英文场景描述，语言纯度需要收敛。")

    if mixed_dialogue_count:
        score -= min(20, mixed_dialogue_count * 8)
        issues.append(f"有 {mixed_dialogue_count} 个镜头对白中英混杂。")
    if mixed_subtitle_count:
        score -= min(15, mixed_subtitle_count * 6)
        issues.append(f"有 {mixed_subtitle_count} 个镜头字幕中英混杂。")

    return {
        "name": "语言纯度",
        "category": "成片验收",
        "score": max(0, score),
        "status": _dimension_status(max(0, score)),
        "evidence": evidence,
        "issues": issues,
    }


def _score_style_consistency_dimension(report: QualityReport, script_payload: dict | None) -> dict:
    score = 100
    evidence: list[str] = []
    issues: list[str] = []
    shots_payload = script_payload.get("shots", []) if script_payload else []
    shot_count = len(shots_payload) if shots_payload else report.shots_total
    mixed_mode_count = 0
    manga_layout_count = 0
    speech_bubble_count = 0
    comic_effect_count = 0

    for shot in shots_payload:
        if not isinstance(shot, dict):
            continue
        shot_mode = str(shot.get("mode", report.mode) or report.mode).strip().lower()
        if shot_mode and shot_mode != report.mode:
            mixed_mode_count += 1
        if str(shot.get("manga_panel_layout", "") or "").strip():
            manga_layout_count += 1
        if str(shot.get("speech_bubble_text", "") or "").strip():
            speech_bubble_count += 1
        if (
            str(shot.get("sfx", "none") or "").strip() != "none"
            or str(shot.get("motion_effect", "none") or "").strip() != "none"
        ):
            comic_effect_count += 1

    manga_layout_ratio = manga_layout_count / max(1, shot_count)
    speech_bubble_ratio = speech_bubble_count / max(1, shot_count)
    comic_effect_ratio = comic_effect_count / max(1, shot_count)
    evidence.append(f"mode 混用镜头数：{mixed_mode_count}")
    evidence.append(f"漫剧布局镜头占比：{manga_layout_ratio:.0%}")
    evidence.append(f"气泡文本镜头占比：{speech_bubble_ratio:.0%}")
    evidence.append(f"漫画效果镜头占比：{comic_effect_ratio:.0%}")

    if mixed_mode_count:
        score = min(score, 55)
        issues.append(f"有 {mixed_mode_count} 个镜头 mode 与报告 mode 不一致，存在前后模式混用。")

    if report.mode == "drama":
        if manga_layout_ratio >= 0.8 and speech_bubble_ratio >= 0.8:
            score = min(score, 52)
            issues.append("drama 模式大量混入漫剧分镜布局与气泡文本，风格严重错位。")
        elif manga_layout_ratio >= 0.4 or speech_bubble_ratio >= 0.4:
            score = min(score, 70)
            issues.append("drama 模式混入明显漫剧表达，现实短剧风格不统一。")
        if comic_effect_ratio >= 0.5:
            score -= 12
            issues.append("大量漫画化运动或音效标记，削弱现实短剧质感。")
    else:
        realistic_english_count = 0
        for shot in shots_payload:
            if not isinstance(shot, dict):
                continue
            visual_text = str(shot.get("visual_prompt", "") or "")
            if _has_any_keyword(visual_text, ["press conference", "office", "hotel room", "corporate"]):
                realistic_english_count += 1
        realistic_ratio = realistic_english_count / max(1, shot_count)
        evidence.append(f"现实短剧场景镜头占比：{realistic_ratio:.0%}")
        if realistic_ratio >= 0.6:
            score = min(score, 68)
            issues.append("manga 模式中现实短剧镜头表达过重，漫剧风格不纯。")

    return {
        "name": "风格一致性",
        "category": "成片验收",
        "score": max(0, score),
        "status": _dimension_status(max(0, score)),
        "evidence": evidence,
        "issues": issues,
    }


def _score_plot_coherence_dimension(report: QualityReport, script_payload: dict | None) -> dict:
    score = 100
    evidence: list[str] = []
    issues: list[str] = []
    shots_payload = script_payload.get("shots", []) if script_payload else []
    disconnected_pairs = 0
    weak_progression_shots = 0
    missing_goal_shots = 0
    missing_conflict_shots = 0
    missing_causal_shots = 0
    beat_reversal_before_conflict = False
    previous_shot: dict | None = None
    beat_sequence = [str(shot.get("beat", "") or "") for shot in shots_payload if isinstance(shot, dict)]

    if "reversal" in beat_sequence and "conflict" in beat_sequence:
        beat_reversal_before_conflict = beat_sequence.index("reversal") < beat_sequence.index("conflict")

    for shot in shots_payload:
        if not isinstance(shot, dict):
            continue
        combined_text = _combined_shot_text(shot)
        has_goal = bool(str(shot.get("character_goal", "") or "").strip()) or _has_any_keyword(combined_text, GOAL_KEYWORDS)
        has_conflict = bool(str(shot.get("conflict", "") or "").strip()) or _has_any_keyword(combined_text, CONFLICT_KEYWORDS)
        has_causal = bool(str(shot.get("causal_link", "") or "").strip()) or _has_any_keyword(combined_text, CAUSAL_KEYWORDS)
        if not has_goal:
            missing_goal_shots += 1
        if not has_conflict:
            missing_conflict_shots += 1
        if not has_causal:
            missing_causal_shots += 1
        if not has_goal and not has_conflict and not has_causal:
            weak_progression_shots += 1
        if previous_shot is not None:
            prev_roles = set(previous_shot.get("has_characters", []) or [])
            current_roles = set(shot.get("has_characters", []) or [])
            prev_tokens = _extract_tokens(str(previous_shot.get("visual_prompt", "") or ""))
            current_tokens = _extract_tokens(str(shot.get("visual_prompt", "") or ""))
            shared_roles = prev_roles & current_roles
            shared_tokens = prev_tokens & current_tokens
            if not shared_roles and len(shared_tokens) < 2:
                disconnected_pairs += 1
        previous_shot = shot

    evidence.append(f"疑似断裂镜头对数：{disconnected_pairs}")
    evidence.append(f"缺少人物目标镜头数：{missing_goal_shots}")
    evidence.append(f"缺少冲突推进镜头数：{missing_conflict_shots}")
    evidence.append(f"缺少因果连接镜头数：{missing_causal_shots}")
    evidence.append(f"弱推进镜头数：{weak_progression_shots}")
    evidence.append(f"节拍序列：{', '.join(beat_sequence) or '无'}")

    if beat_reversal_before_conflict:
        score -= 18
        issues.append("剧情节拍顺序异常，reversal 早于 conflict，因果推进不稳。")
    if disconnected_pairs >= 2:
        score = min(score, 60)
        issues.append("多组相邻镜头缺少角色或场景延续，剧情连贯性不足。")
    elif disconnected_pairs == 1:
        score -= 12
        issues.append("存在一组相邻镜头衔接偏弱，因果推进不够顺畅。")
    if missing_goal_shots >= 2:
        score -= min(24, missing_goal_shots * 6)
        issues.append(f"有 {missing_goal_shots} 个镜头缺少明确人物目标，剧情推进动力不足。")
    if missing_conflict_shots >= 2:
        score -= min(20, missing_conflict_shots * 5)
        issues.append(f"有 {missing_conflict_shots} 个镜头缺少冲突推进信号。")
    if missing_causal_shots >= 3:
        score -= min(24, missing_causal_shots * 5)
        issues.append(f"有 {missing_causal_shots} 个镜头缺少因果连接词或承接动作。")
    if weak_progression_shots >= 2:
        score = min(score, 74)
        issues.append("多个镜头更像视觉堆词，缺少清晰的剧情目标、冲突或因果。")

    return {
        "name": "剧情连贯性",
        "category": "成片验收",
        "score": max(0, score),
        "status": _dimension_status(max(0, score)),
        "evidence": evidence,
        "issues": issues,
    }


def _score_shot_clarity_dimension(report: QualityReport, script_payload: dict | None) -> dict:
    score = 100
    evidence: list[str] = []
    issues: list[str] = []
    shots_payload = script_payload.get("shots", []) if script_payload else []
    unclear_shots = 0
    generic_visual_shots = 0
    missing_goal_shots = 0
    missing_conflict_shots = 0
    missing_action_shots = 0

    for shot in shots_payload:
        if not isinstance(shot, dict):
            continue
        visual_prompt = str(shot.get("visual_prompt", "") or "")
        character_action = str(shot.get("character_action", "") or "")
        dialogue = str(shot.get("dialogue", "") or "")
        combined_text = _combined_shot_text(shot)
        has_roles = bool(shot.get("has_characters", []) or [])
        has_location = bool(str(shot.get("location", "") or "").strip()) or _has_any_keyword(visual_prompt, LOCATION_KEYWORDS)
        has_action = bool(character_action.strip()) or _has_any_keyword(visual_prompt + " " + dialogue, ACTION_KEYWORDS)
        has_emotion = bool(str(shot.get("emotion_tag", "") or "").strip()) or _has_any_keyword(
            visual_prompt + " " + dialogue + " " + character_action,
            EMOTION_KEYWORDS,
        )
        has_goal = bool(str(shot.get("character_goal", "") or "").strip()) or _has_any_keyword(combined_text, GOAL_KEYWORDS)
        has_conflict = bool(str(shot.get("conflict", "") or "").strip()) or _has_any_keyword(combined_text, CONFLICT_KEYWORDS)
        is_generic = _looks_generic_visual_text(visual_prompt + " " + character_action)
        missing_parts = sum(
            1
            for flag in (has_roles, has_location, has_action, has_emotion, has_goal, has_conflict)
            if not flag
        )
        if not has_goal:
            missing_goal_shots += 1
        if not has_conflict:
            missing_conflict_shots += 1
        if not has_action:
            missing_action_shots += 1
        if is_generic:
            generic_visual_shots += 1
        if missing_parts >= 3 or (is_generic and missing_parts >= 2):
            unclear_shots += 1

    unclear_ratio = unclear_shots / max(1, len(shots_payload) or report.shots_total)
    evidence.append(f"可理解性不足镜头数：{unclear_shots}")
    evidence.append(f"可理解性不足镜头占比：{unclear_ratio:.0%}")
    evidence.append(f"泛化视觉堆词镜头数：{generic_visual_shots}")
    evidence.append(f"缺少人物目标镜头数：{missing_goal_shots}")
    evidence.append(f"缺少冲突/情绪镜头数：{missing_conflict_shots}")
    evidence.append(f"无法明确谁在做什么镜头数：{missing_action_shots}")

    if unclear_ratio >= 0.5:
        score = min(score, 58)
        issues.append("大量镜头缺少明确人物、场景、动作或情绪，观众难以理解。")
    elif unclear_ratio >= 0.2:
        score = min(score, 74)
        issues.append("部分镜头信息表达不足，镜头意图不够清晰。")
    if missing_goal_shots >= 2:
        score -= min(20, missing_goal_shots * 5)
        issues.append(f"有 {missing_goal_shots} 个镜头看不出人物目标。")
    if missing_conflict_shots >= 2:
        score -= min(18, missing_conflict_shots * 4)
        issues.append(f"有 {missing_conflict_shots} 个镜头缺少冲突或情绪锚点。")
    if missing_action_shots:
        issues.append(f"有 {missing_action_shots} 个镜头无法明确谁在做什么。")
    if generic_visual_shots >= 2:
        score = min(score, 78)
        issues.append("多个镜头依赖泛化视觉形容，缺少可执行的具体画面信息。")

    return {
        "name": "镜头可理解性",
        "category": "成片验收",
        "score": max(0, score),
        "status": _dimension_status(max(0, score)),
        "evidence": evidence,
        "issues": issues,
    }


def _score_rhythm_dimension(report: QualityReport, script_payload: dict | None) -> dict:
    score = 100
    evidence: list[str] = []
    issues: list[str] = []
    durations: list[float] = []

    if script_payload:
        for shot in script_payload.get("shots", []):
            if isinstance(shot, dict):
                try:
                    durations.append(float(shot.get("duration_sec", 0) or 0))
                except (TypeError, ValueError):
                    continue
    if not durations:
        for shot in report.shots:
            if shot.video_path and Path(shot.video_path).exists():
                durations.append(_read_video_duration(shot.video_path))

    total_duration = sum(durations)
    evidence.append(f"总时长：{total_duration:.2f}s")
    if durations:
        avg_duration = total_duration / len(durations)
        evidence.append(f"平均单镜头时长：{avg_duration:.2f}s")
        too_short = sum(1 for d in durations if d < 1.2)
        too_long = sum(1 for d in durations if d > 8.5)
        if too_short:
            score -= min(20, too_short * 5)
            issues.append(f"有 {too_short} 个镜头时长过短，节奏容易发飘。")
        if too_long:
            score -= min(20, too_long * 6)
            issues.append(f"有 {too_long} 个镜头时长过长，节奏容易拖。")
        if total_duration < 15:
            score -= 12
            issues.append("整片总时长偏短，短剧完成度不足。")
    else:
        score -= 20
        issues.append("缺少可用时长数据，无法有效评估节奏。")

    return {
        "name": "节奏",
        "category": "成片验收",
        "score": max(0, score),
        "status": _dimension_status(max(0, score)),
        "evidence": evidence,
        "issues": issues,
    }


def _score_release_package_dimension(report: QualityReport) -> dict:
    score = 100
    evidence: list[str] = []
    issues: list[str] = []

    reports_dir = Path("assets") / "reports"
    required_reports = [
        reports_dir / "latest_report.json",
        reports_dir / "latest_report.txt",
        reports_dir / "latest_script.json",
    ]
    present_reports = sum(1 for path in required_reports if path.exists())
    evidence.append(f"基础报告文件：{present_reports}/{len(required_reports)}")
    if present_reports < len(required_reports):
        score -= 15
        issues.append("基础验收报告不完整。")

    publish_metadata_exists = False
    package_manifest_exists = False
    releases_dir = Path("assets") / "releases"
    if releases_dir.exists():
        release_dirs = sorted(
            [item for item in releases_dir.iterdir() if item.is_dir()],
            key=lambda item: item.stat().st_mtime,
            reverse=True,
        )
        for release_dir in release_dirs:
            if not publish_metadata_exists and (release_dir / "metadata" / "publish_metadata.json").exists():
                publish_metadata_exists = True
            platform_root = release_dir / "platform_package"
            if platform_root.exists():
                for platform_dir in platform_root.iterdir():
                    if (platform_dir / "metadata" / "package_manifest.json").exists():
                        package_manifest_exists = True
                        break
            if publish_metadata_exists and package_manifest_exists:
                break

    evidence.append(f"发布元数据：{'已生成' if publish_metadata_exists else '未生成'}")
    evidence.append(f"平台包：{'已生成' if package_manifest_exists else '未生成'}")
    if not publish_metadata_exists:
        score -= 10
        issues.append("缺少 publish_metadata.json，发布准备尚未完成。")
    if not package_manifest_exists:
        score -= 10
        issues.append("缺少平台发布包清单，尚未完成平台提审整理。")

    return {
        "name": "发布包",
        "category": "发布准备",
        "score": max(0, score),
        "status": _dimension_status(max(0, score)),
        "evidence": evidence,
        "issues": issues,
    }


def _build_market_baseline(report: QualityReport) -> dict:
    script_payload = _load_script_snapshot()
    _hydrate_report_shot_evidence(report, script_payload)
    dimensions = [
        _score_script_dimension(report, script_payload),
        _score_storyboard_dimension(report, script_payload),
        _score_character_dimension(report, script_payload),
        _score_audio_dimension(report),
        _score_subtitle_dimension(report, script_payload),
        _score_rhythm_dimension(report, script_payload),
        _score_subtitle_break_dimension(report, script_payload),
        _score_protagonist_focus_dimension(report, script_payload),
        _score_opening_hook_dimension(report, script_payload),
        _score_language_purity_dimension(report, script_payload),
        _score_style_consistency_dimension(report, script_payload),
        _score_plot_coherence_dimension(report, script_payload),
        _score_shot_clarity_dimension(report, script_payload),
        _score_release_package_dimension(report),
    ]
    content_dimensions = [item for item in dimensions if item.get("category") == "成片验收"]
    weights = {
        "脚本": 0.12,
        "分镜": 0.10,
        "角色一致性": 0.12,
        "音频": 0.10,
        "字幕": 0.10,
        "节奏": 0.10,
        "字幕断句": 0.07,
        "主角聚焦": 0.06,
        "开头3秒": 0.06,
        "语言纯度": 0.07,
        "风格一致性": 0.06,
        "剧情连贯性": 0.07,
        "镜头可理解性": 0.07,
    }
    overall_score = round(sum(item["score"] * weights.get(item["name"], 0.0) for item in content_dimensions))
    verdict = _baseline_status(overall_score, dimensions)
    weak_dimensions = [item["name"] for item in content_dimensions if item["status"] == "weak"]
    watch_dimensions = [item["name"] for item in content_dimensions if item["status"] == "watch"]
    risk_items: list[str] = []
    for dimension in dimensions:
        for issue in dimension.get("issues", []):
            risk_text = f"{dimension['name']}：{issue}"
            risk_items.append(risk_text)
        if dimension.get("category") == "成片验收" and dimension.get("status") in {"watch", "weak"}:
            dimension_name = str(dimension.get("name", "未知维度"))
            fallback_text = f"{dimension_name}：该维度为 {dimension.get('status')}，需要人工复查并修正。"
            if fallback_text not in risk_items and not dimension.get("issues"):
                risk_items.append(fallback_text)

    def _market_risk_priority(item: str) -> tuple[int, int]:
        dimension_name = item.split("：", 1)[0]
        dimension = next((entry for entry in dimensions if entry.get("name") == dimension_name), {})
        critical_rank = 0 if (
            "mode 与报告 mode 不一致" in item or "缺少角色参考图" in item
        ) else 1
        status_rank = {"weak": 0, "watch": 1, "strong": 2}.get(str(dimension.get("status", "")), 3)
        category_rank = 0 if dimension.get("category") == "成片验收" else 1
        return (critical_rank, status_rank, category_rank)

    sorted_risk_items = sorted(risk_items, key=_market_risk_priority)
    priority_risk_items: list[str] = [
        item
        for item in sorted_risk_items
        if "mode 与报告 mode 不一致" in item or "缺少角色参考图" in item
    ]
    for dimension in content_dimensions:
        if dimension.get("status") not in {"watch", "weak"}:
            continue
        prefix = f"{dimension.get('name')}："
        first_match = next((item for item in sorted_risk_items if item.startswith(prefix)), "")
        if first_match and first_match not in priority_risk_items:
            priority_risk_items.append(first_match)
    ordered_risk_items = priority_risk_items + [
        item for item in sorted_risk_items if item not in priority_risk_items
    ]
    required_actions = ordered_risk_items[:6]
    return {
        "overall_score": overall_score,
        "overall_status": verdict,
        "strictness": "market_acceptance_v4",
        "dimensions": dimensions,
        "summary": {
            "verdict": verdict,
            "can_publish": verdict == "平台可发",
            "strong_count": sum(1 for item in content_dimensions if item["status"] == "strong"),
            "watch_count": len(watch_dimensions),
            "weak_count": len(weak_dimensions),
            "watch_dimensions": watch_dimensions,
            "weak_dimensions": weak_dimensions,
            "top_risks": ordered_risk_items[:5],
            "required_actions": required_actions,
        },
    }


def _read_video_duration(video_path: str) -> float:
    from moviepy import VideoFileClip

    clip = VideoFileClip(video_path)
    try:
        return float(clip.duration or 0.0)
    finally:
        clip.close()


def _read_audio_duration(audio_path: str) -> float:
    from moviepy import AudioFileClip

    clip = AudioFileClip(audio_path)
    try:
        return float(clip.duration or 0.0)
    finally:
        clip.close()


def build_quality_report(
    mode: str,
    output_path: str,
    shot_records: list[ShotQualityRecord],
) -> QualityReport:
    report_issues: list[QualityIssue] = []
    shots_passed = 0
    shots_failed = 0
    final_duration = 0.0
    output_file = Path(output_path)

    if not output_file.exists():
        report_issues.append(
            QualityIssue("error", "final_output", f"Final output file is missing: {output_path}")
        )
    else:
        final_duration = _read_video_duration(str(output_file))
        if final_duration <= 0:
            report_issues.append(
                QualityIssue("error", "final_output", f"Final output duration is invalid: {output_path}")
            )

    for shot_record in shot_records:
        shot_error_found = False

        if not shot_record.audio_path or not Path(shot_record.audio_path).exists():
            shot_record.issues.append(
                QualityIssue("error", f"shot#{shot_record.shot_id}", "Missing shot audio file.")
            )
            shot_error_found = True

        if not shot_record.video_path or not Path(shot_record.video_path).exists():
            shot_record.issues.append(
                QualityIssue("error", f"shot#{shot_record.shot_id}", "Missing shot video file.")
            )
            shot_error_found = True

        if not (shot_record.dialogue or "").strip():
            shot_record.issues.append(
                QualityIssue("warning", f"shot#{shot_record.shot_id}", "Dialogue is empty.")
            )

        if mode == "manga" and shot_record.storyboard_path:
            if not Path(shot_record.storyboard_path).exists():
                shot_record.issues.append(
                    QualityIssue(
                        "error",
                        f"shot#{shot_record.shot_id}",
                        f"Missing manga storyboard file: {shot_record.storyboard_path}",
                    )
                )
                shot_error_found = True

        if (
            shot_record.audio_path
            and Path(shot_record.audio_path).exists()
            and shot_record.video_path
            and Path(shot_record.video_path).exists()
        ):
            audio_duration = _read_audio_duration(shot_record.audio_path)
            video_duration = _read_video_duration(shot_record.video_path)
            if abs(audio_duration - video_duration) > 2:
                shot_record.issues.append(
                    QualityIssue(
                        "warning",
                        f"shot#{shot_record.shot_id}",
                        f"Audio/video duration gap is large: audio={audio_duration:.2f}s video={video_duration:.2f}s",
                    )
                )

        if shot_record.similarity is not None and shot_record.similarity < 0.55:
            shot_record.issues.append(
                QualityIssue(
                    "warning",
                    f"shot#{shot_record.shot_id}",
                    f"Similarity is low: {shot_record.similarity:.3f}",
                )
            )

        if shot_record.max_retries_reached:
            shot_record.issues.append(
                QualityIssue(
                    "warning",
                    f"shot#{shot_record.shot_id}",
                    f"Reached max retries after {shot_record.attempts} attempts.",
                )
            )

        report_issues.extend(shot_record.issues)
        if shot_error_found or any(issue.level == "error" for issue in shot_record.issues):
            shots_failed += 1
        else:
            shots_passed += 1

    score = 100
    for issue in report_issues:
        if issue.level == "error":
            score -= 25
        elif issue.level == "warning":
            score -= 8
    score = max(0, score)

    if any(issue.level == "error" for issue in report_issues) or score < 70:
        status = "failed"
    elif score < 90:
        status = "needs_review"
    else:
        status = "publishable"

    report = QualityReport(
        status=status,
        publish_score=score,
        mode=mode,
        output_path=output_path,
        duration_sec=round(final_duration, 2),
        shots_total=len(shot_records),
        shots_passed=shots_passed,
        shots_failed=shots_failed,
        issues=report_issues,
        shots=shot_records,
    )
    report.market_baseline = _build_market_baseline(report)
    return report


def write_quality_report(report: QualityReport, output_dir: str = "assets/reports") -> tuple[str, str, str]:
    reports_dir = Path(output_dir)
    reports_dir.mkdir(parents=True, exist_ok=True)

    json_path = reports_dir / "latest_report.json"
    txt_path = reports_dir / "latest_report.txt"
    regeneration_plan_path = reports_dir / "regeneration_plan.json"

    json_payload = asdict(report)
    json_path.write_text(
        json.dumps(json_payload, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    error_count = sum(1 for issue in report.issues if issue.level == "error")
    warning_count = sum(1 for issue in report.issues if issue.level == "warning")
    info_count = sum(1 for issue in report.issues if issue.level == "info")
    release_advice = _build_release_advice(report)
    priority_issues = sorted(report.issues, key=_issue_priority)[:5]
    regeneration_candidates = _collect_regeneration_candidates(report.shots)
    market_baseline = report.market_baseline or {}
    market_dimensions = market_baseline.get("dimensions", [])

    regeneration_payload = {
        "mode": report.mode,
        "output_path": report.output_path,
        "created_from_report": str(json_path).replace("\\", "/"),
        "shots": [
            {
                "shot_id": shot.shot_id,
                "reasons": reasons,
                "similarity": shot.similarity,
                "attempts": shot.attempts,
                "audio_path": shot.audio_path,
                "video_path": shot.video_path,
                "storyboard_path": shot.storyboard_path,
                "reference_image": shot.reference_image,
                "role": shot.role,
                "mode": shot.mode,
                "location": shot.location,
                "character_goal": shot.character_goal,
                "conflict": shot.conflict,
                "causal_link": shot.causal_link,
            }
            for shot, reasons in regeneration_candidates
        ],
    }
    regeneration_plan_path.write_text(
        json.dumps(regeneration_payload, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    lines = [
        "AI 短剧引擎 成片验收单",
        "=" * 36,
        "",
        "一、验收结论",
        f"验收状态：{_status_label(report.status)}",
        f"发布分数：{report.publish_score}/100",
        f"生成模式：{report.mode}",
        f"成片路径：{report.output_path}",
        f"成片时长：{report.duration_sec:.2f} 秒",
        f"镜头统计：共 {report.shots_total} 个，通过 {report.shots_passed} 个，未通过 {report.shots_failed} 个",
        f"问题汇总：错误 {error_count} 条，警告 {warning_count} 条，信息 {info_count} 条",
        (
            f"市面级验收基线：{market_baseline.get('overall_score', 'N/A')}/100 "
            f"({market_baseline.get('overall_status', 'unknown')})"
        ),
        "",
        "二、发布建议",
    ]
    lines.extend(f"{idx}. {advice}" for idx, advice in enumerate(release_advice, start=1))

    lines.append("")
    lines.append("三、优先处理项")
    if priority_issues:
        for idx, issue in enumerate(priority_issues, start=1):
            lines.append(
                f"{idx}. [{_issue_label(issue.level)}] {issue.scope} - {issue.message}"
            )
    else:
        lines.append("1. 暂无优先处理项。")

    lines.append("")
    lines.append("四、问题清单")
    if report.issues:
        for idx, issue in enumerate(report.issues, start=1):
            lines.append(
                f"{idx}. [{_issue_label(issue.level)}] {issue.scope} - {issue.message}"
            )
    else:
        lines.append("1. 本次验收未发现异常问题。")

    lines.append("")
    lines.append("五、建议复生成镜头列表")
    if regeneration_candidates:
        for shot, reasons in regeneration_candidates:
            similarity_text = (
                f"{shot.similarity:.3f}" if isinstance(shot.similarity, (int, float)) else "未校验"
            )
            lines.append(
                f"- 镜头 #{shot.shot_id:03d} | 原因：{'；'.join(reasons)} | "
                f"相似度：{similarity_text} | 尝试次数：{shot.attempts}"
            )
    else:
        lines.append("暂无建议复生成镜头。")

    lines.append("")
    lines.append("六、市面级验收基线")
    baseline_summary = market_baseline.get("summary", {})
    if baseline_summary:
        lines.append(f"结论：{baseline_summary.get('verdict', '未知')}")
        lines.append(f"是否可发：{baseline_summary.get('can_publish', False)}")
        top_risks = baseline_summary.get("top_risks", [])
        required_actions = baseline_summary.get("required_actions", [])
        if top_risks:
            lines.append("关键风险：")
            lines.extend(f"- {item}" for item in top_risks)
        if required_actions:
            lines.append("必须动作：")
            lines.extend(f"- {item}" for item in required_actions)
    if market_dimensions:
        for idx, dimension in enumerate(market_dimensions, start=1):
            lines.append(
                f"{idx}. {dimension['name']}：{dimension['score']}/100 "
                f"| 状态：{dimension['status']}"
            )
            for item in dimension.get("evidence", []):
                lines.append(f"- 依据：{item}")
            if dimension.get("issues"):
                for issue in dimension["issues"]:
                    lines.append(f"- 风险：{issue}")
            else:
                lines.append("- 风险：未发现明显短板。")
    else:
        lines.append("暂无市面级验收基线数据。")

    lines.append("")
    lines.append("七、逐镜头验收表")
    for shot in report.shots:
        shot_result = _summarize_shot_result(shot)
        similarity_text = (
            f"{shot.similarity:.3f}" if isinstance(shot.similarity, (int, float)) else "未校验"
        )
        lines.append(
            f"镜头 #{shot.shot_id:03d} | 结果：{shot_result} | 尝试次数：{shot.attempts} | 相似度：{similarity_text}"
        )
        lines.append(
            f"台词：{shot.dialogue.strip() or '无'}"
        )
        lines.append(f"音频：{shot.audio_path or '缺失'}")
        lines.append(f"视频：{shot.video_path or '缺失'}")
        if shot.storyboard_path:
            lines.append(f"分镜图：{shot.storyboard_path}")
        if shot.reference_image:
            lines.append(f"参考图：{shot.reference_image}")
        if shot.role:
            lines.append(f"角色：{shot.role}")
        if shot.location:
            lines.append(f"地点：{shot.location}")
        if shot.character_goal:
            lines.append(f"人物目标：{shot.character_goal}")
        if shot.conflict:
            lines.append(f"冲突/情绪：{shot.conflict}")
        if shot.causal_link:
            lines.append(f"因果推进：{shot.causal_link}")
        if shot.issues:
            for issue in shot.issues:
                lines.append(f"- [{_issue_label(issue.level)}] {issue.message}")
        else:
            lines.append("- 验收通过，未发现问题。")
        lines.append("")

    txt_path.write_text("\n".join(lines), encoding="utf-8")
    return str(json_path), str(txt_path), str(regeneration_plan_path)
