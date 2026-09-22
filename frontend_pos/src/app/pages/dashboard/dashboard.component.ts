import { Component, OnInit, OnDestroy, AfterViewInit, ChangeDetectorRef, ChangeDetectionStrategy, inject } from '@angular/core';
import { CommonModule } from '@angular/common';
import { FormsModule } from '@angular/forms';
import { MatIconModule } from '@angular/material/icon';
import { MatButtonToggleModule } from '@angular/material/button-toggle';
import { MatProgressSpinnerModule } from '@angular/material/progress-spinner';
import { Router } from '@angular/router';
import { Chart, registerables } from 'chart.js';
import { Subscription } from 'rxjs';
import { DashboardService, DashboardState } from './dashboard.service';
import { TrendData, ClientData, ProductRanking, ProveedorRanking, DashboardAlert, CriticalProduct, NoRotationProduct, CashStatus, RecentEvent, BranchPerformance, VendedorRendimiento } from './dashboard.models';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatSelectModule } from '@angular/material/select';
import { SucursalesService, Sucursal } from '../../services/sucursales.service';
import { AuthService } from '../../services/auth.service';
import { SucursalContextService } from '../../services/sucursal-context.service';
import { WebSocketService } from '../../services/websocket.service';
import { AutoSelectDirective } from '../../directives/auto-select.directive';

Chart.register(...registerables);

interface MiniKpiData {
  icon: string;
  title: string;
  value: string;
  change: number;
  isPositive: boolean;
}

@Component({
  selector: 'app-dashboard',
  standalone: true,
  imports: [
    CommonModule,
    FormsModule,
    MatIconModule,
    MatButtonToggleModule,
    MatProgressSpinnerModule,
    MatFormFieldModule,
    MatSelectModule,
    AutoSelectDirective,
  ],
  templateUrl: './dashboard.component.html',
  styleUrls: ['./dashboard.component.scss'],
  changeDetection: ChangeDetectionStrategy.OnPush
})
export class DashboardComponent implements OnInit, OnDestroy, AfterViewInit {
  private dashboardService = inject(DashboardService);
  private cdr = inject(ChangeDetectorRef);
  private router = inject(Router);
  private sucursalesService = inject(SucursalesService);
  private authService = inject(AuthService);
  private sucursalContext = inject(SucursalContextService);
  private ws = inject(WebSocketService);
  private dataSub: Subscription | null = null;
  private sucursalSub: Subscription | null = null;
  private wsSubs: Subscription[] = [];
  private refreshTimer: ReturnType<typeof setTimeout> | null = null;

  private sparklineCharts: Chart[] = [];
  private variationChartInstance: Chart | null = null;
  private historyChartInstance: Chart | null = null;
  private branchesChartInstance: Chart | null = null;
  private viewReady = false;
  private chartFrame: number | null = null;

  isLoading = true;
  selectedPeriod = 'month';
  showAdvancedAnalysis = false;
  fechaInicioModel = '';
  fechaFinModel = '';
  usingCustomRange = false;
  sucursales: Sucursal[] = [];
  selectedSucursalId = '';

  timeOptions = [
    { value: 'today', label: 'Hoy' },
    { value: 'week', label: 'Semana' },
    { value: 'month', label: 'Este Mes' },
    { value: 'year', label: 'Este Año' }
  ];

  trendData: TrendData[] = [];
  prevTrendData: TrendData[] = [];
  topClientes: ClientData[] = [];
  topProductsVolumen: ProductRanking[] = [];
  topProductsGanancia: ProductRanking[] = [];
  topProveedoresVolumen: ProveedorRanking[] = [];
  topProveedoresGanancia: ProveedorRanking[] = [];
  rentabilidadMarcas: { name: string; ventas: number; ganancia: number; margen: number; percentage: number }[] = [];
  operationalAlerts: DashboardAlert[] = [];
  criticalProducts: CriticalProduct[] = [];
  noRotationProducts: NoRotationProduct[] = [];
  inventoryValuation = { cost: 0, sale: 0 };
  reorderSummary = { items: 0, estimatedCost: 0 };
  paymentSummary: { method: string; total: number }[] = [];
  cashStatus: CashStatus = { abierta: false, efectivoEsperado: 0, ingresosEfectivo: 0, totalVentas: 0 };
  recentEvents: RecentEvent[] = [];
  branchPerformance: BranchPerformance[] = [];
  vendedores: VendedorRendimiento[] = [];
  vendedoresTotalVentas = 0;

