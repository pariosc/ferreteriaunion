import { Injectable } from '@angular/core';
import { HttpClient, HttpParams } from '@angular/common/http';
import { Observable, shareReplay, tap } from 'rxjs';
import { CacheInvalidationService } from './cache-invalidation.service';

export interface Producto {
  id: string;
  codigo: string;
  nombre: string;
  color?: string;
  categoria?: string;
  categoria_id?: string;
  proveedor_id?: string;
  proveedor?: string;
  marca?: string;
  precio_compra: number;
  precio_venta: number;
  precio_venta_minimo?: number;
  margen_minimo_porcentaje?: number;
  precio?: number;
  unidad: string;
  stock_minimo: number;
  controlar_stock?: boolean;
  equivalencia_litros?: number | null;
  usa_conversion?: boolean;
  unidad_venta?: string;
  factor_conversion?: number;
  codigo_barras?: string;
  esta_activo: boolean;
  imagen_url?: string;
  stock?: number;
  componentes_venta?: ProductoComponenteVenta[];
  presentaciones?: ProductoPresentacion[];
}

export interface ProductoPresentacion {
  id: string;
  producto_id: string;
  cuenta_admin_id?: string;
  nombre: string;
  abreviatura?: string | null;
  factor_unidad_base: number;
  codigo_barras?: string | null;
  permite_compra: boolean;
  permite_venta: boolean;
  es_base: boolean;
  esta_activo: boolean;
  orden_visual?: number;
  creado_en?: string;
}

export interface SucursalProductoConfig {
  id?: string;
  sucursal_id: string;
  producto_id: string;
  cuenta_admin_id?: string;
  esta_habilitado_venta: boolean;
}

export interface SucursalPresentacionPrecio {
  id?: string;
  sucursal_id: string;
  presentacion_id: string;
  cuenta_admin_id?: string;
  precio_venta: number;
  precio_minimo?: number | null;
  esta_activo: boolean;
}

export interface ProductoComercialConfig {
  producto_id: string;
  unidad_base: string;
  sucursales: { id: string; nombre: string; esta_activo: boolean }[];
  presentaciones: ProductoPresentacion[];
  sucursal_productos: SucursalProductoConfig[];
  precios: SucursalPresentacionPrecio[];
}

export interface ProductoComponenteVenta {
  id?: string;
  producto_principal_id?: string;
  producto_componente_id: string;
  producto_componente_nombre?: string;
  producto_componente_codigo?: string;
  cantidad_por_unidad: number;
  esta_activo?: boolean;
}

export interface LoteItem {
  id: string;
  lote_id: string;
  producto_id: string;
  costo_unitario: number;
  precio_venta?: number;
  cantidad_original: number;
  cantidad_restante: number;
  compra_id?: string;
  fecha_vencimiento?: string;
  producto_nombre?: string;
  producto_codigo?: string;
}

export interface Lote {
  id: string;
  almacen_id: string;
  numero_lote?: string;
  movimiento_id?: string;
  usuario_id?: string;
  nota?: string;
  esta_activo: boolean;
  creado_en: string;
  almacen_nombre?: string;
  items: LoteItem[];
}

export interface LoteConsumo {
  detalle_venta_id: string;
  lote_item_id: string;
  venta_id: string;
  numero_nota: number;
  cantidad: number;
  costo_unitario: number;
  creado_en: string;
  cliente_nombre?: string;
}

export interface LoteOrigen {
  tipo: string;
  numero_operacion?: string;
  usuario_nombre?: string;
  nota?: string;
  creado_en?: string;
}

export interface LoteHistorial {
  lote: Lote;
  origen?: LoteOrigen;
  consumo: LoteConsumo[];
}

export interface HistorialPrecio {
  id: string;
  producto_id: string;
  precio_venta: number;
  precio_compra: number;
  usuario_id?: string;
  creado_en: string;
}

export interface Categoria {
  id: string;
  nombre: string;
  controlar_stock_default?: boolean;
  tipo_uso?: 'catalizador' | null;
  color_pastel?: string;
}

export interface Proveedor {
  id: string;
  nombre: string;
  nit?: string;
  telefono?: string;
  esta_activo?: boolean;
}

export interface Almacen {
  id: string;
  nombre: string;
  sucursal_id: string;
  sucursal?: string;
}

export interface StockItem {
  id: string;
  producto_id: string;
  almacen_id: string;
  cantidad: number;
}

