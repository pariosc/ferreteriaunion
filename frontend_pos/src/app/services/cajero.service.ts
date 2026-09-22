import { Injectable, inject } from '@angular/core';
import { HttpClient, HttpParams } from '@angular/common/http';
import { Observable } from 'rxjs';

export interface OrdenCobroItem {
  id: string;
  producto_id: string;
  producto_nombre: string;
  producto_codigo?: string;
  presentacion_nombre_snapshot?: string;
  cantidad: number;
  precio_unitario: number;
  subtotal: number;
  nota_adicional?: string;
}

export interface OrdenCobro {
  id: string;
  codigo_cobro: string;
  estado: 'pendiente_cobro' | 'en_cobro' | 'cobrada' | 'rechazada' | 'cancelada' | 'vencida';
  version: number;
  sucursal_id: string;
  almacen_id: string;
  vendedor_id: string;
  vendedor_nombre?: string;
  cliente_id?: string | null;
  cliente_nombre?: string | null;
  total_bruto: number;
  descuento: number;
  descuento_tipo: string;
  total: number;
  enviado_caja_en?: string;
  expira_en?: string;
  tomado_por_id?: string | null;
  tomado_hasta?: string | null;
  motivo_rechazo?: string | null;
  venta_id?: string | null;
  items: OrdenCobroItem[];
}

export interface PagoCobro {
  metodo_pago: string;
  monto: number;
  monto_recibido?: number;
  referencia?: string;
}

export interface CobroHistorico {
  id: string;
  numero_nota: number;
  codigo_cobro?: string | null;
  creado_en: string;
  vendedor_nombre?: string | null;
  cajero_nombre?: string | null;
  cliente_nombre?: string | null;
  metodo_pago: string;
  total: number;
  anulada: boolean;
  pagos: { metodo_pago: string; monto: number; referencia?: string | null }[];
}

export interface HistorialCobrosResponse {
  total: number;
  items: CobroHistorico[];
}

export interface FiltrosHistorialCobros {
  sucursal_id: string;
  fecha_inicio: string;
  fecha_fin: string;
  metodo_pago?: string;
  search?: string;
  skip?: number;
  limit?: number;
}

@Injectable({ providedIn: 'root' })
export class CajeroService {
  private http = inject(HttpClient);
  private apiUrl = '/sales';

  pendientes(sucursalId: string): Observable<OrdenCobro[]> {
    const params = new HttpParams().set('sucursal_id', sucursalId);
    return this.http.get<OrdenCobro[]>(`${this.apiUrl}/cajero/pendientes`, { params });
  }

  mias(): Observable<OrdenCobro[]> {
    return this.http.get<OrdenCobro[]>(`${this.apiUrl}/ordenes-cobro/mias`);
  }

  cancelar(orden: OrdenCobro): Observable<OrdenCobro> {
    return this.http.post<OrdenCobro>(`${this.apiUrl}/ordenes-cobro/${orden.id}/cancelar`, { version: orden.version });
  }

  obtener(id: string): Observable<OrdenCobro> {
    return this.http.get<OrdenCobro>(`${this.apiUrl}/cajero/ordenes/${id}`);
  }

  tomar(orden: OrdenCobro): Observable<OrdenCobro> {
    return this.http.post<OrdenCobro>(`${this.apiUrl}/cajero/ordenes/${orden.id}/tomar`, { version: orden.version });
  }

  liberar(orden: OrdenCobro): Observable<OrdenCobro> {
    return this.http.post<OrdenCobro>(`${this.apiUrl}/cajero/ordenes/${orden.id}/liberar`, { version: orden.version });
  }

  rechazar(orden: OrdenCobro, motivo: string): Observable<OrdenCobro> {
    return this.http.post<OrdenCobro>(`${this.apiUrl}/cajero/ordenes/${orden.id}/rechazar`, { version: orden.version, motivo });
  }

  cobrar(orden: OrdenCobro, pagos: PagoCobro[]): Observable<any> {
    return this.http.post(`${this.apiUrl}/cajero/ordenes/${orden.id}/cobrar`, { version: orden.version, pagos });
  }

  cobradas(sucursalId: string): Observable<any[]> {
    const params = new HttpParams().set('sucursal_id', sucursalId);
    return this.http.get<any[]>(`${this.apiUrl}/cajero/cobradas`, { params });
  }

  historial(filtros: FiltrosHistorialCobros): Observable<HistorialCobrosResponse> {
    let params = new HttpParams()
      .set('sucursal_id', filtros.sucursal_id)
      .set('fecha_inicio', filtros.fecha_inicio)
      .set('fecha_fin', filtros.fecha_fin)
      .set('skip', filtros.skip ?? 0)
      .set('limit', filtros.limit ?? 30);
    if (filtros.metodo_pago) params = params.set('metodo_pago', filtros.metodo_pago);
    if (filtros.search?.trim()) params = params.set('search', filtros.search.trim());
    return this.http.get<HistorialCobrosResponse>(`${this.apiUrl}/cajero/historial`, { params });
  }
}