  heroValue = 0;
  heroGrowth = 0;
  heroGrowthLabel = 'vs periodo anterior';

  miniKpis: MiniKpiData[] = [
    { icon: 'shopping_cart', title: 'VENTAS', value: 'Bs 0', change: 0, isPositive: true },
    { icon: 'attach_money', title: 'GANANCIA', value: 'Bs 0', change: 0, isPositive: true },
    { icon: 'receipt', title: 'TICKETS', value: '0', change: 0, isPositive: true },
    { icon: 'calculate', title: 'T. PROMEDIO', value: 'Bs 0', change: 0, isPositive: true },
  ];

  sparklinesData: number[][] = [[], [], [], [], []];

  prevSales = 0;
  currentSales = 0;
  variationPercent = 0;
  variationLabels: string[] = [];
  prevMonthTrend: number[] = [];
  currentMonthTrend: number[] = [];

  gananciaActual = 0;
  metaGanancia = 10000;
  cumplimiento = 0;

  sixMonthLabels: string[] = this.computeSixMonthLabels();
  sixMonthData: number[] = [];

  editandoMeta = false;
  metaInputValue = 0;

  ngOnInit(): void {
    const today = new Date();
    this.heroGrowthLabel = this.getGrowthLabel(this.selectedPeriod);
    this.fechaFinModel = this.formatDate(today);
    this.fechaInicioModel = this.formatDate(new Date(today.getFullYear(), today.getMonth(), 1));
    this.selectedSucursalId = this.sucursalContext.id;
    this.sucursalSub = this.sucursalContext.sucursal$.subscribe(sucursal => {
      const nextId = sucursal?.id || '';
      if (nextId && nextId !== this.selectedSucursalId) {
        this.selectedSucursalId = nextId;
        this.loadData(this.selectedPeriod, this.usingCustomRange ? this.fechaInicioModel : undefined, this.usingCustomRange ? this.fechaFinModel : undefined, nextId);
      }
    });
    this.sucursalesService.getSucursales(true).subscribe({
      next: (sucursales) => {
        this.sucursales = sucursales || [];
        if (!this.selectedSucursalId) this.selectedSucursalId = this.sucursalContext.ensureSucursal(this.sucursales)?.id || '';
        this.cdr.markForCheck();
      },
      error: () => { this.sucursales = []; this.cdr.markForCheck(); },
    });
    this.loadData('month', undefined, undefined, this.selectedSucursalId || undefined);
    this.cargarVendedores();
    this.wsSubs = [
      this.ws.on('venta_creada').subscribe(() => this.refreshLive()),
      this.ws.on('venta_anulada').subscribe(() => this.refreshLive()),
      this.ws.on('devolucion_creada').subscribe(() => this.refreshLive()),
      this.ws.on('devolucion_anulada').subscribe(() => this.refreshLive()),
      this.ws.on('stock_actualizado').subscribe(() => this.refreshLive()),
      this.ws.on('caja_abierta').subscribe(() => this.refreshLive()),
      this.ws.on('caja_cerrada').subscribe(() => this.refreshLive()),
      this.ws.on('preparado_creado').subscribe(() => this.refreshLive()),
      this.ws.on('preparado_estado_actualizado').subscribe(() => this.refreshLive()),
      this.ws.on('preparado_pago_actualizado').subscribe(() => this.refreshLive()),
    ];
  }

  onTimeFilterChange(value: string): void {
    if (value && value !== this.selectedPeriod) {
      this.selectedPeriod = value;
      this.usingCustomRange = false;
      this.heroGrowthLabel = this.getGrowthLabel(value);
      const rango = this.computePeriodRange(value);
      this.fechaInicioModel = rango.desde;
      this.fechaFinModel = rango.hasta;
      this.loadData(value);
      this.cargarVendedores();
    }
  }

