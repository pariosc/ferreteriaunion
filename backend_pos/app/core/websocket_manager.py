import asyncio
import json
from typing import Set
from fastapi import WebSocket


class WebSocketManager:
    def __init__(self):
        self.active_connections: Set[WebSocket] = set()
        self._lock = asyncio.Lock()

    async def connect(self, websocket: WebSocket):
        await websocket.accept()
        async with self._lock:
            self.active_connections.add(websocket)

    async def disconnect(self, websocket: WebSocket):
        async with self._lock:
            self.active_connections.discard(websocket)

    async def broadcast(self, event_type: str, data: dict = None):
        message = json.dumps({"type": event_type, "data": data or {}}, default=str)
        async with self._lock:
            dead = set()
            for ws in self.active_connections:
                try:
                    await ws.send_text(message)
                except Exception:
                    dead.add(ws)
            self.active_connections -= dead


manager = WebSocketManager()