export interface MovimientoStock {
  id: string;
  operacion_id?: string;
  tipo: string;
  ref_id?: string;
  producto_id: string;
  producto_nombre?: string;
  producto_codigo?: string;
  almacen_id: string;
  cantidad: number;
  precio_compra?: number;
  precio_venta?: number;
  stock_antes?: number;
  stock_despues?: number;
  usuario_id?: string;
  nota?: string;
  anulado: boolean;
  anulado_en?: string;
  anulado_por?: string;
  anulado_motivo?: string;
  numero_operacion?: string;
  creado_en: string;
}

export interface Transferencia {
  id: string;
  usuario_id: string;
  almacen_origen_id: string;
  almacen_destino_id: string;
  estado: string;
  nota?: string;
  creado_en: string;
  completado_en?: string;
}

export interface TransferenciaCreate {
  almacen_origen_id: string;
  almacen_destino_id: string;
  nota?: string;
  detalles: { producto_id: string; cantidad: number; presentacion_id?: string | null; cantidad_presentacion?: number }[];
}

// Tipos para operaciones bulk (fuera de la clase)
interface EntradaBulkItem {
  producto_id: string;
  presentacion_id?: string;
  cantidad: number;
  cantidad_presentacion?: number;
  precio_compra?: number;
  precio_venta?: number;
  nota?: string;
  actualizar_precios: boolean;
  crear_lote: boolean;
}

interface SalidaBulkItem {
  producto_id: string;
  cantidad: number;
  razon: string;
}

interface EntradaBulkData {
  almacen_id: string;
  proveedor_id?: string;
  numero_factura?: string;
  fecha?: string;
  items: EntradaBulkItem[];
}

interface SalidaBulkData {
  almacen_id: string;
  motivo: string;
  observaciones?: string;
  items: SalidaBulkItem[];
}

interface AjusteItem {
  producto_id: string;
  cantidad_base: number;
  costo_unitario?: number;
}

interface AjusteData {
  almacen_id: string;
  motivo: string;
  observacion?: string;
  items: AjusteItem[];
}

interface AjusteResponse {
  operacion_id: string;
  numero_operacion: string;
  exitosos: number;
  fallidos: number;
  mensajes: string[];
  detalles: any[];
}

interface OperacionBulkResponse {
  operacion_id?: string;
  numero_operacion?: string;
  exitosos: number;
  fallidos: number;
  mensajes: string[];
  detalles: any[];
}

export interface OperacionAgrupada {
  operacion_id?: string;
  numero_operacion?: string;
  tipo: string;
  tipo_operacion: string;
  fecha: string;
  almacen_nombre?: string;
  almacen_origen_id?: string;
  almacen_origen_nombre?: string;
  almacen_destino_id?: string;
  almacen_destino_nombre?: string;
  proveedor_id?: string;
  proveedor_nombre?: string;
  numero_factura?: string;
  nota?: string;
  usuario_id?: string;
  usuario_nombre?: string;
  total?: number;
  cantidad_total?: number;
  detalles: any[];
  estado?: string;
  anulado?: boolean;
}

export interface OperacionBorradorPayload {
  almacen_id?: string;
  proveedor_id?: string;
  numero_factura?: string;
  observaciones?: string;
  motivo?: string;
  actualizar_precios?: boolean;
  crear_lote?: boolean;
  almacen_origen_id?: string;
  almacen_destino_id?: string;
  responsable?: string;
  nota?: string;
  items: any[];
}

export interface OperacionBorrador {
  id: string;
  usuario_id: string;
  usuario_nombre?: string;
  revisado_por?: string;
  revisor_nombre?: string;
  tipo_operacion: 'entrada' | 'salida' | 'transferencia';
  estado: 'borrador' | 'enviado' | 'aprobado' | 'rechazado';
  titulo: string;
  payload: OperacionBorradorPayload;
  respuesta?: string;
  almacen_destino_id?: string;
  operacion_generada_id?: string;
  creado_en: string;
  actualizado_en: string;
  enviado_en?: string;
  revisado_en?: string;
  confirmado_en?: string;
}

export interface ImportProductosResponse {
  success: boolean;
  creados: number;
  actualizados: number;
  errores: string[];
  advertencias: string[];
  total_errores: number;
  total_advertencias: number;
}

export interface CambioEstadoProductosOmitido {
  id: string;
  codigo?: string | null;
  nombre?: string | null;
  motivo: string;
}

export interface CambioEstadoProductosResponse {
  actualizados: number;
  esta_activo: boolean;
  omitidos: CambioEstadoProductosOmitido[];
}