  // Misma semántica que _get_period_range en dashboard_router.py (backend), solo
  // para reflejar el rango real en los inputs de fecha manual -- el backend sigue
  // resolviendo las fechas de negocio a partir de `period`, esto es solo display.
  private computePeriodRange(period: string): { desde: string; hasta: string } {
    const today = new Date();
    let start: Date;
    switch (period) {
      case 'today':
        start = today;
        break;
      case 'week': {
        const dow = (today.getDay() + 6) % 7; // lunes = 0
        start = new Date(today.getFullYear(), today.getMonth(), today.getDate() - dow);
        break;
      }
      case 'year':
        start = new Date(today.getFullYear(), 0, 1);
        break;
      case 'month':
      default:
        start = new Date(today.getFullYear(), today.getMonth(), 1);
        break;
    }
    return { desde: this.formatDate(start), hasta: this.formatDate(today) };
  }

  private getGrowthLabel(period: string): string {
    switch (period) {
      case 'today':
        return 'vs ayer';
      case 'week':
        return 'vs semana anterior';
      case 'month':
        return 'vs mes anterior';
      case 'year':
        return 'vs anio anterior';
      default:
        return 'vs periodo anterior';
    }
  }

  private computeSixMonthLabels(ref: Date = new Date()): string[] {
    const meses = ['Ene', 'Feb', 'Mar', 'Abr', 'May', 'Jun', 'Jul', 'Ago', 'Sep', 'Oct', 'Nov', 'Dic'];
    const out: string[] = [];
    for (let i = 5; i >= 0; i--) {
      const d = new Date(ref.getFullYear(), ref.getMonth() - i, 1);
      out.push(meses[d.getMonth()]);
    }
    return out;
  }

  private chartAxisColors(): { grid: string; ticks: string } {
    const styles = getComputedStyle(document.documentElement);
    const ticks = (styles.getPropertyValue('--fu-text-muted') || '#8D9093').trim();
    const border = (styles.getPropertyValue('--fu-border') || 'rgba(255,255,255,0.10)').trim();
    return { grid: border, ticks };
  }

  private formatDate(d: Date): string {
    const ye = d.getFullYear();
    const mo = String(d.getMonth() + 1).padStart(2, '0');
    const da = String(d.getDate()).padStart(2, '0');
    return `${ye}-${mo}-${da}`;
  }

  aplicarRangoManual(): void {
    if (!this.fechaInicioModel || !this.fechaFinModel) return;
    this.usingCustomRange = true;
    this.heroGrowthLabel = 'vs rango anterior';
    this.loadData(this.selectedPeriod, this.fechaInicioModel, this.fechaFinModel, this.selectedSucursalId || undefined);
    this.cargarVendedores();
  }

  onSucursalFilterChange(value: string): void {
    this.selectedSucursalId = value || '';
    this.loadData(this.selectedPeriod, this.usingCustomRange ? this.fechaInicioModel : undefined, this.usingCustomRange ? this.fechaFinModel : undefined, this.selectedSucursalId || undefined);
    this.cargarVendedores();
  }

  private cargarVendedores(): void {
    // El rango lo resuelve el backend: rango manual -> desde/hasta; si no, 'period'
    // (misma semántica de negocio que el dashboard, sin recalcular fechas aquí).
    const range = this.usingCustomRange
      ? { desde: this.fechaInicioModel, hasta: this.fechaFinModel }
      : { period: this.selectedPeriod };

    this.dashboardService.getVendedoresReport(range, this.selectedSucursalId || undefined).subscribe({
      next: (res) => {
        this.vendedores = res.rows || [];
        this.vendedoresTotalVentas = this.vendedores.reduce((sum, v) => sum + v.ventas_bs, 0);
        this.cdr.markForCheck();
      },
      error: () => { this.vendedores = []; this.vendedoresTotalVentas = 0; this.cdr.markForCheck(); }
    });
  }

  esAdmin(): boolean {
    return this.authService.isAdmin();
  }

  get variationLabelPrev(): string {
    return 'Periodo anterior';
  }

  get variationLabelCurrent(): string {
    return 'Periodo actual';
  }

