import copy
import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

from dotenv import load_dotenv


OOM_ADVICE = "如遇 OOM/显存不足：建议降到 640x896、减少 steps，并以 --lowvram 启动 ComfyUI。"
load_dotenv()


def _api_url() -> str:
    return (os.getenv("COMFYUI_API_URL", "http://127.0.0.1:8188").strip() or "http://127.0.0.1:8188").rstrip("/")


def _checkpoint_name() -> str:
    return (os.getenv("COMFYUI_CHECKPOINT_NAME", "").strip() or "").strip()


def _request_json(method: str, path: str, payload: dict | None = None) -> dict:
    url = f"{_api_url()}{path}"
    data = None
    headers = {}
    if payload is not None:
        data = json.dumps(payload).encode("utf-8")
        headers["Content-Type"] = "application/json"
    request = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            return json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        response_text = exc.read().decode("utf-8", errors="replace")
        lowered = response_text.lower()
        advice = ""
        if "out of memory" in lowered or "oom" in lowered or "cuda" in lowered:
            advice = f" {OOM_ADVICE}"
        elif "ckpt_name" in lowered or "checkpoint" in lowered or "value not in list" in lowered:
            advice = " 请检查 COMFYUI_CHECKPOINT_NAME 是否与 ComfyUI/models/checkpoints 中的真实模型文件名一致。"
        elif "class_type" in lowered or "node" in lowered:
            advice = " 请检查 workflow 是否为 ComfyUI API format，且节点类型在本机 ComfyUI 中存在。"
        raise RuntimeError(
            f"ComfyUI HTTP 请求失败：status={exc.code}, url={url}, response={response_text}.{advice}"
        ) from exc
    except urllib.error.URLError as exc:
        raise RuntimeError(
            f"ComfyUI 未启动或不可访问：{url}。请先启动 ComfyUI，默认地址为 http://127.0.0.1:8188。"
        ) from exc
    except json.JSONDecodeError as exc:
        raise RuntimeError(f"ComfyUI 返回了非 JSON 响应：{url}。") from exc