export interface SugerenciaPedidoItem {
  producto_id: string;
  producto_codigo: string;
  producto_nombre: string;
  unidad: string;
  stock_actual: number;
  reservado: number;
  disponible: number;
  stock_minimo: number;
  faltante: number;
  cantidad_sugerida: number;
  precio_estimado: number;
  subtotal_estimado: number;
}

export interface SugerenciaPedidoGrupo {
  proveedor_id: string | null;
  proveedor_nombre: string;
  total_items: number;
  total_estimado_bs: number;
  items: SugerenciaPedidoItem[];
}

export interface SugerenciaPedidoResponse {
  generado_en: string;
  almacen_id: string | null;
  factor: number;
  total_general_bs: number;
  grupos: SugerenciaPedidoGrupo[];
}

@Injectable({
  providedIn: 'root'
})
export class InventarioService {
  private apiUrl = '/inventory';
  private productos$?: Observable<Producto[]>;
  private categorias$?: Observable<Categoria[]>;
  private almacenes$?: Observable<Almacen[]>;
  private proveedoresCache = new Map<boolean, Observable<Proveedor[]>>();
  private stockCache = new Map<string, Observable<any[]>>();

  constructor(private http: HttpClient, private cacheInvalidation: CacheInvalidationService) {
    this.cacheInvalidation.events$.subscribe(scope => {
      if (scope === 'productos') this.productos$ = undefined;
      if (scope === 'categorias') this.categorias$ = undefined;
      if (scope === 'proveedores') this.proveedoresCache.clear();
      if (scope === 'almacenes') this.almacenes$ = undefined;
      if (scope === 'stock') this.stockCache.clear();
    });
  }

  // Productos
  getProductos(): Observable<Producto[]> {
    return this.productos$ ??= this.http.get<Producto[]>(`${this.apiUrl}/productos`).pipe(shareReplay(1));
  }

  /** Lista completa incluyendo inactivos (sin caché). Para la gestión de estado en Inventario. */
  getProductosConInactivos(): Observable<Producto[]> {
    return this.http.get<Producto[]>(`${this.apiUrl}/productos`, { params: { incluir_inactivos: true } });
  }

  /** Activa/desactiva varios productos a la vez. */
  cambiarEstadoProductos(productoIds: string[], estaActivo: boolean): Observable<CambioEstadoProductosResponse> {
    return this.http.patch<CambioEstadoProductosResponse>(`${this.apiUrl}/productos/estado`, {
      producto_ids: productoIds,
      esta_activo: estaActivo,
    }).pipe(tap(() => { this.invalidateProductos(); this.invalidateStock(); }));
  }

  /** Sugerencia de pedido a proveedores en base a las alertas de stock. */
  getSugerenciaPedido(opts: { almacenId?: string; proveedorIds?: string[]; factor?: number } = {}): Observable<SugerenciaPedidoResponse> {
    let params = new HttpParams();
    if (opts.almacenId) params = params.set('almacen_id', opts.almacenId);
    if (opts.factor != null) params = params.set('factor', String(opts.factor));
    for (const pid of opts.proveedorIds || []) params = params.append('proveedor_ids', pid);
    return this.http.get<SugerenciaPedidoResponse>(`${this.apiUrl}/sugerencia-pedido`, { params });
  }

  createProducto(producto: Partial<Producto>): Observable<Producto> {
    return this.http.post<Producto>(`${this.apiUrl}/productos`, producto).pipe(tap(() => this.invalidateProductos()));
  }

  updateProducto(id: string, producto: Partial<Producto>): Observable<Producto> {
    return this.http.put<Producto>(`${this.apiUrl}/productos/${id}`, producto).pipe(tap(() => this.invalidateProductos()));
  }

  deleteProducto(id: string): Observable<void> {
    return this.http.delete<void>(`${this.apiUrl}/productos/${id}`).pipe(tap(() => this.invalidateProductos()));
  }

  uploadImagen(productoId: string, file: File): Observable<{ imagen_url: string }> {
    const formData = new FormData();
    formData.append('file', file);
    return this.http.post<{ imagen_url: string }>(`${this.apiUrl}/productos/${productoId}/imagen`, formData).pipe(tap(() => this.invalidateProductos()));
  }

  getHistorialPrecios(productoId: string): Observable<HistorialPrecio[]> {
    return this.http.get<HistorialPrecio[]>(`${this.apiUrl}/productos/${productoId}/historial-precios`);
  }

  generarCodigoBarras(productoId: string): Observable<{ codigo_barras: string }> {
    return this.http.post<{ codigo_barras: string }>(`${this.apiUrl}/productos/${productoId}/generar-barras`, {});
  }

