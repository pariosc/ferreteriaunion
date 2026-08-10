import { Component, OnDestroy, computed, inject, signal, afterNextRender, effect } from '@angular/core';
import { CommonModule } from '@angular/common';
import { MatIconModule } from '@angular/material/icon';
import { MatButtonModule } from '@angular/material/button';
import { Router } from '@angular/router';
import { VentasService } from '../../services/ventas.service';
import { CajaService, SesionCaja } from '../../services/caja.service';
import { PreparadosService, OrdenPreparado } from '../../services/preparados.service';
import { SucursalContextService } from '../../services/sucursal-context.service';
import { WebSocketService } from '../../services/websocket.service';
import { Subscription } from 'rxjs';
import { Chart, registerables } from 'chart.js';

Chart.register(...registerables);

function localYMD(d: Date): string {
  const y = d.getFullYear();
  const m = String(d.getMonth() + 1).padStart(2, '0');
  const day = String(d.getDate()).padStart(2, '0');
  return `${y}-${m}-${day}`;
}

interface DiaSemana {
  label: string;
  fecha: string;
  total: number;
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
          <small>
            {{ ventasHoy().length }} tickets emitidos
            <span class="vs-semana" *ngIf="comparacionSemanal() !== null" [class.positivo]="comparacionSemanal()! >= 0" [class.negativo]="comparacionSemanal()! < 0">
              · vs semana pasada {{ comparacionSemanal()! >= 0 ? '+' : '' }}{{ comparacionSemanal() | number:'1.1-1' }}%
            </span>
          </small>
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

