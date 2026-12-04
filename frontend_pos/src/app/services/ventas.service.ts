import { Injectable } from '@angular/core';
import { HttpClient, HttpParams } from '@angular/common/http';
import { Observable, shareReplay, tap } from 'rxjs';
import { CacheInvalidationService } from './cache-invalidation.service';

export interface ItemVenta {
  producto_id: string;
  presentacion_id?: string | null;
  cantidad_presentacion?: number;
  nombre?: string;
  cantidad: number;
  costo_unitario?: number;
  precio_unitario: number;
  subtotal: number;
  nota_adicional?: string;
  codigo_manual?: string;
}

export interface PosPresentacionCatalogo {
  id: string;
  nombre: string;
  abreviatura?: string | null;
  factor_unidad_base: number;
  codigo_barras?: string | null;
  precio_venta: number;
  precio_minimo?: number | null;
  es_base?: boolean;
}

export interface PosProductoCatalogo {
  id: string;
  catalogo_producto_id?: string | null;
  codigo: string;
  codigo_barras?: string | null;
  nombre: string;
  marca?: string | null;
  descripcion?: string | null;
  imagen_url?: string | null;
  categoria_id?: string | null;
  categoria: string;
  categoria_tipo_uso?: 'catalizador' | null;
  color_pastel?: string | null;
  unidad_base: string;
  ubicacion?: string | null;
  controlar_stock: boolean;
  equivalencia_litros?: number | null;
  usa_conversion: boolean;
  unidad_venta: string;
  factor_conversion: number;
  componentes_venta: {
    producto_componente_id: string;
    producto_componente_nombre?: string | null;
    producto_componente_codigo?: string | null;
    cantidad_por_unidad: number;
    esta_activo: boolean;
  }[];
  stock_base: number;
  stock_fisico_base: number;
  stock_reservado_base: number;
  stock_disponible_base: number;
  presentaciones: PosPresentacionCatalogo[];
}

export interface VentaRequest {
  sucursal_id: string;
  almacen_id?: string;
  cliente_id?: string;
  total_bruto?: number;
  total: number;
  descuento?: number;
  descuento_tipo?: string;
  metodo_pago: string;
  detalles: ItemVenta[];
}

export interface VentaResponse {
  id: string;
  numero_nota: number;
  total: number;
  created_at: string;
  message?: string;
}

export interface ClienteBusqueda {
  id: string;
  nombre_completo: string;
  nit?: string;
  telefono?: string;
}

export interface Venta {
  id: string;
  numero_nota: number;
  total: number;
  metodo_pago: string;
  creado_en: string;
  anulada?: boolean;
  descuento?: number;
  descuento_tipo?: string;
  cliente?: ClienteBusqueda;
  usuario?: any;
}

export interface VentaDetalle {
  producto_id: string;
  presentacion_id?: string | null;
  producto_nombre?: string;
  producto_nombre_snapshot?: string | null;
  producto_codigo_snapshot?: string | null;
  presentacion_nombre_snapshot?: string | null;
  factor_unidad_base_snapshot?: number | null;
  cantidad_presentacion?: number | null;
  cantidad_base?: number | null;
  cantidad: number;
  precio_unitario: number;
  subtotal: number;
  ubicacion_id?: string | null;
}

export interface OrdenEnEsperaRequest {
  sucursal_id?: string;
  cliente: { id: string; nombre_completo: string; nit?: string } | null;
  items: {
    producto: any;
    cantidad: number;
    subtotal: number;
    precioUnitario: number;
    costoUnitario: number;
    nota_adicional?: string;
    codigo_manual?: string;
  }[];
  total: number;
  descuento: number | null;
  descuento_tipo: 'bs' | '%';
  metodo_pago: string;
}

export interface OrdenEnEsperaResponse extends OrdenEnEsperaRequest {
  id: string;
  fecha: string;
}

export interface OrdenDestinatario {
  id: string;
  nombre_usuario: string;
  nombre_completo?: string | null;
  tipo: 'vendedor';
  rol_nombre?: string | null;
  sucursal_id?: string | null;
  sucursal_nombre?: string | null;
}

