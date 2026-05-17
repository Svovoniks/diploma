from __future__ import annotations

import cv2
import numpy as np
from fastapi import UploadFile


def normalize_relevance_mask(mask: np.ndarray | None) -> np.ndarray | None:
    if mask is None:
        return None
    if mask.ndim == 3:
        mask = mask[..., 0]
    binary = (mask > 0).astype(np.uint8)
    contours, _ = cv2.findContours(binary, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    filled = np.zeros_like(binary)
    if contours:
        cv2.drawContours(filled, contours, -1, color=255, thickness=cv2.FILLED)
    return filled


def read_png_mask_upload(upload: UploadFile | None) -> bytes | None:
    if upload is None:
        return None
    data = upload.file.read()
    upload.file.seek(0)
    if not data:
        return None
    if not data.startswith(b"\x89PNG\r\n\x1a\n"):
        raise ValueError(f"{upload.filename or 'Mask'} must be a PNG image.")
    if cv2.imdecode(np.frombuffer(data, dtype=np.uint8), cv2.IMREAD_UNCHANGED) is None:
        raise ValueError(f"{upload.filename or 'Mask'} could not be decoded as a PNG image.")
    return data


def load_relevance_mask(mask_png: bytes | None) -> np.ndarray | None:
    if not mask_png:
        return None
    mask = cv2.imdecode(np.frombuffer(mask_png, dtype=np.uint8), cv2.IMREAD_UNCHANGED)
    return normalize_relevance_mask(mask)


def resize_mask_to_frame(relevance_mask: np.ndarray, frame_bgr: np.ndarray) -> np.ndarray:
    if frame_bgr.shape[:2] == relevance_mask.shape[:2]:
        return relevance_mask
    return cv2.resize(
        relevance_mask,
        (frame_bgr.shape[1], frame_bgr.shape[0]),
        interpolation=cv2.INTER_NEAREST,
    )


def apply_relevance_mask_to_frame(frame_bgr: np.ndarray, relevance_mask: np.ndarray | None) -> np.ndarray:
    if relevance_mask is None:
        return frame_bgr
    mask = resize_mask_to_frame(relevance_mask, frame_bgr)
    return cv2.bitwise_and(frame_bgr, frame_bgr, mask=mask)


def prediction_is_in_relevant_area(bbox_xyxy: list[float], relevance_mask: np.ndarray | None, frame_bgr: np.ndarray) -> bool:
    if relevance_mask is None:
        return True
    mask = resize_mask_to_frame(relevance_mask, frame_bgr)
    x1, y1, x2, y2 = bbox_xyxy
    cx = int(round((x1 + x2) / 2.0))
    cy = int(round((y1 + y2) / 2.0))
    cx = max(0, min(mask.shape[1] - 1, cx))
    cy = max(0, min(mask.shape[0] - 1, cy))
    return bool(mask[cy, cx] > 0)
