import { Injectable, NgZone } from '@angular/core';
import { BehaviorSubject, Observable, Subject, filter } from 'rxjs';
import { AuthService } from './auth.service';

export interface WsMessage {
  type: string;
  data: any;
}

@Injectable({
  providedIn: 'root'
})
export class WebSocketService {
  private ws: WebSocket | null = null;
  private messages = new Subject<WsMessage>();
  private connected = new BehaviorSubject<boolean>(false);
  private reconnectTimer: any = null;

  readonly connectionStatus$ = this.connected.asObservable();

  constructor(private zone: NgZone, private authService: AuthService) {}

  connect() {
    if (this.ws?.readyState === WebSocket.OPEN) return;

    const token = this.authService.getToken();
    if (!token) return;

    const protocol = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
    const host = window.location.host;
    const url = `${protocol}//${host}/ws?token=${encodeURIComponent(token)}`;

    try {
      this.ws = new WebSocket(url);
      this.ws.onopen = () => {
        this.zone.run(() => this.connected.next(true));
        console.log('[WS] Conectado');
      };
      this.ws.onmessage = (event) => {
        this.zone.run(() => {
          try {
            const msg = JSON.parse(event.data);
            this.messages.next(msg);
          } catch {}
        });
      };
      this.ws.onclose = () => {
        this.zone.run(() => this.connected.next(false));
        console.log('[WS] Desconectado, reconectando en 5s...');
        this.ws = null;
        this.reconnectTimer = setTimeout(() => this.connect(), 5000);
      };
      this.ws.onerror = () => this.ws?.close();
    } catch {
      this.reconnectTimer = setTimeout(() => this.connect(), 5000);
    }
  }

  disconnect() {
    clearTimeout(this.reconnectTimer);
    this.ws?.close();
    this.ws = null;
    this.connected.next(false);
  }

  on(eventType: string): Observable<WsMessage> {
    return this.messages.pipe(
      filter(msg => msg.type === eventType)
    );
  }

  onAny(): Observable<WsMessage> {
    return this.messages.asObservable();
  }
}