  // Lotes
  getLotes(filtros?: {
    productoId?: string;
    almacenId?: string;
    soloConStock?: boolean;
    search?: string;
    fechaDesde?: string;
    fechaHasta?: string;
    limit?: number;
    offset?: number;
  }): Observable<Lote[]> {
    const url = `${this.apiUrl}/lotes`;
    const p = new URLSearchParams();
    if (filtros?.productoId) p.append('producto_id', filtros.productoId);
    if (filtros?.almacenId)  p.append('almacen_id', filtros.almacenId);
    if (filtros?.soloConStock) p.append('solo_con_stock', 'true');
    if (filtros?.search)     p.append('search', filtros.search);
    if (filtros?.fechaDesde) p.append('fecha_desde', filtros.fechaDesde);
    if (filtros?.fechaHasta) p.append('fecha_hasta', filtros.fechaHasta);
    if (filtros?.limit)      p.append('limit', String(filtros.limit));
    if (filtros?.offset)     p.append('offset', String(filtros.offset));
    const qs = p.toString();
    return this.http.get<Lote[]>(qs ? `${url}?${qs}` : url);
  }

  getLote(loteId: string): Observable<Lote> {
    return this.http.get<Lote>(`${this.apiUrl}/lotes/${loteId}`);
  }

  getLoteHistorial(loteId: string): Observable<LoteHistorial> {
    return this.http.get<LoteHistorial>(`${this.apiUrl}/lotes/${loteId}/historial`);
  }

  updateItemLote(loteId: string, itemId: string, data: Partial<LoteItem>): Observable<LoteItem> {
    return this.http.put<LoteItem>(`${this.apiUrl}/lotes/${loteId}/items/${itemId}`, data);
  }

  createLote(data: {
    almacen_id: string;
    numero_lote?: string;
    items: { producto_id: string; costo_unitario: number; precio_venta?: number; cantidad: number; fecha_vencimiento?: string }[];
  }): Observable<Lote> {
    return this.http.post<Lote>(`${this.apiUrl}/lotes`, data);
  }

  // Categorías
  getCategorias(): Observable<Categoria[]> {
    return this.categorias$ ??= this.http.get<Categoria[]>(`${this.apiUrl}/categorias`).pipe(shareReplay(1));
  }

  createCategoria(categoria: Partial<Categoria>): Observable<Categoria> {
    return this.http.post<Categoria>(`${this.apiUrl}/categorias`, categoria).pipe(tap(() => this.invalidateCategorias()));
  }

  // Proveedores
  getProveedores(incluirInactivos = false): Observable<Proveedor[]> {
    if (!this.proveedoresCache.has(incluirInactivos)) {
      this.proveedoresCache.set(incluirInactivos, this.http.get<Proveedor[]>(`${this.apiUrl}/proveedores?incluir_inactivos=${incluirInactivos}`).pipe(shareReplay(1)));
    }
    return this.proveedoresCache.get(incluirInactivos)!;
  }

  createProveedor(proveedor: Partial<Proveedor>): Observable<Proveedor> {
    return this.http.post<Proveedor>(`${this.apiUrl}/proveedores`, proveedor).pipe(tap(() => this.invalidateProveedores()));
  }

  updateProveedor(id: string, proveedor: Partial<Proveedor>): Observable<Proveedor> {
    return this.http.put<Proveedor>(`${this.apiUrl}/proveedores/${id}`, proveedor).pipe(tap(() => this.invalidateProveedores()));
  }

  deleteProveedor(id: string): Observable<void> {
    return this.http.delete<void>(`${this.apiUrl}/proveedores/${id}`).pipe(tap(() => this.invalidateProveedores()));
  }

  toggleActivoProveedor(id: string): Observable<Proveedor> {
    return this.http.patch<Proveedor>(`${this.apiUrl}/proveedores/${id}/toggle-activo`, {}).pipe(tap(() => this.invalidateProveedores()));
  }

  // Almacenes
  getAlmacenes(): Observable<Almacen[]> {
    return this.almacenes$ ??= this.http.get<Almacen[]>(`${this.apiUrl}/almacenes`).pipe(shareReplay(1));
  }

  // Stock
  getStock(almacenId?: string): Observable<any[]> {
    const key = almacenId || 'all';
    if (!this.stockCache.has(key)) {
      const params = almacenId ? new HttpParams().set('almacen_id', almacenId) : undefined;
      this.stockCache.set(key, this.http.get<any[]>(`${this.apiUrl}/stock/detallado`, { params }).pipe(shareReplay(1)));
    }
    return this.stockCache.get(key)!;
  }

