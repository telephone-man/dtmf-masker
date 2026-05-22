from __future__ import annotations

import os
from dataclasses import dataclass

try:
    from dotenv import load_dotenv
except ImportError:
    load_dotenv = None

if load_dotenv:
    load_dotenv()


def _int_from_env(name: str, default: int) -> int:
    value = (os.getenv(name) or "").strip()
    if not value:
        return default
    return int(value)


@dataclass(frozen=True)
class Settings:
    app_name: str = os.getenv("APP_NAME", "baseline_voip_esl")
    log_level: str = os.getenv("LOG_LEVEL", "INFO")
    esl_host: str = os.getenv("APP_ESL_HOST", os.getenv("ESL_HOST", "0.0.0.0"))
    esl_port: int = _int_from_env("APP_ESL_PORT", _int_from_env("ESL_PORT", 5050))
    freeswitch_event_socket_host: str = (
        os.getenv("FREESWITCH_EVENT_SOCKET_HOST", "freeswitch") or ""
    ).strip()
    freeswitch_event_socket_port: int = _int_from_env(
        "FREESWITCH_EVENT_SOCKET_PORT",
        8021,
    )
    freeswitch_event_socket_password: str = os.getenv(
        "FREESWITCH_EVENT_SOCKET_PASSWORD",
        os.getenv("FREESWITCH_ESL_PASSWORD", "freeswitch"),
    )
    freeswitch_event_socket_reconnect_seconds: int = _int_from_env(
        "FREESWITCH_EVENT_SOCKET_RECONNECT_SECONDS",
        2,
    )
    diagnostics_echo_number: str = (
        os.getenv("DIAGNOSTICS_ECHO_NUMBER", "7000") or ""
    ).strip()
    diagnostics_auto_error_number: str = (
        os.getenv("DIAGNOSTICS_AUTO_ERROR_NUMBER", "7001") or ""
    ).strip()
    diagnostics_temp_error_number: str = (
        os.getenv("DIAGNOSTICS_TEMP_ERROR_NUMBER", "7002") or ""
    ).strip()
    secure_dtmf_demo_number: str = (
        os.getenv("SECURE_DTMF_DEMO_NUMBER", "7100") or ""
    ).strip()
    secure_dtmf_caller_extension: str = (
        os.getenv("SECURE_DTMF_CALLER_EXTENSION", "1001") or ""
    ).strip()
    secure_dtmf_receiver_extension: str = (
        os.getenv("SECURE_DTMF_RECEIVER_EXTENSION", "1002") or ""
    ).strip()
    secure_dtmf_capture_timeout_seconds: int = _int_from_env(
        "SECURE_DTMF_CAPTURE_TIMEOUT_SECONDS",
        120,
    )
    webrtc_ws_port: int = _int_from_env("WEBRTC_WS_PORT", 15066)


settings = Settings()
