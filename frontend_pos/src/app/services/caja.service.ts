import { Injectable } from '@angular/core';
import { HttpClient } from '@angular/common/http';
import { Observable } from 'rxjs';

export interface SesionCaja {
  id: string;
  usuario_id: string;
  sucursal_id: string;
  sucursal_nombre?: string;
  usuario_nombre?: string;
  usuario_nombre_completo?: string;
  apertura_en: string;
  cierre_en?: string;
  monto_apertura: number;
  monto_real?: number;
  estado: string;
  nota_cierre?: string;
}

export interface SesionCajaCompleta extends SesionCaja {
  // Same structure, just adding the extra fields from backend
}

export interface SesionCajaConResumen extends SesionCaja {
  resumen: ResumenCaja;
}

export interface DetalleTicketVenta {
  producto_nombre: string;
  nota_adicional?: string;
  cantidad: number;
  subtotal: number;
}

export interface TicketVenta {
  numero_nota: number;
  creado_en: string;
  metodo_pago: string;
  total: number;
  detalles: DetalleTicketVenta[];
  toggleOpen?: boolean;
}

export interface ProductoConsolidado {
  producto_nombre: string;
  cantidad_total: number;
  subtotal_total: number;
}

export interface ReporteZ {
  sesion_id: string;
  apertura_en: string;
  cierre_en?: string;
  monto_apertura: number;
  monto_real?: number;
  estado: string;
  usuario_apertura?: string;
  resumen_ventas: {
    efectivo: number;
    qr: number;
    transferencia: number;
    tarjeta: number;
    total_general: number;
    total_ventas: number;
  };
  productos_vendidos: ProductoConsolidado[];
  ventas: TicketVenta[];
  movimientos: MovimientoCajaSchema[];
}

export interface MovimientoCajaSchema {
  id: string;
  tipo: 'ingreso' | 'egreso';
  monto: number;
  concepto: string;
  comprobante?: string;
  usuario_nombre?: string;
  created_at: string;
}

export interface MovimientoCaja {
  id: string;
  sesion_caja_id: string;
  tipo: 'ingreso' | 'egreso';
  monto: number;
  concepto: string;
  comprobante?: string;
  usuario_nombre?: string;
  created_at: string;
}

export interface ResumenCaja {
  monto_apertura: number;
  ingresos_efectivo: number;
  ingresos_transferencia: number;
  ingresos_qr: number;
  ingresos_tarjeta: number;
  egresos: number;
  efectivo_esperado: number;
  total_ventas: number;
}

export interface CajaPreparadoAnticipoItem {
  anticipo_id: string;
  orden_preparado_id?: string;
  numero_preparado?: number;
  cliente_id?: string;
  cliente_nombre: string;
  descripcion_preparado?: string;
  total_preparado: number;
  monto_a_cuenta: number;
  saldo_preparado: number;
  monto_original: number;
  monto_disponible: number;
  monto_aplicado: number;
  metodo_pago: string;
  estado_anticipo: string;
  estado_preparado?: string;
  cobrado: boolean;
  venta_id?: string;
  sesion_caja_id: string;
  caja_estado: string;
  caja_abierta_en?: string;
  caja_cerrada_en?: string;
  recibido_por_id: string;
  recibido_por: string;
  registrado_por_id?: string;
  registrado_por?: string;
  recibido_por_otro_usuario: boolean;
  creado_en: string;
}

export interface CajaPreparadosResumen {
  total_anticipos: number;
  monto_recibido: number;
  monto_disponible: number;
  monto_aplicado: number;
  preparados_con_saldo: number;
  preparados_cobrados: number;
}

export interface CajaPreparadosResponse {
  resumen: CajaPreparadosResumen;
  items: CajaPreparadoAnticipoItem[];
}

export interface MovimientoCreate {
  sesion_caja_id: string;
  tipo: 'ingreso' | 'egreso';
  monto: number;
  concepto: string;
  comprobante?: string;
}