  invalidarStock() {
    this.stockCache.clear();
  }

  ignorarAlerta(stockId: string): Observable<any> {
    return this.http.post<any>(`${this.apiUrl}/stock/${stockId}/ignorar-alerta`, {});
  }

  restaurarAlerta(stockId: string): Observable<any> {
    return this.http.post<any>(`${this.apiUrl}/stock/${stockId}/restaurar-alerta`, {});
  }

  restaurarAlertasTodas(): Observable<any> {
    return this.http.post<any>(`${this.apiUrl}/stock/alertas/restaurar-todas`, {});
  }

  // Movimientos de stock
  getMovimientos(
    tipo?: string, 
    producto_id?: string, 
    almacen_id?: string,
    fecha_desde?: string,
    fecha_hasta?: string,
    ordenar_por?: string,
    orden?: string
  ): Observable<MovimientoStock[]> {
    let url = `${this.apiUrl}/movimientos/flat`;
    const params = new URLSearchParams();
    if (tipo) params.append('tipo', tipo);
    if (producto_id) params.append('producto_id', producto_id);
    if (almacen_id) params.append('almacen_id', almacen_id);
    if (fecha_desde) params.append('fecha_desde', fecha_desde);
    if (fecha_hasta) params.append('fecha_hasta', fecha_hasta);
    if (ordenar_por) params.append('ordenar_por', ordenar_por);
    if (orden) params.append('orden', orden);
    const qs = params.toString();
    return this.http.get<MovimientoStock[]>(qs ? `${url}?${qs}` : url);
  }

  // Exportar movimientos a Excel
  exportarMovimientos(
    tipo?: string,
    almacen_id?: string,
    fecha_desde?: string,
    fecha_hasta?: string
  ): Observable<Blob> {
    let url = `${this.apiUrl}/movimientos/exportar`;
    const params = new URLSearchParams();
    if (tipo) params.append('tipo', tipo);
    if (almacen_id) params.append('almacen_id', almacen_id);
    if (fecha_desde) params.append('fecha_desde', fecha_desde);
    if (fecha_hasta) params.append('fecha_hasta', fecha_hasta);
    const qs = params.toString();
    return this.http.get(`${qs ? `${url}?${qs}` : url}`, { responseType: 'blob' });
  }

  exportarStock(almacen_id?: string): Observable<Blob> {
    const params = new URLSearchParams();
    if (almacen_id && almacen_id !== 'todos') params.append('almacen_id', almacen_id);
    const url = `${this.apiUrl}/stock/exportar`;
    const qs = params.toString();
    return this.http.get(`${qs ? `${url}?${qs}` : url}`, { responseType: 'blob' });
  }

  // Registrar entrada (ingreso)
  registrarEntrada(data: { 
    producto_id: string; 
    presentacion_id?: string;
    almacen_id: string; 
    cantidad: number; 
    cantidad_presentacion?: number;
    precio_compra?: number;
    precio_venta?: number;
    nota?: string;
    actualizar_precios_producto?: boolean;
    crear_lote?: boolean;
  }): Observable<MovimientoStock> {
    return this.http.post<MovimientoStock>(`${this.apiUrl}/movimientos/entradas`, data).pipe(tap(() => this.invalidateStockAndProducts()));
  }

  // Registrar salida
  registrarSalida(data: { producto_id: string; almacen_id: string; cantidad: number; nota?: string }): Observable<MovimientoStock> {
    return this.http.post<MovimientoStock>(`${this.apiUrl}/movimientos/salidas`, data).pipe(tap(() => this.invalidateStock()));
  }

  // Transferencias
  getTransferencias(estado?: string): Observable<Transferencia[]> {
    let url = `${this.apiUrl}/transferencias`;
    if (estado) url += `?estado=${estado}`;
    return this.http.get<Transferencia[]>(url);
  }

  createTransferencia(data: TransferenciaCreate): Observable<Transferencia> {
    return this.http.post<Transferencia>(`${this.apiUrl}/transferencias`, data).pipe(tap(() => this.invalidateStock()));
  }

  getDetalleTransferencia(id: string): Observable<any[]> {
    return this.http.get<any[]>(`${this.apiUrl}/transferencias/${id}/detalle`);
  }

  confirmarTransferencia(id: string): Observable<Transferencia> {
    return this.http.put<Transferencia>(`${this.apiUrl}/transferencias/${id}/confirmar`, {}).pipe(tap(() => this.invalidateStock()));
  }

