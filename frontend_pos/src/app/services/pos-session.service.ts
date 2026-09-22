import { Injectable, inject } from '@angular/core';
import { HttpClient, HttpParams } from '@angular/common/http';
import { Observable } from 'rxjs';
import { WebSocketService, WsMessage } from './websocket.service';

export interface PosSessionItem {
  id: string;
  producto_id: string;
  presentacion_id?: string | null;
  cantidad: number;
  cantidad_base?: number | null;
  factor_unidad_base_snapshot?: number | null;
  presentacion_nombre_snapshot?: string | null;
  costo_unitario: number;
  precio_unitario: number;
  subtotal: number;
  nota_adicional?: string;
  codigo_manual?: string;
  cantidad_libre_litros?: boolean;
  es_componente_auto?: boolean;
  producto_principal_id?: string | null;
  componente_desemparejado?: boolean;
  line_id?: string;
  ubicacion_id?: string | null;
}

export interface PosSession {
  id: string;
  usuario_id: string;
  sucursal_id: string;
  almacen_id: string;
  cliente_id?: string | null;
  metodo_pago: string;
  descuento?: number | null;
  descuento_tipo: string;
  estado: string;
  version: number;
  codigo_cobro?: string | null;
  enviado_caja_en?: string | null;
  expira_en?: string | null;
  venta_id?: string | null;
  items: PosSessionItem[];
}

export interface PosSessionItemPayload {
  producto_id: string;
  presentacion_id?: string | null;
  cantidad: number;
  costo_unitario?: number;
  precio_unitario: number;
  subtotal: number;
  nota_adicional?: string;
  codigo_manual?: string;
  cantidad_libre_litros?: boolean;
  es_componente_auto?: boolean;
  producto_principal_id?: string | null;
  componente_desemparejado?: boolean;
  line_id?: string;
  ubicacion_id?: string | null;
}

@Injectable({ providedIn: 'root' })
export class PosSessionService {
  private http = inject(HttpClient);
  private ws = inject(WebSocketService);
  private apiUrl = '/sales/pos-session';

  connectRealtime() {
    this.ws.connect();
  }

  onCartUpdated(): Observable<WsMessage> {
    return this.ws.on('pos_cart_updated');
  }

  onCartCheckedOut(): Observable<WsMessage> {
    return this.ws.on('pos_cart_checked_out');
  }

  onCartCancelled(): Observable<WsMessage> {
    return this.ws.on('pos_cart_cancelled');
  }

  getActive(sucursalId: string, almacenId: string): Observable<PosSession> {
    const params = new HttpParams().set('sucursal_id', sucursalId).set('almacen_id', almacenId);
    return this.http.get<PosSession>(`${this.apiUrl}/active`, { params });
  }

  updateSession(sessionId: string, data: Partial<PosSession> & { version?: number }): Observable<PosSession> {
    return this.http.patch<PosSession>(`${this.apiUrl}/${sessionId}`, data);
  }

  addItem(sessionId: string, item: PosSessionItemPayload): Observable<PosSession> {
    return this.http.post<PosSession>(`${this.apiUrl}/${sessionId}/items`, item);
  }

  updateItem(sessionId: string, itemId: string, data: Partial<PosSessionItemPayload> & { version?: number }): Observable<PosSession> {
    return this.http.patch<PosSession>(`${this.apiUrl}/${sessionId}/items/${itemId}`, data);
  }

  deleteItem(sessionId: string, itemId: string, version?: number): Observable<PosSession> {
    const params = version ? new HttpParams().set('version', version) : undefined;
    return this.http.delete<PosSession>(`${this.apiUrl}/${sessionId}/items/${itemId}`, { params });
  }

  cancel(sessionId: string): Observable<PosSession> {
    return this.http.post<PosSession>(`${this.apiUrl}/${sessionId}/cancel`, {});
  }

  clear(sessionId: string): Observable<PosSession> {
    return this.http.post<PosSession>(`${this.apiUrl}/${sessionId}/clear`, {});
  }

  replace(sessionId: string, data: Partial<PosSession> & { items: PosSessionItemPayload[]; version?: number }): Observable<PosSession> {
    return this.http.post<PosSession>(`${this.apiUrl}/${sessionId}/replace`, data);
  }

  checkout(sessionId: string, version?: number, pagos?: { metodo_pago: string; monto: number; monto_recibido?: number; referencia?: string }[]): Observable<any> {
    return this.http.post<any>(`${this.apiUrl}/${sessionId}/checkout`, { version, pagos });
  }

  sendToCashier(sessionId: string, version?: number): Observable<any> {
    return this.http.post<any>(`${this.apiUrl}/${sessionId}/enviar-caja`, { version });
  }
}
