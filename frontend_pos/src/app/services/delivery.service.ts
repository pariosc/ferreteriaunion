import { Injectable, inject } from '@angular/core';
import { HttpClient } from '@angular/common/http';
import { Observable } from 'rxjs';

export interface DeliveryDetallePayload {
  producto_id: string;
  cantidad: number;
  costo_unitario?: number;
  precio_unitario: number;
  subtotal: number;
  nota_adicional?: string;
  es_componente_auto?: boolean;
  producto_principal_id?: string | null;
  componente_desemparejado?: boolean;
  producto_nombre?: string | null;
  producto_codigo?: string | null;
}

export interface DeliveryUbicacionPayload {
  latitud: number;
  longitud: number;
  accuracy?: number | null;
  registrada_en?: string;
  lugar_nombre?: string;
  tipo_visita?: string;
  resultado?: string;
  nota?: string;
}

export interface DeliveryUbicacionRegistro extends DeliveryUbicacionPayload {
  id: string;
  offline_id: string;
  usuario_id: string;
  usuario_nombre?: string;
  sucursal_id: string;
  sucursal_nombre?: string;
  lugar_nombre?: string;
  tipo_visita?: string;
  resultado?: string;
  sincronizado_en: string;
}

export interface DeliveryUbicacionLocal extends DeliveryUbicacionPayload {
  offline_id: string;
  sucursal_id: string;
}

export interface DeliveryProformaPayload {
  offline_id: string;
  sucursal_id: string;
  almacen_id: string;
  nombre_referencial: string;
  total_bruto: number;
  descuento?: number;
  descuento_tipo?: 'bs' | '%';
  total: number;
  metodo_pago: string;
  lugar_nombre?: string | null;
  direccion_referencia?: string | null;
  prioridad?: string;
  monto_a_cobrar?: number | null;
  creado_en?: string;
  ubicacion?: DeliveryUbicacionPayload | null;
  detalles: DeliveryDetallePayload[];
}

export interface DeliveryProforma extends DeliveryProformaPayload {
  id: string;
  usuario_id: string;
  usuario_nombre?: string;
  sucursal_nombre?: string;
  almacen_nombre?: string;
  cliente_id?: string | null;
  cliente_nombre?: string | null;
  cliente_telefono?: string | null;
  estado: string;
  latitud?: number;
  longitud?: number;
  accuracy?: number;
  ubicacion_registrada_en?: string;
  nota_ubicacion?: string;
  delivery_asignado_id?: string | null;
  delivery_asignado_nombre?: string | null;
  fecha_entrega?: string | null;
  prioridad?: string;
  direccion_referencia?: string | null;
  lugar_nombre?: string | null;
  estado_delivery?: string;
  monto_a_cobrar?: number | null;
  monto_cobrado?: number;
  resultado_visita?: string | null;
  nota_delivery?: string | null;
  entregado_en?: string | null;
  cobrado_en?: string | null;
  venta_id?: string;
  sincronizado_en: string;
}

export interface DeliveryAsignarPayload {
  delivery_asignado_id?: string | null;
  fecha_entrega?: string | null;
  prioridad?: string;
  direccion_referencia?: string | null;
  lugar_nombre?: string | null;
  monto_a_cobrar?: number | null;
  nota_delivery?: string | null;
}

export interface DeliveryEstadoPayload {
  estado_delivery: string;
  resultado_visita?: string | null;
  monto_cobrado?: number | null;
  nota_delivery?: string | null;
  ubicacion?: DeliveryUbicacionPayload | null;
}

export interface DeliveryRepartidor {
  id: string;
  nombre_usuario: string;
  nombre_completo?: string | null;
  sucursal_id?: string | null;
  sucursal_nombre?: string | null;
}

@Injectable({ providedIn: 'root' })
export class DeliveryService {
  private http = inject(HttpClient);
  private apiUrl = '/delivery';

  syncProformas(proformas: DeliveryProformaPayload[]): Observable<{ sincronizadas: { offline_id: string; id: string; estado: string; duplicada: boolean }[] }> {
    return this.http.post<{ sincronizadas: { offline_id: string; id: string; estado: string; duplicada: boolean }[] }>(`${this.apiUrl}/proformas/sync`, { proformas });
  }

  getProformas(estado?: string): Observable<DeliveryProforma[]> {
    const url = estado ? `${this.apiUrl}/proformas?estado=${encodeURIComponent(estado)}` : `${this.apiUrl}/proformas`;
    return this.http.get<DeliveryProforma[]>(url);
  }

  getRepartidores(): Observable<DeliveryRepartidor[]> {
    return this.http.get<DeliveryRepartidor[]>(`${this.apiUrl}/repartidores`);
  }

  asignarProforma(proformaId: string, payload: DeliveryAsignarPayload): Observable<DeliveryProforma> {
    return this.http.post<DeliveryProforma>(`${this.apiUrl}/proformas/${proformaId}/asignar`, payload);
  }

  getMisEntregas(estadoDelivery?: string): Observable<DeliveryProforma[]> {
    const url = estadoDelivery ? `${this.apiUrl}/entregas/mias?estado_delivery=${encodeURIComponent(estadoDelivery)}` : `${this.apiUrl}/entregas/mias`;
    return this.http.get<DeliveryProforma[]>(url);
  }

  actualizarEstadoDelivery(proformaId: string, payload: DeliveryEstadoPayload): Observable<DeliveryProforma> {
    return this.http.post<DeliveryProforma>(`${this.apiUrl}/proformas/${proformaId}/estado-delivery`, payload);
  }

  syncUbicaciones(ubicaciones: DeliveryUbicacionLocal[]): Observable<{ sincronizadas: { offline_id: string; id: string; duplicada: boolean }[] }> {
    return this.http.post<{ sincronizadas: { offline_id: string; id: string; duplicada: boolean }[] }>(`${this.apiUrl}/ubicaciones/sync`, { ubicaciones });
  }

  getUbicaciones(): Observable<DeliveryUbicacionRegistro[]> {
    return this.http.get<DeliveryUbicacionRegistro[]>(`${this.apiUrl}/ubicaciones`);
  }

  registrarUbicacionLive(ubicacion: DeliveryUbicacionPayload): Observable<DeliveryUbicacionRegistro> {
    return this.http.post<DeliveryUbicacionRegistro>(`${this.apiUrl}/ubicaciones/live`, ubicacion);
  }

  registrarUbicacion(proformaId: string, ubicacion: DeliveryUbicacionPayload): Observable<DeliveryProforma> {
    return this.http.post<DeliveryProforma>(`${this.apiUrl}/proformas/${proformaId}/ubicacion`, ubicacion);
  }

  convertirVenta(proformaId: string, clienteId: string, metodoPago?: string): Observable<{ success: boolean; venta_id: string; numero_nota: number }> {
    return this.http.post<{ success: boolean; venta_id: string; numero_nota: number }>(`${this.apiUrl}/proformas/${proformaId}/convertir-venta`, {
      cliente_id: clienteId,
      metodo_pago: metodoPago,
    });
  }
}
