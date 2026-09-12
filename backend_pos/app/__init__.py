from app.modules.auth.models import Permiso, Rol, Usuario
from app.modules.config.models import ConfiguracionSistema
from app.modules.inventory.models import Sucursal, Almacen, Categoria, Proveedor, Producto, ProductoComponenteVenta, Stock, Compra, Lote, LoteItem
from app.modules.catalog.models import CatalogoProducto
from app.modules.sales.models import Cliente, SesionCaja, Venta, DetalleVenta, DetalleVentaLote
from app.modules.notifications.models import Notificacion
from app.core.audit import LogAuditoria
