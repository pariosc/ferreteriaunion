from fastapi import FastAPI, Request, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
import os
from app.core.websocket_manager import manager

# Importamos los routers de cada modulo
from app.modules.auth.router import router as auth_router
from app.modules.inventory.router import router as inventory_router
from app.modules.sales.router import router as sales_router
from app.modules.reports.router import router as reports_router
from app.modules.reports.dashboard_router import router as dashboard_router
from app.modules.config.router import router as config_router
from app.core.audit import setup_audit, reset_current_user
from app.core.database import SessionLocal
from app.core.deps import get_current_user_from_token

# Metadata de la API
app = FastAPI(
    title="API POS Saavedra Colors",
    description="Sistema de Gestion de Inventarios y Ventas para Distribucion de Pinturas Automotrices",
    version="1.0.0",
)

# ── MIDDLEWARE PARA LIMPIAR CONTEXTO DE AUDITORÍA ────
@app.middleware("http")
async def cleanup_audit_context(request: Request, call_next):
    """Limpiar el contexto de auditoría después de cada request."""
    response = await call_next(request)
    reset_current_user()
    return response

# ── MIDDLEWARE CORS OFICIAL ────────────────────────────
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:4200", "http://127.0.0.1:4200"],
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
app.mount("/static/productos", StaticFiles(directory=static_dir), name="productos")

# ── WEBSOCKET PARA TIEMPO REAL ────────────────────
@app.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket):
    token = websocket.query_params.get("token")
    if not token:
        await websocket.close(code=1008)
        return

    db = SessionLocal()
    try:
        get_current_user_from_token(token, db)
    except Exception:
        db.close()
        await websocket.close(code=1008)
        return
    finally:
        db.close()

    await manager.connect(websocket)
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

# ── ENDPOINTS BASE ─────────────────────────────────
@app.get("/", tags=["Health Check"])
def read_root():
    return {
        "status": "online",
        "message": "Servidor de Saavedra Colors operando correctamente",
        "version": "1.0.0"
    }