export interface EnviarOrdenRequest {
  tipo_destino: 'vendedor';
  usuario_destino_id: string;
  almacen_id?: string | null;
  fecha_entrega?: string | null;
  prioridad?: string;
  direccion_referencia?: string | null;
  lugar_nombre?: string | null;
}

export interface DetalleDevolucionRequest {
  detalle_venta_id: string;
  producto_id: string;
  cantidad: number;
  costo_unitario: number;
  precio_unitario: number;
  subtotal: number;
}

export interface DevolucionRequest {
  venta_id: string;
  sucursal_id: string;
  total: number;
  motivo: string;
  tipo_reembolso: string;
  solicitud_id?: string;
  detalles: DetalleDevolucionRequest[];
}

@Injectable({
  providedIn: 'root'
})
export class VentasService {
  private apiUrl = '/sales';
  private invUrl = '/inventory';
  private productos$?: Observable<any[]>;
  private categorias$?: Observable<any[]>;
  private sucursales$?: Observable<any[]>;
  private almacenes$?: Observable<any[]>;
  private clientes$?: Observable<ClienteBusqueda[]>;
  private stockCache = new Map<string, Observable<any[]>>();
  private ventaDetalleCache = new Map<string, Observable<any>>();
  private ordenesEnEspera$?: Observable<OrdenEnEsperaResponse[]>;

  constructor(private http: HttpClient, private cacheInvalidation: CacheInvalidationService) {
    this.cacheInvalidation.events$.subscribe(scope => {
      if (scope === 'productos') this.productos$ = undefined;
      if (scope === 'categorias') this.categorias$ = undefined;
      if (scope === 'sucursales') this.sucursales$ = undefined;
      if (scope === 'almacenes') this.almacenes$ = undefined;
      if (scope === 'clientes') this.clientes$ = undefined;
      if (scope === 'stock') this.stockCache.clear();
      if (scope === 'ventas') this.ventaDetalleCache.clear();
    });
  }

  getProductos(): Observable<any[]> {
    return this.productos$ ??= this.http.get<any[]>(`${this.invUrl}/productos`).pipe(shareReplay(1));
  }

  getPosCatalogo(sucursalId: string): Observable<PosProductoCatalogo[]> {
    const params = new HttpParams().set('sucursal_id', sucursalId);
    return this.http.get<PosProductoCatalogo[]>(`${this.apiUrl}/pos/catalogo`, { params });
  }

  getPosCategoriaVentas(sucursalId: string): Observable<{ periodo_dias: number; fuente: string; categorias: Array<{ categoria_id: string; ventas_90d: number }> }> {
    const params = new HttpParams().set('sucursal_id', sucursalId);
    return this.http.get<{ periodo_dias: number; fuente: string; categorias: Array<{ categoria_id: string; ventas_90d: number }> }>(
      `${this.apiUrl}/pos/categorias-ventas`, { params },
    );
  }

  resolverPosBarcode(sucursalId: string, barcode: string): Observable<PosProductoCatalogo> {
    const params = new HttpParams().set('sucursal_id', sucursalId);
    return this.http.get<PosProductoCatalogo>(`${this.apiUrl}/pos/barcode/${encodeURIComponent(barcode)}`, { params });
  }

  getStock(almacenId?: string): Observable<any[]> {
    const key = almacenId || 'all';
    if (!this.stockCache.has(key)) {
      const params = almacenId ? new HttpParams().set('almacen_id', almacenId) : undefined;
      this.stockCache.set(key, this.http.get<any[]>(`${this.invUrl}/stock/detallado`, { params }).pipe(shareReplay(1)));
    }
    return this.stockCache.get(key)!;
  }

  getCategorias(): Observable<any[]> {
    return this.categorias$ ??= this.http.get<any[]>(`${this.invUrl}/categorias`).pipe(shareReplay(1));
  }

   getSucursales(): Observable<any[]> {
     return this.sucursales$ ??= this.http.get<any[]>(`${this.invUrl}/sucursales`).pipe(shareReplay(1));
   }
   
