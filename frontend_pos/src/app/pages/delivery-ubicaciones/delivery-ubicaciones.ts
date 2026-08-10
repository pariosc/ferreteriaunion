import { Component, OnDestroy, inject, signal } from '@angular/core';
import { CommonModule } from '@angular/common';
import { FormsModule } from '@angular/forms';
import { MatIconModule } from '@angular/material/icon';
import { MatButtonModule } from '@angular/material/button';
import { MatSnackBar, MatSnackBarModule } from '@angular/material/snack-bar';
import { MatDialog, MatDialogModule } from '@angular/material/dialog';
import { DeliveryService, DeliveryUbicacionPayload } from '../../services/delivery.service';
import { SucursalContextService } from '../../services/sucursal-context.service';
import { ConfirmDialog } from '../../components/shared/confirm-dialog/confirm-dialog';

interface GeoFix {
  latitud: number;
  longitud: number;
  accuracy: number;
  timestamp: number;
}

@Component({
  selector: 'app-delivery-ubicaciones',
  standalone: true,
  imports: [CommonModule, FormsModule, MatIconModule, MatButtonModule, MatSnackBarModule, MatDialogModule],
  template: `
    <section class="inv-page">
      <header class="page-header">
        <div class="header-left">
          <div class="header-icon"><mat-icon>location_on</mat-icon></div>
          <div>
            <h1 class="page-title">Registrar visita</h1>
            <p class="page-sub">Registra el taller, cliente o tienda visitada con ubicación GPS y detalle de la visita.</p>
          </div>
        </div>
        <div class="header-actions">
          <button class="btn-secondary" type="button" (click)="cargar()"><mat-icon>refresh</mat-icon>Actualizar</button>
        </div>
      </header>

      <section class="main-card form-card">
        <div class="form-grid">
          <label class="span-2">Nombre del lugar visitado
            <input class="form-input" [(ngModel)]="lugarNombre" placeholder="Ej: Taller Don Luis, Cliente Juan, Tienda zona norte">
          </label>
          <label>Tipo de visita
            <select class="form-input" [(ngModel)]="tipoVisita">
              <option value="entrega">Entrega</option>
              <option value="cobro">Cobro</option>
              <option value="cotizacion">Cotización</option>
              <option value="pedido">Pedido</option>
              <option value="visita">Visita</option>
              <option value="otro">Otro</option>
            </select>
          </label>
          <label>Resultado
            <select class="form-input" [(ngModel)]="resultado">
              <option value="completado">Completado</option>
              <option value="pendiente">Pendiente</option>
              <option value="no_estaba">No estaba</option>
              <option value="rechazado">Rechazado</option>
              <option value="volver_despues">Volver después</option>
            </select>
          </label>
          <label class="span-2">Nota
            <textarea class="form-input" [(ngModel)]="nota" rows="3" placeholder="Ej: dejó pedido, pidió cotización, se debe volver mañana"></textarea>
          </label>
        </div>

        <div class="gps-panel" [class.good]="gpsCalidad() === 'good'" [class.warn]="gpsCalidad() === 'warn'" [class.bad]="gpsCalidad() === 'bad'">
          <div>
            <strong>{{ gpsTitulo() }}</strong>
            <small>{{ gpsDetalle() }}</small>
          </div>
          <button class="btn-primary" type="button" (click)="tomarUbicacion()" [disabled]="capturing()">
            <mat-icon>my_location</mat-icon>{{ capturing() ? 'Buscando GPS...' : 'Tomar ubicación' }}
          </button>
        </div>

        <div class="actions">
          <button class="btn-secondary" type="button" (click)="limpiarFormulario()"><mat-icon>backspace</mat-icon>Limpiar</button>
          <button class="btn-primary" type="button" (click)="guardarVisita()" [disabled]="saving()">
            <mat-icon>save</mat-icon>{{ saving() ? 'Guardando...' : 'Guardar visita' }}
          </button>
        </div>
      </section>

      <section class="main-card visitas-card">
        <div class="toolbar"><strong>Visitas locales</strong><span>{{ ubicaciones().length }} registro(s)</span></div>
        <article *ngFor="let u of ubicaciones()" class="visit-card" [class.ok]="u.sync_estado === 'sincronizada'">
          <div>
            <strong>{{ u.lugar_nombre || 'Lugar sin nombre' }}</strong>
            <small>{{ tipoLabel(u.tipo_visita) }} · {{ resultadoLabel(u.resultado) }} · {{ u.registrada_en | date:'short' }}</small>
            <p *ngIf="u.nota">{{ u.nota }}</p>
            <small>Precisión {{ u.accuracy || 0 | number:'1.0-0' }}m · {{ u.latitud }}, {{ u.longitud }}</small>
          </div>
          <a [href]="mapsUrl(u)" target="_blank">Ver mapa</a>
          <span>registrada</span>
        </article>
        <div class="empty" *ngIf="ubicaciones().length === 0"><mat-icon>explore</mat-icon><strong>Aún no registraste visitas</strong></div>
      </section>
    </section>
  `,
  styles: [`
    :host{--red:var(--ds-red,#E8000E);--red-dim:var(--ds-red-dim,rgba(232,0,14,.08));--border:var(--ds-border,#E5E7EB);--bg:var(--ds-bg,#F3F4F6);--white:var(--ds-white,#fff);--text:var(--ds-text,#111827);--text2:var(--ds-text2,#374151);--muted:var(--ds-muted,#6B7280);--surface:var(--ds-surface,#F9FAFB);--radius:var(--ds-radius,10px);display:block}.inv-page{width:100%;min-height:100%;padding:0 0 32px;background:var(--bg);font-family:var(--font-sans,'Barlow','Inter',sans-serif);color:var(--text)}.page-header{display:flex;align-items:center;justify-content:space-between;gap:12px;flex-wrap:wrap;padding:22px 24px 18px}.header-left{display:flex;align-items:center;gap:12px;min-width:0}.header-icon{width:40px;height:40px;border-radius:10px;background:var(--red-dim);display:flex;align-items:center;justify-content:center;flex-shrink:0}.header-icon mat-icon{color:var(--red);font-size:22px;width:22px;height:22px}.page-title{margin:0;color:var(--text);font-size:1.4rem;font-weight:700;letter-spacing:-.02em;line-height:1.15}.page-sub{margin:2px 0 0;color:var(--muted);font-size:.8rem}.main-card{background:var(--white);border:1px solid var(--border);border-radius:var(--radius);margin:0 24px 14px;overflow:hidden}.form-card{padding:16px}.form-grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:12px}.span-2{grid-column:1 / -1}label{display:grid;gap:6px;color:#4B5563;font-weight:700;font-size:.82rem}.form-input{width:100%;border:1.5px solid var(--border);border-radius:8px;padding:10px 12px;background:var(--surface);color:var(--text2);font:inherit;box-sizing:border-box}textarea.form-input{resize:vertical}.btn-primary,.btn-secondary{height:40px;border-radius:8px;padding:0 16px;display:inline-flex;align-items:center;justify-content:center;gap:6px;font-weight:600;cursor:pointer;white-space:nowrap}.btn-primary{border:0;background:var(--red);color:#fff}.btn-secondary{border:1.5px solid var(--border);background:#fff;color:var(--text2)}button:disabled{opacity:.55;cursor:not-allowed}.gps-panel{display:flex;align-items:center;justify-content:space-between;gap:12px;border:1px dashed #9CA3AF;border-radius:10px;background:var(--surface);padding:12px;margin-top:14px}.gps-panel small{display:block;color:var(--muted);margin-top:3px}.gps-panel.good{border-color:#10B981;background:#ECFDF5}.gps-panel.warn{border-color:#F59E0B;background:#FFFBEB}.gps-panel.bad{border-color:#EF4444;background:#FEF2F2}.actions{display:flex;justify-content:flex-end;gap:10px;margin-top:14px}.toolbar{display:flex;align-items:center;justify-content:space-between;gap:12px;padding:12px 16px;border-bottom:1px solid var(--border);background:var(--surface)}.toolbar span{color:var(--muted);font-size:.8rem}.visit-card{display:grid;grid-template-columns:1fr auto auto;gap:14px;align-items:center;border-bottom:1px solid #F3F4F6;padding:14px 16px}.visit-card.ok{box-shadow:inset 4px 0 0 #10B981}.visit-card:not(.ok){box-shadow:inset 4px 0 0 var(--red)}.visit-card strong{color:var(--text)}.visit-card small{display:block;color:var(--muted);margin-top:4px}.visit-card p{margin:6px 0 0;color:var(--text2)}.visit-card a{color:var(--red);font-weight:700;text-decoration:none}.visit-card>span{font-size:.72rem;font-weight:800;text-transform:uppercase;color:#92400E}.visit-card.ok>span{color:#065F46}.empty{display:grid;place-items:center;gap:8px;padding:40px;color:var(--muted);text-align:center}@media(max-width:760px){.page-header{align-items:flex-start;padding:14px 12px 12px}.header-left{align-items:flex-start}.header-icon{width:38px;height:38px}.page-title{font-size:1.28rem}.main-card{margin-left:12px;margin-right:12px}.form-grid{grid-template-columns:1fr}.form-input{font-size:16px}.gps-panel,.actions,.visit-card{align-items:stretch;grid-template-columns:1fr;flex-direction:column}.gps-panel,.actions{display:flex}.actions button,.gps-panel button,.header-actions,.header-actions button{width:100%}.toolbar{align-items:flex-start;flex-direction:column}.visit-card{display:grid}}@media(max-width:480px){.main-card{margin-left:8px;margin-right:8px}.form-card{padding:12px}}
  `]
})
export class DeliveryUbicacionesPage implements OnDestroy {
  private delivery = inject(DeliveryService);
  private sucursalContext = inject(SucursalContextService);
  private snackBar = inject(MatSnackBar);
  private dialog = inject(MatDialog);
  ubicaciones = signal<any[]>([]);
  capturing = signal(false);
  saving = signal(false);
  lugarNombre = '';
  tipoVisita = 'entrega';
  resultado = 'completado';
  nota = '';
  fix = signal<GeoFix | null>(null);
  private activeWatchId: number | null = null;

