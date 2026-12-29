"""Local-only assets. The session secret is delivered in a URL fragment."""

import asyncio
import contextlib
import secrets
from pathlib import Path
from typing import Literal

from fastapi import FastAPI, HTTPException, Query, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field, StrictBool

from . import analysis, exports
from .recorder import Recorder

STATIC = Path(__file__).parent / "static"
MAX_AUDIO = 60 * 1024 * 1024
Mode = Literal["ble", "serial", "wifi"]


class Options(BaseModel):
    model_config = ConfigDict(extra="forbid")
    mode: Mode
    device: str = Field(default="", max_length=300)
    focus: StrictBool = False


class Action(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: Literal["guided", "snapshot", "cancel", "disconnect"]
    advanced: StrictBool = False


def create_app(key, vehicle=None):
    recorder = Recorder(vehicle)

    @contextlib.asynccontextmanager
    async def lifetime(app):
        yield
        if recorder.job and not recorder.job.done():
            recorder.action("disconnect")
            await recorder.job

    app = FastAPI(lifespan=lifetime, docs_url=None, redoc_url=None, openapi_url=None)
    app.state.recorder = recorder

    def allowed(headers, token):
        origin = headers.get("origin")
        return (
            origin is None or origin == "http://" + headers.get("host", "")
        ) and secrets.compare_digest(token.encode(), key.encode())

    @app.middleware("http")
    async def protect(request: Request, call_next):
        if request.url.path.startswith("/api/") and not allowed(
            request.headers, request.headers.get("x-obd-key", "")
        ):
            return Response(status_code=403)
        response = await call_next(request)
        response.headers.update(
            {
                "Cache-Control": "no-store",
                "Referrer-Policy": "no-referrer",
                "Content-Security-Policy": "default-src 'self'; script-src 'self'; style-src 'self'; connect-src 'self' ws:; media-src 'self' blob:; frame-ancestors 'none'; object-src 'none'; base-uri 'none'",
                "X-Content-Type-Options": "nosniff",
            }
        )
        return response

    @app.get("/")
    async def index():
        return FileResponse(STATIC / "index.html")

    @app.post("/api/scan/{mode}")
    async def scan(mode: Mode):
        if recorder.scanning or recorder.state != "offline":
            raise HTTPException(409, "Cihaz işlemi devam ediyor.")
        recorder.scanning = True
        try:
            return await recorder.discovery.scan(mode)
        except Exception as exc:
            raise HTTPException(503, f"Tarama başarısız. {exc}") from exc
        finally:
            recorder.scanning = False

    @app.post("/api/connect")
    async def connect(options: Options):
        try:
            recorder.start(options.mode, options.device, options.focus)
        except ValueError as exc:
            raise HTTPException(409, str(exc)) from exc
        return {"accepted": True}

    @app.post("/api/action")
    async def action(cmd: Action):
        if cmd.kind != "snapshot" and cmd.advanced:
            raise HTTPException(400, "Gelişmiş mod yalnızca tek bir tarama için seçilebilir.")
        try:
            recorder.action(cmd.kind, cmd.advanced)
        except ValueError as exc:
            raise HTTPException(409, str(exc)) from exc
        return {"accepted": True}

    @app.post("/api/audio")
    async def audio(
        request: Request,
        source: Literal["mic", "file"],
        session_id: str | None = Query(default=None, max_length=64),
        start_ms: int | None = None,
        sync_r: float | None = Query(default=None, ge=-1, le=1),
        name: str = Query(default="", max_length=200),
    ):
        declared = request.headers.get("content-length")
        if declared and declared.isdigit() and int(declared) > MAX_AUDIO:
            raise HTTPException(413, "Ses dosyası 60 MB sınırını aşıyor.")
        body = bytearray()
        async for chunk in request.stream():
            body.extend(chunk)
            if len(body) > MAX_AUDIO:
                raise HTTPException(413, "Ses dosyası 60 MB sınırını aşıyor.")
        if len(body) < 512:
            raise HTTPException(400, "Ses kaydı boş görünüyor.")
        if session_id is not None and session_id != recorder.meta["session_id"]:
            raise HTTPException(409, "Oturum değişti. Ses yeni oturuma eklenmedi.")
        try:
            return await recorder.add_audio(
                bytes(body),
                request.headers.get("content-type", ""),
                source,
                start_ms if source == "mic" or sync_r is not None else None,
                name,
                dict(method="mac_clock")
                if source == "mic"
                else dict(method="loudness_rpm_correlation", r=sync_r)
                if sync_r is not None
                else None,
            )
        except ValueError as exc:
            raise HTTPException(409, str(exc)) from exc

    @app.get("/api/rpm")
    async def rpm():
        return recorder.rpm_series()

    @app.get("/api/export/{kind}")
    async def export(kind: Literal["json", "csv", "zip", "ai"]):
        mime = {"json": "application/json", "csv": "text/csv"}.get(kind, "application/zip")
        content = await asyncio.to_thread(
            exports.output, recorder.export(), kind, list(recorder.clips)
        )
        filename = "obd_ai_paketi.zip" if kind == "ai" else f"{exports.NAME}.{kind}"
        return Response(
            content,
            media_type=mime,
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )

    @app.websocket("/ws")
    async def live(socket: WebSocket):
        offered = socket.scope.get("subprotocols", [])
        if (
            len(offered) != 2
            or offered[0] != "obdlogger"
            or not allowed(socket.headers, offered[1])
        ):
            await socket.close(code=1008)
            return
        await socket.accept(subprotocol="obdlogger")
        cursor = 0
        session = None
        try:
            await socket.send_json(
                {"phases": analysis.PHASES, "duration_ms": analysis.DURATION}
            )
            while True:
                if session != recorder.meta["session_id"]:
                    session = recorder.meta["session_id"]
                    cursor = 0
                packet = recorder.status(cursor)
                cursor = packet["count"]
                await socket.send_json(packet)
                await asyncio.sleep(0.1 if recorder.state != "offline" else 0.45)
        except (WebSocketDisconnect, OSError):
            pass

    app.mount("/static", StaticFiles(directory=STATIC), name="static")
    return app