   getAlmacenes(): Observable<any[]> {
     return this.almacenes$ ??= this.http.get<any[]>(`${this.invUrl}/almacenes`).pipe(shareReplay(1));
   }

  getClientes(): Observable<ClienteBusqueda[]> {
    return this.clientes$ ??= this.http.get<ClienteBusqueda[]>(`${this.apiUrl}/clientes`).pipe(shareReplay(1));
  }

  buscarClientes(texto: string): Observable<ClienteBusqueda[]> {
    if (!texto.trim()) {
      return this.getClientes();
    }
    return this.http.get<ClienteBusqueda[]>(`${this.apiUrl}/clientes?q=${encodeURIComponent(texto)}`);
  }

  crearCliente(data: { nombre_completo: string; nit?: string; telefono?: string }): Observable<ClienteBusqueda> {
    return this.http.post<ClienteBusqueda>(`${this.apiUrl}/clientes`, data).pipe(tap(() => this.invalidateClientes()));
  }

  createVenta(venta: VentaRequest): Observable<VentaResponse> {
    return this.http.post<VentaResponse>(`${this.apiUrl}/ventas`, {
      sucursal_id: venta.sucursal_id,
      almacen_id: venta.almacen_id,
      cliente_id: venta.cliente_id,
      total_bruto: venta.total_bruto,
      total: venta.total,
      descuento: venta.descuento || 0,
      descuento_tipo: venta.descuento_tipo || 'bs',
      metodo_pago: venta.metodo_pago,
      detalles: venta.detalles.map(d => ({
        producto_id: d.producto_id,
        presentacion_id: d.presentacion_id || undefined,
        cantidad: d.cantidad,
        costo_unitario: d.costo_unitario,
        precio_unitario: d.precio_unitario,
        subtotal: d.subtotal,
        nota_adicional: d.nota_adicional || d.codigo_manual || undefined,
      }))
    }).pipe(tap(() => this.invalidateAfterVentaChange()));
  }

   getVentas(params: any): Observable<{ ventas: Venta[]; total: number; total_ventas: number }> {
     let httpParams = new HttpParams()
       .set('skip', params.skip || 0)
       .set('limit', params.limit || 20);
     
     if (params.sucursal_id) httpParams = httpParams.set('sucursal_id', params.sucursal_id);
     if (params.fecha_inicio) httpParams = httpParams.set('fecha_inicio', params.fecha_inicio);
     if (params.fecha_fin) httpParams = httpParams.set('fecha_fin', params.fecha_fin);
     if (params.search) httpParams = httpParams.set('search', params.search);
     
     return this.http.get<{ ventas: Venta[]; total: number; total_ventas: number }>(`${this.apiUrl}/ventas`, { params: httpParams });
   }

  getVentaDetalle(ventaId: string): Observable<VentaDetalle[]> {
    return this.http.get<VentaDetalle[]>(`${this.apiUrl}/ventas/${ventaId}/detalles`);
  }

  getVentaCompleta(ventaId: string): Observable<any> {
    if (!this.ventaDetalleCache.has(ventaId)) {
      this.ventaDetalleCache.set(ventaId, this.http.get<any>(`${this.apiUrl}/ventas/${ventaId}`).pipe(shareReplay(1)));
    }
    return this.ventaDetalleCache.get(ventaId)!;
  }

  anularVenta(ventaId: string, motivo: string, solicitudId?: string): Observable<any> {
    return this.http.post<any>(`${this.apiUrl}/ventas/${ventaId}/anular`, { motivo, solicitud_id: solicitudId }).pipe(tap(() => this.invalidateAfterVentaChange(ventaId)));
  }

  corregirVenta(ventaId: string, motivo: string, ventaPayload: any, solicitudId?: string): Observable<any> {
    return this.http.post<any>(`${this.apiUrl}/ventas/${ventaId}/corregir`, {
      motivo,
      solicitud_id: solicitudId || undefined,
      venta: ventaPayload,
    }).pipe(tap(() => this.invalidateAfterVentaChange(ventaId)));
  }

