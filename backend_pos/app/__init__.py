from app.modules.auth.models import Permiso, Rol, Usuario
from app.modules.prepared_orders.models import OrdenPreparado, AnticipoPreparado, AplicacionAnticipoPreparado
from app.modules.whatsapp.models import MensajeWhatsApp
from app.modules.config.models import ConfiguracionSistema
from app.modules.inventory.models import Sucursal, Almacen, Categoria, Proveedor, Producto, ProductoComponenteVenta, Stock, Compra
from app.modules.sales.models import Cliente, SesionCaja, Venta, DetalleVenta
from app.core.audit import LogAuditoria