  get heroGrowthIsPositive(): boolean {
    return (this.heroGrowth ?? 0) >= 0;
  }

  get heroGrowthIcon(): string {
    return this.heroGrowthIsPositive ? 'arrow_upward' : 'arrow_downward';
  }

  puedeEditarConfiguracionSucursal(): boolean {
    return this.esAdmin() && !!this.selectedSucursalId;
  }

  iniciarEditarMeta(): void {
    if (!this.puedeEditarConfiguracionSucursal()) return;
    this.metaInputValue = this.metaGanancia;
    this.editandoMeta = true;
  }

  guardarMeta(): void {
    const sucursalId = this.selectedSucursalId || this.sucursalContext.id;
    if (!sucursalId || this.metaInputValue < 0) return;
    this.editandoMeta = false;
    this.dashboardService.guardarMeta(sucursalId, this.metaInputValue).subscribe({
      next: () => this.loadData(this.selectedPeriod, this.usingCustomRange ? this.fechaInicioModel : undefined, this.usingCustomRange ? this.fechaFinModel : undefined, this.selectedSucursalId || undefined),
      error: (err) => console.error('Error guardando meta:', err),
    });
  }

  cancelarEditarMeta(): void {
    this.editandoMeta = false;
  }

  private getBaseRoute(): string {
    return window.location.pathname.startsWith('/vendedor') ? '/vendedor' : '/admin';
  }

  goToCriticalProducts(): void {
    this.router.navigate([`${this.getBaseRoute()}/inventario`], { queryParams: { tab: 'alertas' } });
  }

  goToNoRotation(): void {
    this.router.navigate([`${this.getBaseRoute()}/inventario`], { queryParams: { tab: 'productos' } });
  }

  goToInventory(): void {
    this.router.navigate([`${this.getBaseRoute()}/inventario`], { queryParams: { tab: 'stock' } });
  }

  goToCaja(): void {
    this.router.navigate([`${this.getBaseRoute()}/caja`], { queryParams: { tab: 'operaciones' } });
  }

  goToRecentEvents(): void {
    this.router.navigate([`${this.getBaseRoute()}/historial-ventas`], { queryParams: { period: 'today' } });
  }

  goToReports(): void {
    this.router.navigate([`${this.getBaseRoute()}/reportes`]);
  }

  get alertasComerciales(): { icon: string; title: string; detail: string; tone: 'danger' | 'warn' | 'info' | 'success' }[] {
    if (this.operationalAlerts.length > 0) {
      return this.operationalAlerts;
    }
    const items: { icon: string; title: string; detail: string; tone: 'danger' | 'warn' | 'info' | 'success' }[] = [];

    if (this.currentSales <= 0) {
      items.push({ icon: 'point_of_sale', title: 'Sin ventas registradas', detail: 'No hay ventas en el período actual.', tone: 'warn' });
    }

    if (this.cumplimiento < 50) {
      items.push({ icon: 'target', title: 'Meta por debajo de lo esperado', detail: `Cumplimiento actual: ${this.cumplimiento.toFixed(1)}%`, tone: 'danger' });
    }

    if (items.length === 0) {
      items.push({ icon: 'check_circle', title: 'Sin alertas críticas', detail: 'La operación comercial se ve estable en este período.', tone: 'success' });
    }

    return items;
  }

  ngAfterViewInit(): void {
    this.viewReady = true;
    this.scheduleChartsRender();
  }

  ngOnDestroy(): void {
    this.dataSub?.unsubscribe();
    this.sucursalSub?.unsubscribe();
    this.wsSubs.forEach(s => s.unsubscribe());
    if (this.refreshTimer) clearTimeout(this.refreshTimer);
    if (this.chartFrame !== null) cancelAnimationFrame(this.chartFrame);
    this.destroyAllCharts();
  }

  private refreshLive(): void {
    if (this.refreshTimer) clearTimeout(this.refreshTimer);
    this.refreshTimer = setTimeout(() => {
      this.loadData(this.selectedPeriod, this.usingCustomRange ? this.fechaInicioModel : undefined, this.usingCustomRange ? this.fechaFinModel : undefined, this.selectedSucursalId || undefined);
      this.cargarVendedores();
    }, 600);
  }