export interface CierreCaja {
  monto_real: number;
  nota?: string;
}

@Injectable({
  providedIn: 'root'
})
export class CajaService {
  private apiUrl = '/sales';

  constructor(private http: HttpClient) {}

  getSesionActiva(sucursalId: string): Observable<SesionCaja> {
    return this.http.get<SesionCaja>(`${this.apiUrl}/sesiones-caja/activa?sucursal_id=${sucursalId}`);
  }

  getSesionesActivas(sucursalId: string): Observable<SesionCaja[]> {
    return this.http.get<SesionCaja[]>(`${this.apiUrl}/sesiones-caja/activas?sucursal_id=${sucursalId}`);
  }

  getSesionesActivasConResumen(sucursalId: string): Observable<SesionCajaConResumen[]> {
    return this.http.get<SesionCajaConResumen[]>(`${this.apiUrl}/sesiones-caja/activas-resumen?sucursal_id=${sucursalId}`);
  }

  getResumenRapido(sesionId: string): Observable<ResumenCaja> {
    return this.http.get<ResumenCaja>(`${this.apiUrl}/caja/${sesionId}/resumen`);
  }

  abrirCaja(sucursalId: string, montoApertura: number): Observable<SesionCaja> {
    return this.http.post<SesionCaja>(`${this.apiUrl}/sesiones-caja`, {
      sucursal_id: sucursalId,
      monto_apertura: montoApertura
    });
  }

  cerrarCaja(sesionId: string, data: CierreCaja): Observable<SesionCaja> {
    return this.http.post<SesionCaja>(`${this.apiUrl}/sesiones-caja/${sesionId}/cerrar`, data);
  }

  getResumen(sesionId: string): Observable<ResumenCaja> {
    return this.http.get<ResumenCaja>(`${this.apiUrl}/caja/${sesionId}/resumen`);
  }

  getReporteZ(sesionId: string): Observable<ReporteZ> {
    return this.http.get<ReporteZ>(`${this.apiUrl}/sesiones-caja/${sesionId}/reporte-z`);
  }

  crearMovimiento(data: MovimientoCreate): Observable<MovimientoCaja> {
    return this.http.post<MovimientoCaja>(`${this.apiUrl}/movimientos-caja`, data);
  }

  getMovimientos(sesionId: string): Observable<MovimientoCaja[]> {
    return this.http.get<MovimientoCaja[]>(`${this.apiUrl}/movimientos-caja/${sesionId}`);
  }

  getHistorial(params?: { sucursal_id?: string; fecha_desde?: string; fecha_hasta?: string }): Observable<SesionCaja[]> {
    let url = `${this.apiUrl}/historial-caja`;
    const parts: string[] = [];
    if (params?.sucursal_id) parts.push(`sucursal_id=${params.sucursal_id}`);
    if (params?.fecha_desde) parts.push(`fecha_desde=${params.fecha_desde}`);
    if (params?.fecha_hasta) parts.push(`fecha_hasta=${params.fecha_hasta}`);
    if (parts.length > 0) url += '?' + parts.join('&');
    return this.http.get<SesionCaja[]>(url);
  }

  getPreparadosCaja(params: {
    sucursal_id: string;
    fecha_desde?: string;
    fecha_hasta?: string;
    sesion_caja_id?: string;
    estado_anticipo?: string;
    estado_preparado?: string;
    q?: string;
  }): Observable<CajaPreparadosResponse> {
    const parts = Object.entries(params)
      .filter(([, value]) => value !== undefined && value !== null && String(value).trim() !== '')
      .map(([key, value]) => `${key}=${encodeURIComponent(String(value))}`);
    return this.http.get<CajaPreparadosResponse>(`${this.apiUrl}/caja/preparados?${parts.join('&')}`);
  }

  getSucursales(): Observable<any[]> {
    return this.http.get<any[]>('/inventory/sucursales');
  }
}
