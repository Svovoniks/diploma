from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import yaml
from fastapi import UploadFile

from common.services.calibration import CalibrationError, validate_and_enrich_calibration


VALID_MODES = {"rgb_only", "thermal_only", "rgb_thermal"}


@dataclass(frozen=True)
class ParsedStreamConfig:
    name: str
    mode: str
    rgb_url: str | None
    thermal_url: str | None
    calibration: dict[str, Any]


def _require_string(config: dict[str, Any], key: str) -> str:
    value = config.get(key)
    if not isinstance(value, str) or not value.strip():
        raise CalibrationError(f"{key} is required in config YAML.")
    return value.strip()


def _optional_string(config: dict[str, Any], key: str) -> str | None:
    value = config.get(key)
    if value is None:
        return None
    if not isinstance(value, str) or not value.strip():
        raise CalibrationError(f"{key} must be a non-empty string when provided.")
    return value.strip()


def parse_stream_config_yaml(upload: UploadFile, mode: str) -> ParsedStreamConfig:
    if mode not in VALID_MODES:
        raise CalibrationError("mode must be rgb_only, thermal_only, or rgb_thermal.")
    if not upload.filename or not upload.filename.lower().endswith((".yml", ".yaml")):
        raise CalibrationError("Config file must be a .yml or .yaml file.")

    raw = upload.file.read()
    if not raw:
        raise CalibrationError("Config YAML file is empty.")

    try:
        parsed = yaml.safe_load(raw.decode("utf-8"))
    except yaml.YAMLError as exc:
        raise CalibrationError(f"Config YAML is invalid: {exc}") from exc

    if not isinstance(parsed, dict):
        raise CalibrationError("Config YAML must contain a mapping/object at the top level.")

    name = _require_string(parsed, "name")
    if "mode" in parsed:
        raise CalibrationError("mode must be selected in the UI, not provided in config YAML.")

    rgb_url = _optional_string(parsed, "rgb_url")
    thermal_url = _optional_string(parsed, "thermal_url")
    if mode in {"rgb_only", "rgb_thermal"} and not rgb_url:
        raise CalibrationError("rgb_url is required for this mode.")
    if mode in {"thermal_only", "rgb_thermal"} and not thermal_url:
        raise CalibrationError("thermal_url is required for this mode.")

    calibration = parsed.get("calibration")
    if not isinstance(calibration, dict):
        raise CalibrationError("calibration is required in config YAML.")

    enriched_calibration = validate_and_enrich_calibration(mode, calibration)
    return ParsedStreamConfig(
        name=name,
        mode=mode,
        rgb_url=rgb_url,
        thermal_url=thermal_url,
        calibration=enriched_calibration,
    )
