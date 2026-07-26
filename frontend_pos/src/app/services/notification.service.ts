import { Injectable, signal, afterNextRender } from '@angular/core';
import { HttpClient } from '@angular/common/http';
import { WebSocketService } from './websocket.service';
import { Subscription, filter } from 'rxjs';

export interface Notificacion {
  id: string;
  usuario_id: string;
  tipo: string;
  titulo: string;
  mensaje?: string;
  referencia_tipo?: string;
  referencia_id?: string;
  leida: boolean;
  creado_en: string;
}

@Injectable({
  providedIn: 'root'
})
export class NotificationService {
  private apiUrl = '/notifications';
  private wsSub: Subscription | null = null;
  private wsReconnectSub: Subscription | null = null;

  readonly notificaciones = signal<Notificacion[]>([]);
  readonly noLeidas = signal(0);

  constructor(
    private http: HttpClient,
    private ws: WebSocketService,
  ) {
    afterNextRender(() => {
      this.cargar();
      this.wsReconnectSub = this.ws.connectionStatus$.pipe(
        filter(connected => connected)
      ).subscribe(() => this.cargar());
    });
    this.wsSub = this.ws.on('notificacion').subscribe(msg => {
      const n = msg.data as Notificacion;
      this.notificaciones.update(list => [n, ...list]);
      this.noLeidas.update(c => c + 1);
    });
  }

  cargar() {
    this.http.get<{ items: Notificacion[]; no_leidas: number }>(this.apiUrl).subscribe({
      next: res => {
        this.notificaciones.set(res.items);
        this.noLeidas.set(res.no_leidas);
      },
      error: () => {}
    });
  }

  marcarLeida(id: string) {
    this.http.put<Notificacion>(`${this.apiUrl}/${id}/leer`, {}).subscribe({
      next: () => {
        this.notificaciones.update(list =>
          list.map(n => n.id === id ? { ...n, leida: true } : n)
        );
        this.noLeidas.update(c => Math.max(0, c - 1));
      },
      error: () => {}
    });
  }

  marcarTodasLeidas() {
    this.http.put(`${this.apiUrl}/leer-todas`, {}).subscribe({
      next: () => {
        this.notificaciones.update(list =>
          list.map(n => ({ ...n, leida: true }))
        );
        this.noLeidas.set(0);
      },
      error: () => {}
    });
  }
}
