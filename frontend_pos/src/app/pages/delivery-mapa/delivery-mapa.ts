import { Component, OnDestroy, inject, signal } from '@angular/core';
import { CommonModule } from '@angular/common';
import { FormsModule } from '@angular/forms';
import { DomSanitizer, SafeResourceUrl } from '@angular/platform-browser';
import { MatIconModule } from '@angular/material/icon';
import { MatButtonModule } from '@angular/material/button';
import { DeliveryService, DeliveryUbicacionRegistro } from '../../services/delivery.service';
import { WebSocketService } from '../../services/websocket.service';
import { Subscription } from 'rxjs';

@Component({
  selector: 'app-delivery-mapa',
  standalone: true,
  imports: [CommonModule, FormsModule, MatIconModule, MatButtonModule],
  template: `
    <section class="inv-page">
      <header class="page-header">
        <div class="header-left">
          <div class="header-icon"><mat-icon>map</mat-icon></div>
          <div>
            <h1 class="page-title">Mapa de visitas</h1>
            <p class="page-sub">Revisa visitas registradas por delivery, lugar, resultado y precisión GPS.</p>
          </div>
        </div>
        <div class="header-actions">
          <button class="btn-primary" type="button" (click)="cargar()"><mat-icon>refresh</mat-icon>Actualizar</button>
        </div>
      </header>

      <section class="kpi-row">
        <article class="kpi"><span>Visitas hoy</span><strong>{{ visitasHoy() }}</strong></article>
        <article class="kpi ok"><span>Completadas</span><strong>{{ completadas() }}</strong></article>
        <article class="kpi warn"><span>Pendientes</span><strong>{{ pendientes() }}</strong></article>
        <article class="kpi danger"><span>Precisión baja</span><strong>{{ precisionBaja() }}</strong></article>
      </section>

      <section class="toolbar main-card">
        <div class="search-box">
          <mat-icon>search</mat-icon>
          <input class="search-input" [(ngModel)]="busqueda" placeholder="Buscar por lugar, delivery, sucursal o nota">
        </div>
        <select class="filter-select" [(ngModel)]="tipoFiltro">
          <option value="todos">Todos los tipos</option>
          <option value="entrega">Entrega</option>
          <option value="cobro">Cobro</option>
          <option value="cotizacion">Cotización</option>
          <option value="pedido">Pedido</option>
          <option value="visita">Visita</option>
          <option value="otro">Otro</option>
        </select>
        <select class="filter-select" [(ngModel)]="resultadoFiltro">
          <option value="todos">Todos los resultados</option>
          <option value="completado">Completado</option>
          <option value="pendiente">Pendiente</option>
          <option value="no_estaba">No estaba</option>
          <option value="rechazado">Rechazado</option>
          <option value="volver_despues">Volver después</option>
        </select>
        <strong>{{ liveStatus() }} · {{ filtradas().length }} visita(s)</strong>
      </section>

      <div class="grid">
        <section class="map-card">
          <iframe *ngIf="mapUrl()" [src]="mapUrl()" loading="lazy"></iframe>
          <div class="empty-map" *ngIf="!mapUrl()"><mat-icon>map</mat-icon><strong>Seleccione una visita</strong></div>
        </section>

        <aside class="list">
          <article *ngIf="seleccionada() as s" class="selected-summary" [class.bad]="isPrecisionBaja(s)">
            <strong>{{ s.lugar_nombre || 'Visita seleccionada' }}</strong>
            <small>{{ s.registrada_en | date:'dd/MM/yyyy HH:mm' }} · Precisión {{ s.accuracy || 0 | number:'1.0-0' }}m</small>
            <p *ngIf="isPrecisionBaja(s)">Precisión baja: revise el punto en Google Maps antes de tomar decisiones.</p>
          </article>

          <article *ngFor="let u of filtradas(); let i = index" (click)="seleccionar(u)" [class.active]="seleccionada()?.id === u.id" [class.bad]="isPrecisionBaja(u)">
            <b>{{ i + 1 }}</b>
            <div>
              <strong>{{ u.lugar_nombre || u.usuario_nombre || 'Visita' }}</strong>
              <small>{{ u.usuario_nombre || 'Delivery' }} · {{ u.registrada_en | date:'dd/MM/yyyy HH:mm' }}</small>
              <small>{{ u.sucursal_nombre || 'Sucursal' }} · {{ visitaLabel(u.tipo_visita) }} · {{ resultadoLabel(u.resultado) }}</small>
              <small>Precisión {{ u.accuracy || 0 | number:'1.0-0' }}m</small>
              <p>{{ u.nota || 'Sin nota' }}</p>
            </div>
            <a [href]="googleUrl(u)" target="_blank" (click)="$event.stopPropagation()">Google</a>
          </article>
          <div class="empty" *ngIf="filtradas().length === 0"><mat-icon>location_off</mat-icon><strong>No hay visitas registradas</strong></div>
        </aside>
      </div>
    </section>
  `,
  styles: [`
    :host{--red:var(--ds-red,#E8000E);--red-dim:var(--ds-red-dim,rgba(232,0,14,.08));--border:var(--ds-border,#E5E7EB);--bg:var(--ds-bg,#F3F4F6);--white:var(--ds-white,#fff);--text:var(--ds-text,#111827);--text2:var(--ds-text2,#374151);--muted:var(--ds-muted,#6B7280);--surface:var(--ds-surface,#F9FAFB);--radius:var(--ds-radius,10px);display:block}.inv-page{width:100%;min-height:100%;padding:0 0 32px;background:var(--bg);color:var(--text);font-family:var(--font-sans,'Barlow','Inter',sans-serif)}.page-header{display:flex;align-items:center;justify-content:space-between;gap:12px;flex-wrap:wrap;padding:22px 24px 18px}.header-left{display:flex;align-items:center;gap:12px;min-width:0}.header-icon{width:40px;height:40px;border-radius:10px;background:var(--red-dim);display:flex;align-items:center;justify-content:center;flex-shrink:0}.header-icon mat-icon{color:var(--red);font-size:22px;width:22px;height:22px}.page-title{margin:0;color:var(--text);font-size:1.4rem;font-weight:700;letter-spacing:-.02em;line-height:1.15}.page-sub{margin:2px 0 0;color:var(--muted);font-size:.8rem}.header-actions{display:flex;gap:8px;align-items:center;flex-wrap:wrap}.btn-primary{height:40px;border:0;border-radius:8px;padding:0 18px;display:inline-flex;align-items:center;justify-content:center;gap:6px;background:var(--red);color:#fff;font-size:.875rem;font-weight:600;cursor:pointer;white-space:nowrap}.kpi-row{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:12px;margin:0 24px 14px}.kpi{background:#fff;border:1px solid var(--border);border-radius:var(--radius);padding:14px 16px}.kpi span{display:block;color:var(--muted);font-size:.74rem;font-weight:800;text-transform:uppercase;letter-spacing:.05em}.kpi strong{display:block;margin-top:4px;color:var(--text);font-size:1.4rem}.kpi.ok{border-left:4px solid #10B981}.kpi.warn{border-left:4px solid #F59E0B}.kpi.danger{border-left:4px solid #EF4444}.main-card{background:var(--white);border:1px solid var(--border);border-radius:var(--radius);margin:0 24px 14px;overflow:hidden}.toolbar{display:flex;align-items:center;justify-content:space-between;gap:12px;padding:10px 16px;flex-wrap:wrap}.toolbar strong{color:var(--muted);font-size:.8rem;white-space:nowrap}.search-box{display:flex;align-items:center;gap:6px;background:var(--surface);border:1.5px solid var(--border);border-radius:8px;padding:0 10px;height:40px;min-width:240px;max-width:420px;flex:1}.search-input{border:0;background:transparent;outline:0;font-size:.875rem;color:var(--text2);min-width:0;flex:1}.filter-select{height:40px;border:1.5px solid var(--border);border-radius:8px;background:var(--surface);color:var(--text2);padding:0 10px}.grid{display:grid;grid-template-columns:minmax(0,1fr) 460px;gap:16px;margin:0 24px}.map-card,.list{background:var(--white);border:1px solid var(--border);border-radius:var(--radius);box-shadow:none;overflow:hidden}.map-card{min-height:620px}.map-card iframe{width:100%;height:100%;min-height:620px;border:0}.empty-map,.empty{height:100%;min-height:300px;display:grid;place-items:center;gap:8px;color:var(--muted);text-align:center}.list{padding:12px;max-height:620px;overflow:auto}.list article{display:grid;grid-template-columns:34px 1fr auto;gap:10px;align-items:start;border:1px solid var(--border);border-radius:12px;padding:12px;margin-bottom:10px;cursor:pointer;background:var(--white)}.list article.active{border-color:var(--red);background:#FFF5F5}.list article.bad{border-left:4px solid #F59E0B}.selected-summary{display:block!important;background:#F9FAFB!important;cursor:default!important}.selected-summary.bad{background:#FFFBEB!important}.selected-summary p{color:#92400E}.list b{display:grid;place-items:center;width:28px;height:28px;border-radius:999px;background:var(--red);color:white}.list small{display:block;color:var(--muted);margin-top:3px}.list p{margin:6px 0 0;color:var(--text2)}.list a{font-weight:800;color:var(--red);text-decoration:none}@media(max-width:1100px){.kpi-row{grid-template-columns:repeat(2,minmax(0,1fr))}.grid{grid-template-columns:1fr}.list{max-height:420px}.map-card,.map-card iframe{min-height:460px}}@media(max-width:760px){.page-header{align-items:flex-start;padding:14px 12px 12px}.header-left{align-items:flex-start}.header-icon{width:38px;height:38px}.page-title{font-size:1.28rem}.header-actions,.btn-primary,.main-card,.search-box,.filter-select{width:100%;max-width:none}.kpi-row,.main-card,.grid{margin-left:12px;margin-right:12px}.kpi-row{grid-template-columns:1fr}.toolbar{align-items:stretch;flex-direction:column;padding:12px}.toolbar strong{white-space:normal}.search-input,.filter-select{font-size:16px}.map-card,.map-card iframe{min-height:340px}.list{max-height:none}.list article{grid-template-columns:28px 1fr;gap:8px}.list article a{grid-column:2;justify-self:start}.list b{width:26px;height:26px}.empty-map,.empty{min-height:220px}}@media(max-width:420px){.kpi-row,.main-card,.grid{margin-left:8px;margin-right:8px}.list article{grid-template-columns:1fr}.list b{display:none}.list article a{grid-column:auto}.map-card,.map-card iframe{min-height:300px}}
  `]
})
export class DeliveryMapaPage implements OnDestroy {
  private delivery = inject(DeliveryService);
  private sanitizer = inject(DomSanitizer);
  private ws = inject(WebSocketService);
  ubicaciones = signal<DeliveryUbicacionRegistro[]>([]);
  seleccionada = signal<DeliveryUbicacionRegistro | null>(null);
  liveStatus = signal('Visitas registradas');
  busqueda = '';
  tipoFiltro = 'todos';
  resultadoFiltro = 'todos';
  private wsSubs: Subscription[] = [];
  private refreshTimer: ReturnType<typeof setTimeout> | null = null;