  cancelarTransferencia(id: string): Observable<Transferencia> {
    return this.http.put<Transferencia>(`${this.apiUrl}/transferencias/${id}/cancelar`, {}).pipe(tap(() => this.invalidateStock()));
  }

  anularTransferencia(id: string, motivo: string): Observable<Transferencia> {
    return this.http.put<Transferencia>(`${this.apiUrl}/transferencias/${id}/anular`, { motivo }).pipe(tap(() => this.invalidateStock()));
  }

  registrarEntradasBulk(data: EntradaBulkData): Observable<OperacionBulkResponse> {
    return this.http.post<OperacionBulkResponse>(`${this.apiUrl}/movimientos/entradas-bulk`, data).pipe(tap(() => this.invalidateStockAndProducts()));
  }

  getPresentaciones(productoId: string): Observable<ProductoPresentacion[]> {
    return this.http.get<ProductoPresentacion[]>(`${this.apiUrl}/productos/${productoId}/presentaciones`);
  }

  createPresentacion(productoId: string, data: Partial<ProductoPresentacion>): Observable<ProductoPresentacion> {
    return this.http.post<ProductoPresentacion>(`${this.apiUrl}/productos/${productoId}/presentaciones`, { ...data, producto_id: productoId }).pipe(tap(() => this.invalidateProductos()));
  }

  updatePresentacion(productoId: string, presentacionId: string, data: Partial<ProductoPresentacion>): Observable<ProductoPresentacion> {
    return this.http.put<ProductoPresentacion>(`${this.apiUrl}/productos/${productoId}/presentaciones/${presentacionId}`, data).pipe(tap(() => this.invalidateProductos()));
  }

  getProductoComercial(productoId: string): Observable<ProductoComercialConfig> {
    return this.http.get<ProductoComercialConfig>(`${this.apiUrl}/productos/${productoId}/comercial`);
  }

  configurarSucursalProducto(data: SucursalProductoConfig): Observable<SucursalProductoConfig> {
    return this.http.post<SucursalProductoConfig>(`${this.apiUrl}/sucursal-productos`, data).pipe(tap(() => this.invalidateProductos()));
  }

  configurarPrecioPresentacion(data: SucursalPresentacionPrecio): Observable<SucursalPresentacionPrecio> {
    return this.http.post<SucursalPresentacionPrecio>(`${this.apiUrl}/sucursal-presentacion-precios`, data).pipe(tap(() => this.invalidateProductos()));
  }

  registrarSalidasBulk(data: SalidaBulkData): Observable<OperacionBulkResponse> {
    return this.http.post<OperacionBulkResponse>(`${this.apiUrl}/movimientos/salidas-bulk`, data).pipe(tap(() => this.invalidateStock()));
  }

  ajustarStock(data: AjusteData): Observable<AjusteResponse> {
    return this.http.post<AjusteResponse>(`${this.apiUrl}/ajustes`, data).pipe(tap(() => this.invalidateStockAndProducts()));
  }

  // Importar productos desde Excel
  importarProductos(file: File): Observable<ImportProductosResponse> {
    const formData = new FormData();
    formData.append('file', file);
    return this.http.post<ImportProductosResponse>(`${this.apiUrl}/productos/importar`, formData).pipe(tap(() => this.invalidateStockAndProducts()));
  }

  // Anular movimiento de stock
  anularMovimiento(id: string, motivo: string): Observable<MovimientoStock> {
    return this.http.post<MovimientoStock>(`${this.apiUrl}/movimientos/${id}/anular`, { motivo }).pipe(tap(() => this.invalidateStock()));
  }

  anularGrupoMovimientos(operacionId: string, motivo: string): Observable<MovimientoStock[]> {
    return this.http.post<MovimientoStock[]>(`${this.apiUrl}/movimientos/anular-grupo`, { operacion_id: operacionId, motivo }).pipe(tap(() => this.invalidateStock()));
  }

  editarOperacion(operacionId: string, data: { nota?: string; proveedor_id?: string; numero_factura?: string }): Observable<any> {
    return this.http.put(`${this.apiUrl}/movimientos/operacion/${operacionId}`, data).pipe(tap(() => this.invalidateStockAndProducts()));
  }

