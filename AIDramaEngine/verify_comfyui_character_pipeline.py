import argparse
import json
import os
import tempfile
from pathlib import Path

from modules.comfyui_client import apply_workflow_inputs, load_workflow_template
from prepare_characters import (
    NEGATIVE_PROMPT,
    build_character_cards,
    run_prepare,
    verify_face,
)


REPO_ROOT = Path(__file__).resolve().parent
WORKFLOW_PATH = str(REPO_ROOT / "workflows" / "comfyui_sdxl_character.json")


def _find_values(workflow: dict, class_type: str, key: str) -> list:
    values = []
    prompt = workflow.get("prompt", workflow)
    for node in prompt.values():
        if isinstance(node, dict) and node.get("class_type") == class_type:
            inputs = node.get("inputs", {})
            if key in inputs:
                values.append(inputs[key])
    return values


def _nodes_by_class(workflow: dict, class_type: str) -> list[dict]:
    prompt = workflow.get("prompt", workflow)
    return [
        node
        for node in prompt.values()
        if isinstance(node, dict) and node.get("class_type") == class_type
    ]


def _node_titles(workflow: dict) -> set[str]:
    prompt = workflow.get("prompt", workflow)
    titles = set()
    for node in prompt.values():
        if isinstance(node, dict):
            title = str((node.get("_meta") or {}).get("title", "") or "")
            if title:
                titles.add(title)
    return titles


def _assert_workflow_api_format(workflow: dict) -> None:
    assert isinstance(workflow, dict)
    assert "nodes" not in workflow, "workflow appears to be UI/LiteGraph format, not API prompt format"
    required_classes = {
        "CheckpointLoaderSimple",
        "CLIPTextEncode",
        "EmptyLatentImage",
        "KSampler",
        "VAEDecode",
        "SaveImage",
    }
    class_types = {
        node.get("class_type")
        for node in workflow.values()
        if isinstance(node, dict)
    }
    for class_type in required_classes:
        assert class_type in class_types, f"workflow missing node class: {class_type}"
    assert len(_nodes_by_class(workflow, "CLIPTextEncode")) >= 2
    titles = _node_titles(workflow)
    for title in {
        "Positive Prompt",
        "Negative Prompt",
        "Seed Sampler",
        "Latent Image",
        "Save Character Image",
    }:
        assert title in titles, f"workflow missing _meta.title: {title}"


def _assert_card_prompts(cards: list[dict]) -> None:
    roles = {card["role"] for card in cards}
    assert roles == {"hero", "heroine", "villain"}
    required_positive = [
        "真人短剧",
        "单人",
        "正脸",
        "半身",
        "清晰五官",
        "适合人脸识别",
    ]
    required_negative = [
        "漫画",
        "二次元",
        "多人",
        "侧脸",
        "遮挡脸",
        "墨镜",
        "帽子",
        "脸部扭曲",
    ]
    for card in cards:
        prompt = card["image_prompt"]
        negative_prompt = card["negative_prompt"]
        for term in required_positive:
            assert term in prompt, f"positive prompt missing {term}: {card['role']}"
        for term in required_negative:
            assert term in negative_prompt, f"negative prompt missing {term}: {card['role']}"
        assert card["output_path"].endswith(f"{card['role']}.jpg")
    assert "多余手指" in NEGATIVE_PROMPT


def _assert_workflow_replace() -> None:
    workflow = load_workflow_template(WORKFLOW_PATH)
    _assert_workflow_api_format(workflow)
    previous_checkpoint = os.getenv("COMFYUI_CHECKPOINT_NAME")
    os.environ["COMFYUI_CHECKPOINT_NAME"] = "realistic_sdxl_test.safetensors"
    updated = apply_workflow_inputs(
        workflow,
        positive_prompt="正向提示词测试",
        negative_prompt="负向提示词测试",
        seed=987654,
        output_prefix="verify_character",
    )
    if previous_checkpoint is None:
        os.environ.pop("COMFYUI_CHECKPOINT_NAME", None)
    else:
        os.environ["COMFYUI_CHECKPOINT_NAME"] = previous_checkpoint
    clip_texts = _find_values(updated, "CLIPTextEncode", "text")
    assert "正向提示词测试" in clip_texts
    assert "负向提示词测试" in clip_texts
    assert 987654 in _find_values(updated, "KSampler", "seed")
    assert "verify_character" in _find_values(updated, "SaveImage", "filename_prefix")
    assert "realistic_sdxl_test.safetensors" in _find_values(updated, "CheckpointLoaderSimple", "ckpt_name")

    latent_nodes = _nodes_by_class(updated, "EmptyLatentImage")
    assert latent_nodes, "workflow missing EmptyLatentImage"
    latent_inputs = latent_nodes[0]["inputs"]
    assert latent_inputs["batch_size"] == 1
    assert latent_inputs["width"] == 704
    assert latent_inputs["height"] == 960
    sampler_steps = _find_values(updated, "KSampler", "steps")
    sampler_cfg = _find_values(updated, "KSampler", "cfg")
    sampler_names = _find_values(updated, "KSampler", "sampler_name")
    schedulers = _find_values(updated, "KSampler", "scheduler")
    assert sampler_steps and sampler_steps[0] == 24
    assert sampler_cfg and sampler_cfg[0] == 6.5
    assert sampler_names and sampler_names[0] in {"dpmpp_2m", "dpmpp_2m_sde"}
    assert schedulers and schedulers[0] == "karras"


def _assert_dry_run() -> None:
    with tempfile.TemporaryDirectory() as tmpdir:
        args = argparse.Namespace(
            roles="hero,heroine,villain",
            outline="现代都市爽文女主逆袭",
            workflow=WORKFLOW_PATH,
            output_dir=tmpdir,
            seed=100,
            dry_run=True,
        )
        cards = run_prepare(args)
        cards_path = Path(tmpdir) / "character_cards.json"
        assert cards_path.exists()
        saved_cards = json.loads(cards_path.read_text(encoding="utf-8"))
        assert len(saved_cards) == 3
        assert [card["seed"] for card in cards] == [100, 101, 102]
        assert not (Path(tmpdir) / "hero.jpg").exists()


def _assert_face_dependency_message() -> None:
    with tempfile.TemporaryDirectory() as tmpdir:
        image_path = Path(tmpdir) / "dummy.jpg"
        image_path.write_bytes(b"not-a-real-image")
        try:
            verify_face(str(image_path))
        except RuntimeError as exc:
            assert "缺少验脸依赖" in str(exc)
        except ValueError:
            # insightface exists but dummy image has no face, which is also an acceptable local-only path.
            pass


def main() -> None:
    cards = build_character_cards(
        ["hero", "heroine", "villain"],
        "现代都市爽文：女主发布会逆袭",
        "assets/characters",
        seed=42,
    )
    _assert_card_prompts(cards)
    _assert_workflow_replace()
    _assert_dry_run()
    _assert_face_dependency_message()
    print("ComfyUI character pipeline verification passed")


if __name__ == "__main__":
    main()
