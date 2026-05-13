import os
import time
from pathlib import Path
from typing import Any, Dict

import jwt
import requests
import urllib3

from core.schema import Shot, normalize_engine_mode
from modules.style_presets import DEFAULT_VISUAL_STYLE, get_style_preset

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)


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


def _make_jwt_token() -> str:
    access_key_id = os.getenv("KLING_ACCESS_KEY_ID")
    access_key_secret = os.getenv("KLING_ACCESS_KEY_SECRET")

    if not access_key_id:
        raise RuntimeError(
            "未配置 KLING_ACCESS_KEY_ID。修复建议：请在 .env 或启动器中填写 Kling Access Key ID。"
        )
    if not access_key_secret:
        raise RuntimeError(
            "未配置 KLING_ACCESS_KEY_SECRET。修复建议：请在 .env 或启动器中填写 Kling Access Key Secret。"
        )

    now = int(time.time())
    token = jwt.encode(
        {
            "iss": access_key_id,
            "exp": now + 1800,
            "nbf": now - 30,
        },
        access_key_secret,
        algorithm="HS256",
        headers={"alg": "HS256", "typ": "JWT"},
    )
    return token if isinstance(token, str) else token.decode("utf-8")


def _raise_with_http_diagnostics(
    response: requests.Response,
    endpoint: str,
    mode: str,
    payload: dict | None = None,
) -> None:
    payload_keys = list(payload.keys()) if payload else []
    raise RuntimeError(
        "Kling API request failed. "
        f"status_code={response.status_code}; "
        f"endpoint={endpoint}; "
        f"mode={mode}; "
        f"payload_keys={payload_keys}; "
        f"response_text={response.text}"
    )


def _clean_manga_prompt_text(text: str) -> str:
    cleaned = (text or "").strip()
    replacements = {
        "现实发布会现场": "漫画发布会舞台",
        "现实短剧": "漫剧",
        "真实人物表演": "漫画角色表演",
        "真实人物": "漫画角色",
        "现实场景": "漫画场景",
        "实拍质感": "动态漫画质感",
        "实拍": "漫画",
        "抛光调色": "漫画色彩",
        "polished color grading": "",
        "realistic city atmosphere": "",
        "modern urban cinematic style": "modern urban comic style",
        "modern city comic style": "现代都市漫画风格",
        "stylish urban backgrounds": "时尚都市漫画背景",
        "expressive contemporary character design": "现代角色表情设计",
        "dramatic comic lighting": "漫画强情绪光影",
        "dramatic_full_page": "整页强戏剧分镜",
        "manga panel layout": "漫画分镜布局",
        "motion effect speed lines": "速度线动态效果",
        "speed lines": "速度线",
        "slow_zoom_in": "缓慢推进动态效果",
        "slow_zoom_out": "缓慢拉远动态效果",
        "pan_left": "向左平移动效",
        "pan_right": "向右平移动效",
        "tilt_up": "向上摇镜动效",
        "tilt_down": "向下摇镜动效",
        "impact": "冲击拟声",
        "whoosh": "呼啸拟声",
        "heartbeat": "心跳拟声",
        "suspense_hit": "悬疑重音",
        "soft_chime": "柔和提示音",
        "live-action": "animated comic",
        "cinematic": "漫画化",
        "realistic": "漫画化",
    }
    for source, target in replacements.items():
        cleaned = cleaned.replace(source, target)
    return " ".join(cleaned.split())


