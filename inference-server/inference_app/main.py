from __future__ import annotations

import os
import time
from pathlib import Path
from typing import Any

import cv2
import numpy as np
from fastapi import FastAPI, HTTPException, Request

from common.core.config import settings
from common.services.detection import CLASS_NAMES, suppress_duplicate_detections
from common.services.metrics import TrackedDetection


app = FastAPI(title="YOLO Inference Server", version="0.1.0")
_model = None


def _model_path() -> Path:
    explicit = os.getenv("MODEL_PATH")
    if explicit:
        return Path(explicit)
    modality = os.getenv("MODEL_MODALITY", "rgb")
    return settings.thermal_model_path if modality == "thermal" else settings.rgb_model_path


def _get_model():
    global _model
    if _model is not None:
        return _model
    from ultralytics import YOLO

    path = _model_path()
    if not path.exists():
        raise FileNotFoundError(f"Missing model weights: {path}")
    _model = YOLO(str(path))
    return _model


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.post("/predict")
async def predict(request: Request) -> dict[str, Any]:
    body = await request.body()
    frame = cv2.imdecode(np.frombuffer(body, dtype=np.uint8), cv2.IMREAD_COLOR)
    if frame is None:
        raise HTTPException(status_code=400, detail="Request body must be a JPEG image.")

    started = time.perf_counter()
    result = _get_model().predict(
        source=frame,
        conf=settings.detection_confidence,
        imgsz=settings.detection_imgsz,
        classes=list(settings.target_classes),
        verbose=False,
        save=False,
    )[0]

    detections: list[TrackedDetection] = []
    if result.boxes is not None and len(result.boxes) > 0:
        boxes = result.boxes.xyxy.cpu().numpy()
        classes = result.boxes.cls.int().cpu().tolist()
        confidences = result.boxes.conf.cpu().tolist()
        for index, (xyxy, class_id, confidence) in enumerate(zip(boxes, classes, confidences), start=1):
            detections.append(
                TrackedDetection(
                    track_id=index,
                    class_name=CLASS_NAMES.get(int(class_id), str(class_id)),
                    confidence=float(confidence),
                    bbox_xyxy=[float(value) for value in xyxy],
                )
            )

    detections = suppress_duplicate_detections(detections, settings.detection_nms_iou)
    return {
        "detections": [
            {
                "bbox_xyxy": detection.bbox_xyxy,
                "class_id": _class_id(detection.class_name),
                "class_name": detection.class_name,
                "confidence": detection.confidence,
            }
            for detection in detections
        ],
        "inference_ms": round((time.perf_counter() - started) * 1000, 2),
        "model": str(_model_path()),
    }


def _class_id(class_name: str) -> int:
    for class_id, name in CLASS_NAMES.items():
        if name == class_name:
            return class_id
    return -1