  crearIntercambio(ventaId: string, motivo: string, devolucion: any, ventaNueva: any, solicitudId?: string): Observable<any> {
    return this.http.post<any>(`${this.apiUrl}/ventas/${ventaId}/intercambio`, {
      motivo,
      solicitud_id: solicitudId || undefined,
      devolucion,
      venta_nueva: ventaNueva,
    }).pipe(tap(() => this.invalidateAfterVentaChange(ventaId)));
  }

  getOrdenesEnEspera(): Observable<OrdenEnEsperaResponse[]> {
    return this.ordenesEnEspera$ ??= this.http.get<OrdenEnEsperaResponse[]>(`${this.apiUrl}/ordenes-espera`).pipe(shareReplay(1));
  }

  createOrdenEnEspera(data: OrdenEnEsperaRequest): Observable<OrdenEnEsperaResponse> {
    return this.http.post<OrdenEnEsperaResponse>(`${this.apiUrl}/ordenes-espera`, data).pipe(tap(() => this.invalidateOrdenesEnEspera()));
  }

  deleteOrdenEnEspera(id: string): Observable<void> {
    return this.http.delete<void>(`${this.apiUrl}/ordenes-espera/${id}`).pipe(tap(() => this.invalidateOrdenesEnEspera()));
  }

  getOrdenDestinatarios(ordenId: string): Observable<OrdenDestinatario[]> {
    const params = new HttpParams().set('orden_id', ordenId);
    return this.http.get<OrdenDestinatario[]>(`${this.apiUrl}/ordenes-espera/destinatarios`, { params });
  }

  enviarOrdenEnEspera(id: string, data: EnviarOrdenRequest): Observable<{ success: boolean; tipo_destino: string; orden_id?: string; proforma_id?: string }> {
    return this.http.post<{ success: boolean; tipo_destino: string; orden_id?: string; proforma_id?: string }>(`${this.apiUrl}/ordenes-espera/${id}/enviar`, data).pipe(tap(() => this.invalidateOrdenesEnEspera()));
  }

  createDevolucion(data: DevolucionRequest): Observable<any> {
    return this.http.post<any>(`${this.apiUrl}/devoluciones`, data).pipe(tap(() => this.invalidateAfterVentaChange()));
  }

  getDevoluciones(params: any): Observable<{ devoluciones: any[]; total: number }> {
    let httpParams = new HttpParams()
      .set('skip', params.skip || 0)
      .set('limit', params.limit || 100);
    if (params.sucursal_id) httpParams = httpParams.set('sucursal_id', params.sucursal_id);
    if (params.fecha_inicio) httpParams = httpParams.set('fecha_inicio', params.fecha_inicio);
    if (params.fecha_fin) httpParams = httpParams.set('fecha_fin', params.fecha_fin);
    if (params.venta_id) httpParams = httpParams.set('venta_id', params.venta_id);
    return this.http.get<{ devoluciones: any[]; total: number }>(`${this.apiUrl}/devoluciones`, { params: httpParams });
  }

  getDevolucionCompleta(devolucionId: string): Observable<any> {
    return this.http.get<any>(`${this.apiUrl}/devoluciones/${devolucionId}`);
  }

  getDevolucionesPorVenta(ventaId: string): Observable<any[]> {
    return this.http.get<any[]>(`${this.apiUrl}/ventas/${ventaId}/devoluciones`);
  }

  anularDevolucion(devolucionId: string, motivo: string): Observable<any> {
    return this.http.post<any>(`${this.apiUrl}/devoluciones/${devolucionId}/anular`, { motivo })
      .pipe(tap(() => {
        this.cacheInvalidation.invalidateMany(['stock', 'ventas']);
      }));
  }

  invalidateStock(): void {
    this.stockCache.clear();
    this.cacheInvalidation.invalidate('stock');
  }

  invalidateClientes(): void {
    this.clientes$ = undefined;
    this.cacheInvalidation.invalidate('clientes');
  }

  invalidateOrdenesEnEspera(): void {
    this.ordenesEnEspera$ = undefined;
  }

  private invalidateAfterVentaChange(ventaId?: string): void {
    this.cacheInvalidation.invalidateMany(['stock', 'ventas']);
    if (ventaId) this.ventaDetalleCache.delete(ventaId);
  }
}
