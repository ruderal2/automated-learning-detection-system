from __future__ import annotations

from typing import Any

DEFAULTS: dict[str, Any] = {
    # Lifecycle / shell
    "app.onboarding_complete": False,
    "app.close_to_tray": True,
    "app.autostart": False,
    "app.widget_enabled": False,
    "app.widget_x": -1,
    "app.widget_y": -1,
    "app.reduced_motion": False,
    "app.notifications": False,
    "app.last_page": "dashboard",
    "app.install_id": "",
    # Capture
    "monitor.enabled": False,
    "monitor.recording_started_at": 0,
    "monitor.interval_sec": 30,
    "monitor.idle_sec": 180,
    "monitor.paused_until": 0,
    "monitor.privacy_mask": False,
    "monitor.capture_mode": "window",
    "monitor.max_edge": 1600,
    "monitor.jpeg_quality": 80,
    "monitor.screen_scale": 1.0,
    "privacy.ocr_mask": False,
    "learning.rules": "",
    "coach.enabled": False,
    "coach.cooldown": 45,
    "coach.break_minutes": 0,
    "coach.threshold": 3,
    # Analysis
    "analysis.mode": "vision",
    "analysis.ai_enabled": True,
    "analysis.interval_sec": 300,
    "analysis.model_vision": "deepseek-flash",
    "analysis.model_text": "deepseek-chat",
    "analysis.base_url": "https://api.deepseek.com",
    "analysis.quality": "balanced",
    "analysis.max_frames": 2,
    "analysis.max_tokens": 520,
    "analysis.image_max_edge": 1152,
    "analysis.jpeg_quality": 78,
    "analysis.timeout_sec": 25,
    "analysis.max_retries": 3,
    "analysis.max_concurrency": 2,
    "analysis.daily_budget_tokens": 500000,
    "analysis.upload_preview": False,
    "analysis.generate_summaries": True,
    "analysis.warm_connection": True,
    "analysis.image_detail": "high",
    "analysis.prompt_version": "segment-v1.6",
    "analysis.local_media_recognition": True,
    "analysis.price_input_per_m": 0.0,
    "analysis.price_output_per_m": 0.0,
    # Privacy
    "privacy.consent_capture": False,
    "privacy.consent_upload": False,
    "privacy.consent_at": "",
    "privacy.redact_titles": True,
    "privacy.upload_keyframes": True,
    "privacy.block_sensitive_titles": True,
    "privacy.mask_regions": [],
    "privacy.auto_redact_text": True,
    # Reports / retention
    "retention.raw_frames_days": 7,
    "retention.keyframes_days": 30,
    "retention.thumbs_days": 30,
    "retention.ai_raw_days": 180,
    "retention.logs_days": 14,
    "retention.cleanup_hour": 3,
    "retention.last_cleanup_day": "",
    # Internal circuit / diagnostics
    "ai.circuit_until": 0,
    "ai.fail_streak": 0,
    "ai.last_error": "",
    "ai.last_success_at": 0,
    "ai.budget_notice_day": "",
    "app.first_run_at": 0,
    "app.last_clean_exit": 0,
    "app.last_start_at": 0,
    "app.last_shutdown_ms": 0,
    "app.install_id": "",
}

# Keys that are stored in the database but never exported in a diagnostic bundle.
PRIVATE_KEYS: set[str] = set()

SETTINGS_META: dict[str, tuple[str, str]] = {
    "monitor.enabled": ("bool", "监测开关"),
    "monitor.interval_sec": ("int", "采样间隔"),
    "monitor.idle_sec": ("int", "空闲判定"),
    "analysis.mode": ("str", "分析模式"),
    "analysis.interval_sec": ("int", "分析片段长度"),
    "analysis.daily_budget_tokens": ("int", "每日 token 预算"),
}


def coerce(key: str, value: Any) -> Any:
    default = DEFAULTS.get(key)
    if isinstance(default, bool):
        if isinstance(value, str):
            return value.strip().lower() in {"1", "true", "yes", "on"}
        return bool(value)
    if isinstance(default, int) and not isinstance(default, bool):
        try:
            return int(value)
        except (TypeError, ValueError):
            return default
    if isinstance(default, float):
        try:
            return float(value)
        except (TypeError, ValueError):
            return default
    if isinstance(default, list):
        return value if isinstance(value, list) else default
    if isinstance(default, dict):
        return value if isinstance(value, dict) else default
    if default is None:
        return value
    return str(value) if value is not None else default


def validate(key: str, value: Any) -> Any:
    value = coerce(key, value)
    if key == "monitor.interval_sec":
        value = max(10, min(300, int(value)))
    elif key == "monitor.idle_sec":
        value = max(60, min(1800, int(value)))
    elif key == "analysis.interval_sec":
        value = max(120, min(1800, int(value)))
    elif key in {"analysis.max_frames", "analysis.max_tokens"}:
        value = max(1, min(3, int(value))) if key == "analysis.max_frames" else max(256, min(1200, int(value)))
    elif key in {"analysis.image_max_edge"}:
        value = max(768, min(1600, int(value)))
    elif key in {"analysis.jpeg_quality", "monitor.jpeg_quality"}:
        value = max(50, min(95, int(value)))
    elif key == "analysis.timeout_sec":
        value = max(8, min(90, int(value)))
    elif key in {"analysis.max_retries", "analysis.max_concurrency"}:
        value = max(0, min(5, int(value))) if key.endswith("retries") else max(1, min(3, int(value)))
    elif key == "analysis.daily_budget_tokens":
        value = max(1000, min(20_000_000, int(value)))
    elif key.startswith("retention.") and key.endswith("_days"):
        value = max(1, min(3650, int(value)))
    return value
