import { Injectable, signal } from '@angular/core';
import { HttpClient } from '@angular/common/http';
import { Observable, Subject, tap } from 'rxjs';

export type SystemShutdownMode = 'open' | 'closed' | 'recurring';

export interface SystemShutdownStatus {
  mode: SystemShutdownMode;
  effective_closed: boolean;
  schedule_days: number[];
  turn_on_time: string | null;
  turn_off_time: string | null;
  next_transition_at: string | null;
  next_transition_action: 'turn_on' | 'turn_off' | null;
  updated_at: string | null;
  updated_by: string | null;
  server_now: string;
}

@Injectable({ providedIn: 'root' })
export class SystemShutdownService {
  readonly status = signal<SystemShutdownStatus | null>(null);
  readonly closed$ = new Subject<SystemShutdownStatus>();
  private scheduleTimer: ReturnType<typeof setTimeout> | null = null;

  constructor(private http: HttpClient) {}

  load(): Observable<SystemShutdownStatus> {
    return this.http.get<SystemShutdownStatus>('/config/system-shutdown').pipe(
      tap(status => this.applyStatus(status)),
    );
  }

  shutdownNow(): Observable<SystemShutdownStatus> {
    return this.update({ action: 'shutdown_now' });
  }

  schedule(days: number[], turnOnTime: string, turnOffTime: string): Observable<SystemShutdownStatus> {
    return this.update({
      action: 'schedule',
      schedule_days: days,
      turn_on_time: turnOnTime,
      turn_off_time: turnOffTime,
    });
  }

  reopen(): Observable<SystemShutdownStatus> {
    return this.update({ action: 'reopen' });
  }

  applyStatus(status: SystemShutdownStatus): void {
    this.status.set(status);
    if (this.scheduleTimer) clearTimeout(this.scheduleTimer);
    this.scheduleTimer = null;

    if (status.effective_closed) {
      this.closed$.next(status);
    }
    if (status.mode !== 'recurring' || !status.next_transition_at) return;

    const serverNow = new Date(status.server_now).getTime();
    const referenceNow = Number.isFinite(serverNow) ? serverNow : Date.now();
    const remaining = new Date(status.next_transition_at).getTime() - referenceNow;
    if (remaining <= 0) {
      this.load().subscribe({ error: () => {} });
      return;
    }
    // El cálculo parte de la hora del servidor, no del reloj del dispositivo.
    // Para programaciones lejanas se resincroniza cada 15 minutos.
    const wait = Math.min(remaining, 15 * 60_000);
    this.scheduleTimer = setTimeout(() => {
      this.load().subscribe({ error: () => {} });
    }, wait);
  }

  describe(status = this.status()): string {
    if (!status || status.mode === 'open') return 'Sistema habilitado para vendedores';
    if (status.mode === 'closed') return 'Sistema cerrado manualmente para vendedores';
    const action = status.next_transition_action === 'turn_on' ? 'Enciende' : 'Apaga';
    return `${status.effective_closed ? 'Sistema cerrado' : 'Horario activo'} · ${action} ${this.formatBolivia(status.next_transition_at)}`;
  }

  formatBolivia(value: string | null): string {
    if (!value) return '';
    return new Intl.DateTimeFormat('es-BO', {
      timeZone: 'America/La_Paz',
      dateStyle: 'medium',
      timeStyle: 'short',
    }).format(new Date(value));
  }

  private update(body: {
    action: string;
    schedule_days?: number[];
    turn_on_time?: string;
    turn_off_time?: string;
  }): Observable<SystemShutdownStatus> {
    return this.http.put<SystemShutdownStatus>('/config/system-shutdown', body).pipe(
      tap(status => this.applyStatus(status)),
    );
  }
}