  constructor() { this.cargar(); }
  ngOnDestroy() { this.clearWatch(); }

  cargar() {
    this.delivery.getUbicaciones().subscribe({
      next: data => this.ubicaciones.set((data || []).sort((a, b) => String(b.registrada_en).localeCompare(String(a.registrada_en)))),
      error: () => this.notify('Sin conexión al servidor. Conéctese a internet para ver visitas.'),
    });
  }

  tomarUbicacion() {
    if (!navigator.geolocation) { this.notify('GPS no disponible en este dispositivo'); return; }
    this.clearWatch();
    this.capturing.set(true);
    this.fix.set(null);
    let best: GeoFix | null = null;
    const startedAt = Date.now();

    const finish = () => {
      this.clearWatch();
      this.capturing.set(false);
      if (!best) this.notify('No se pudo obtener ubicación. Active GPS y permisos del navegador.');
      else this.fix.set(best);
    };

    const timeout = window.setTimeout(finish, 15000);
    this.activeWatchId = navigator.geolocation.watchPosition(pos => {
      const age = Math.abs(Date.now() - pos.timestamp);
      if (age > 30000) return;
      const current: GeoFix = { latitud: pos.coords.latitude, longitud: pos.coords.longitude, accuracy: pos.coords.accuracy || 9999, timestamp: pos.timestamp };
      if (!best || current.accuracy < best.accuracy) {
        best = current;
        this.fix.set(current);
      }
      if (current.accuracy <= 50 || Date.now() - startedAt > 15000) {
        window.clearTimeout(timeout);
        finish();
      }
    }, err => {
      window.clearTimeout(timeout);
      this.clearWatch();
      this.capturing.set(false);
      this.notify(err.code === 1 ? 'Permiso GPS denegado' : 'No se pudo obtener ubicación');
    }, { enableHighAccuracy: true, maximumAge: 0, timeout: 15000 });
  }

