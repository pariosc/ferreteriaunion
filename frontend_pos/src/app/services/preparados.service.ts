import { Injectable } from '@angular/core';
import { HttpClient, HttpParams } from '@angular/common/http';
import { Observable } from 'rxjs';

export type EstadoPreparado = 'pendiente' | 'en_preparacion' | 'listo' | 'recogido' | 'anulado';
export type UrgenciaPreparado = 'normal' | 'urgente' | 'muy_urgente';

export interface OrdenPreparado {
  id: string;
  sucursal_id: string;
  cliente_id?: string;
  producto_id?: string;
  producto_nombre?: string;
  producto_codigo?: string;
  categoria_id?: string;
  encargado_id?: string;
  encargado_nombre?: string;
  numero_preparado: number;
  categoria_nombre?: string;
  categoria_color?: string;
  cliente_nombre: string;
  cliente_telefono?: string;
  descripcion_preparado: string;
  codigo_color?: string;
  cantidad: number;
  unidad: string;
  estado: EstadoPreparado;
  urgencia: UrgenciaPreparado;
  total: number;
  monto_a_cuenta: number;
  saldo: number;
  pagado: boolean;
  cobrado: boolean;
  metodo_pago_adelanto?: string;
  hora_recogida_estimada?: string;
  nota?: string;
  venta_id?: string;
  creado_en?: string;
  preparado_en?: string;
  listo_en?: string;
  recogido_en?: string;
  cobrado_en?: string;
  motivo_anulacion?: string;
  whatsapp_estado?: string;
  whatsapp_error?: string;
  whatsapp_enviado_en?: string;
}

export interface OrdenesPreparadoResumen {
  total: number;
  pendientes: number;
  urgentes: number;
  en_preparacion: number;
  listos: number;
  recogidos_hoy: number;
  saldos_pendientes: number;
}

export interface OrdenesPreparadoResponse {
  ordenes: OrdenPreparado[];
  resumen: OrdenesPreparadoResumen;
}

export interface OrdenPreparadoCreate {
  sucursal_id: string;
  cliente_id?: string;
  producto_id?: string;
  categoria_id?: string;
  encargado_id?: string;
  cliente_nombre: string;
  cliente_telefono?: string;
  descripcion_preparado: string;
  codigo_color?: string;
  cantidad: number;
  unidad: string;
  urgencia: UrgenciaPreparado;
  total: number;
  monto_a_cuenta: number;
  metodo_pago_adelanto?: string;
  hora_recogida_estimada?: string;
  nota?: string;
}

export interface PreparadosClienteResponse {
  ordenes: OrdenPreparado[];
  anticipo_disponible: number;
}

@Injectable({ providedIn: 'root' })
export class PreparadosService {
  private apiUrl = '/prepared-orders';

  constructor(private http: HttpClient) {}

  listar(params: { estado?: string; urgencia?: string; sucursal_id?: string; fecha_desde?: string; fecha_hasta?: string; q?: string; con_saldo?: boolean } = {}): Observable<OrdenesPreparadoResponse> {
    let httpParams = new HttpParams();
    for (const [key, value] of Object.entries(params)) {
      if (value !== undefined && value !== null && value !== '') httpParams = httpParams.set(key, String(value));
    }
    return this.http.get<OrdenesPreparadoResponse>(this.apiUrl, { params: httpParams });
  }

  listarPorCliente(clienteId: string, sucursalId?: string): Observable<PreparadosClienteResponse> {
    let params = new HttpParams();
    if (sucursalId) params = params.set('sucursal_id', sucursalId);
    return this.http.get<PreparadosClienteResponse>(`${this.apiUrl}/cliente/${clienteId}`, { params });
  }

  crear(data: OrdenPreparadoCreate): Observable<OrdenPreparado> {
    return this.http.post<OrdenPreparado>(this.apiUrl, data);
  }

  actualizar(id: string, data: Partial<OrdenPreparadoCreate>): Observable<OrdenPreparado> {
    return this.http.patch<OrdenPreparado>(`${this.apiUrl}/${id}`, data);
  }

  cambiarEstado(id: string, estado: EstadoPreparado): Observable<OrdenPreparado> {
    return this.http.post<OrdenPreparado>(`${this.apiUrl}/${id}/estado/${estado}`, {});
  }

  registrarPago(id: string, monto: number, metodo_pago: string): Observable<OrdenPreparado> {
    return this.http.post<OrdenPreparado>(`${this.apiUrl}/${id}/pago`, { monto, metodo_pago });
  }

  marcarCobrado(id: string, venta_id?: string): Observable<OrdenPreparado> {
    return this.http.post<OrdenPreparado>(`${this.apiUrl}/${id}/cobrado`, { venta_id });
  }

  anular(id: string, motivo: string): Observable<OrdenPreparado> {
    return this.http.post<OrdenPreparado>(`${this.apiUrl}/${id}/anular`, { motivo });
  }

  reenviarWhatsAppListo(id: string): Observable<OrdenPreparado> {
    return this.http.post<OrdenPreparado>(`${this.apiUrl}/${id}/whatsapp/listo`, {});
  }

  registrarWhatsAppManualAbierto(id: string): Observable<OrdenPreparado> {
    return this.http.post<OrdenPreparado>(`${this.apiUrl}/${id}/whatsapp/manual-abierto`, {});
  }
}
