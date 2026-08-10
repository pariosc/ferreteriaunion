import { Component, OnDestroy, inject, signal } from '@angular/core';
import { CommonModule } from '@angular/common';
import { FormsModule } from '@angular/forms';
import { ReactiveFormsModule, FormControl } from '@angular/forms';
import { MatIconModule } from '@angular/material/icon';
import { MatButtonModule } from '@angular/material/button';
import { MatAutocompleteModule } from '@angular/material/autocomplete';
import { MatSnackBar, MatSnackBarModule } from '@angular/material/snack-bar';
import { DeliveryProforma, DeliveryRepartidor, DeliveryService } from '../../services/delivery.service';
import { VentasService, ClienteBusqueda } from '../../services/ventas.service';
import { WebSocketService } from '../../services/websocket.service';
import { AutoSelectDirective } from '../../directives/auto-select.directive';
import { of, Subscription } from 'rxjs';
import { debounceTime, distinctUntilChanged, switchMap } from 'rxjs/operators';

@Component({
  selector: 'app-delivery-proformas',
  standalone: true,
  imports: [CommonModule, FormsModule, ReactiveFormsModule, MatIconModule, MatButtonModule, MatAutocompleteModule, MatSnackBarModule, AutoSelectDirective],
  template: `
    <section class="inv-page">
      <header class="page-header">
        <div class="header-left">
          <div class="header-icon"><mat-icon>assignment</mat-icon></div>
          <div>
            <h1 class="page-title">Asignar Entregas</h1>
            <p class="page-sub">Asigna proformas a repartidores, define fecha, prioridad y monto a cobrar.</p>
          </div>
        </div>
        <div class="header-actions">
          <button class="btn-primary" type="button" (click)="cargar()"><mat-icon>refresh</mat-icon>Actualizar</button>
        </div>
      </header>

      <div class="main-card">
        <div class="toolbar">
          <div class="toolbar-left">
            <span class="result-count">{{ proformas().length }} proforma(s)</span>
          </div>
        </div>

        <div class="table-wrap">
          <table class="data-table mobile-cards">
            <thead>
              <tr>
                <th>Fecha</th>
                <th>Delivery</th>
                <th>Referencia</th>
                <th>Total</th>
                <th>Ubicación</th>
                <th>Entrega</th>
                <th>Asignar</th>
                <th>Convertir</th>
              </tr>
            </thead>
            <tbody>
              <tr *ngFor="let p of proformas()">
                <td data-label="Fecha">{{ p.creado_en | date:'short' }}</td>
                <td data-label="Delivery">{{ p.usuario_nombre || '-' }}</td>
                <td data-label="Referencia"><strong class="cell-name">{{ p.nombre_referencial }}</strong><small>{{ p.detalles.length }} item(s)</small></td>
                <td data-label="Total">Bs {{ p.total | number:'1.2-2' }}</td>
                <td data-label="Ubicación">
                  <a *ngIf="p.latitud && p.longitud" [href]="mapsUrl(p)" target="_blank">Ver mapa</a>
                  <small *ngIf="p.latitud && p.longitud">Precisión {{ p.accuracy || 0 | number:'1.0-0' }}m</small>
                  <small *ngIf="p.ubicacion_registrada_en">{{ p.ubicacion_registrada_en | date:'dd/MM/yyyy HH:mm' }}</small>
                  <small *ngIf="p.nota_ubicacion">{{ p.nota_ubicacion }}</small>
                  <span *ngIf="!p.latitud || !p.longitud">Sin ubicación</span>
                </td>
                <td data-label="Entrega">
                  <span class="status-badge" [class.active]="p.estado_delivery === 'entregada' || p.estado_delivery === 'cobrada'" [class.pending]="p.estado_delivery !== 'entregada' && p.estado_delivery !== 'cobrada'">{{ p.estado_delivery || 'pendiente' }}</span>
                  <small>{{ p.delivery_asignado_nombre || 'Sin asignar' }}</small>
                  <small *ngIf="p.fecha_entrega">{{ p.fecha_entrega | date:'dd/MM/yyyy HH:mm' }}</small>
                  <small *ngIf="p.resultado_visita">{{ p.resultado_visita }}</small>
                </td>
                <td data-label="Asignar" class="convert">
                  <select class="delivery-field" [(ngModel)]="deliveryPorProforma[p.id]">
                    <option value="">Sin asignar</option>
                    <option *ngFor="let d of deliveries()" [value]="d.id">{{ d.nombre_completo || d.nombre_usuario }}</option>
                  </select>
                  <select class="delivery-field delivery-field-sm" [(ngModel)]="prioridadPorProforma[p.id]">
                    <option value="normal">Normal</option>
                    <option value="alta">Alta</option>
                    <option value="urgente">Urgente</option>
                  </select>
                  <input class="delivery-field" type="datetime-local" [(ngModel)]="fechaPorProforma[p.id]">
                  <input class="delivery-field" type="text" placeholder="Lugar / referencia" [(ngModel)]="lugarPorProforma[p.id]">
                  <input class="delivery-field delivery-field-money" type="number" min="0" step="0.01" placeholder="Monto a cobrar" [(ngModel)]="montoPorProforma[p.id]">
                  <button type="button" [disabled]="guardandoAsignacion[p.id]" (click)="asignar(p)"><mat-icon>assignment_ind</mat-icon>{{ guardandoAsignacion[p.id] ? 'Guardando...' : 'Guardar' }}</button>
                  <small *ngIf="guardadoAsignacion[p.id]" class="save-ok">Guardado</small>
                </td>
                <td data-label="Convertir" class="convert">
                  <div class="client-search">
                    <input class="delivery-field client-field" type="text" [formControl]="clienteControl(p.id)" [matAutocomplete]="autoCliente" [disabled]="p.estado === 'convertida'" placeholder="Buscar cliente...">
                    <button class="clear-client" *ngIf="clientePorProforma[p.id] && p.estado !== 'convertida'" type="button" (click)="limpiarCliente(p)"><mat-icon>close</mat-icon></button>
                    <mat-autocomplete #autoCliente="matAutocomplete" [displayWith]="displayCliente" (optionSelected)="seleccionarCliente(p, $event.option.value)">
                      <mat-option *ngFor="let c of clientesFiltradosPorProforma[p.id] || []" [value]="c">
                        {{ c.nombre_completo }} {{ c.nit ? '(' + c.nit + ')' : '' }}
                      </mat-option>
                    </mat-autocomplete>
                  </div>
                  <button type="button" [disabled]="p.estado === 'convertida' || !clientePorProforma[p.id]" (click)="convertir(p)"><mat-icon>point_of_sale</mat-icon>Venta</button>
                </td>
              </tr>
              <tr *ngIf="proformas().length === 0">
                <td [attr.colspan]="8">
                  <div class="empty-state"><mat-icon>two_wheeler</mat-icon><strong>No hay entregas</strong><small>Envía proformas guardadas desde el POS con el botón Enviar a...</small></div>
                </td>
              </tr>
            </tbody>
          </table>
        </div>
      </div>
    </section>
  `,
  styles: [`
    :host{--red:var(--ds-red,#E8000E);--red-dim:var(--ds-red-dim,rgba(232,0,14,.08));--border:var(--ds-border,#E5E7EB);--bg:var(--ds-bg,#F3F4F6);--white:var(--ds-white,#fff);--text:var(--ds-text,#111827);--text2:var(--ds-text2,#374151);--muted:var(--ds-muted,#6B7280);--surface:var(--ds-surface,#F9FAFB);--radius:var(--ds-radius,10px);display:block}.inv-page{width:100%;min-height:100%;padding:0 0 32px;background:var(--bg);color:var(--text);font-family:var(--font-sans,'Barlow','Inter',sans-serif)}.page-header{display:flex;align-items:center;justify-content:space-between;gap:12px;flex-wrap:wrap;padding:22px 24px 18px}.header-left{display:flex;align-items:center;gap:12px;min-width:0}.header-icon{width:40px;height:40px;border-radius:10px;background:var(--red-dim);display:flex;align-items:center;justify-content:center;flex-shrink:0}.header-icon mat-icon{color:var(--red);font-size:22px;width:22px;height:22px}.page-title{margin:0;color:var(--text);font-size:1.4rem;font-weight:700;letter-spacing:-.02em;line-height:1.15}.page-sub{margin:2px 0 0;color:var(--muted);font-size:.8rem}.header-actions{display:flex;gap:8px;align-items:center;flex-wrap:wrap}.btn-primary{height:40px;border:0;border-radius:8px;padding:0 18px;display:inline-flex;align-items:center;justify-content:center;gap:6px;background:var(--red);color:#fff;font-size:.875rem;font-weight:600;cursor:pointer;white-space:nowrap}.main-card{background:var(--white);border:1px solid var(--border);border-radius:var(--radius);margin:0 24px;overflow:hidden}.toolbar{display:flex;justify-content:space-between;align-items:center;gap:12px;padding:10px 16px;border-bottom:1px solid var(--border);background:var(--white);flex-wrap:wrap}.result-count{font-size:.8rem;font-weight:600;color:var(--muted);white-space:nowrap}.table-wrap{overflow-x:auto;-webkit-overflow-scrolling:touch}.data-table{width:100%;border-collapse:collapse}.data-table th{text-align:left;padding:10px 14px;font-size:.7rem;font-weight:700;color:#6B7280;text-transform:uppercase;letter-spacing:.08em;background:#F9FAFB;border-bottom:1px solid #E5E7EB;white-space:nowrap}.data-table td{padding:10px 14px;font-size:.875rem;color:var(--text2);border-bottom:1px solid #F3F4F6;vertical-align:middle}.data-table tr:hover td{background:#FAFAFA}.cell-name{font-weight:600;color:var(--text)}small{display:block;color:var(--muted);margin-top:4px}.status-badge{display:inline-flex;align-items:center;padding:3px 10px;border-radius:20px;font-size:.72rem;font-weight:600}.status-badge.active{background:var(--red-dim);color:var(--red)}.status-badge.pending{background:#FEF3C7;color:#92400E}.convert{display:flex;gap:8px;align-items:center}.convert select{min-width:220px;border:1.5px solid var(--border);border-radius:8px;padding:0 10px;height:40px;background:var(--surface);color:var(--text2)}.convert button{height:40px;border:0;border-radius:8px;padding:0 14px;display:inline-flex;align-items:center;justify-content:center;gap:6px;background:var(--red);color:#fff;font-weight:600;cursor:pointer}.convert button:disabled,.convert select:disabled{opacity:.45;cursor:not-allowed}.data-table a{color:var(--red);font-weight:700;text-decoration:none}.empty-state{display:grid;place-items:center;gap:8px;padding:48px 24px;color:var(--muted);text-align:center}@media(max-width:900px){.page-header{padding:18px 12px 14px}.header-actions{width:100%}.header-actions>*{flex:1 1 100%}.main-card{margin:0 12px}.table-wrap{overflow:visible}.mobile-cards thead{display:none}.mobile-cards tbody,.mobile-cards tr,.mobile-cards td{display:block;width:100%;box-sizing:border-box}.mobile-cards tbody{display:grid;gap:12px;padding:12px}.mobile-cards tr{background:#fff;border:1px solid var(--border);border-left:5px solid var(--red);border-radius:12px;padding:12px;overflow:hidden}.mobile-cards td{display:grid;grid-template-columns:110px 1fr;gap:10px;align-items:start;padding:8px 0!important;border:0!important;text-align:left}.mobile-cards td::before{content:attr(data-label);font-size:.72rem;font-weight:700;text-transform:uppercase;letter-spacing:.05em;color:var(--muted)}.convert{display:grid!important;grid-template-columns:1fr!important;gap:8px}.convert select,.convert button{width:100%;min-width:0;min-height:42px}.empty-state{background:#fff}}@media(max-width:640px){.page-header{align-items:flex-start;padding:14px 12px 12px}.header-left{align-items:flex-start}.header-icon{width:38px;height:38px}.page-title{font-size:1.28rem}.mobile-cards td{grid-template-columns:1fr;gap:4px}.convert select{font-size:16px}.main-card{margin-left:8px;margin-right:8px}.mobile-cards tbody{padding:8px}}
    .convert{min-width:220px}.delivery-field{width:100%;min-width:170px;height:36px;padding:0 11px;border:1.5px solid var(--border);border-radius:9px;background:var(--white);color:var(--text);font-family:var(--font-sans,'Barlow','Inter',sans-serif);font-size:.84rem;font-weight:500;outline:none;transition:border-color .15s,box-shadow .15s,background .15s}.delivery-field::placeholder{color:#9CA3AF;font-weight:400}.delivery-field:hover:not(:disabled){border-color:#CBD5E1;background:#FFF}.delivery-field:focus{border-color:var(--red);box-shadow:0 0 0 3px rgba(232,0,14,.11)}.delivery-field:disabled{background:#F3F4F6;color:#9CA3AF;cursor:not-allowed}.delivery-field-sm{min-width:112px}.delivery-field-money{min-width:135px;font-variant-numeric:tabular-nums}.client-search{position:relative;width:100%;min-width:220px}.client-field{padding-right:36px}.clear-client{position:absolute;right:5px;top:50%;transform:translateY(-50%);width:26px;height:26px;border:0;border-radius:7px;background:transparent;color:#6B7280;display:inline-flex;align-items:center;justify-content:center;cursor:pointer}.clear-client:hover{background:var(--red-dim);color:var(--red)}.clear-client mat-icon{font-size:17px;width:17px;height:17px}.save-ok{display:inline-flex;align-items:center;align-self:flex-start;padding:3px 8px;border-radius:999px;background:#ECFDF5;color:#047857;font-size:.72rem;font-weight:700}.convert button:disabled{opacity:.55;cursor:not-allowed}@media(max-width:760px){.delivery-field,.client-search{min-width:0}.convert{min-width:0}}
  `]
})
export class DeliveryProformasPage implements OnDestroy {
  private delivery = inject(DeliveryService);
  private ventas = inject(VentasService);
  private ws = inject(WebSocketService);
  private snackBar = inject(MatSnackBar);
  proformas = signal<DeliveryProforma[]>([]);
  clientes = signal<ClienteBusqueda[]>([]);
  deliveries = signal<DeliveryRepartidor[]>([]);
  clientePorProforma: Record<string, string> = {};
  clientesFiltradosPorProforma: Record<string, ClienteBusqueda[]> = {};
  clienteControls: Record<string, FormControl<string | ClienteBusqueda | null>> = {};
  guardandoAsignacion: Record<string, boolean> = {};
  guardadoAsignacion: Record<string, boolean> = {};
  deliveryPorProforma: Record<string, string> = {};
  prioridadPorProforma: Record<string, string> = {};
  fechaPorProforma: Record<string, string> = {};
  lugarPorProforma: Record<string, string> = {};
  montoPorProforma: Record<string, number | null> = {};
  private wsSubs: Subscription[] = [];
  private clienteSearchSubs: Record<string, Subscription> = {};
  private refreshTimer: ReturnType<typeof setTimeout> | null = null;