def load_workflow_template(path: str) -> dict:
    workflow_path = Path(path)
    if not workflow_path.exists():
        raise FileNotFoundError(
            f"未找到 ComfyUI workflow 模板：{path}。请确认路径，或导出自己的 API workflow 后替换。"
        )
    try:
        return json.loads(workflow_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ValueError(f"workflow JSON 格式错误：{path}。") from exc


def _nodes(workflow: dict) -> list[dict]:
    prompt = workflow.get("prompt", workflow)
    if not isinstance(prompt, dict):
        raise ValueError("workflow 结构无效：顶层必须是 dict 或包含 prompt dict。")
    nodes = []
    for node_id, node in prompt.items():
        if isinstance(node, dict) and "class_type" in node:
            node["_node_id"] = str(node_id)
            nodes.append(node)
    return nodes


def _api_prompt(workflow: dict) -> dict:
    prompt = workflow.get("prompt", workflow)
    if not isinstance(prompt, dict):
        raise ValueError("workflow 结构无效：顶层必须是 dict 或包含 prompt dict。")
    return {
        str(node_id): node
        for node_id, node in prompt.items()
        if isinstance(node, dict) and "class_type" in node
    }


def _node_title(node: dict) -> str:
    meta = node.get("_meta") or {}
    return str(meta.get("title", "") or "").lower()


def _find_clip_nodes(nodes: list[dict]) -> tuple[dict, dict]:
    clip_nodes = [node for node in nodes if node.get("class_type") == "CLIPTextEncode"]
    positive = next((node for node in clip_nodes if "positive" in _node_title(node) or "正向" in _node_title(node)), None)
    negative = next((node for node in clip_nodes if "negative" in _node_title(node) or "负向" in _node_title(node)), None)
    if positive is None and clip_nodes:
        positive = clip_nodes[0]
    if negative is None and len(clip_nodes) >= 2:
        negative = clip_nodes[1]
    if positive is None or negative is None:
        raise KeyError("workflow 节点字段找不到：需要两个 CLIPTextEncode 节点用于正向/负向提示词。")
    return positive, negative


def _find_node(nodes: list[dict], class_type: str, title_terms: tuple[str, ...] = ()) -> dict:
    candidates = [node for node in nodes if node.get("class_type") == class_type]
    for node in candidates:
        title = _node_title(node)
        if any(term.lower() in title for term in title_terms):
            return node
    if candidates:
        return candidates[0]
    raise KeyError(f"workflow 节点字段找不到：缺少 {class_type} 节点。")


def apply_workflow_inputs(
    workflow: dict,
    positive_prompt: str,
    negative_prompt: str,
    seed: int,
    output_prefix: str,
) -> dict:
    updated = copy.deepcopy(workflow)
    nodes = _nodes(updated)
    positive_node, negative_node = _find_clip_nodes(nodes)
    sampler_node = _find_node(nodes, "KSampler", ("sampler", "采样"))
    save_node = _find_node(nodes, "SaveImage", ("save", "保存"))
    checkpoint_node = _find_node(nodes, "CheckpointLoaderSimple", ("checkpoint", "模型"))

    for node, text in ((positive_node, positive_prompt), (negative_node, negative_prompt)):
        inputs = node.setdefault("inputs", {})
        if "text" not in inputs:
            raise KeyError("workflow 节点字段找不到：CLIPTextEncode.inputs.text。")
        inputs["text"] = text

    checkpoint_name = _checkpoint_name()
    if checkpoint_name:
        checkpoint_inputs = checkpoint_node.setdefault("inputs", {})
        if "ckpt_name" not in checkpoint_inputs:
            raise KeyError("workflow 节点字段找不到：CheckpointLoaderSimple.inputs.ckpt_name。")
        checkpoint_inputs["ckpt_name"] = checkpoint_name

    sampler_inputs = sampler_node.setdefault("inputs", {})
    if "seed" not in sampler_inputs:
        raise KeyError("workflow 节点字段找不到：KSampler.inputs.seed。")
    sampler_inputs["seed"] = int(seed)

    save_inputs = save_node.setdefault("inputs", {})
    if "filename_prefix" not in save_inputs:
        raise KeyError("workflow 节点字段找不到：SaveImage.inputs.filename_prefix。")
    save_inputs["filename_prefix"] = output_prefix
    return updated


def submit_prompt(workflow: dict) -> str:
    payload = {"prompt": _api_prompt(workflow)}
    response = _request_json("POST", "/prompt", payload)
    prompt_id = response.get("prompt_id")
    if not prompt_id:
        raise RuntimeError(f"ComfyUI 未返回 prompt_id：{response}")
    return str(prompt_id)


def wait_for_history(prompt_id: str, timeout_sec: int = 300, poll_interval_sec: float = 1.5) -> dict:
    started_at = time.time()
    last_response: dict[str, Any] = {}
    while time.time() - started_at <= timeout_sec:
        history = _request_json("GET", f"/history/{urllib.parse.quote(prompt_id)}")
        last_response = history
        if prompt_id in history:
            payload = history[prompt_id]
            status = payload.get("status", {})
            if status.get("status_str") == "error":
                messages = json.dumps(status, ensure_ascii=False)
                raise RuntimeError(f"ComfyUI 生成失败：{messages}。{OOM_ADVICE}")
            return payload
        time.sleep(poll_interval_sec)
    raise TimeoutError(
        f"ComfyUI 生成超时：prompt_id={prompt_id}, timeout={timeout_sec}s。最后响应：{last_response}。{OOM_ADVICE}"
    )


def _first_output_image(history: dict) -> dict:
    outputs = history.get("outputs", {})
    for output in outputs.values():
        images = output.get("images", []) if isinstance(output, dict) else []
        if images:
            return images[0]
    raise RuntimeError("没有找到输出图片：ComfyUI history 中没有 images 输出。")


def download_first_image(history: dict, output_path: str) -> str:
    image = _first_output_image(history)
    filename = image.get("filename")
    if not filename:
        raise RuntimeError(f"没有找到输出图片文件名：{image}")
    query = urllib.parse.urlencode(
        {
            "filename": filename,
            "subfolder": image.get("subfolder", ""),
            "type": image.get("type", "output"),
        }
    )
    url = f"{_api_url()}/view?{query}"
    try:
        with urllib.request.urlopen(url, timeout=60) as response:
            data = response.read()
    except urllib.error.URLError as exc:
        raise RuntimeError(f"下载 ComfyUI 输出图片失败：{url}") from exc
    path = Path(output_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.suffix.lower() in {".jpg", ".jpeg"}:
        try:
            from io import BytesIO

            from PIL import Image

            image_obj = Image.open(BytesIO(data)).convert("RGB")
            image_obj.save(path, format="JPEG", quality=95)
        except Exception as exc:
            raise RuntimeError(f"ComfyUI 输出图片转 JPEG 失败：{path}") from exc
    else:
        path.write_bytes(data)
    return str(path)


def generate_image(
    workflow_path: str,
    positive_prompt: str,
    negative_prompt: str,
    seed: int,
    output_prefix: str,
    output_path: str,
    timeout_sec: int = 300,
) -> str:
    workflow = load_workflow_template(workflow_path)
    workflow = apply_workflow_inputs(
        workflow,
        positive_prompt=positive_prompt,
        negative_prompt=negative_prompt,
        seed=seed,
        output_prefix=output_prefix,
    )
    prompt_id = submit_prompt(workflow)
    history = wait_for_history(prompt_id, timeout_sec=timeout_sec)
    return download_first_image(history, output_path)