def build_video_prompt(shot: Shot, visual_style: str = DEFAULT_VISUAL_STYLE) -> str:
    preset = get_style_preset(visual_style)
    env_mode = normalize_engine_mode(os.getenv("ENGINE_MODE", "drama"))
    shot_mode = normalize_engine_mode(getattr(shot, "mode", env_mode), default=env_mode)
    if shot_mode != env_mode:
        raise ValueError(
            f"Shot mode mismatch: shot #{shot.id:03d} mode={shot_mode}, ENGINE_MODE={env_mode}."
        )
    engine_mode = env_mode
    if engine_mode == "drama":
        prompt_parts = [
            "现实短剧实拍质感",
            "保持同一角色外貌一致",
            f"地点：{shot.location.strip()}" if shot.location.strip() else "",
            f"画面：{shot.visual_prompt.strip()}",
            f"人物动作：{shot.character_action.strip()}",
            f"人物目标：{shot.character_goal.strip()}" if shot.character_goal.strip() else "",
            f"冲突情绪：{shot.conflict.strip()}" if shot.conflict.strip() else "",
            f"因果推进：{shot.causal_link.strip()}" if shot.causal_link.strip() else "",
            f"镜头运动：{shot.camera_movement.strip()}",
            f"灯光：{shot.lighting.strip()}",
            f"构图：{shot.composition.strip()}",
            "短剧镜头语言，真实人物表演，现实场景，动作和情绪清晰",
        ]
    else:
        prompt_parts = [
            "漫剧风格",
            "漫画分镜",
            "二次元动态漫画",
            "保持漫画角色一致性",
            "使用中文漫剧提示词",
            _clean_manga_prompt_text(shot.visual_prompt),
            _clean_manga_prompt_text(shot.character_action),
            _clean_manga_prompt_text(shot.camera_movement),
            _clean_manga_prompt_text(shot.lighting),
            _clean_manga_prompt_text(shot.composition),
            _clean_manga_prompt_text(str(preset["manga_style"])),
        ]
        prompt_parts.extend(
            [
                _clean_manga_prompt_text(shot.manga_panel_layout),
                _clean_manga_prompt_text(shot.speech_bubble_text),
                _clean_manga_prompt_text(shot.sfx),
                _clean_manga_prompt_text(shot.motion_effect),
            ]
        )
    prompt = ", ".join(part for part in prompt_parts if part)
    if engine_mode == "drama":
        prompt = f"{prompt}。避免：画面模糊、脸部扭曲、多余手指、肢体错误、低质量。"
    else:
        negative_parts = [
            shot.negative_prompt.strip(),
            "画面模糊、脸部扭曲、多余手指、肢体错误、低质量",
        ]
        merged_negative_prompt = ", ".join(part for part in negative_parts if part)
        if merged_negative_prompt:
            prompt = f"{prompt}。避免：{merged_negative_prompt}" if prompt else (
                f"避免：{merged_negative_prompt}"
            )
    return prompt


def _normalize_kling_duration(duration_sec: float) -> int:
    requested_duration = float(duration_sec)
    normalized_duration = 5 if requested_duration <= 5 else 10
    print(
        f"[Kling] normalized duration: requested={requested_duration} -> sent={normalized_duration}"
    )
    return normalized_duration


def request_video(
    visual_prompt: str,
    reference_image_path: str,
    duration_sec: float,
    aspect_ratio: str = "9:16",
    stable_output_path: str = "",
) -> str:
    token = _make_jwt_token()
    ref_path = Path(reference_image_path) if reference_image_path else None
    normalized_aspect_ratio = aspect_ratio.strip() or os.getenv("VIDEO_ASPECT_RATIO", "9:16")
    kling_duration = _normalize_kling_duration(duration_sec)

    if ref_path and ref_path.exists():
        import base64

        image_b64 = base64.b64encode(ref_path.read_bytes()).decode("utf-8")
        api_url = "https://api-beijing.klingai.com/v1/videos/image2video"
        mode = "image2video"
        payload = {
            "model_name": os.getenv("KLING_IMAGE_MODEL_NAME", "kling-v2-6").strip() or "kling-v2-6",
            "image": image_b64,
            "prompt": visual_prompt,
            "negative_prompt": "",
            "duration": str(kling_duration),
            "mode": os.getenv("KLING_IMAGE_MODE", "pro").strip() or "pro",
            "sound": "off",
            "callback_url": "",
            "external_task_id": "",
        }
    else:
        api_url = "https://api-beijing.klingai.com/v1/videos/text2video"
        mode = "text2video"
        payload = {
            "model_name": "kling-v1",
            "prompt": visual_prompt,
            "duration": str(kling_duration),
            "aspect_ratio": normalized_aspect_ratio,
        }

    last_submit_exception = ""
    response = None
    for submit_attempt in range(1, 4):
        try:
            response = requests.post(
                api_url,
                headers={
                    "Authorization": f"Bearer {token}",
                    "Content-Type": "application/json",
                },
                json=payload,
                proxies=_get_system_proxy(),
                verify=False,
                timeout=60,
            )
            break
        except (
            requests.exceptions.ReadTimeout,
            requests.exceptions.ConnectionError,
            requests.exceptions.SSLError,
        ) as exc:
            last_submit_exception = f"{type(exc).__name__}: {exc}"
            if submit_attempt == 3:
                raise RuntimeError(
                    "Kling API submit failed after retries. "
                    f"endpoint={api_url}; "
                    f"mode={mode}; "
                    f"payload_keys={list(payload.keys())}; "
                    f"last_exception={last_submit_exception}"
                ) from exc
            print(
                f"[Kling Submit Retry] mode={mode} attempt={submit_attempt}/3 "
                f"endpoint={api_url} exception_type={type(exc).__name__} message={exc}"
            )

    if response is None:
        raise RuntimeError(
            "Kling API submit failed before response creation. "
            f"endpoint={api_url}; "
            f"mode={mode}; "
            f"payload_keys={list(payload.keys())}; "
            f"last_exception={last_submit_exception}"
        )
    try:
        response.raise_for_status()
    except requests.HTTPError as exc:
        raise RuntimeError(
            "Kling API request failed. "
            f"status_code={response.status_code}; "
            f"endpoint={api_url}; "
            f"mode={mode}; "
            f"payload_keys={list(payload.keys())}; "
            f"response_text={response.text}"
        ) from exc
    task_id = response.json()["data"]["task_id"]
    return _poll_and_download(
        task_id,
        bool(ref_path and ref_path.exists()),
        stable_output_path=stable_output_path,
    )


