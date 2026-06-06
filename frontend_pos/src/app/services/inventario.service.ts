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
  precio?: number;
  unidad: string;
  stock_minimo: number;
  controlar_stock?: boolean;
  equivalencia_litros?: number;
  esta_activo: boolean;
  imagen_url?: string;
  stock?: number;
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
  padre_id?: string;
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
  detalles: { producto_id: string; cantidad: number }[];
}

// Tipos para operaciones bulk (fuera de la clase)
interface EntradaBulkItem {
  producto_id: string;
  cantidad: number;
  precio_compra?: number;
  precio_venta?: number;
  nota?: string;
  actualizar_precios: boolean;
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
    almacen_id: string; 
    cantidad: number; 
    precio_compra?: number;
    precio_venta?: number;
    nota?: string;
    actualizar_precios_producto?: boolean;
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

  registrarSalidasBulk(data: SalidaBulkData): Observable<OperacionBulkResponse> {
    return this.http.post<OperacionBulkResponse>(`${this.apiUrl}/movimientos/salidas-bulk`, data).pipe(tap(() => this.invalidateStock()));
  }

  // Importar productos desde Excel
  importarProductos(file: File): Observable<any> {
    const formData = new FormData();
    formData.append('file', file);
    return this.http.post<any>(`${this.apiUrl}/productos/importar`, formData).pipe(tap(() => this.invalidateStockAndProducts()));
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
}
