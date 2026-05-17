from __future__ import annotations

import logging
from fractions import Fraction

import numpy as np

from common.core.config import settings

logger = logging.getLogger(__name__)


class H264Publisher:
    def __init__(self, stream_id: int, width: int, height: int, fps: float | None = None) -> None:
        self.stream_id = stream_id
        self.width = width
        self.height = height
        self.fps = fps or settings.h264_publish_fps
        self.url = f"{settings.mediamtx_rtsp_url.rstrip('/')}/streams/{stream_id}/annotated"
        self._container = None
        self._stream = None

    def start(self) -> None:
        if self._container is not None and self._stream is not None:
            return

        try:
            import av
        except ImportError as exc:  # pragma: no cover - deployment dependency guard
            raise RuntimeError("PyAV is required to publish annotated H264 streams.") from exc

        container = av.open(
            self.url,
            mode="w",
            format="rtsp",
            options={"rtsp_transport": "tcp"},
        )
        stream = container.add_stream("libx264", rate=Fraction(self.fps).limit_denominator(1000))
        stream.width = self.width
        stream.height = self.height
        stream.pix_fmt = "yuv420p"
        stream.options = {"preset": "veryfast", "tune": "zerolatency"}

        self._container = container
        self._stream = stream

    def write(self, frame_bgr: np.ndarray) -> None:
        if frame_bgr.shape[0] != self.height or frame_bgr.shape[1] != self.width:
            raise ValueError("Published frame size changed; restart the publisher first.")
        self.start()
        if self._container is None or self._stream is None:
            return
        try:
            import av

            video_frame = av.VideoFrame.from_ndarray(frame_bgr, format="bgr24")
            for packet in self._stream.encode(video_frame):
                self._container.mux(packet)
        except Exception as exc:  # pragma: no cover - runtime encoder/network boundary
            logger.warning("H264 publisher for stream %s stopped: %s", self.stream_id, exc)
            self.stop()

    def stop(self) -> None:
        container = self._container
        stream = self._stream
        self._container = None
        self._stream = None
        if container is None:
            return
        try:
            if stream is not None:
                for packet in stream.encode():
                    container.mux(packet)
        except Exception as exc:  # pragma: no cover - best-effort shutdown
            logger.debug("Could not flush H264 publisher for stream %s: %s", self.stream_id, exc)
        finally:
            container.close()