  // ==================== DATA FLOW ====================

  private loadData(period: string, desde?: string, hasta?: string, sucursalId?: string): void {
    this.isLoading = true;
    this.cdr.markForCheck();
    this.dataSub?.unsubscribe();
    this.dataSub = this.dashboardService.getDashboardData(period, desde, hasta, sucursalId).subscribe({
      next: (state) => this.onDataReceived(state),
      error: (err) => { console.error('Dashboard load error:', err); this.isLoading = false; this.cdr.markForCheck(); }
    });
  }

  private onDataReceived(state: DashboardState): void {
    try {
      this.trendData = state.trendData;
      this.prevTrendData = state.prevTrendData || [];
      this.topClientes = state.topClientes;
      this.topProductsVolumen = state.topProductsVolumen;
      this.topProductsGanancia = state.topProductsGanancia;
      this.topProveedoresVolumen = state.topProveedoresVolumen;
      this.topProveedoresGanancia = state.topProveedoresGanancia;
      this.rentabilidadMarcas = state.rentabilidadMarcas || [];
      this.operationalAlerts = state.operationalAlerts || [];
      this.criticalProducts = state.criticalProducts || [];
      this.noRotationProducts = state.noRotationProducts || [];
      this.inventoryValuation = state.inventoryValuation || { cost: 0, sale: 0 };
      this.reorderSummary = state.reorderSummary || { items: 0, estimatedCost: 0 };
      this.paymentSummary = state.paymentSummary || [];
      this.cashStatus = state.cashStatus || { abierta: false, efectivoEsperado: 0, ingresosEfectivo: 0, totalVentas: 0 };
      this.recentEvents = state.recentEvents || [];
      this.branchPerformance = state.branchPerformance || [];

      this.heroValue = state.gananciaActual || 0;
      // El badge del hero acompaña al título "Ventas del Período": refleja la variación de ventas.
      this.heroGrowth = state.variationPercent || 0;

      const ventas = state.kpiCards[0]?.value || 0;
      const ganancia = state.kpiCards[1]?.value || 0;
      const tickets = state.currentTickets ?? state.kpiCards[2]?.value ?? 0;
      const prevTickets = state.prevTickets ?? 0;
      const prevAvgTicket = prevTickets > 0 ? (state.prevSales || 0) / prevTickets : 0;

      this.miniKpis[0].value = `Bs ${ventas.toLocaleString()}`;
      this.miniKpis[0].change = state.kpiCards[0]?.change || 0;
      this.miniKpis[0].isPositive = state.kpiCards[0]?.isPositive ?? true;

      this.miniKpis[1].value = `Bs ${ganancia.toLocaleString()}`;
      this.miniKpis[1].change = state.kpiCards[1]?.change || 0;
      this.miniKpis[1].isPositive = state.kpiCards[1]?.isPositive ?? true;

      this.miniKpis[2].value = `${tickets}`;
      this.miniKpis[2].change = state.kpiCards[2]?.change || 0;
      this.miniKpis[2].isPositive = state.kpiCards[2]?.isPositive ?? true;

      const ticketProm = tickets > 0 ? ventas / tickets : 0;
      this.miniKpis[3].value = `Bs ${ticketProm.toFixed(1)}`;
      this.miniKpis[3].change = prevAvgTicket > 0 ? Math.round(((ticketProm - prevAvgTicket) / prevAvgTicket) * 1000) / 10 : 0;
      this.miniKpis[3].isPositive = ticketProm >= prevAvgTicket;

      this.buildSparklinesData();

      this.prevSales = state.prevSales;
      this.currentSales = state.currentSales;
      this.variationPercent = state.variationPercent;
      this.buildVariationSeries();

      this.gananciaActual = state.gananciaActual;
      this.metaGanancia = state.metaGanancia;
      this.cumplimiento = state.cumplimiento;

      this.sixMonthData = state.sixMonthData;
      this.sixMonthLabels = state.sixMonthLabels?.length === 6
        ? state.sixMonthLabels
        : this.computeSixMonthLabels();

    } catch (e) {
      console.error('onDataReceived error:', e);
    } finally {
      this.isLoading = false;
      this.cdr.detectChanges();
      this.scheduleChartsRender();
    }
  }

