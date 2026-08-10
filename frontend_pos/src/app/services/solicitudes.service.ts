import { Injectable } from '@angular/core';
import { HttpClient, HttpParams } from '@angular/common/http';
import { Observable } from 'rxjs';

export type SolicitudEstado = 'pendiente' | 'en_revision' | 'aprobada' | 'rechazada' | 'ejecutada' | 'cancelada';

export interface Solicitud {
  id: string;
  tipo: string;
  modulo?: string;
  titulo: string;
  descripcion: string;
  prioridad: string;
  estado: SolicitudEstado;
  referencia_id?: string;
  referencia_label?: string;
  respuesta?: string;
  solicitante_id: string;
  solicitante_nombre?: string;
  sucursal_id?: string;
  sucursal_nombre?: string;
  resuelto_por?: string;
  resuelto_por_nombre?: string;
  creado_en?: string;
  actualizado_en?: string;
  resuelto_en?: string;
}

export interface SolicitudCreate {
  tipo: string;
  modulo?: string;
  titulo: string;
  descripcion: string;
  prioridad: string;
  referencia_id?: string;
  referencia_label?: string;
}

@Injectable({ providedIn: 'root' })
export class SolicitudesService {
  private apiUrl = '/requests';

  constructor(private http: HttpClient) {}

  listar(params: { estado?: string; tipo?: string; modulo?: string; referencia_id?: string; q?: string; skip?: number; limit?: number } = {}): Observable<{ solicitudes: Solicitud[]; total: number }> {
    let httpParams = new HttpParams();
    for (const [key, value] of Object.entries(params)) {
      if (value !== undefined && value !== null && value !== '') httpParams = httpParams.set(key, String(value));
    }
    return this.http.get<{ solicitudes: Solicitud[]; total: number }>(this.apiUrl, { params: httpParams });
  }

  crear(data: SolicitudCreate): Observable<Solicitud> {
    return this.http.post<Solicitud>(this.apiUrl, data);
  }

  actualizarEstado(id: string, estado: SolicitudEstado, respuesta?: string): Observable<Solicitud> {
    return this.http.patch<Solicitud>(`${this.apiUrl}/${id}/estado`, { estado, respuesta });
  }
}
