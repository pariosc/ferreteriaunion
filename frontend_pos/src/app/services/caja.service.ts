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
  cantidad_devuelta?: number;
  monto_devuelto?: number;
}

export interface TicketVenta {
  numero_nota: number;
  creado_en: string;
  metodo_pago: string;
  total: number;
  total_devuelto?: number;
  total_neto?: number;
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
    total_neto_despues_devoluciones?: number;
  };
  resumen_devoluciones?: { total: number; cantidad: number; por_metodo: Record<string, number>; atribucion?: string };
  devoluciones?: Array<{ numero_nota: number; numero_venta_original?: number; total: number; tipo_reembolso?: string; motivo: string; usuario_nombre?: string; creado_en: string }>;
  anulaciones?: Array<{ numero_nota?: number; tipo: string; motivo: string; monto: number; numero_nota_corregida?: number; usuario_nombre?: string; creado_en: string }>;
  resumen_movimientos_caja?: { ingresos_manuales: number; egresos: number; flujo_neto_manual: number };
  efectivo_esperado?: number;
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
  usuario_id?: string;
  auditorias?: MovimientoCajaAuditoria[];
}

export interface MovimientoCajaAuditoria {
  id: string;
  usuario_id: string;
  usuario_nombre?: string;
  motivo: string;
  valores_anteriores: { tipo: string; monto: string; concepto: string; comprobante: string | null };
  valores_nuevos: { tipo: string; monto: string; concepto: string; comprobante: string | null };
  creado_en: string;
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
  usuario_id?: string;
  auditorias?: MovimientoCajaAuditoria[];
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
  arqueo?: {
    billetes: Record<string, number>;
    monedas: Record<string, number>;
  };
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

  actualizarMovimiento(id: string, data: { tipo: 'ingreso' | 'egreso'; monto: number; concepto: string; comprobante?: string; motivo: string }): Observable<MovimientoCaja> {
    return this.http.put<MovimientoCaja>(`${this.apiUrl}/movimientos-caja/${id}`, data);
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

  getSucursales(): Observable<any[]> {
    return this.http.get<any[]>('/inventory/sucursales');
  }
}
