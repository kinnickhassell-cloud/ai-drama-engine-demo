import cv2
import numpy as np

THRESHOLDS = {
    "hero": 0.60,
    "heroine": 0.60,
}
DEFAULT_THRESHOLD = 0.45
WIDE_SHOT_FACE_AREA_RATIO = 0.02

_app = None


def _get_app():
    global _app
    if _app is None:
        from insightface.app import FaceAnalysis

        _app = FaceAnalysis(name="buffalo_sc", providers=["CPUExecutionProvider"])
        _app.prepare(ctx_id=0, det_size=(320, 320))
    return _app


def load_reference_encoding(ref_image_path: str) -> np.ndarray:
    img = cv2.imread(ref_image_path)
    faces = _get_app().get(img)
    if not faces:
        raise ValueError(f"No face detected in reference image: {ref_image_path}")
    return faces[0].normed_embedding


def load_character_roster(characters_dir: str) -> dict[str, np.ndarray]:
    import os

    roster = {}
    for fname in os.listdir(characters_dir):
        stem, ext = os.path.splitext(fname)
        if ext.lower() not in (".jpg", ".jpeg", ".png"):
            continue
        path = os.path.join(characters_dir, fname)
        try:
            roster[stem] = load_reference_encoding(path)
        except ValueError:
            pass
    return roster


def check_video(
    video_path: str,
    ref_encoding: np.ndarray | None,
    has_characters: list[str] | None = None,
    roster: dict[str, np.ndarray] | None = None,
    shot_type: str = "standard",
) -> tuple[bool, float]:
    if not has_characters:
        return (True, 1.0)

    cap = cv2.VideoCapture(str(video_path))
    if not cap.isOpened():
        return (False, 0.0)

    total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    frame_w = cap.get(cv2.CAP_PROP_FRAME_WIDTH)
    frame_h = cap.get(cv2.CAP_PROP_FRAME_HEIGHT)
    frame_area = frame_w * frame_h
    step = max(1, total // 12)

    effective_roster: dict[str, np.ndarray] = roster or {}
    if ref_encoding is not None and "hero" not in effective_roster:
        effective_roster = {"hero": ref_encoding, **effective_roster}

    roles_to_check = [r for r in has_characters if r in effective_roster]
    if not roles_to_check:
        return (False, 0.0)

    role_best: dict[str, float] = {r: 0.0 for r in roles_to_check}

    try:
        for i in range(0, total, step):
            cap.set(cv2.CAP_PROP_POS_FRAMES, i)
            ok, frame = cap.read()
            if not ok or frame is None:
                continue

            faces = _get_app().get(frame)
            if not faces:
                continue

            for face in faces:
                x1, y1, x2, y2 = face.bbox
                face_area_ratio = ((x2 - x1) * (y2 - y1)) / frame_area

                if shot_type == "wide_shot" and face_area_ratio < WIDE_SHOT_FACE_AREA_RATIO:
                    return (True, 1.0)

                for role in roles_to_check:
                    sim = float(np.dot(effective_roster[role], face.normed_embedding))
                    if sim > role_best[role]:
                        role_best[role] = sim
    finally:
        cap.release()

    all_pass = all(
        role_best[r] >= THRESHOLDS.get(r, DEFAULT_THRESHOLD) for r in roles_to_check
    )
    avg = sum(role_best.values()) / len(role_best) if role_best else 0.0
    return (all_pass, avg)
