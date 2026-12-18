from __future__ import annotations

from pathlib import Path


def assess_image_quality(path: Path) -> dict:
    if not path.exists():
        return {"valid": False, "blur_score": 0.0, "brightness": 0.0, "flags": []}
    try:
        import cv2

        image = cv2.imread(str(path))
        if image is None:
            return {"valid": False, "blur_score": 0.0, "brightness": 0.0, "flags": ["cropped_or_obstructed"]}
        gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
        blur_score = float(cv2.Laplacian(gray, cv2.CV_64F).var())
        brightness = float(gray.mean())
        flags: list[str] = []
        if blur_score < 45:
            flags.append("blurry_image")
        if brightness < 45 or brightness > 230:
            flags.append("low_light_or_glare")
        return {
            "valid": True,
            "blur_score": round(blur_score, 2),
            "brightness": round(brightness, 2),
            "flags": flags,
        }
    except Exception:
        return {"valid": path.exists(), "blur_score": 0.0, "brightness": 0.0, "flags": []}
