import asyncio
import json
from typing import Set
from fastapi import WebSocket

from app.core.timezone import utc_now


class WebSocketManager:
    def __init__(self):
        self.active_connections: Set[WebSocket] = set()
        self._user_map: dict[str, list[dict]] = {}
        self._cuenta_map: dict[str, list[WebSocket]] = {}
        self._lock = asyncio.Lock()

    async def connect(
        self,
        websocket: WebSocket,
        user_id: str = None,
        username: str = None,
        nombre: str = None,
        sucursal_id: str = None,
        permisos: list[str] | None = None,
        is_admin: bool = False,
        is_superadmin: bool = False,
        cuenta_admin_id: str = None,
    ):
        await websocket.accept()
        async with self._lock:
            self.active_connections.add(websocket)
            if user_id:
                self._user_map.setdefault(user_id, []).append({
                    'websocket': websocket,
                    'username': username,
                    'nombreCompleto': nombre,
                    'sucursal_id': sucursal_id,
                    'permisos': permisos or [],
                    'is_admin': is_admin,
                    'is_superadmin': is_superadmin,
                    'cuenta_admin_id': cuenta_admin_id,
                    'connected_at': utc_now().isoformat()
                })
            if cuenta_admin_id:
                self._cuenta_map.setdefault(cuenta_admin_id, []).append(websocket)

    async def disconnect(self, websocket: WebSocket):
        async with self._lock:
            self.active_connections.discard(websocket)
            for uid, conns in list(self._user_map.items()):
                self._user_map[uid] = [conn for conn in conns if conn['websocket'] != websocket]
                if not self._user_map[uid]:
                    del self._user_map[uid]
            for cuenta_id, ws_list in list(self._cuenta_map.items()):
                if websocket in ws_list:
                    self._cuenta_map[cuenta_id] = [w for w in ws_list if w != websocket]
                    if not self._cuenta_map[cuenta_id]:
                        del self._cuenta_map[cuenta_id]

    def get_active_users(self) -> list[dict]:
        return [
            {
                'user_id': uid,
                'username': conn['username'],
                'nombreCompleto': conn['nombreCompleto'],
                'connected_at': conn['connected_at']
            }
            for uid, conns in self._user_map.items()
            for conn in conns
        ]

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

    async def broadcast_cuenta(self, cuenta_admin_id: str, event_type: str, data: dict = None):
        message = json.dumps({"type": event_type, "data": data or {}}, default=str)
        async with self._lock:
            ws_list = self._cuenta_map.get(cuenta_admin_id, [])
            dead = []
            for ws in ws_list:
                try:
                    await ws.send_text(message)
                except Exception:
                    dead.append(ws)
            for ws in dead:
                self.active_connections.discard(ws)
                if ws in self._cuenta_map.get(cuenta_admin_id, []):
                    self._cuenta_map[cuenta_admin_id] = [w for w in self._cuenta_map[cuenta_admin_id] if w != ws]

    async def broadcast_superadmins(self, event_type: str, data: dict = None):
        message = json.dumps({"type": event_type, "data": data or {}}, default=str)
        async with self._lock:
            dead = set()
            sent = set()
            for connections in self._user_map.values():
                for connection in connections:
                    ws = connection['websocket']
                    if not connection.get('is_superadmin') or ws in sent:
                        continue
                    sent.add(ws)
                    try:
                        await ws.send_text(message)
                    except Exception:
                        dead.add(ws)
            self.active_connections -= dead

    async def broadcast_multi_cuentas(self, cuenta_admin_ids: list[str], event_type: str, data: dict = None):
        message = json.dumps({"type": event_type, "data": data or {}}, default=str)
        async with self._lock:
            processed = set()
            for cuenta_id in cuenta_admin_ids:
                for ws in self._cuenta_map.get(cuenta_id, []):
                    if ws in processed:
                        continue
                    processed.add(ws)
                    try:
                        await ws.send_text(message)
                    except Exception:
                        self.active_connections.discard(ws)
            dead_ws = [ws for ws in self.active_connections if ws not in processed]
            for ws in dead_ws:
                self.active_connections.discard(ws)

    async def send_to_user(self, user_id: str, event_type: str, data: dict = None):
        message = json.dumps({"type": event_type, "data": data or {}}, default=str)
        async with self._lock:
            conns = self._user_map.get(user_id, [])
            dead = []
            for conn in conns:
                try:
                    await conn['websocket'].send_text(message)
                except Exception:
                    dead.append(conn)
                    self.active_connections.discard(conn['websocket'])
            if dead:
                self._user_map[user_id] = [conn for conn in conns if conn not in dead]
                if not self._user_map[user_id]:
                    self._user_map.pop(user_id, None)

manager = WebSocketManager()