  constructor() {
    this.cargar();
    this.ventas.getClientes().subscribe(d => this.clientes.set(d || []));
    this.delivery.getRepartidores().subscribe(d => this.deliveries.set(d || []));
    this.wsSubs = [
      this.ws.on('delivery_proforma_creada').subscribe(() => this.refreshLive()),
      this.ws.on('delivery_proforma_asignada').subscribe(() => this.refreshLive()),
      this.ws.on('delivery_estado_actualizado').subscribe(() => this.refreshLive()),
      this.ws.on('delivery_proforma_convertida').subscribe(() => this.refreshLive()),
      this.ws.on('delivery_ubicacion_actualizada').subscribe(() => this.refreshLive()),
    ];
  }

  ngOnDestroy() {
    this.wsSubs.forEach(s => s.unsubscribe());
    Object.values(this.clienteSearchSubs).forEach(s => s.unsubscribe());
    if (this.refreshTimer) clearTimeout(this.refreshTimer);
  }

  private refreshLive() {
    if (this.refreshTimer) clearTimeout(this.refreshTimer);
    this.refreshTimer = setTimeout(() => this.cargar(), 350);
  }

  cargar() {
    this.delivery.getProformas().subscribe(d => {
      this.proformas.set(d || []);
      for (const p of d || []) {
        this.deliveryPorProforma[p.id] = p.delivery_asignado_id || '';
        this.prioridadPorProforma[p.id] = p.prioridad || 'normal';
        this.fechaPorProforma[p.id] = p.fecha_entrega ? p.fecha_entrega.slice(0, 16) : '';
        this.lugarPorProforma[p.id] = p.lugar_nombre || p.direccion_referencia || '';
        this.montoPorProforma[p.id] = p.monto_a_cobrar ?? p.total;
        this.clienteControl(p.id);
      }
    });
  }
  mapsUrl(p: DeliveryProforma) { return `https://www.google.com/maps?q=${p.latitud},${p.longitud}`; }

