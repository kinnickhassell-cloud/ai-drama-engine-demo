import gc
import os
from pathlib import Path
from typing import Any

import cv2
import numpy as np
import torch


class LocalLipSyncAgent:
    def __init__(self) -> None:
        self._model = None
        self._device = "cuda" if torch.cuda.is_available() else "cpu"

    def _load_model(self) -> Any:
        if self._model is None:
            model_path = os.getenv("WAV2LIP_MODEL_PATH", "models/wav2lip_gan.pth")
            if not Path(model_path).exists():
                raise FileNotFoundError(
                    f"Wav2Lip 模型文件不存在：{model_path}。"
                    " 修复建议：请确认 WAV2LIP_MODEL_PATH 正确，或先下载 wav2lip_gan.pth。"
                )

            import sys
            wav2lip_path = os.getenv("WAV2LIP_PATH", "").strip()
            if not wav2lip_path:
                raise RuntimeError(
                    "未配置 WAV2LIP_PATH。修复建议：请在 .env 或启动器中填写 Wav2Lip 项目目录。"
                )

            wav2lip_root = Path(wav2lip_path)
            if not wav2lip_root.exists():
                raise FileNotFoundError(
                    f"Wav2Lip 路径不存在：{wav2lip_root}。"
                    " 修复建议：请检查 .env 或启动器中的 WAV2LIP_PATH 是否正确。"
                )

            if str(wav2lip_root) not in sys.path:
                sys.path.insert(0, str(wav2lip_root))

            from models import Wav2Lip

            self._model = Wav2Lip()
            checkpoint = torch.load(model_path, map_location=self._device)
            self._model.load_state_dict(checkpoint["state_dict"])
            self._model = self._model.to(self._device)
            self._model.eval()

        return self._model

    def process_video(
        self, input_video_path: str, input_audio_path: str, output_path: str
    ) -> str:
        output_path_obj = Path(output_path)
        output_path_obj.parent.mkdir(parents=True, exist_ok=True)

        try:
            model = self._load_model()

            video_stream = cv2.VideoCapture(input_video_path)
            fps = video_stream.get(cv2.CAP_PROP_FPS)

            import librosa
            audio, sr = librosa.load(input_audio_path, sr=16000)

            mel_chunks = self._get_mel_chunks(audio, fps)
            frame_batch = self._get_frame_batch(video_stream)

            gen_frames = []
            for mel_chunk, frame in zip(mel_chunks, frame_batch):
                mel_tensor = torch.FloatTensor(mel_chunk).unsqueeze(0).to(self._device)
                frame_tensor = torch.FloatTensor(frame).unsqueeze(0).to(self._device)

                with torch.no_grad():
                    pred = model(mel_tensor, frame_tensor)
                    pred_frame = pred.squeeze(0).cpu().numpy().transpose(1, 2, 0)
                    pred_frame = (pred_frame * 255).astype(np.uint8)
                    gen_frames.append(pred_frame)

            video_stream.release()

            out = cv2.VideoWriter(
                str(output_path_obj),
                cv2.VideoWriter_fourcc(*"mp4v"),
                fps,
                (gen_frames[0].shape[1], gen_frames[0].shape[0]),
            )
            for frame in gen_frames:
                out.write(frame)
            out.release()

            self._merge_audio(str(output_path_obj), input_audio_path)

            return str(output_path_obj)

        finally:
            if self._model is not None:
                del self._model
                self._model = None
            gc.collect()
            if torch.cuda.is_available():
                torch.cuda.empty_cache()

    def _get_mel_chunks(self, audio: np.ndarray, fps: float) -> list:
        import librosa
        mel = librosa.feature.melspectrogram(y=audio, sr=16000, n_mels=80)
        mel_chunks = []
        mel_step_size = 16
        for i in range(0, mel.shape[1], mel_step_size):
            mel_chunks.append(mel[:, i : i + mel_step_size])
        return mel_chunks

    def _get_frame_batch(self, video_stream: cv2.VideoCapture) -> list:
        frames = []
        while True:
            ret, frame = video_stream.read()
            if not ret:
                break
            frame = cv2.resize(frame, (96, 96))
            frames.append(frame.transpose(2, 0, 1) / 255.0)
        return frames

    def _merge_audio(self, video_path: str, audio_path: str) -> None:
        import subprocess
        temp_output = video_path.replace(".mp4", "_temp.mp4")
        subprocess.run(
            [
                "ffmpeg",
                "-y",
                "-i",
                video_path,
                "-i",
                audio_path,
                "-c:v",
                "copy",
                "-c:a",
                "aac",
                "-strict",
                "experimental",
                temp_output,
            ],
            check=True,
            capture_output=True,
        )
        os.replace(temp_output, video_path)
