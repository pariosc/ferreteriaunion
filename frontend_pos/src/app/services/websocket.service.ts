import { Injectable, NgZone, signal } from '@angular/core';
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
  private heartbeatTimer: any = null;
  private intentionalClose = false;

  readonly connectionStatus$ = this.connected.asObservable();
  readonly reconnecting = signal(false);
  readonly lastConnectedAt = signal<Date | null>(null);
  readonly lastMessageAt = signal<Date | null>(null);

  get isConnected(): boolean {
    return this.ws?.readyState === WebSocket.OPEN;
  }

  constructor(private zone: NgZone, private authService: AuthService) {}

  connect() {
    if (this.ws?.readyState === WebSocket.OPEN || this.ws?.readyState === WebSocket.CONNECTING) return;

    clearTimeout(this.reconnectTimer);
    clearInterval(this.heartbeatTimer);
    this.intentionalClose = false;

    const token = this.authService.getToken();
    if (!token) return;

    const protocol = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
    const host = window.location.host;
    const url = `${protocol}//${host}/ws?token=${encodeURIComponent(token)}`;

    try {
      this.ws = new WebSocket(url);
      this.ws.onopen = () => {
        this.zone.run(() => {
          this.connected.next(true);
          this.reconnecting.set(false);
          this.lastConnectedAt.set(new Date());
        });
        this.heartbeatTimer = setInterval(() => {
          if (this.ws?.readyState === WebSocket.OPEN) this.ws.send('ping');
        }, 30000);
      };
      this.ws.onmessage = (event) => {
        this.zone.run(() => {
          try {
            const msg = JSON.parse(event.data);
            this.lastMessageAt.set(new Date());
            this.messages.next(msg);
          } catch {}
        });
      };
      this.ws.onclose = () => {
        this.zone.run(() => this.connected.next(false));
        clearInterval(this.heartbeatTimer);
        this.ws = null;
        if (!this.intentionalClose) {
          this.reconnecting.set(true);
          this.reconnectTimer = setTimeout(() => this.connect(), 5000);
        }
      };
      this.ws.onerror = () => this.ws?.close();
    } catch {
      this.reconnectTimer = setTimeout(() => this.connect(), 5000);
    }
  }

  disconnect() {
    this.intentionalClose = true;
    clearTimeout(this.reconnectTimer);
    clearInterval(this.heartbeatTimer);
    this.ws?.close();
    this.ws = null;
    this.connected.next(false);
    this.reconnecting.set(false);
  }

  reconnect() {
    this.intentionalClose = false;
    this.reconnecting.set(true);
    clearTimeout(this.reconnectTimer);
    clearInterval(this.heartbeatTimer);
    this.ws?.close();
    this.ws = null;
    this.connected.next(false);
    this.connect();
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