  displayCliente = (value: string | ClienteBusqueda | null): string => {
    if (!value) return '';
    return typeof value === 'string' ? value : value.nombre_completo;
  };

  clienteControl(proformaId: string): FormControl<string | ClienteBusqueda | null> {
    if (this.clienteControls[proformaId]) return this.clienteControls[proformaId];
    const control = new FormControl<string | ClienteBusqueda | null>('');
    this.clienteControls[proformaId] = control;
    this.clientesFiltradosPorProforma[proformaId] = this.clientes().slice(0, 30);
    this.clienteSearchSubs[proformaId] = control.valueChanges.pipe(
      debounceTime(220),
      distinctUntilChanged(),
      switchMap(value => {
        if (value && typeof value !== 'string') return of([value]);
        const q = (value || '').trim();
        if (!q) return of(this.clientes().slice(0, 30));
        return this.ventas.buscarClientes(q);
      })
    ).subscribe(clientes => {
      this.clientesFiltradosPorProforma[proformaId] = clientes || [];
      const value = control.value;
      if (!value || typeof value === 'string') this.clientePorProforma[proformaId] = '';
    });
    return control;
  }

  seleccionarCliente(p: DeliveryProforma, cliente: ClienteBusqueda) {
    this.clientePorProforma[p.id] = cliente.id;
    this.clienteControl(p.id).setValue(cliente, { emitEvent: false });
  }