  filtradas() {
    const q = this.busqueda.toLowerCase().trim();
    return this.ubicaciones().filter(u => {
      const okSearch = !q || [u.lugar_nombre, u.usuario_nombre, u.sucursal_nombre, u.nota, u.tipo_visita, u.resultado].some(v => (v || '').toLowerCase().includes(q));
      const okTipo = this.tipoFiltro === 'todos' || u.tipo_visita === this.tipoFiltro;
      const okResultado = this.resultadoFiltro === 'todos' || u.resultado === this.resultadoFiltro;
      return okSearch && okTipo && okResultado;
    });
  }

  constructor() {
    this.cargar();
    this.ws.connect();
    this.wsSubs = [
      this.ws.on('delivery_ubicacion_live').subscribe(msg => this.recibirLive(msg.data)),
      this.ws.on('delivery_ubicacion_actualizada').subscribe(() => this.refreshLive()),
      this.ws.on('delivery_estado_actualizado').subscribe(() => this.refreshLive()),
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

  cargar() {
    this.delivery.getUbicaciones().subscribe(data => {
      const rows = data || [];
      this.ubicaciones.set(rows);
      if (!this.seleccionada() && rows.length) this.seleccionada.set(rows[0]);
    });
  }

  seleccionar(u: DeliveryUbicacionRegistro) { this.seleccionada.set(u); }

  private recibirLive(row: DeliveryUbicacionRegistro) {
    if (!row?.id) return;
    const actual = this.ubicaciones().filter(u => u.id !== row.id);
    this.ubicaciones.set([row, ...actual].slice(0, 1000));
    this.seleccionada.set(row);
    this.liveStatus.set(`En vivo ${new Date().toLocaleTimeString('es-BO', { timeZone: 'America/La_Paz' })}`);
  }

  mapUrl(): SafeResourceUrl | null {
    const u = this.seleccionada();
    if (!u) return null;
    const lat = Number(u.latitud);
    const lon = Number(u.longitud);
    const delta = 0.006;
    const bbox = [lon - delta, lat - delta, lon + delta, lat + delta].join(',');
    return this.sanitizer.bypassSecurityTrustResourceUrl(`https://www.openstreetmap.org/export/embed.html?bbox=${bbox}&layer=mapnik&marker=${lat},${lon}`);
  }

  visitasHoy() {
    const today = new Date().toLocaleDateString('en-CA', { timeZone: 'America/La_Paz' });
    return this.ubicaciones().filter(u => u.registrada_en && new Date(u.registrada_en).toLocaleDateString('en-CA', { timeZone: 'America/La_Paz' }) === today).length;
  }
  completadas() { return this.ubicaciones().filter(u => u.resultado === 'completado').length; }
  pendientes() { return this.ubicaciones().filter(u => ['pendiente', 'volver_despues', 'no_estaba'].includes(u.resultado || '')).length; }
  precisionBaja() { return this.ubicaciones().filter(u => this.isPrecisionBaja(u)).length; }
  isPrecisionBaja(u: DeliveryUbicacionRegistro) { return Number(u.accuracy || 0) > 100; }
  googleUrl(u: DeliveryUbicacionRegistro) { return `https://www.google.com/maps?q=${u.latitud},${u.longitud}`; }
  visitaLabel(v?: string) { return ({ entrega: 'Entrega', cobro: 'Cobro', cotizacion: 'Cotización', pedido: 'Pedido', visita: 'Visita', otro: 'Otro' } as Record<string, string>)[v || ''] || 'Visita'; }
  resultadoLabel(v?: string) { return ({ completado: 'Completado', pendiente: 'Pendiente', no_estaba: 'No estaba', rechazado: 'Rechazado', volver_despues: 'Volver después' } as Record<string, string>)[v || ''] || 'Pendiente'; }
}
