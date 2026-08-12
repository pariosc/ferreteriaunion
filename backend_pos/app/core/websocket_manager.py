import asyncio
import json
from typing import Set
from fastapi import WebSocket

from app.core.timezone import utc_now


class WebSocketManager:
    def __init__(self):
        self.active_connections: Set[WebSocket] = set()
        self._user_map: dict[str, list[dict]] = {}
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
                    'connected_at': utc_now().isoformat()
                })

    async def disconnect(self, websocket: WebSocket):
        async with self._lock:
            self.active_connections.discard(websocket)
            for uid, conns in list(self._user_map.items()):
                self._user_map[uid] = [conn for conn in conns if conn['websocket'] != websocket]
                if not self._user_map[uid]:
                    del self._user_map[uid]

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

    async def broadcast_delivery_scope(self, event_type: str, data: dict, sucursal_id: str):
        message = json.dumps({"type": event_type, "data": data or {}}, default=str)
        async with self._lock:
            dead = []
            for uid, conns in list(self._user_map.items()):
                for conn in conns:
                    permisos = set(conn.get('permisos') or [])
                    can_receive = (
                        conn.get('is_admin')
                        or 'ventas' in permisos
                        or ('delivery_proformas' in permisos and 'delivery' not in permisos)
                    )
                    if not can_receive:
                        continue
                    if not conn.get('is_admin') and str(conn.get('sucursal_id') or '') != str(sucursal_id):
                        continue
                    try:
                        await conn['websocket'].send_text(message)
                    except Exception:
                        dead.append((uid, conn))
                        self.active_connections.discard(conn['websocket'])
            for uid, conn in dead:
                conns = self._user_map.get(uid, [])
                self._user_map[uid] = [item for item in conns if item != conn]
                if not self._user_map[uid]:
                    self._user_map.pop(uid, None)

    async def broadcast_delivery_update(self, event_type: str, data: dict, sucursal_id: str, related_user_ids: list[str] | None = None):
        message = json.dumps({"type": event_type, "data": data or {}}, default=str)
        related = {str(uid) for uid in (related_user_ids or []) if uid}
        async with self._lock:
            dead = []
            for uid, conns in list(self._user_map.items()):
                for conn in conns:
                    permisos = set(conn.get('permisos') or [])
                    is_admin_conn = conn.get('is_admin')
                    same_sucursal = str(conn.get('sucursal_id') or '') == str(sucursal_id)
                    can_admin_view = is_admin_conn or (same_sucursal and ('ventas' in permisos or 'delivery_proformas' in permisos))
                    can_related_view = str(uid) in related
                    if not (can_admin_view or can_related_view):
                        continue
                    try:
                        await conn['websocket'].send_text(message)
                    except Exception:
                        dead.append((uid, conn))
                        self.active_connections.discard(conn['websocket'])
            for uid, conn in dead:
                conns = self._user_map.get(uid, [])
                self._user_map[uid] = [item for item in conns if item != conn]
                if not self._user_map[uid]:
                    self._user_map.pop(uid, None)


manager = WebSocketManager()