  limpiarCliente(p: DeliveryProforma) {
    this.clientePorProforma[p.id] = '';
    this.clienteControl(p.id).setValue('', { emitEvent: true });
  }

  asignar(p: DeliveryProforma) {
    this.guardandoAsignacion[p.id] = true;
    this.guardadoAsignacion[p.id] = false;
    this.delivery.asignarProforma(p.id, {
      delivery_asignado_id: this.deliveryPorProforma[p.id] || null,
      fecha_entrega: this.fechaPorProforma[p.id] ? new Date(this.fechaPorProforma[p.id]).toISOString() : null,
      prioridad: this.prioridadPorProforma[p.id] || 'normal',
      lugar_nombre: this.lugarPorProforma[p.id] || null,
      direccion_referencia: this.lugarPorProforma[p.id] || null,
      monto_a_cobrar: this.montoPorProforma[p.id] ?? null,
    }).subscribe({
      next: () => {
        this.guardandoAsignacion[p.id] = false;
        this.guardadoAsignacion[p.id] = true;
        this.snackBar.open('Entrega guardada', 'Cerrar', { duration: 2500 });
        this.cargar();
      },
      error: err => {
        this.guardandoAsignacion[p.id] = false;
        this.snackBar.open(err?.error?.detail || 'No se pudo asignar la entrega', 'Cerrar', { duration: 3500 });
      }
    });
  }
  convertir(p: DeliveryProforma) {
    const clienteId = this.clientePorProforma[p.id];
    if (!clienteId) return;
    this.delivery.convertirVenta(p.id, clienteId, p.metodo_pago).subscribe({
      next: res => {
        this.snackBar.open(`Venta #${res.numero_nota} creada`, 'Cerrar', { duration: 2500 });
        this.cargar();
      },
      error: err => this.snackBar.open(err?.error?.detail || 'No se pudo convertir. Verifique caja y stock.', 'Cerrar', { duration: 3500 })
    });
  }
}