  getOperacionesAgrupadas(params?: { tipo_operacion?: string; fecha_desde?: string; fecha_hasta?: string }): Observable<OperacionAgrupada[]> {
    let p = new HttpParams();
    // HttpParams es inmutable: set() retorna una nueva instancia
    if (params?.tipo_operacion) p = p.set('tipo_operacion', params.tipo_operacion);
    if (params?.fecha_desde) p = p.set('fecha_desde', params.fecha_desde);
    if (params?.fecha_hasta) p = p.set('fecha_hasta', params.fecha_hasta);
    const url = p.toString() ? `${this.apiUrl}/movimientos/agrupados?${p.toString()}` : `${this.apiUrl}/movimientos/agrupados`;
    return this.http.get<OperacionAgrupada[]>(url);
  }

  getOperacionBorradores(params?: { estado?: string; tipo_operacion?: string }): Observable<OperacionBorrador[]> {
    let p = new HttpParams();
    if (params?.estado) p = p.set('estado', params.estado);
    if (params?.tipo_operacion) p = p.set('tipo_operacion', params.tipo_operacion);
    const url = p.toString() ? `${this.apiUrl}/operacion-borradores?${p.toString()}` : `${this.apiUrl}/operacion-borradores`;
    return this.http.get<OperacionBorrador[]>(url);
  }

  createOperacionBorrador(data: {
    tipo_operacion: 'entrada' | 'salida' | 'transferencia';
    titulo: string;
    payload: OperacionBorradorPayload;
    estado?: 'borrador' | 'enviado';
  }): Observable<OperacionBorrador> {
    return this.http.post<OperacionBorrador>(`${this.apiUrl}/operacion-borradores`, data);
  }

  updateOperacionBorrador(id: string, data: Partial<Pick<OperacionBorrador, 'tipo_operacion' | 'titulo' | 'payload'>>): Observable<OperacionBorrador> {
    return this.http.put<OperacionBorrador>(`${this.apiUrl}/operacion-borradores/${id}`, data);
  }

  enviarOperacionBorrador(id: string): Observable<OperacionBorrador> {
    return this.http.post<OperacionBorrador>(`${this.apiUrl}/operacion-borradores/${id}/enviar`, {});
  }

  aprobarOperacionBorrador(id: string, respuesta?: string, almacenDestinoId?: string, payloadConfirmado?: OperacionBorradorPayload): Observable<OperacionBorrador> {
    return this.http.post<OperacionBorrador>(`${this.apiUrl}/operacion-borradores/${id}/aprobar`, {
      respuesta,
      almacen_destino_id: almacenDestinoId,
      payload_confirmado: payloadConfirmado,
    }).pipe(tap(() => this.invalidateStockAndProducts()));
  }

  rechazarOperacionBorrador(id: string, respuesta?: string): Observable<OperacionBorrador> {
    return this.http.post<OperacionBorrador>(`${this.apiUrl}/operacion-borradores/${id}/rechazar`, { respuesta });
  }

  deleteOperacionBorrador(id: string): Observable<void> {
    return this.http.delete<void>(`${this.apiUrl}/operacion-borradores/${id}`);
  }

  // Descargar plantilla
  descargarPlantilla(): Observable<Blob> {
    return this.http.get(`${this.apiUrl}/productos/plantilla`, { responseType: 'blob' });
  }

  exportarProductos(): Observable<Blob> {
    return this.http.get(`${this.apiUrl}/productos/exportar`, { responseType: 'blob' });
  }


  // Categorías - Actualizar
  actualizarCategoria(id: string, data: any): Observable<Categoria> {
    return this.http.put<Categoria>(`${this.apiUrl}/categorias/${id}`, data).pipe(tap(() => this.invalidateCategorias()));
  }

  // Categorías - Eliminar
  eliminarCategoria(id: string): Observable<any> {
    return this.http.delete(`${this.apiUrl}/categorias/${id}`).pipe(tap(() => this.invalidateCategorias()));
  }

  invalidateProductos(): void {
    this.productos$ = undefined;
    this.cacheInvalidation.invalidateMany(['productos', 'stock']);
  }

  invalidateCategorias(): void {
    this.categorias$ = undefined;
    this.productos$ = undefined;
    this.cacheInvalidation.invalidateMany(['categorias', 'productos']);
  }

  invalidateProveedores(): void {
    this.proveedoresCache.clear();
    this.productos$ = undefined;
    this.cacheInvalidation.invalidateMany(['proveedores', 'productos']);
  }

  invalidateStock(): void {
    this.stockCache.clear();
    this.cacheInvalidation.invalidate('stock');
  }

  private invalidateStockAndProducts(): void {
    this.productos$ = undefined;
    this.cacheInvalidation.invalidateMany(['stock', 'productos']);
  }

  // Nota: se removio importacion/plantilla de compras por Excel.

