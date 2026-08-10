import { CommonModule } from '@angular/common';
import { Component, OnDestroy, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { MatButtonModule } from '@angular/material/button';
import { MatIconModule } from '@angular/material/icon';
import { MatSnackBar, MatSnackBarModule } from '@angular/material/snack-bar';
import { MatDialog, MatDialogModule } from '@angular/material/dialog';
import { DeliveryProforma, DeliveryService } from '../../services/delivery.service';
import { WebSocketService } from '../../services/websocket.service';
import { Subscription } from 'rxjs';
import { InputDialog } from '../../components/shared/input-dialog/input-dialog';

@Component({
  selector: 'app-delivery-mis-entregas',
  standalone: true,
  imports: [CommonModule, FormsModule, MatIconModule, MatButtonModule, MatSnackBarModule, MatDialogModule],
  template: `
    <section class="page">
      <header class="page-header">
        <div class="header-left">
          <div class="header-icon"><mat-icon>local_shipping</mat-icon></div>
          <div>
            <h1>Mis Entregas</h1>
            <p>Pedidos asignados por administración para entregar, visitar o cobrar.</p>
          </div>
        </div>
        <button class="btn-primary" type="button" (click)="cargar()"><mat-icon>refresh</mat-icon>Actualizar</button>
      </header>

      <div class="filters">
        <button type="button" [class.active]="filtro() === ''" (click)="setFiltro('')">Todas</button>
        <button type="button" [class.active]="filtro() === 'asignada'" (click)="setFiltro('asignada')">Asignadas</button>
        <button type="button" [class.active]="filtro() === 'en_ruta'" (click)="setFiltro('en_ruta')">En ruta</button>
        <button type="button" [class.active]="filtro() === 'visitada'" (click)="setFiltro('visitada')">Visitadas</button>
      </div>

      <div class="cards">
        <article class="card" *ngFor="let p of entregas()">
          <div class="card-top">
            <div>
              <h2>{{ p.cliente_nombre || p.lugar_nombre || p.nombre_referencial }}</h2>
              <p>{{ p.direccion_referencia || p.nombre_referencial }}</p>
              <p class="phone" *ngIf="p.cliente_telefono"><mat-icon>call</mat-icon>{{ p.cliente_telefono }}</p>
              <p class="phone muted" *ngIf="!p.cliente_telefono"><mat-icon>phone_disabled</mat-icon>Sin celular registrado</p>
            </div>
            <span class="badge" [class.done]="isFinalizada(p)" [class.route]="p.estado_delivery === 'en_ruta'">{{ estadoLabel(p) }}</span>
          </div>

          <div class="meta">
            <span><mat-icon>schedule</mat-icon>{{ p.fecha_entrega ? (p.fecha_entrega | date:'dd/MM HH:mm') : 'Sin hora' }}</span>
            <span><mat-icon>priority_high</mat-icon>{{ p.prioridad || 'normal' }}</span>
            <span><mat-icon>payments</mat-icon>Bs {{ (p.monto_a_cobrar ?? p.total) | number:'1.2-2' }}</span>
          </div>

          <div class="items">
            <strong>{{ p.detalles.length }} item(s)</strong>
            <small *ngFor="let d of p.detalles">{{ d.cantidad }} x {{ d.producto_nombre || d.producto_codigo }}</small>
          </div>

          <div class="result">
            <div class="quick-actions">
              <a class="call-btn" *ngIf="p.cliente_telefono" [href]="telUrl(p)"><mat-icon>call</mat-icon>Llamar</a>
              <a class="map-btn" *ngIf="p.latitud && p.longitud" [href]="mapsUrl(p)" target="_blank"><mat-icon>map</mat-icon>Mapa</a>
            </div>
            <div class="flow-actions" *ngIf="!isFinalizada(p)">
              <button class="primary-flow" type="button" [disabled]="guardando() === p.id" (click)="accionPrincipal(p)">
                <mat-icon>{{ accionIcon(p) }}</mat-icon>{{ accionLabel(p) }}
              </button>
              <button class="secondary-flow" type="button" *ngIf="p.estado_delivery === 'en_ruta'" [disabled]="guardando() === p.id" (click)="marcarFallida(p)">
                <mat-icon>report_problem</mat-icon>No entregado
              </button>
              <button class="danger-flow" type="button" *ngIf="p.estado_delivery === 'asignada' || !p.estado_delivery" [disabled]="guardando() === p.id" (click)="cancelar(p)">
                <mat-icon>cancel</mat-icon>Cancelar
              </button>
            </div>
            <div class="done-actions" *ngIf="isFinalizada(p)">
              <mat-icon>check_circle</mat-icon>{{ estadoLabel(p) }}
            </div>
          </div>
        </article>

        <div class="empty" *ngIf="entregas().length === 0">
          <mat-icon>assignment_turned_in</mat-icon>
          <strong>No tienes entregas asignadas</strong>
        </div>
      </div>
    </section>
  `,
  styles: [`
    :host{display:block;--red:#E8000E;--border:#E5E7EB;--bg:#F3F4F6;--text:#111827;--muted:#6B7280}.page{min-height:100%;background:var(--bg);padding-bottom:28px;color:var(--text);font-family:var(--font-sans,'Barlow','Inter',sans-serif)}.page-header{display:flex;align-items:center;justify-content:space-between;gap:12px;flex-wrap:wrap;padding:22px 24px 14px}.header-left{display:flex;align-items:center;gap:12px}.header-icon{width:42px;height:42px;border-radius:10px;background:rgba(232,0,14,.08);display:flex;align-items:center;justify-content:center}.header-icon mat-icon{color:var(--red)}h1{margin:0;font-size:1.45rem;line-height:1.1}p{margin:3px 0 0;color:var(--muted);font-size:.86rem}.phone{display:flex;align-items:center;gap:5px;color:#111827;font-weight:800}.phone mat-icon{font-size:16px;width:16px;height:16px}.phone.muted{color:#9CA3AF}.btn-primary{border:0;border-radius:8px;background:var(--red);color:#fff;height:40px;padding:0 16px;display:inline-flex;align-items:center;gap:6px;font-weight:700;cursor:pointer}.filters{display:flex;gap:8px;flex-wrap:wrap;padding:0 24px 14px}.filters button{border:1px solid var(--border);background:#fff;border-radius:999px;padding:8px 14px;font-weight:700;color:#374151;cursor:pointer}.filters button.active{border-color:var(--red);color:var(--red);background:rgba(232,0,14,.06)}.cards{display:grid;grid-template-columns:repeat(auto-fill,minmax(320px,1fr));gap:14px;padding:0 24px}.card{background:#fff;border:1px solid var(--border);border-radius:12px;padding:16px;box-shadow:0 1px 2px rgba(15,23,42,.04)}.card-top{display:flex;justify-content:space-between;gap:12px;align-items:flex-start}.card h2{font-size:1.05rem;margin:0}.badge{border-radius:999px;padding:5px 10px;background:#FEF3C7;color:#92400E;font-size:.75rem;font-weight:800;text-transform:uppercase}.badge.done{background:#DCFCE7;color:#166534}.badge.route{background:#DBEAFE;color:#1D4ED8}.meta{display:grid;gap:8px;margin:14px 0}.meta span{display:flex;align-items:center;gap:7px;color:#374151;font-size:.88rem}.meta mat-icon{font-size:18px;width:18px;height:18px;color:var(--red)}.items{border-top:1px solid var(--border);border-bottom:1px solid var(--border);padding:10px 0;display:grid;gap:4px}.items small{color:#4B5563}.result{display:grid;gap:10px;margin-top:12px}.quick-actions,.flow-actions{display:grid;grid-template-columns:1fr 1fr;gap:8px}.quick-actions a,.flow-actions button{min-height:42px;border-radius:10px;border:1px solid var(--border);display:inline-flex;align-items:center;justify-content:center;gap:7px;font-weight:900;text-decoration:none;cursor:pointer}.call-btn{background:#ECFDF5;color:#047857}.map-btn{background:#EFF6FF;color:#1D4ED8}.primary-flow{grid-column:1/-1;background:var(--red);color:#fff;border-color:var(--red)!important}.secondary-flow{background:#FEF3C7;color:#92400E}.danger-flow{background:#FEF2F2;color:#991B1B}.flow-actions button:disabled{opacity:.65;cursor:wait}.done-actions{min-height:42px;border-radius:10px;background:#F0FDF4;color:#166534;display:flex;align-items:center;justify-content:center;gap:7px;font-weight:900}.empty{grid-column:1/-1;background:#fff;border:1px dashed var(--border);border-radius:12px;padding:30px;display:grid;place-items:center;gap:8px;color:var(--muted)}@media(max-width:700px){.page-header,.filters,.cards{padding-left:14px;padding-right:14px}.cards{grid-template-columns:1fr}.btn-primary{width:100%;justify-content:center}}
  `]
})
export class DeliveryMisEntregasPage implements OnDestroy {
  private delivery = inject(DeliveryService);
  private ws = inject(WebSocketService);
  private snackBar = inject(MatSnackBar);
  private dialog = inject(MatDialog);
  entregas = signal<DeliveryProforma[]>([]);
  filtro = signal('');
  guardando = signal('');
  estadoPorEntrega: Record<string, string> = {};
  resultadoPorEntrega: Record<string, string> = {};
  montoPorEntrega: Record<string, number | null> = {};
  notaPorEntrega: Record<string, string> = {};
  private wsSubs: Subscription[] = [];
  private refreshTimer: ReturnType<typeof setTimeout> | null = null;

  constructor() {
    this.cargar();
    this.wsSubs = [
      this.ws.on('delivery_proforma_asignada').subscribe(() => this.refreshLive()),
      this.ws.on('delivery_estado_actualizado').subscribe(() => this.refreshLive()),
      this.ws.on('delivery_proforma_convertida').subscribe(() => this.refreshLive()),
      this.ws.on('delivery_ubicacion_actualizada').subscribe(() => this.refreshLive()),
    ];
  }

  ngOnDestroy() {
    this.wsSubs.forEach(s => s.unsubscribe());
    if (this.refreshTimer) clearTimeout(this.refreshTimer);
  }

  private refreshLive() {
    if (this.refreshTimer) clearTimeout(this.refreshTimer);
    this.refreshTimer = setTimeout(() => this.cargar(), 350);
  }

  setFiltro(valor: string) {
    this.filtro.set(valor);
    this.cargar();
  }

  cargar() {
    this.delivery.getMisEntregas(this.filtro() || undefined).subscribe(data => {
      this.entregas.set(data || []);
      for (const p of data || []) {
        this.estadoPorEntrega[p.id] = p.estado_delivery || 'asignada';
        this.resultadoPorEntrega[p.id] = p.resultado_visita || '';
        this.montoPorEntrega[p.id] = p.monto_cobrado ?? null;
        this.notaPorEntrega[p.id] = p.nota_delivery || '';
      }
    });
  }

  mapsUrl(p: DeliveryProforma) { return `https://www.google.com/maps?q=${p.latitud},${p.longitud}`; }
  telUrl(p: DeliveryProforma) { return `tel:${String(p.cliente_telefono || '').replace(/\s+/g, '')}`; }

  estadoLabel(p: DeliveryProforma) {
    const map: Record<string, string> = { asignada: 'Pendiente', en_ruta: 'En ruta', visitada: 'Visitada', entregada: 'Entregado', cobrada: 'Cobrado', fallida: 'No entregado', cancelada: 'Cancelado' };
    return map[p.estado_delivery || 'asignada'] || p.estado_delivery || 'Pendiente';
  }

  isFinalizada(p: DeliveryProforma) {
    return ['cobrada', 'fallida', 'cancelada'].includes(p.estado_delivery || '');
  }

  accionLabel(p: DeliveryProforma) {
    if (p.estado_delivery === 'en_ruta') return 'Entregado';
    if (p.estado_delivery === 'entregada') return 'Marcar cobrado';
    return 'Iniciar ruta';
  }

  accionIcon(p: DeliveryProforma) {
    if (p.estado_delivery === 'en_ruta') return 'check_circle';
    if (p.estado_delivery === 'entregada') return 'payments';
    return 'route';
  }

  accionPrincipal(p: DeliveryProforma) {
    if (p.estado_delivery === 'en_ruta') {
      this.pedirMontoCobrado(p, 'entregada', 'entregado', 'Entregado');
      return;
    }
    if (p.estado_delivery === 'entregada') {
      this.pedirMontoCobrado(p, 'cobrada', 'cobrado', 'Cobrado');
      return;
    }
    this.actualizar(p, 'en_ruta', 'en_ruta', this.montoPorEntrega[p.id] ?? null, 'Ruta iniciada');
  }

  private pedirMontoCobrado(p: DeliveryProforma, estado: string, resultado: string, notaDefault: string) {
    this.dialog.open(InputDialog, {
      width: '420px',
      data: {
        title: 'Monto cobrado',
        label: 'Monto cobrado',
        initialValue: String(p.monto_a_cobrar ?? p.total ?? 0),
        confirmText: 'Continuar',
        inputType: 'number',
        required: true,
      }
    }).afterClosed().subscribe(raw => {
      if (raw === null || raw === undefined) return;
      const monto = Number(raw);
      if (!Number.isFinite(monto) || monto < 0) {
        this.snackBar.open('Monto inválido', 'Cerrar', { duration: 3000 });
        return;
      }
      this.actualizar(p, estado, resultado, monto, this.notaPorEntrega[p.id] || notaDefault);
    });
  }

  marcarFallida(p: DeliveryProforma) {
    this.dialog.open(InputDialog, {
      width: '560px',
      data: {
        title: 'No entregado',
        label: 'Motivo de no entrega',
        initialValue: this.notaPorEntrega[p.id] || 'Cliente ausente',
        confirmText: 'Marcar no entregado',
        tone: 'danger',
        icon: 'report_problem',
        rows: 3,
      }
    }).afterClosed().subscribe(motivo => {
      if (motivo === null || motivo === undefined) return;
      this.actualizar(p, 'fallida', 'no_entregado', this.montoPorEntrega[p.id] ?? null, motivo || 'No entregado');
    });
  }

  cancelar(p: DeliveryProforma) {
    this.dialog.open(InputDialog, {
      width: '560px',
      data: {
        title: 'Cancelar entrega',
        label: 'Motivo de cancelación',
        placeholder: 'Describe el motivo...',
        confirmText: 'Cancelar entrega',
        tone: 'danger',
        icon: 'cancel',
        rows: 3,
      }
    }).afterClosed().subscribe(motivo => {
      if (motivo === null || motivo === undefined) return;
      this.actualizar(p, 'cancelada', 'cancelado', this.montoPorEntrega[p.id] ?? null, motivo || 'Cancelado');
    });
  }

  actualizar(p: DeliveryProforma, estado = this.estadoPorEntrega[p.id] || 'visitada', resultado = this.resultadoPorEntrega[p.id] || null, monto = this.montoPorEntrega[p.id] ?? null, nota = this.notaPorEntrega[p.id] || null) {
    this.guardando.set(p.id);
    this.obtenerUbicacion().then(ubicacion => {
      this.delivery.actualizarEstadoDelivery(p.id, {
        estado_delivery: estado,
        resultado_visita: resultado,
        monto_cobrado: monto,
        nota_delivery: nota,
        ubicacion: ubicacion ? { ...ubicacion, lugar_nombre: p.lugar_nombre || p.nombre_referencial, tipo_visita: 'entrega', resultado: resultado || estado } : null,
      }).subscribe({
        next: () => { this.guardando.set(''); this.cargar(); },
        error: err => {
          this.guardando.set('');
          this.snackBar.open(err?.error?.detail || 'No se pudo actualizar la entrega', 'Cerrar', { duration: 3500 });
        }
      });
    });
  }

  private obtenerUbicacion(): Promise<{ latitud: number; longitud: number; accuracy?: number | null; registrada_en: string; nota?: string } | null> {
    if (!navigator.geolocation) return Promise.resolve(null);
    return new Promise(resolve => {
      navigator.geolocation.getCurrentPosition(
        pos => resolve({ latitud: pos.coords.latitude, longitud: pos.coords.longitude, accuracy: pos.coords.accuracy, registrada_en: new Date().toISOString() }),
        () => resolve(null),
        { enableHighAccuracy: true, timeout: 12000, maximumAge: 0 }
      );
    });
  }
}
