from fastapi import FastAPI, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import JSONResponse
from fastapi.middleware.cors import CORSMiddleware
from starlette.staticfiles import StaticFiles
import os
import asyncio
from starlette.concurrency import run_in_threadpool
from app.core.websocket_manager import manager


class StaticFilesCached(StaticFiles):
    async def __call__(self, scope, receive, send) -> None:
        if scope["type"] == "http" and scope["method"] == "GET":
            async def send_with_headers(message):
                if message["type"] == "http.response.start":
                    headers = list(message.get("headers", []))
                    headers.append((b"cache-control", b"public, max-age=86400"))
                    message["headers"] = headers
                await send(message)
            await super().__call__(scope, receive, send_with_headers)
        else:
            await super().__call__(scope, receive, send)

# Importamos los routers de cada modulo
from app.modules.auth.router import router as auth_router
from app.modules.inventory.router import router as inventory_router
from app.modules.sales.router import router as sales_router
from app.modules.reports.router import router as reports_router
from app.modules.reports.dashboard_router import router as dashboard_router
from app.modules.config.router import router as config_router, backup_scheduler_loop, is_restore_in_progress
from app.modules.notifications.router import router as notifications_router
from app.modules.scanner.router import router as scanner_router
from app.modules.requests.router import router as requests_router
from app.modules.interadmin.router import router as interadmin_router
from app.modules.superadmin.router import router as superadmin_router
from app.modules.catalog.router import router as catalog_router
from app.modules.notes.router import router as notes_router
from app.core.audit import setup_audit, reset_current_user, set_current_ip
from app.core.database import SessionLocal
from app.core.deps import get_current_user_from_token
from app.core.config import settings

# Metadata de la API
app = FastAPI(
    title="API POS Ferreteria Union",
    description="Sistema de Gestion de Inventarios y Ventas para Ferreteria Union",
    version="1.0.0",
    docs_url="/docs" if settings.docs_enabled else None,
    redoc_url="/redoc" if settings.docs_enabled else None,
    openapi_url="/openapi.json" if settings.docs_enabled else None,
)


@app.on_event("startup")
async def start_backup_scheduler():
    app.state.backup_scheduler_task = (
        asyncio.create_task(backup_scheduler_loop())
        if settings.BACKUP_SCHEDULER_ENABLED
        else None
    )


@app.on_event("shutdown")
async def stop_backup_scheduler():
    task = getattr(app.state, "backup_scheduler_task", None)
    if task:
        task.cancel()

# ── MIDDLEWARE PARA LIMPIAR CONTEXTO DE AUDITORÍA ────
@app.middleware("http")
async def block_requests_during_restore(request: Request, call_next):
    if is_restore_in_progress() and request.url.path != "/health":
        return JSONResponse(
            status_code=503,
            content={
                "detail": "El sistema está temporalmente en mantenimiento por restauración de respaldo",
                "code": "BACKUP_RESTORE_IN_PROGRESS",
            },
            headers={"Retry-After": "60"},
        )
    return await call_next(request)


@app.middleware("http")
async def cleanup_audit_context(request: Request, call_next):
    """Fijar la IP de origen para la auditoría y limpiar el contexto al terminar."""
    set_current_ip(request.client.host if request.client else None)
    try:
        response = await call_next(request)
    finally:
        reset_current_user()
    return response

# ── MIDDLEWARE CORS OFICIAL ────────────────────────────
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.allowed_origins_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Removed custom FixCORSMiddleware - using official CORS middleware above

# Configurar auditoria
setup_audit()

# ── ARCHIVOS ESTÁTICOS (imágenes de productos) ───
app_dir = os.path.dirname(os.path.abspath(__file__))
# Imágenes en backend_pos/app/static/productos/
static_dir = os.path.join(app_dir, "static", "productos")
print(f"[Static] Sirviendo imágenes desde: {static_dir}")
os.makedirs(static_dir, exist_ok=True)
app.mount("/static/productos", StaticFilesCached(directory=static_dir), name="productos")

# ── WEBSOCKET PARA TIEMPO REAL ────────────────────
def _resolve_ws_user_info(token: str, client_host: str | None) -> dict:
    """Valida el token y arma user_info. Se ejecuta en threadpool: hace
    consultas sincronas a la DB (selectinload de rol/permisos/sucursal) y no
    debe correr en el event loop, que es unico (un solo worker de uvicorn)."""
    db = SessionLocal()
    try:
        user = get_current_user_from_token(token, db, client_host=client_host)
        rol_nombre = (user.rol.nombre or '') if user.rol else ''
        return {
            'user_id': str(user.id),
            'username': user.nombre_usuario,
            'nombre': user.nombre_completo or user.nombre_usuario,
            'sucursal_id': str(user.sucursal_id) if user.sucursal_id else None,
            'permisos': [p.codigo for p in (user.rol.permisos if user.rol else [])],
            'is_admin': rol_nombre.lower() == 'admin',
            'is_superadmin': rol_nombre.lower() == 'superadmin',
            'cuenta_admin_id': str(user.cuenta_admin_id) if user.cuenta_admin_id else None,
        }
    finally:
        db.close()


@app.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket):
    token = websocket.query_params.get("token")
    if not token:
        await websocket.close(code=1008)
        return

    try:
        client_host = websocket.client.host if websocket.client else None
        user_info = await run_in_threadpool(_resolve_ws_user_info, token, client_host)
    except Exception:
        await websocket.close(code=1008)
        return

    await manager.connect(websocket, **user_info)
    try:
        while True:
            await websocket.receive_text()
    except WebSocketDisconnect:
        await manager.disconnect(websocket)
    except Exception:
        await manager.disconnect(websocket)

# ── REGISTRO DE ROUTERS ────────────────────────────
app.include_router(auth_router)
app.include_router(inventory_router)
app.include_router(sales_router)
app.include_router(reports_router)
app.include_router(dashboard_router)
app.include_router(config_router)
app.include_router(notifications_router)
app.include_router(scanner_router)
app.include_router(requests_router)
app.include_router(interadmin_router)
app.include_router(superadmin_router)
app.include_router(catalog_router)
app.include_router(notes_router)

# ── ENDPOINTS BASE ─────────────────────────────────
@app.get("/", tags=["Health Check"])
def read_root():
    return {
        "status": "online",
        "message": "Servidor de Ferreteria Union operando correctamente",
        "version": "1.0.0"
    }


@app.get("/health", tags=["Health Check"])
def health_check():
    return {"status": "ok"}