  // ─── Conteo Físico ───
  getConteos(almacen_id?: string, estado?: string): Observable<ConteoFisico[]> {
    const params = new URLSearchParams();
    if (almacen_id) params.append('almacen_id', almacen_id);
    if (estado) params.append('estado', estado);
    const url = `${this.apiUrl}/conteos`;
    const qs = params.toString();
    return this.http.get<ConteoFisico[]>(`${qs ? `${url}?${qs}` : url}`);
  }

  getConteo(id: string): Observable<ConteoFisico> {
    return this.http.get<ConteoFisico>(`${this.apiUrl}/conteos/${id}`);
  }

  crearConteo(data: { almacen_id: string; incluir_sin_stock: boolean }): Observable<ConteoFisico> {
    return this.http.post<ConteoFisico>(`${this.apiUrl}/conteos`, data);
  }

  iniciarConteo(id: string, data: { almacen_id: string; incluir_sin_stock: boolean }): Observable<ConteoFisico> {
    return this.http.post<ConteoFisico>(`${this.apiUrl}/conteos/${id}/iniciar`, data);
  }

  guardarLineasConteo(id: string, lineas: ConteoLineaUpdate[]): Observable<ConteoFisico> {
    return this.http.put<ConteoFisico>(`${this.apiUrl}/conteos/${id}/lineas`, { lineas });
  }

  completarConteo(id: string, nota?: string, motivo?: string, observacion?: string): Observable<ConteoFisico> {
    return this.http.post<ConteoFisico>(`${this.apiUrl}/conteos/${id}/completar`, { nota: nota || null, motivo: motivo || null, observacion: observacion || null });
  }

  anularConteo(id: string): Observable<ConteoFisico> {
    return this.http.post<ConteoFisico>(`${this.apiUrl}/conteos/${id}/anular`, {});
  }

  listarAjustes(): Observable<AjusteInventario[]> {
    return this.http.get<AjusteInventario[]>(`${this.apiUrl}/ajustes`);
  }

  obtenerAjuste(id: string): Observable<AjusteInventario> {
    return this.http.get<AjusteInventario>(`${this.apiUrl}/ajustes/${id}`);
  }

}

export interface AjusteInventario {
  id: string;
  cuenta_admin_id: string | null;
  almacen_id: string;
  almacen_nombre: string;
  usuario_id: string;
  usuario_nombre: string;
  sucursal_id: string | null;
  conteo_id: string | null;
  tipo_origen: string;
  numero_operacion: string | null;
  motivo: string;
  observacion: string | null;
  estado: string;
  creado_en: string;
  confirmado_en: string | null;
  items: AjusteInventarioItem[];
}

export interface AjusteInventarioItem {
  id: string;
  producto_id: string;
  producto_nombre: string;
  producto_codigo: string;
  producto_unidad: string;
  presentacion_id: string | null;
  presentacion_nombre_snapshot: string | null;
  cantidad_base: number;
  cantidad_presentacion: number | null;
  costo_unitario: number | null;
  stock_sistema_snapshot: number | null;
  stock_antes: number | null;
  stock_despues: number | null;
  lotes: AjusteInventarioLote[];
}

export interface AjusteInventarioLote {
  lote_item_id: string;
  cantidad_base: number;
  costo_unitario: number | null;
}

export interface ConteoFisico {
  id: string;
  almacen_id: string;
  almacen_nombre: string;
  usuario_id: string;
  usuario_nombre: string;
  sucursal_id: string;
  estado: 'borrador' | 'en_progreso' | 'completado' | 'anulado';
  numero: string | null;
  nota: string | null;
  motivo: string | null;
  observacion: string | null;
  creado_en: string;
  actualizado_en: string;
  iniciado_en: string | null;
  completado_en: string | null;
  confirmado_en: string | null;
  anulado_en: string | null;
  total_productos: number;
  total_contados: number;
  total_sobrantes: number;
  total_faltantes: number;
  detalles: ConteoDetalleItem[];
}

export interface ConteoDetalleItem {
  id: string;
  producto_id: string;
  producto_nombre: string;
  producto_codigo: string;
  producto_unidad: string;
  presentacion_id: string | null;
  presentacion_nombre_snapshot: string | null;
  factor_unidad_base_snapshot: number | null;
  cantidad_presentacion: number | null;
  stock_sistema: number;
  cantidad_contada: number | null;
  diferencia: number | null;
  costo_unitario: number | null;
}

export interface ConteoLineaUpdate {
  producto_id: string;
  cantidad_contada: number | null;
  costo_unitario?: number | null;
}
