import asyncio
import logging
from typing import Any

from fastapi import WebSocket

logger = logging.getLogger(__name__)


class ConnectionManager:
    """Manages active WebSocket clients and thread-safe JSON event broadcasting."""

    def __init__(self) -> None:
        self.active_connections: list[WebSocket] = []
        self._event_loop: asyncio.AbstractEventLoop | None = None

    def set_event_loop(self, loop: asyncio.AbstractEventLoop) -> None:
        self._event_loop = loop

    async def connect(self, websocket: WebSocket) -> None:
        await websocket.accept()
        self.active_connections.append(websocket)
        logger.info(
            "WebSocket client connected (active: %d)", len(self.active_connections)
        )

    def disconnect(self, websocket: WebSocket) -> None:
        if websocket in self.active_connections:
            self.active_connections.remove(websocket)
            logger.info(
                "WebSocket client disconnected (active: %d)",
                len(self.active_connections),
            )

    async def send_json(self, payload: dict[str, Any], websocket: WebSocket) -> None:
        await websocket.send_json(payload)

    async def broadcast_json(self, payload: dict[str, Any]) -> None:
        if not self.active_connections:
            return

        for connection in list(self.active_connections):
            try:
                await connection.send_json(payload)
            except Exception as exc:
                logger.warning("WebSocket send error: %s", exc)
                self.disconnect(connection)

    def broadcast_threadsafe(self, payload: dict[str, Any]) -> None:
        """Schedule a JSON broadcast from a background thread."""
        event_type = payload.get("type")
        if event_type == "transcript_update":
            segments = payload.get("segments", [])
            interim = payload.get("interim", "")
            last_seg = segments[-1]["text"] if segments else ""
            logger.info("[TRANSCRIPT] last=%r | interim=%r", last_seg, interim)
        elif event_type == "session_state":
            logger.info("[SESSION] status=%s", payload.get("status"))

        if self._event_loop is None or self._event_loop.is_closed():
            return
        asyncio.run_coroutine_threadsafe(
            self.broadcast_json(payload), self._event_loop
        )