  guardarVisita() {
    const sucursalId = this.sucursalContext.id || localStorage.getItem('sucursal_id') || '';
    if (!sucursalId) { this.notify('No hay sucursal asignada'); return; }
    if (!this.lugarNombre.trim()) { this.notify('Ingrese el nombre del lugar visitado'); return; }
    const point = this.fix();
    if (!point) { this.notify('Primero tome la ubicación GPS'); return; }
    if (point.accuracy > 100) {
      this.dialog.open(ConfirmDialog, {
        width: '520px',
        data: {
          title: 'Precisión baja',
          message: `La precisión es baja (${Math.round(point.accuracy)}m). ¿Guardar igual?`,
          confirmText: 'Guardar igual',
          icon: 'location_on',
        }
      }).afterClosed().subscribe(ok => {
        if (ok) this.registrarVisita(point);
      });
      return;
    }
    this.registrarVisita(point);
  }

  private registrarVisita(point: GeoFix) {
    this.saving.set(true);
    const ubicacion: DeliveryUbicacionPayload = {
      latitud: point.latitud,
      longitud: point.longitud,
      accuracy: point.accuracy,
      registrada_en: new Date(point.timestamp || Date.now()).toISOString(),
      lugar_nombre: this.lugarNombre.trim(),
      tipo_visita: this.tipoVisita,
      resultado: this.resultado,
      nota: this.nota.trim() || undefined,
    };
    this.delivery.registrarUbicacionLive(ubicacion).subscribe({
      next: () => {
        this.limpiarFormulario();
        this.saving.set(false);
        this.cargar();
      },
      error: () => {
        this.saving.set(false);
        this.notify('Sin conexión al servidor. Conéctese a internet para registrar la visita.');
      },
    });
  }

