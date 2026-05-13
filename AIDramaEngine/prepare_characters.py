import argparse
import json
from pathlib import Path

from modules.comfyui_client import generate_image


ROLE_DEFAULTS = {
    "hero": {
        "gender": "male",
        "age_range": "32-38",
        "face_features": "五官立体，眉眼清晰，轮廓干净，成熟可信任",
        "hairstyle": "利落商务短发",
        "wardrobe": "深色高级西装，白衬衫，低调投资人造型",
        "temperament": "可选正派男性支持者或投资人，成熟克制，可信任，有资源但不抢主角光芒",
        "expression": "冷静克制，正视镜头，眼神可靠",
    },
    "heroine": {
        "gender": "female",
        "age_range": "24-30",
        "face_features": "清晰五官，眼神坚韧清醒，面部无遮挡，带锋利感",
        "hairstyle": "自然中长发，干净利落的都市职场发型",
        "wardrobe": "都市职场套装，浅色衬衫，简洁精致，发布会逆袭气质",
        "temperament": "被羞辱后逆袭的女主，都市职场，坚韧、清醒、锋利感",
        "expression": "坚定克制，正视镜头，带反击前的冷静锋芒",
    },
    "villain": {
        "gender": "male",
        "age_range": "30-40",
        "face_features": "眉眼冷峻，轮廓锐利，五官清晰，压迫感强",
        "hairstyle": "整齐背头或商务短发",
        "wardrobe": "黑色高定西装，深色领带，强势总裁造型",
        "temperament": "总裁未婚夫或背叛者，冷峻、压迫感、精英反派，控制欲强",
        "expression": "冷漠审视，正脸看镜头，带居高临下的压迫感",
    },
}

POSITIVE_REQUIREMENTS = [
    "真人短剧风格",
    "单人",
    "正脸",
    "半身像",
    "清晰五官",
    "干净背景",
    "均匀光线",
    "适合人脸识别",
    "不要漫画风",
]

NEGATIVE_PROMPT = (
    "漫画，二次元，多人，侧脸，遮挡脸，墨镜，帽子，低清晰度，"
    "脸部扭曲，多余手指，五官变形，面部阴影过重，夸张妆容"
)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="使用本地 ComfyUI + SDXL 准备短剧角色参考图。")
    parser.add_argument("--roles", default="hero,heroine,villain", help="角色列表，例如 hero,heroine,villain")
    parser.add_argument("--outline", default="", help="剧情大纲，用于补充角色气质，不调用外部 LLM")
    parser.add_argument("--workflow", default="workflows/comfyui_sdxl_character.json", help="ComfyUI API workflow JSON")
    parser.add_argument("--output-dir", default="assets/characters", help="输出目录")
    parser.add_argument("--seed", type=int, default=None, help="基础 seed；不传则使用默认固定 seed")
    parser.add_argument("--dry-run", action="store_true", help="只生成角色卡和 prompt，不调用 ComfyUI")
    return parser.parse_args()


def _parse_roles(raw_roles: str) -> list[str]:
    roles = []
    for item in raw_roles.split(","):
        role = item.strip().lower()
        if not role:
            continue
        if role not in ROLE_DEFAULTS:
            raise ValueError(f"不支持的角色：{role}。当前只支持 hero, heroine, villain。")
        if role not in roles:
            roles.append(role)
    if not roles:
        raise ValueError("未提供有效角色。")
    return roles


def _role_prompt(role: str, outline: str) -> str:
    defaults = ROLE_DEFAULTS[role]
    parts = [
        *POSITIVE_REQUIREMENTS,
        defaults["temperament"],
        defaults["face_features"],
        defaults["hairstyle"],
        defaults["wardrobe"],
        defaults["expression"],
        "自然肤色，真实人像摄影，短剧角色定妆照",
    ]
    if outline.strip():
        parts.append(f"剧情气质参考：{outline.strip()[:120]}")
    return "，".join(parts)


def build_character_cards(
    roles: list[str],
    outline: str,
    output_dir: str,
    seed: int | None = None,
) -> list[dict]:
    cards = []
    base_seed = 20260510 if seed is None else seed
    for index, role in enumerate(roles):
        defaults = ROLE_DEFAULTS[role]
        output_path = str(Path(output_dir) / f"{role}.jpg").replace("\\", "/")
        cards.append(
            {
                "role": role,
                "gender": defaults["gender"],
                "age_range": defaults["age_range"],
                "face_features": defaults["face_features"],
                "hairstyle": defaults["hairstyle"],
                "wardrobe": defaults["wardrobe"],
                "temperament": defaults["temperament"],
                "expression": defaults["expression"],
                "image_prompt": _role_prompt(role, outline),
                "negative_prompt": NEGATIVE_PROMPT,
                "seed": base_seed + index,
                "output_path": output_path,
            }
        )
    return cards


def save_character_cards(cards: list[dict], output_dir: str) -> str:
    path = Path(output_dir) / "character_cards.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(cards, ensure_ascii=False, indent=2), encoding="utf-8")
    return str(path)


def verify_face(image_path: str) -> dict:
    path = Path(image_path)
    result = {
        "exists": path.exists(),
        "face_detected": False,
        "embedding_shape": None,
    }
    if not path.exists():
        return result
    try:
        from modules.consistency_checker import load_reference_encoding

        embedding = load_reference_encoding(str(path))
    except ModuleNotFoundError as exc:
        raise RuntimeError(
            f"缺少验脸依赖 {exc.name}，无法做人脸检测。请先安装项目所需 InsightFace/本地视觉依赖，"
            "再重新运行 prepare_characters.py。"
        ) from exc
    except (AttributeError, ValueError):
        return result
    result["face_detected"] = True
    result["embedding_shape"] = list(getattr(embedding, "shape", (len(embedding),)))
    return result


def run_prepare(args: argparse.Namespace) -> list[dict]:
    roles = _parse_roles(args.roles)
    cards = build_character_cards(roles, args.outline, args.output_dir, args.seed)
    cards_path = save_character_cards(cards, args.output_dir)
    print(f"[Characters] character_cards={cards_path}")

    if args.dry_run:
        for card in cards:
            print(f"[Characters] dry-run role={card['role']} output={card['output_path']}")
        return cards

    for card in cards:
        print(f"[Characters] generating role={card['role']} seed={card['seed']}")
        generate_image(
            workflow_path=args.workflow,
            positive_prompt=card["image_prompt"],
            negative_prompt=card["negative_prompt"],
            seed=int(card["seed"]),
            output_prefix=f"aidrama_{card['role']}",
            output_path=card["output_path"],
        )
        face_result = verify_face(card["output_path"])
        print(
            f"[Characters] role={card['role']} exists={face_result['exists']} "
            f"face_detected={face_result['face_detected']} "
            f"embedding_shape={face_result['embedding_shape']}"
        )
        if not face_result["face_detected"]:
            raise RuntimeError(
                f"角色 {card['role']} 参考图未检测到人脸：{card['output_path']}。"
                "请调整 prompt、seed 或模型后重新生成。"
            )
    return cards


def main() -> int:
    args = parse_args()
    run_prepare(args)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
