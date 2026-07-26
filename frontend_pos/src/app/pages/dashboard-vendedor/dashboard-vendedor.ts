import { Component, computed, inject, signal } from '@angular/core';
import { CommonModule } from '@angular/common';
import { MatIconModule } from '@angular/material/icon';
import { MatButtonModule } from '@angular/material/button';
import { Router } from '@angular/router';
import { VentasService } from '../../services/ventas.service';
import { CajaService, SesionCaja } from '../../services/caja.service';
import { PreparadosService, OrdenPreparado } from '../../services/preparados.service';
import { SucursalContextService } from '../../services/sucursal-context.service';

function localYMD(d: Date): string {
  const y = d.getFullYear();
  const m = String(d.getMonth() + 1).padStart(2, '0');
  const day = String(d.getDate()).padStart(2, '0');
  return `${y}-${m}-${day}`;
}

@Component({
  selector: 'app-dashboard-vendedor',
  standalone: true,
  imports: [CommonModule, MatIconModule, MatButtonModule],
  template: `
    <section class="seller-dashboard">
      <header class="hero-card">
        <div>
          <span class="eyebrow">Panel vendedor</span>
          <h1>Ventas y operación de hoy</h1>
          <p>{{ sucursalNombre() }} · {{ hoy }}</p>
        </div>
        <button mat-flat-button class="hero-action" (click)="go('/vendedor/ventas')">
          <mat-icon>point_of_sale</mat-icon>
          Nueva venta
        </button>
      </header>

      <section class="status-grid">
        <article class="status-card">
          <div class="icon"><mat-icon>payments</mat-icon></div>
          <span>Ventas hoy</span>
          <strong>Bs {{ totalVentas() | number:'1.2-2' }}</strong>
          <small>{{ ventasHoy().length }} tickets emitidos</small>
        </article>
        <article class="status-card">
          <div class="icon"><mat-icon>receipt_long</mat-icon></div>
          <span>Ticket promedio</span>
          <strong>Bs {{ ticketPromedio() | number:'1.2-2' }}</strong>
          <small>Calculado sobre ventas del día</small>
        </article>
        <article class="status-card" [class.ok]="cajaActiva()">
          <div class="icon"><mat-icon>account_balance_wallet</mat-icon></div>
          <span>Caja</span>
          <strong>{{ cajaActiva() ? 'Abierta' : 'Sin abrir' }}</strong>
          <small>{{ cajaActiva() ? ('Desde ' + formatHora(cajaActiva()?.apertura_en)) : 'Abre caja para iniciar cobros' }}</small>
        </article>
        <article class="status-card prep">
          <div class="icon"><mat-icon>palette</mat-icon></div>
          <span>Preparados activos</span>
          <strong>{{ preparadosActivos() }}</strong>
          <small>{{ preparadosUrgentes() }} urgentes</small>
        </article>
      </section>

      <section class="work-grid">
        <article class="actions-card">
          <h2>Accesos rápidos</h2>
          <div class="quick-actions">
            <button type="button" (click)="go('/vendedor/ventas')"><mat-icon>add_shopping_cart</mat-icon><span>Punto de venta</span></button>
            <button type="button" (click)="go('/vendedor/preparados')"><mat-icon>palette</mat-icon><span>Órdenes preparados</span></button>
            <button type="button" (click)="go('/vendedor/stock')"><mat-icon>inventory_2</mat-icon><span>Consultar stock</span></button>
            <button type="button" (click)="go('/vendedor/ordenes-inventario')"><mat-icon>assignment</mat-icon><span>Órdenes inventario</span></button>
            <button type="button" (click)="go('/vendedor/caja')"><mat-icon>calculate</mat-icon><span>Arqueo caja</span></button>
            <button type="button" (click)="go('/vendedor/calculadora')"><mat-icon>science</mat-icon><span>Control bases</span></button>
          </div>
        </article>

        <article class="sales-card">
          <div class="section-title">
            <h2>Últimas ventas</h2>
            <button mat-button (click)="go('/vendedor/historial-ventas')">Ver historial</button>
          </div>
          <div class="sale-row" *ngFor="let v of ventasHoy().slice(0, 6)">
            <div>
              <strong>#{{ v.numero_nota }}</strong>
              <span>{{ v.cliente_nombre || v.cliente?.nombre_completo || 'Consumidor final' }}</span>
            </div>
            <div class="right">
              <strong>Bs {{ v.total | number:'1.2-2' }}</strong>
              <span>{{ formatHora(v.creado_en) }}</span>
            </div>
          </div>
          <div class="empty" *ngIf="ventasHoy().length === 0">Sin ventas registradas hoy.</div>
        </article>
      </section>

      <section class="readonly-note">
        <mat-icon>admin_panel_settings</mat-icon>
        Modificaciones de ventas, anulaciones y devoluciones se gestionan con administración.
      </section>
    </section>
  `,
  styles: [`
    .seller-dashboard { max-width: 1500px; margin: 0 auto; color: #111827; }
    .hero-card { display: flex; justify-content: space-between; align-items: center; gap: 18px; padding: 24px; color: #fff; border-radius: 24px; background: radial-gradient(circle at top left, rgba(255,255,255,.18), transparent 38%), linear-gradient(135deg, #374151, #6B7280); box-shadow: 0 20px 45px rgba(31, 41, 55, .2); margin-bottom: 18px; }
    .eyebrow { text-transform: uppercase; letter-spacing: .12em; font-size: .72rem; opacity: .8; } h1 { margin: 5px 0; font-size: clamp(1.9rem, 4vw, 3.2rem); } p { margin: 0; opacity: .88; }
    .hero-action { background: #fff !important; color: #374151 !important; border-radius: 14px; }
    .status-grid { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 14px; margin-bottom: 16px; }
    .status-card { background: #fff; border: 1px solid #E5E7EB; border-radius: 20px; padding: 18px; display: grid; gap: 8px; box-shadow: 0 10px 28px rgba(15, 23, 42, .06); }
    .status-card .icon { width: 42px; height: 42px; display: grid; place-items: center; border-radius: 14px; color: #374151; background: #F3F4F6; } .status-card span, .status-card small { color: #6B7280; } .status-card strong { font-size: 1.7rem; }
    .status-card.ok .icon { background: #D1FAE5; color: #047857; } .status-card.prep .icon { background: #FCE7F3; color: #BE185D; }
    .work-grid { display: grid; grid-template-columns: 1fr 1.15fr; gap: 16px; }
    .actions-card, .sales-card { background: #fff; border: 1px solid #E5E7EB; border-radius: 20px; padding: 18px; box-shadow: 0 10px 28px rgba(15, 23, 42, .06); }
    h2 { margin: 0 0 14px; font-size: 1.12rem; }
    .quick-actions { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 12px; } .quick-actions button { min-height: 88px; border: 1px solid #E5E7EB; border-radius: 16px; background: #F9FAFB; color: #374151; cursor: pointer; display: grid; place-items: center; gap: 6px; font-weight: 800; } .quick-actions mat-icon { font-size: 28px; width: 28px; height: 28px; }
    .section-title { display: flex; justify-content: space-between; align-items: center; } .sale-row { display: flex; justify-content: space-between; gap: 14px; padding: 12px 0; border-bottom: 1px solid #F3F4F6; } .sale-row span { display: block; color: #6B7280; margin-top: 2px; } .right { text-align: right; } .empty { color: #6B7280; padding: 24px 0; text-align: center; }
    .readonly-note { display: flex; align-items: center; gap: 10px; margin-top: 16px; padding: 14px 16px; border-radius: 16px; background: #F3F4F6; color: #374151; border: 1px dashed #9CA3AF; }
    @media (max-width: 1000px) { .status-grid { grid-template-columns: repeat(2, 1fr); } .work-grid { grid-template-columns: 1fr; } }
    @media (max-width: 640px) { .hero-card { align-items: flex-start; flex-direction: column; } .status-grid, .quick-actions { grid-template-columns: 1fr; } }
  `]
})
export class DashboardVendedor {
  private ventasService = inject(VentasService);
  private cajaService = inject(CajaService);
  private preparadosService = inject(PreparadosService);
  private sucursalContext = inject(SucursalContextService);
  private router = inject(Router);

