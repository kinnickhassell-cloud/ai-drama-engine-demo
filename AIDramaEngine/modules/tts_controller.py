import gc
import os
import re
from pathlib import Path
from typing import Any

import soundfile as sf
import torch


def _normalize_chinese_text(text: str) -> str:
    text = text.replace(",", "，").replace(".", "。").replace("?", "？")
    text = text.replace("!", "！").replace(";", "；").replace(":", "：")
    text = text.replace("(", "（").replace(")", "）")
    text = text.replace('"', '"').replace("'", "'")
    text = text.replace("...", "…")
    text = re.sub(r"\s+", "", text)
    return text.strip()


class ChatTTSAgent:
    def __init__(self) -> None:
        self._model = None
        self._spk_emb = None

    def _load_model(self) -> Any:
        if self._model is None:
            import sys

            chattts_path = os.getenv("CHATTTS_PATH", "").strip()
            if not chattts_path:
                raise RuntimeError(
                    "未配置 CHATTTS_PATH。修复建议：请在 .env 或启动器中填写 ChatTTS 项目目录。"
                )

            chattts_root = Path(chattts_path)
            if not chattts_root.exists():
                raise FileNotFoundError(
                    f"ChatTTS 路径不存在：{chattts_root}。"
                    " 修复建议：请检查 .env 或启动器中的 CHATTTS_PATH 是否正确。"
                )

            asset_path = chattts_root / "asset"
            if not asset_path.exists():
                raise FileNotFoundError(
                    f"ChatTTS 资源目录不存在：{asset_path}。"
                    " 修复建议：请确认 ChatTTS 安装完整，并且 asset 目录存在。"
                )

            if str(chattts_root) not in sys.path:
                sys.path.insert(0, str(chattts_root))

            import ChatTTS

            self._model = ChatTTS.Chat()
            self._model.load(source="custom", custom_path=str(asset_path))
            try:
                self._spk_emb = self._model.sample_random_speaker(seed=2222)
            except TypeError:
                self._spk_emb = self._model.sample_random_speaker()
        return self._model

    def generate_audio(self, text: str, emotion: str, output_path: str) -> str:
        model = self._load_model()
        cleaned_text = _normalize_chinese_text(text)
        enriched_text = f"[{emotion}]{cleaned_text}"
        target_path = Path(output_path)
        target_path.parent.mkdir(parents=True, exist_ok=True)

        try:
            params_refine_text = model.RefineTextParams(temperature=0.1)
            params_infer_code = model.InferCodeParams(spk_emb=self._spk_emb)
            result = model.infer(
                [enriched_text],
                params_refine_text=params_refine_text,
                params_infer_code=params_infer_code,
                use_decoder=True
            )

            if not result:
                raise RuntimeError(
                    "ChatTTS 未返回音频数据。修复建议：请检查输入文本、模型资源和显存状态后重试。"
                )

            audio = result[0]
            if not isinstance(audio, torch.Tensor):
                audio = torch.tensor(audio, dtype=torch.float32)

            if audio.dim() == 1:
                audio = audio.unsqueeze(0)

            sf.write(str(target_path), audio.cpu().squeeze().numpy(), 24000)
            return str(target_path)
        finally:
            torch.cuda.empty_cache()
            gc.collect()