  limpiarFormulario() { this.lugarNombre = ''; this.tipoVisita = 'entrega'; this.resultado = 'completado'; this.nota = ''; this.fix.set(null); }
  mapsUrl(u: DeliveryUbicacionPayload) { return `https://www.google.com/maps?q=${u.latitud},${u.longitud}`; }
  gpsCalidad() { const a = this.fix()?.accuracy; if (!a) return ''; if (a <= 50) return 'good'; if (a <= 100) return 'warn'; return 'bad'; }
  gpsTitulo() { if (this.capturing()) return 'Buscando mejor señal GPS'; const a = this.fix()?.accuracy; if (!a) return 'Ubicación pendiente'; return a <= 50 ? 'Ubicación precisa' : a <= 100 ? 'Precisión aceptable' : 'Precisión baja'; }
  gpsDetalle() { const f = this.fix(); if (!f) return 'Presione “Tomar ubicación” al llegar al lugar visitado.'; return `Precisión ${Math.round(f.accuracy)}m · ${f.latitud.toFixed(7)}, ${f.longitud.toFixed(7)}`; }
  tipoLabel(v?: string) { return ({ entrega: 'Entrega', cobro: 'Cobro', cotizacion: 'Cotización', pedido: 'Pedido', visita: 'Visita', otro: 'Otro' } as Record<string, string>)[v || ''] || 'Visita'; }
  resultadoLabel(v?: string) { return ({ completado: 'Completado', pendiente: 'Pendiente', no_estaba: 'No estaba', rechazado: 'Rechazado', volver_despues: 'Volver después' } as Record<string, string>)[v || ''] || 'Pendiente'; }
  private clearWatch() { if (this.activeWatchId !== null) navigator.geolocation.clearWatch(this.activeWatchId); this.activeWatchId = null; }
  private notify(message: string) { this.snackBar.open(message, 'Cerrar', { duration: 3500 }); }
}