  // ==================== CHART METHODS ====================

  private ensureChartsReady(): void {
    if (this.sparklineCharts.length < this.miniKpis.length) this.initSparklines();
    if (!this.variationChartInstance) this.initVariationChart();
    if (!this.historyChartInstance) this.initHistoryChart();
    if (!this.branchesChartInstance) this.initBranchesChart();
  }

  /** Ejes coherentes con el tema oscuro del dashboard. */
  private themedScales(): any {
    const { grid, ticks } = this.chartAxisColors();
    return {
      y: { beginAtZero: true, grid: { color: grid }, ticks: { color: ticks, font: { size: 11 } } },
      x: { grid: { display: false }, ticks: { color: ticks, font: { size: 11 } } },
    };
  }

  private scheduleChartsRender(): void {
    if (!this.viewReady) return;
    if (this.chartFrame !== null) cancelAnimationFrame(this.chartFrame);
    this.chartFrame = requestAnimationFrame(() => {
      this.chartFrame = null;
      try {
        this.ensureChartsReady();
        this.updateAllCharts();
        this.resizeAllCharts();
      } catch (e) {
        console.error('Chart render error:', e);
      }
    });
  }

  private resizeAllCharts(): void {
    this.sparklineCharts.forEach(chart => chart.resize());
    this.variationChartInstance?.resize();
    this.historyChartInstance?.resize();
    this.branchesChartInstance?.resize();
  }

  private updateAllCharts(): void {
    this.sparklineCharts.forEach((chart, i) => {
      const data = this.sparklinesData[i] || [];
      chart.data.labels = data.map((_, idx) => String(idx + 1));
      chart.data.datasets[0].data = data;
      chart.update('none');
    });
    if (this.variationChartInstance) {
      this.variationChartInstance.data.labels = this.variationLabels;
      this.variationChartInstance.data.datasets[0].data = this.prevMonthTrend;
      this.variationChartInstance.data.datasets[1].data = this.currentMonthTrend;
      this.variationChartInstance.update('none');
    }
    if (this.historyChartInstance) {
      this.historyChartInstance.data.labels = this.sixMonthLabels;
      this.historyChartInstance.data.datasets[0].data = this.sixMonthData;
      this.historyChartInstance.update('none');
    }
    if (this.branchesChartInstance) {
      this.branchesChartInstance.data.labels = this.branchPerformance.map(b => b.sucursalNombre);
      this.branchesChartInstance.data.datasets[0].data = this.branchPerformance.map(b => b.ventas);
      this.branchesChartInstance.data.datasets[1].data = this.branchPerformance.map(b => b.ganancia);
      this.branchesChartInstance.update('none');
    }
  }

  private destroyAllCharts(): void {
    this.sparklineCharts.forEach(c => c.destroy());
    this.sparklineCharts = [];
    this.variationChartInstance?.destroy();
    this.historyChartInstance?.destroy();
    this.branchesChartInstance?.destroy();
  }

  private safeGetCanvas(id: string): CanvasRenderingContext2D | null {
    const canvas = document.getElementById(id) as HTMLCanvasElement | null;
    if (!canvas) { console.warn(`Canvas #${id} not found`); return null; }
    return canvas.getContext('2d');
  }

  private initSparklines(): void {
    this.sparklineCharts.forEach(c => c.destroy());
    this.sparklineCharts = [];
    for (let i = 1; i <= this.miniKpis.length; i++) {
      const ctx = this.safeGetCanvas(`spark${i}`);
      if (!ctx) continue;
      const data = this.sparklinesData[i - 1] || [];
      const chart = new Chart(ctx, {
        type: 'line',
        data: { labels: data.map(() => ''), datasets: [{ data, borderColor: '#FD7B41', backgroundColor: 'transparent', borderWidth: 1.5, tension: 0.4, pointRadius: 0, fill: false }] },
        options: { responsive: true, maintainAspectRatio: false, plugins: { legend: { display: false }, tooltip: { enabled: false } }, scales: { x: { display: false }, y: { display: false } }, elements: { point: { radius: 0 } } }
      });
      this.sparklineCharts.push(chart);
    }
  }