def _poll_and_download(
    task_id: str,
    is_image2video: bool = False,
    stable_output_path: str = "",
) -> str:
    endpoint = "image2video" if is_image2video else "text2video"
    task_url = f"https://api-beijing.klingai.com/v1/videos/{endpoint}/{task_id}"
    started_at = time.time()
    last_status = "unknown"
    last_response_text = ""
    last_exception_message = ""

    for poll_index in range(1, 61):
        token = _make_jwt_token()
        try:
            response = requests.get(
                task_url,
                headers={"Authorization": f"Bearer {token}"},
                proxies=_get_system_proxy(),
                verify=False,
                timeout=60,
            )
            last_response_text = response.text
            response.raise_for_status()
        except (
            requests.exceptions.SSLError,
            requests.exceptions.ConnectionError,
            requests.exceptions.Timeout,
        ) as exc:
            elapsed = round(time.time() - started_at, 2)
            last_exception_message = f"{type(exc).__name__}: {exc}"
            print(
                f"[Kling Poll Retry] mode={endpoint} task_id={task_id} "
                f"poll={poll_index}/60 elapsed={elapsed}s "
                f"exception_type={type(exc).__name__} message={exc}"
            )
            time.sleep(10)
            continue
        except requests.HTTPError as exc:
            raise RuntimeError(
                "Kling API polling failed. "
                f"status_code={response.status_code}; "
                f"endpoint={task_url}; "
                f"mode={endpoint}; "
                "payload_keys=[]; "
                f"response_text={response.text}"
            ) from exc
        task_data: Dict[str, Any] = response.json()
        data = task_data.get("data", {})
        status = data.get("task_status")
        last_status = str(status or "unknown")
        elapsed = round(time.time() - started_at, 2)
        print(
            f"[Kling Poll] task_id={task_id} poll={poll_index}/60 "
            f"task_status={last_status} elapsed={elapsed}s"
        )

        if status == "succeed":
            videos = data.get("task_result", {}).get("videos", [])
            video_url = videos[0].get("url") if videos else None
            if not video_url:
                raise RuntimeError(
                    "视频任务已完成，但未返回下载地址。修复建议：请检查 Kling 接口响应或稍后重试。"
                )

            output_dir = Path("assets") / "video"
            output_dir.mkdir(parents=True, exist_ok=True)
            output_path = output_dir / f"{task_id}.mp4"
            stable_path = Path(stable_output_path) if stable_output_path else None

            for download_attempt in range(1, 4):
                try:
                    download_response = requests.get(
                        video_url,
                        proxies={"http": None, "https": None},
                        verify=False,
                        timeout=120,
                    )
                    download_response.raise_for_status()
                    output_path.write_bytes(download_response.content)
                    if stable_path:
                        stable_path.parent.mkdir(parents=True, exist_ok=True)
                        stable_path.write_bytes(download_response.content)
                    return str(output_path)
                except (
                    requests.exceptions.SSLError,
                    requests.exceptions.ConnectionError,
                    requests.exceptions.Timeout,
                ) as exc:
                    last_exception_message = f"{type(exc).__name__}: {exc}"
                    print(
                        f"[Kling Download Retry] mode={endpoint} task_id={task_id} "
                        f"attempt={download_attempt}/3 exception_type={type(exc).__name__} "
                        f"message={exc}"
                    )
                    if download_attempt == 3:
                        raise RuntimeError(
                            "Kling video download failed after retries. "
                            f"task_id={task_id}; endpoint={video_url}; mode={endpoint}; "
                            f"last_exception={last_exception_message}"
                        ) from exc
                    time.sleep(5)

        if status == "failed":
            raise RuntimeError(
                "视频生成失败。"
                f" task_id={task_id}; endpoint={task_url}; mode={endpoint}; "
                f"task_status={status}; "
                f"task_status_msg={data.get('task_status_msg', '')}; "
                f"task_info={data.get('task_info', {})}; "
                f"task_result={data.get('task_result', {})}; "
                f"final_unit_deduction={data.get('final_unit_deduction', '')}。"
                "修复建议：请根据 task_status_msg 判断是否为额度、参数、图片或风控审核问题；"
                "若为风控审核，请降低冲突词、羞辱/诬陷等敏感表达强度后重试。"
            )

        time.sleep(10)

    raise TimeoutError(
        "视频生成超时。"
        f" task_id={task_id}; endpoint={task_url}; mode={endpoint}; "
        f"last_task_status={last_status}; "
        f"last_response_text={last_response_text}; "
        f"last_exception={last_exception_message}。"
        "修复建议：请稍后重试，或检查网络与代理连接。"
    )
