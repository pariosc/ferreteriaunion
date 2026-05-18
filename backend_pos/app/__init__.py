from app.modules.auth.models import Permiso, Rol, Usuario
from app.modules.inventory.models import Sucursal, Almacen, Categoria, Proveedor, Producto, Stock, Compra
from app.modules.sales.models import Cliente, SesionCaja, Venta, DetalleVenta
from app.core.audit import LogAuditoria