      <section class="semana-card">
        <div class="semana-title">
          <h2>Mi semana</h2>
          <span class="semana-total">Total: Bs {{ totalSemanal() | number:'1.2-2' }}</span>
        </div>
        <div class="semana-chart-wrapper">
          <canvas id="semanaChart"></canvas>
        </div>
        <div class="semana-barras-movil">
          <div class="barra-dia" *ngFor="let d of semanaData()">
            <div class="barra-label">{{ d.label }}</div>
            <div class="barra-track">
              <div class="barra-fill" [style.height]="barraAltura(d.total)"></div>
            </div>
            <div class="barra-valor" *ngIf="d.total > 0">Bs {{ d.total | number:'1.0-0' }}</div>
            <div class="barra-valor barra-cero" *ngIf="d.total === 0">-</div>
          </div>
        </div>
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
    .vs-semana { font-weight: 700; margin-left: 2px; }
    .vs-semana.positivo { color: #047857; }
    .vs-semana.negativo { color: #B42318; }

    .semana-card { background: #fff; border: 1px solid #E5E7EB; border-radius: 20px; padding: 18px; box-shadow: 0 10px 28px rgba(15, 23, 42, .06); margin-bottom: 16px; }
    .semana-title { display: flex; justify-content: space-between; align-items: center; margin-bottom: 12px; }
    .semana-title h2 { margin: 0; font-size: 1.12rem; }
    .semana-total { font-size: 0.92rem; font-weight: 700; color: #374151; background: #F3F4F6; padding: 6px 14px; border-radius: 10px; }
    .semana-chart-wrapper { position: relative; height: 180px; }
    .semana-chart-wrapper canvas { width: 100% !important; height: 100% !important; }

    .semana-barras-movil { display: none; }
    @media (max-width: 768px) {
      .semana-chart-wrapper { display: none; }
      .semana-barras-movil { display: flex; justify-content: space-between; align-items: flex-end; gap: 4px; height: 140px; padding-top: 8px; }
      .barra-dia { flex: 1; display: flex; flex-direction: column; align-items: center; gap: 4px; height: 100%; justify-content: flex-end; }
      .barra-label { font-size: 0.7rem; color: #6B7280; font-weight: 600; }
      .barra-track { width: 100%; max-width: 36px; flex: 1; background: #F3F4F6; border-radius: 8px 8px 0 0; display: flex; flex-direction: column; justify-content: flex-end; overflow: hidden; }
      .barra-fill { width: 100%; background: linear-gradient(180deg, #E8000E, #F87171); border-radius: 8px 8px 0 0; min-height: 4px; transition: height 400ms ease; }
      .barra-valor { font-size: 0.62rem; color: #374151; font-weight: 700; white-space: nowrap; }
      .barra-cero { color: #9CA3AF; }
    }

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
export class DashboardVendedor implements OnDestroy {
  private ventasService = inject(VentasService);
  private cajaService = inject(CajaService);
  private preparadosService = inject(PreparadosService);
  private sucursalContext = inject(SucursalContextService);
  private ws = inject(WebSocketService);
  private router = inject(Router);

  ventasHoy = signal<any[]>([]);
  cajaActiva = signal<SesionCaja | null>(null);
  preparados = signal<OrdenPreparado[]>([]);
  semanaData = signal<DiaSemana[]>([]);
  sucursalNombre = signal(localStorage.getItem('sucursal_nombre') || 'Sucursal');
  hoy = new Date().toLocaleDateString('es-BO', { weekday: 'long', day: '2-digit', month: 'long' });
  private semanaChart: Chart | null = null;
  private wsSubs: Subscription[] = [];
  private refreshTimer: ReturnType<typeof setTimeout> | null = null;

  totalVentas = computed(() => this.ventasHoy().reduce((sum, v) => sum + Number(v.total || 0), 0));
  ticketPromedio = computed(() => this.ventasHoy().length ? this.totalVentas() / this.ventasHoy().length : 0);
  totalSemanal = computed(() => this.semanaData().reduce((sum, d) => sum + d.total, 0));
  preparadosActivos = computed(() => this.preparados().filter(o => o.estado !== 'recogido' && o.estado !== 'anulado').length);
  preparadosUrgentes = computed(() => this.preparados().filter(o => o.estado !== 'anulado' && (o.urgencia === 'urgente' || o.urgencia === 'muy_urgente')).length);
  comparacionSemanal = signal<number | null>(null);

  maxSemanal = computed(() => {
    const max = Math.max(...this.semanaData().map(d => d.total), 1);
    return max;
  });

  barraAltura(total: number): string {
    const pct = this.maxSemanal() > 0 ? (total / this.maxSemanal()) * 90 : 0;
    return `${Math.max(pct, total > 0 ? 4 : 0)}%`;
  }

  constructor() {
    this.cargar();
    this.sucursalContext.sucursal$.subscribe(sucursal => {
      this.sucursalNombre.set(sucursal?.nombre || localStorage.getItem('sucursal_nombre') || 'Sucursal');
      this.cargar();
    });
    afterNextRender(() => {
      this.initSemanaChart();
    });
    this.wsSubs = [
      this.ws.on('venta_creada').subscribe(() => this.refreshLive()),
      this.ws.on('venta_anulada').subscribe(() => this.refreshLive()),
      this.ws.on('devolucion_creada').subscribe(() => this.refreshLive()),
      this.ws.on('caja_abierta').subscribe(() => this.refreshLive()),
      this.ws.on('caja_cerrada').subscribe(() => this.refreshLive()),
      this.ws.on('preparado_creado').subscribe(() => this.refreshLive()),
      this.ws.on('preparado_estado_actualizado').subscribe(() => this.refreshLive()),
      this.ws.on('preparado_pago_actualizado').subscribe(() => this.refreshLive()),
    ];
  }

  ngOnDestroy() {
    this.wsSubs.forEach(s => s.unsubscribe());
    if (this.refreshTimer) clearTimeout(this.refreshTimer);
  }

  private refreshLive() {
    if (this.refreshTimer) clearTimeout(this.refreshTimer);
    this.refreshTimer = setTimeout(() => this.cargar(), 500);
  }

  cargar() {
    const sucursalId = this.sucursalContext.id || localStorage.getItem('sucursal_id') || '';
    const today = localYMD(new Date());
    const params: any = { skip: 0, limit: 20, fecha_inicio: today, fecha_fin: today };
    if (sucursalId) params.sucursal_id = sucursalId;

    this.ventasService.getVentas(params).subscribe({ next: d => this.ventasHoy.set(d.ventas || []), error: () => this.ventasHoy.set([]) });
    if (sucursalId) {
      this.cajaService.getSesionActiva(sucursalId).subscribe({ next: c => this.cajaActiva.set(c), error: () => this.cajaActiva.set(null) });
      this.preparadosService.listar({ estado: 'todos', sucursal_id: sucursalId, fecha_desde: today }).subscribe({ next: d => this.preparados.set(d.ordenes || []), error: () => this.preparados.set([]) });
    }
    this.cargarSemana(sucursalId);
  }

  private cargarSemana(sucursalId: string) {
    const hoy = new Date();
    const dow = hoy.getDay();
    const lunesOffset = dow === 0 ? 6 : dow - 1;
    const lunes = new Date(hoy);
    lunes.setDate(hoy.getDate() - lunesOffset);
    const lunesStr = localYMD(lunes);
    const hoyStr = localYMD(hoy);

    const diasLabels = ['Lun', 'Mar', 'Mié', 'Jue', 'Vie', 'Sáb', 'Dom'];
    const semanaInicial: DiaSemana[] = [];
    for (let i = 0; i < 7; i++) {
      const d = new Date(lunes);
      d.setDate(lunes.getDate() + i);
      semanaInicial.push({ label: diasLabels[i], fecha: localYMD(d), total: 0 });
      if (localYMD(d) === hoyStr) break;
    }

    const semanaParams: any = { skip: 0, limit: 200, fecha_inicio: lunesStr, fecha_fin: hoyStr };
    if (sucursalId) semanaParams.sucursal_id = sucursalId;

    this.ventasService.getVentas(semanaParams).subscribe({
      next: d => {
        const ventas: any[] = d.ventas || [];
        const totalPorDia = new Map<string, number>();
        ventas.forEach(v => {
          if (!v.anulada) {
            const fechaVenta = v.creado_en ? v.creado_en.substring(0, 10) : '';
            totalPorDia.set(fechaVenta, (totalPorDia.get(fechaVenta) || 0) + Number(v.total || 0));
          }
        });
        let currTotal = 0;
        const result = semanaInicial.map(dia => {
          const t = totalPorDia.get(dia.fecha) || 0;
          currTotal += t;
          return { ...dia, total: t };
        });
        this.semanaData.set(result);

        const lunesAnterior = new Date(lunes);
        lunesAnterior.setDate(lunes.getDate() - 7);
        const domingoAnterior = new Date(hoy);
        domingoAnterior.setDate(hoy.getDate() - 7);
        const prevParams: any = { skip: 0, limit: 200, fecha_inicio: localYMD(lunesAnterior), fecha_fin: localYMD(domingoAnterior) };
        if (sucursalId) prevParams.sucursal_id = sucursalId;

        this.ventasService.getVentas(prevParams).subscribe({
          next: pd => {
            const prevTotal = (pd.ventas || []).filter((v: any) => !v.anulada).reduce((sum: number, v: any) => sum + Number(v.total || 0), 0);
            this.comparacionSemanal.set(prevTotal > 0 ? Math.round(((currTotal - prevTotal) / prevTotal) * 1000) / 10 : (currTotal > 0 ? 100 : 0));
          },
          error: () => this.comparacionSemanal.set(null),
        });
        setTimeout(() => this.updateSemanaChart(), 50);
      },
      error: () => this.semanaData.set(semanaInicial),
    });
  }

  private initSemanaChart() {
    const canvas = document.getElementById('semanaChart') as HTMLCanvasElement | null;
    if (!canvas) return;
    if (this.semanaChart) this.semanaChart.destroy();
    this.semanaChart = new Chart(canvas, {
      type: 'bar',
      data: {
        labels: this.semanaData().map(d => d.label),
        datasets: [{
          label: 'Ventas Bs',
          data: this.semanaData().map(d => d.total),
          backgroundColor: this.semanaData().map((_, i) => {
            const hoy = new Date().getDay();
            const hoyIdx = hoy === 0 ? 6 : hoy - 1;
            return i === hoyIdx ? '#E8000E' : 'rgba(232, 0, 14, 0.25)';
          }),
          borderRadius: 8,
          borderSkipped: false,
        }],
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        plugins: { legend: { display: false } },
        scales: {
          y: { beginAtZero: true, grid: { color: 'rgba(0,0,0,0.05)' }, ticks: { font: { size: 10 }, callback: (v) => 'Bs ' + v } },
          x: { grid: { display: false }, ticks: { font: { size: 10 } } },
        },
      },
    });
  }

  private updateSemanaChart() {
    if (!this.semanaChart) {
      this.initSemanaChart();
      return;
    }
    const data = this.semanaData();
    this.semanaChart.data.labels = data.map(d => d.label);
    this.semanaChart.data.datasets[0].data = data.map(d => d.total);
    this.semanaChart.data.datasets[0].backgroundColor = data.map((_, i) => {
      const hoy = new Date().getDay();
      const hoyIdx = hoy === 0 ? 6 : hoy - 1;
      return i === hoyIdx ? '#E8000E' : 'rgba(232, 0, 14, 0.25)';
    });
    this.semanaChart.update('none');
  }

  formatHora(value?: string): string {
    if (!value) return '-';
    return new Date(value).toLocaleTimeString('es-BO', { timeZone: 'America/La_Paz', hour: '2-digit', minute: '2-digit' });
  }

  go(route: string) {
    this.router.navigate([route]);
  }
}
