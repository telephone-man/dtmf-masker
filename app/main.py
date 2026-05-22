from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from app.call_flows.flows.diagnostics import diagnostics_manifest
from app.call_flows.flows.secure_dtmf import secure_dtmf_manifest
from app.config.settings import settings
from app.esl_manager import ESLManager
from app.logger import logger
from app.secure_dtmf.api import router as secure_dtmf_router
from app.secure_dtmf.freeswitch_event_monitor import FreeSwitchEventMonitor

app = FastAPI(title=settings.app_name)
esl_manager: ESLManager | None = None
freeswitch_event_monitor: FreeSwitchEventMonitor | None = None
STATIC_DIR = Path(__file__).parent / "static"
WEBRTC_CLIENT_PATH = STATIC_DIR / "webrtc-client.html"
SECURE_DTMF_LAB_PATH = STATIC_DIR / "secure-dtmf-lab.html"
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")
app.include_router(secure_dtmf_router)


@app.get("/health")
async def health():
    if esl_manager and esl_manager.is_healthy():
        return {
            "status": "ok",
            "esl": "ok",
            "freeswitchEventMonitor": (
                "ok"
                if freeswitch_event_monitor and freeswitch_event_monitor.is_healthy()
                else "starting"
            ),
        }
    return JSONResponse(
        status_code=503,
        content={
            "status": "degraded",
            "esl": "down",
            "freeswitchEventMonitor": (
                "ok"
                if freeswitch_event_monitor and freeswitch_event_monitor.is_healthy()
                else "starting"
            ),
        },
    )


@app.get("/call-flows")
async def call_flows():
    return {"call_flows": [diagnostics_manifest(), secure_dtmf_manifest()]}


@app.get("/call-flows/diagnostics")
async def diagnostics_call_flow():
    return diagnostics_manifest()


@app.get("/webrtc-client", response_class=HTMLResponse)
async def webrtc_client():
    return WEBRTC_CLIENT_PATH.read_text(encoding="utf-8").replace(
        "__WEBRTC_WS_PORT__",
        str(settings.webrtc_ws_port),
    )


@app.get("/secure-dtmf-lab", response_class=HTMLResponse)
async def secure_dtmf_lab():
    return (
        SECURE_DTMF_LAB_PATH.read_text(encoding="utf-8")
        .replace("__WEBRTC_WS_PORT__", str(settings.webrtc_ws_port))
        .replace("__SECURE_DTMF_DEMO_NUMBER__", settings.secure_dtmf_demo_number)
        .replace("__SECURE_DTMF_CALLER_EXTENSION__", settings.secure_dtmf_caller_extension)
        .replace("__SECURE_DTMF_RECEIVER_EXTENSION__", settings.secure_dtmf_receiver_extension)
    )


@app.on_event("startup")
async def startup_event() -> None:
    global esl_manager, freeswitch_event_monitor
    logger.info("Application startup")
    esl_manager = ESLManager()
    esl_manager.start_background()
    freeswitch_event_monitor = FreeSwitchEventMonitor()
    freeswitch_event_monitor.start_background()


@app.on_event("shutdown")
async def shutdown_event() -> None:
    logger.info("Application shutdown")
    if freeswitch_event_monitor:
        await freeswitch_event_monitor.stop()