  ventasHoy = signal<any[]>([]);
  cajaActiva = signal<SesionCaja | null>(null);
  preparados = signal<OrdenPreparado[]>([]);
  sucursalNombre = signal(localStorage.getItem('sucursal_nombre') || 'Sucursal');
  hoy = new Date().toLocaleDateString('es-BO', { weekday: 'long', day: '2-digit', month: 'long' });

  totalVentas = computed(() => this.ventasHoy().reduce((sum, v) => sum + Number(v.total || 0), 0));
  ticketPromedio = computed(() => this.ventasHoy().length ? this.totalVentas() / this.ventasHoy().length : 0);
  preparadosActivos = computed(() => this.preparados().filter(o => o.estado !== 'recogido' && o.estado !== 'anulado').length);
  preparadosUrgentes = computed(() => this.preparados().filter(o => o.estado !== 'anulado' && (o.urgencia === 'urgente' || o.urgencia === 'muy_urgente')).length);

  constructor() {
    this.cargar();
    this.sucursalContext.sucursal$.subscribe(sucursal => {
      this.sucursalNombre.set(sucursal?.nombre || localStorage.getItem('sucursal_nombre') || 'Sucursal');
      this.cargar();
    });
  }

  cargar() {
    const sucursalId = this.sucursalContext.id || localStorage.getItem('sucursal_id') || '';
    const today = localYMD(new Date());
    const params: any = { skip: 0, limit: 20, fecha_inicio: today, fecha_fin: today };
    if (sucursalId) params.sucursal_id = sucursalId;

    this.ventasService.getVentas(params).subscribe({ next: d => this.ventasHoy.set(d.ventas || []), error: () => this.ventasHoy.set([]) });
    if (sucursalId) {
      this.cajaService.getSesionActiva(sucursalId).subscribe({ next: c => this.cajaActiva.set(c), error: () => this.cajaActiva.set(null) });
      this.preparadosService.listar({ estado: 'todos', sucursal_id: sucursalId, fecha: today }).subscribe({ next: d => this.preparados.set(d.ordenes || []), error: () => this.preparados.set([]) });
    }
  }

  formatHora(value?: string): string {
    if (!value) return '-';
    return new Date(value).toLocaleTimeString('es-BO', { timeZone: 'America/La_Paz', hour: '2-digit', minute: '2-digit' });
  }

  go(route: string) {
    this.router.navigate([route]);
  }
}
