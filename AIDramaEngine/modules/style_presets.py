STYLE_PRESETS = {
    "modern_city": {
        "label": "现代都市",
        "script_instruction": (
            "使用现代都市视觉：时尚职场、城市室内、霓虹反光、玻璃建筑，"
            "并围绕都市关系中的情绪冲突推进剧情。"
        ),
        "video_style": (
            "现代都市现实短剧风格，时尚服装，城市室内氛围，霓虹与玻璃建筑质感，统一中文短剧镜头语言"
        ),
        "manga_style": (
            "现代都市漫剧风格，时尚城市背景，现代角色表情设计，漫画分镜清晰"
        ),
        "negative_prompt": "画面模糊、脸部扭曲、多余手指、肢体错误、低质量",
    },
    "idol_romance": {
        "label": "甜宠偶像剧",
        "script_instruction": (
            "使用甜宠偶像剧视觉：柔光、美型人物、浪漫构图、时尚造型，"
            "并突出甜蜜互动和情绪拉扯。"
        ),
        "video_style": (
            "甜宠偶像剧现实短剧风格，柔和发光灯效，浪漫构图，精致服装，甜蜜氛围"
        ),
        "manga_style": (
            "少女漫甜宠风格，柔和色调，闪光细节，梦幻恋爱分镜"
        ),
        "negative_prompt": "画面模糊、脸部扭曲、多余手指、肢体错误、低质量、灯光沉闷",
    },
    "ancient_power": {
        "label": "古风权谋",
        "script_instruction": (
            "使用古风权谋视觉：宫廷或宅院场景、服饰层次、克制的权力张力，"
            "并保持古风剧的典雅画面语言。"
        ),
        "video_style": (
            "古风权谋现实短剧风格，精致服饰层次，宫廷宅院建筑，克制灯影，权力压迫感"
        ),
        "manga_style": (
            "古风国漫分镜风格，飘逸衣袍，宫廷权谋氛围，水墨感场景设计"
        ),
        "negative_prompt": "画面模糊、脸部扭曲、多余手指、肢体错误、低质量、现代道具乱入",
    },
    "suspense_cold": {
        "label": "悬疑冷色",
        "script_instruction": (
            "使用悬疑冷色视觉：低饱和色彩、压迫构图、阴影场景，"
            "并营造心理压迫和不安氛围。"
        ),
        "video_style": (
            "悬疑冷色现实短剧风格，蓝灰低饱和色调，强阴影反差，紧张构图，压迫氛围"
        ),
        "manga_style": (
            "悬疑冷色漫画风格，冷峻黑色氛围，强烈明暗反差，阴影压迫分镜"
        ),
        "negative_prompt": "画面模糊、脸部扭曲、多余手指、肢体错误、低质量、氛围过度欢快",
    },
    "manga_bw": {
        "label": "黑白漫画",
        "script_instruction": (
            "使用黑白漫画分镜逻辑：清晰剪影、强戏剧节拍、格子化调度、网点和粗线表现。"
        ),
        "video_style": (
            "黑白漫画化短剧风格，强黑白反差，图形化阴影，漫画戏剧张力"
        ),
        "manga_style": (
            "黑白漫画风格，网点阴影，粗线分格，速度线，墨色反差"
        ),
        "negative_prompt": "画面模糊、脸部扭曲、多余手指、肢体错误、低质量、灰阶发灰",
    },
    "guoman_color": {
        "label": "国漫彩色",
        "script_instruction": (
            "使用国漫彩色视觉：鲜艳色彩、动态人物姿态、风格化光影，"
            "并突出强情绪和高辨识度画面。"
        ),
        "video_style": (
            "国漫彩色短剧风格，鲜艳色彩，风格化光影，动态构图，情绪表达强"
        ),
        "manga_style": (
            "全彩国漫分镜风格，鲜明色彩，动态特效，强戏剧漫剧能量"
        ),
        "negative_prompt": "画面模糊、脸部扭曲、多余手指、肢体错误、低质量、色彩浑浊",
    },
}

DEFAULT_VISUAL_STYLE = "modern_city"


def get_style_preset(style_key: str) -> dict:
    normalized = (style_key or "").strip()
    return STYLE_PRESETS.get(normalized, STYLE_PRESETS[DEFAULT_VISUAL_STYLE])


def get_style_options() -> list[str]:
    return list(STYLE_PRESETS.keys())
