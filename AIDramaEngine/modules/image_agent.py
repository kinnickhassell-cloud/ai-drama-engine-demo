import os
import time
from pathlib import Path

import cv2
import jwt
import requests
import urllib3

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
    if not access_key_id or not access_key_secret:
        raise RuntimeError(
            "未配置 Kling 凭据。修复建议：请在 .env 或启动器中填写 KLING_ACCESS_KEY_ID 和 KLING_ACCESS_KEY_SECRET。"
        )
    now = int(time.time())
    token = jwt.encode(
        {"iss": access_key_id, "exp": now + 1800, "nbf": now - 30},
        access_key_secret,
        algorithm="HS256",
        headers={"alg": "HS256", "typ": "JWT"},
    )
    return token if isinstance(token, str) else token.decode("utf-8")


def generate_character_image(prompt: str, output_path: str) -> str:
    response = requests.post(
        "https://api-beijing.klingai.com/v1/images/generations",
        headers={
            "Authorization": f"Bearer {_make_jwt_token()}",
            "Content-Type": "application/json",
        },
        json={
            "model_name": "kling-v1",
            "prompt": prompt,
            "n": 1,
            "aspect_ratio": "1:1",
        },
        proxies=_get_system_proxy(),
        verify=False,
        timeout=60,
    )
    response.raise_for_status()
    task_id = response.json()["data"]["task_id"]

    task_url = f"https://api-beijing.klingai.com/v1/images/generations/{task_id}"
    for _ in range(60):
        r = requests.get(
            task_url,
            headers={"Authorization": f"Bearer {_make_jwt_token()}"},
            proxies=_get_system_proxy(),
            verify=False,
            timeout=60,
        )
        r.raise_for_status()
        data = r.json()["data"]
        if data["task_status"] == "succeed":
            image_url = data["task_result"]["images"][0]["url"]
            img = requests.get(
                image_url,
                proxies={"http": None, "https": None},
                verify=False,
                timeout=120,
            )
            img.raise_for_status()
            output = Path(output_path)
            output.parent.mkdir(parents=True, exist_ok=True)
            output.write_bytes(img.content)
            return str(output)
        if data["task_status"] == "failed":
            raise RuntimeError(
                f"角色图生成失败，任务号：{task_id}。修复建议：请检查 Kling 额度、代理和提示词后重试。"
            )
        time.sleep(10)

    raise TimeoutError(
        f"角色图生成超时，任务号：{task_id}。修复建议：请稍后重试，或检查网络与代理连接。"
    )


def extract_frame_from_video(video_path: str, output_path: str) -> str:
    cap = cv2.VideoCapture(video_path)
    total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    cap.set(cv2.CAP_PROP_POS_FRAMES, total // 2)
    ok, frame = cap.read()
    cap.release()
    if not ok or frame is None:
        raise RuntimeError(
            f"无法从视频中提取参考帧：{video_path}。修复建议：请确认视频文件可正常播放且未损坏。"
        )
    output = Path(output_path)
    output.parent.mkdir(parents=True, exist_ok=True)
    cv2.imwrite(str(output), frame)
    return str(output)
