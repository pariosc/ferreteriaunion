import { Injectable } from '@angular/core';
import { HttpClient, HttpParams } from '@angular/common/http';
import { Observable, tap } from 'rxjs';

export type NotaTipo = 'informativa' | 'tarea' | 'entrega' | 'seguimiento';
export type NotaEstado = 'pendiente' | 'en_progreso' | 'completada' | 'cancelada';
export type NotaPrioridad = 'baja' | 'media' | 'alta' | 'urgente';

export interface NotaHistorial {
  id: string;
  usuario_id: string;
  usuario_nombre: string;
  campo: string;
  valor_anterior: string | null;
  valor_nuevo: string | null;
  creado_en: string | null;
}

export interface Nota {
  id: string;
  cuenta_admin_id: string;
  usuario_id: string;
  usuario_nombre: string;
  responsable_id: string | null;
  responsable_nombre: string | null;
  titulo: string;
  contenido: string;
  tipo: NotaTipo;
  estado: NotaEstado;
  prioridad: NotaPrioridad;
  categoria: string;
  referencia_tipo: string | null;
  referencia_id: string | null;
  referencia_nombre: string | null;
  monto: number | null;
  monto_pagado: number;
  saldo: number | null;
  moneda: string;
  condicion_pago: string;
  color: string;
  es_compartida: boolean;
  esta_fijada: boolean;
  esta_archivada: boolean;
  fecha_limite: string | null;
  fecha_completada: string | null;
  completada_por: string | null;
  creado_en: string | null;
  actualizado_en: string | null;
  historial?: NotaHistorial[];
}

export interface NotasListResponse {
  notas: Nota[];
  total: number;
  pendientes: number;
  vencidas: number;
}

export interface NotaPayload {
  titulo: string;
  contenido: string;
  tipo: NotaTipo;
  estado?: NotaEstado;
  prioridad: NotaPrioridad;
  categoria: string;
  referencia_tipo?: string | null;
  referencia_id?: string | null;
  referencia_nombre?: string | null;
  monto?: number | null;
  monto_pagado?: number;
  moneda?: string;
  condicion_pago?: string;
  color: string;
  es_compartida: boolean;
  responsable_id?: string | null;
  fecha_limite?: string | null;
}

export interface NotaReferencia { id: string; label: string; detail: string; }
export interface NotaReferencias { clientes: NotaReferencia[]; proveedores: NotaReferencia[]; productos: NotaReferencia[]; }

@Injectable({ providedIn: 'root' })
export class NotasService {
  private readonly apiUrl = '/notes';

  constructor(private http: HttpClient) {}

  listar(filters: { estado?: string; tipo?: string; categoria?: string; prioridad?: string; q?: string; archivadas?: boolean; solo_fijadas?: boolean; solo_vencidas?: boolean } = {}): Observable<NotasListResponse> {
    let params = new HttpParams();
    Object.entries(filters).forEach(([key, value]) => {
      if (value !== undefined && value !== null && value !== '') params = params.set(key, String(value));
    });
    return this.http.get<NotasListResponse>(this.apiUrl, { params });
  }

  crear(data: NotaPayload): Observable<Nota> {
    return this.http.post<Nota>(this.apiUrl, data);
  }

  referencias(): Observable<NotaReferencias> { return this.http.get<NotaReferencias>(`${this.apiUrl}/references`); }

  actualizar(id: string, data: Partial<NotaPayload> & { esta_fijada?: boolean; esta_archivada?: boolean }): Observable<Nota> {
    return this.http.patch<Nota>(`${this.apiUrl}/${id}`, data);
  }

  cambiarEstado(id: string, estado: NotaEstado): Observable<Nota> {
    return this.http.patch<Nota>(`${this.apiUrl}/${id}/estado`, { estado });
  }

  obtener(id: string): Observable<Nota> {
    return this.http.get<Nota>(`${this.apiUrl}/${id}`);
  }

  historial(id: string): Observable<NotaHistorial[]> {
    return this.http.get<NotaHistorial[]>(`${this.apiUrl}/${id}/history`);
  }

  eliminar(id: string): Observable<void> {
    return this.http.delete<void>(`${this.apiUrl}/${id}`);
  }
}