  private buildSparklinesData(): void {
    // Cada sparkline es la evolución del período actual del KPI que acompaña.
    this.sparklinesData = [
      this.trendData.map(d => d.sales),
      this.trendData.map(d => d.ganancia),
      this.trendData.map(d => d.tickets ?? 0),
      this.trendData.map(d => ((d.tickets ?? 0) > 0 ? d.sales / (d.tickets as number) : 0)),
    ].map(series => series.length ? [...series] : [0]);
  }

  private buildVariationSeries(): void {
    this.prevMonthTrend = this.prevTrendData.map(d => d.sales);
    this.currentMonthTrend = this.trendData.map(d => d.sales);

    const maxLen = Math.max(this.prevMonthTrend.length, this.currentMonthTrend.length);
    this.variationLabels = Array.from({ length: maxLen }, (_, i) =>
      this.trendData[i]?.day || this.prevTrendData[i]?.day || String(i + 1)
    );
  }

  private initVariationChart(): void {
    if (this.variationChartInstance) this.variationChartInstance.destroy();
    const ctx = this.safeGetCanvas('varMesChart');
    if (!ctx) return;
    this.variationChartInstance = new Chart(ctx, {
      type: 'line',
      data: {
        labels: this.variationLabels,
        datasets: [
          { label: 'Período anterior', data: this.prevMonthTrend, borderColor: '#9CA3AF', backgroundColor: 'transparent', borderWidth: 2, borderDash: [5, 5], tension: 0.4, pointRadius: 3, pointBackgroundColor: '#9CA3AF', fill: false },
          { label: 'Período actual', data: this.currentMonthTrend, borderColor: '#FD7B41', backgroundColor: 'transparent', borderWidth: 2.5, tension: 0.4, pointRadius: 4, pointBackgroundColor: '#FD7B41', pointBorderColor: '#FFFFFF', pointBorderWidth: 2, fill: false }
        ]
      },
      options: {
        responsive: true, maintainAspectRatio: false,
        plugins: { legend: { position: 'bottom', labels: { usePointStyle: true, padding: 16, color: this.chartAxisColors().ticks, font: { size: 11 } } } },
        scales: this.themedScales()
      }
    });
  }

  private initHistoryChart(): void {
    if (this.historyChartInstance) this.historyChartInstance.destroy();
    const ctx = this.safeGetCanvas('histChart');
    if (!ctx) return;
    this.historyChartInstance = new Chart(ctx, {
      type: 'line',
      data: {
        labels: this.sixMonthLabels,
        datasets: [{ label: 'Ventas', data: this.sixMonthData, borderColor: '#FD7B41', backgroundColor: 'rgba(253, 123, 65, 0.08)', borderWidth: 2.5, tension: 0, pointRadius: 6, pointBackgroundColor: '#FD7B41', pointBorderColor: '#FFFFFF', pointBorderWidth: 2, fill: true }]
      },
      options: { responsive: true, maintainAspectRatio: false, plugins: { legend: { display: false } }, scales: this.themedScales() }
    });
  }

  private initBranchesChart(): void {
    if (this.branchesChartInstance) this.branchesChartInstance.destroy();
    const ctx = this.safeGetCanvas('branchesChart');
    if (!ctx) return;
    this.branchesChartInstance = new Chart(ctx, {
      type: 'bar',
      data: {
        labels: this.branchPerformance.map(b => b.sucursalNombre),
        datasets: [
          { label: 'Ventas', data: this.branchPerformance.map(b => b.ventas), backgroundColor: '#FD7B41', borderRadius: 8, maxBarThickness: 26 },
          { label: 'Ganancia', data: this.branchPerformance.map(b => b.ganancia), backgroundColor: '#10B981', borderRadius: 8, maxBarThickness: 26 },
        ]
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        plugins: {
          legend: { position: 'bottom', labels: { usePointStyle: true, padding: 14, color: this.chartAxisColors().ticks, font: { size: 11 } } }
        },
        scales: this.themedScales()
      }
    });
  }
}
