import { Component, OnInit, OnDestroy, AfterViewInit, ChangeDetectorRef, inject } from '@angular/core';
import { CommonModule } from '@angular/common';
import { FormsModule } from '@angular/forms';
import { MatIconModule } from '@angular/material/icon';
import { MatButtonToggleModule } from '@angular/material/button-toggle';
import { MatProgressSpinnerModule } from '@angular/material/progress-spinner';
import { Router } from '@angular/router';
import { Chart, registerables } from 'chart.js';
import { Subscription } from 'rxjs';
import { DashboardService, DashboardState } from './dashboard.service';
import { TrendData, ClientData, DoughnutData, RankingItem, ProductRanking, ProveedorRanking, DashboardAlert, CriticalProduct, NoRotationProduct, CashStatus, RecentEvent, BranchPerformance, VendedorRendimiento } from './dashboard.models';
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
  styleUrls: ['./dashboard.component.scss']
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

  private mainChartInstance: Chart | null = null;
  private sparklineCharts: Chart[] = [];
  private variationChartInstance: Chart | null = null;
  private historyChartInstance: Chart | null = null;
  private categoryChartInstance: Chart | null = null;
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
  doughnutData: DoughnutData = { estante: { value: 0, percent: 0 }, preparados: { value: 0, percent: 0 } };
  topProveedores: RankingItem[] = [];
  topProductsVolumen: ProductRanking[] = [];
  topProductsGanancia: ProductRanking[] = [];
  topProveedoresVolumen: ProveedorRanking[] = [];
  topProveedoresGanancia: ProveedorRanking[] = [];
  operationalAlerts: DashboardAlert[] = [];
  criticalProducts: CriticalProduct[] = [];
  noRotationProducts: NoRotationProduct[] = [];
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
    { icon: 'palette', title: 'PREPARADOS', value: '0', change: 0, isPositive: true },
  ];

  sparklinesData: number[][] = [[], [], [], [], []];

  prevSales = 0;
  currentSales = 0;
  variationPercent = 0;
  variationLabels: string[] = [];
  prevMonthTrend: number[] = [];
  currentMonthTrend: number[] = [];

  gananciaActual = 0;
  gananciaActualRaw = 0;
  metaGanancia = 10000;
  cumplimiento = 0;

  ventasPreparados = 0;
  ventasEstante = 0;
  gananciaPreparadosEst = 0;
  gananciaEstante = 0;
  penalizacionPreparadosPct = 30;

  sixMonthLabels = ['Ene', 'Feb', 'Mar', 'Abr', 'May', 'Jun'];
  sixMonthData: number[] = [];

  editandoMeta = false;
  metaInputValue = 0;

  editandoPenal = false;
  penalInputValue = 30;

  ngOnInit(): void {
    const today = new Date();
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
      },
      error: () => this.sucursales = [],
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
      this.loadData(value);
      this.cargarVendedores();
    }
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
    const hoy = new Date();
    let desde: Date;
    if (this.usingCustomRange) {
      desde = new Date(this.fechaInicioModel + 'T00:00:00');
    } else {
      switch (this.selectedPeriod) {
        case 'today': desde = hoy; break;
        case 'week': {
          const dow = hoy.getDay();
          const lunesOffset = dow === 0 ? 6 : dow - 1;
          desde = new Date(hoy);
          desde.setDate(hoy.getDate() - lunesOffset);
          break;
        }
        case 'month': desde = new Date(hoy.getFullYear(), hoy.getMonth(), 1); break;
        case 'year': desde = new Date(hoy.getFullYear(), 0, 1); break;
        default: desde = new Date(hoy.getFullYear(), hoy.getMonth(), 1);
      }
    }
    const hasta = this.usingCustomRange ? this.fechaFinModel : this.formatDate(hoy);
    const desdeStr = this.formatDate(desde);

    this.dashboardService.getVendedoresReport(desdeStr, hasta, this.selectedSucursalId || undefined).subscribe({
      next: (res) => {
        this.vendedores = res.rows || [];
        this.vendedoresTotalVentas = this.vendedores.reduce((sum, v) => sum + v.ventas_bs, 0);
      },
      error: () => { this.vendedores = []; this.vendedoresTotalVentas = 0; }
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

  iniciarEditarPenal(): void {
    if (!this.puedeEditarConfiguracionSucursal()) return;
    this.penalInputValue = this.penalizacionPreparadosPct;
    this.editandoPenal = true;
  }

  guardarPenal(): void {
    const sucursalId = this.selectedSucursalId || this.sucursalContext.id;
    if (!sucursalId) return;
    const v = Math.max(0, Math.min(100, this.penalInputValue));
    this.editandoPenal = false;
    this.dashboardService.guardarPenalizacionPreparados(sucursalId, v).subscribe({
      next: () => this.loadData(this.selectedPeriod, this.usingCustomRange ? this.fechaInicioModel : undefined, this.usingCustomRange ? this.fechaFinModel : undefined, this.selectedSucursalId || undefined),
      error: (err) => console.error('Error guardando penalizacion:', err),
    });
  }

  cancelarEditarPenal(): void {
    this.editandoPenal = false;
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

  goToCaja(): void {
    this.router.navigate([`${this.getBaseRoute()}/caja`], { queryParams: { tab: 'operaciones' } });
  }

  goToRecentEvents(): void {
    this.router.navigate([`${this.getBaseRoute()}/historial-ventas`], { queryParams: { period: 'today' } });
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

    if (this.penalizacionPreparadosPct > 45) {
      items.push({ icon: 'palette', title: 'Penalización de preparados alta', detail: `Ajuste actual: ${this.penalizacionPreparadosPct.toFixed(1)}%`, tone: 'warn' });
    }

    if (this.ventasPreparados > this.ventasEstante && this.currentSales > 0) {
      items.push({ icon: 'compare_arrows', title: 'Predominan preparados', detail: 'Las ventas de preparados superan a las de estante.', tone: 'info' });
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
      this.doughnutData = state.doughnutData;
      this.topProveedores = state.topProveedores;
      this.topProductsVolumen = state.topProductsVolumen;
      this.topProductsGanancia = state.topProductsGanancia;
      this.topProveedoresVolumen = state.topProveedoresVolumen;
      this.topProveedoresGanancia = state.topProveedoresGanancia;
      this.operationalAlerts = state.operationalAlerts || [];
      this.criticalProducts = state.criticalProducts || [];
      this.noRotationProducts = state.noRotationProducts || [];
      this.cashStatus = state.cashStatus || { abierta: false, efectivoEsperado: 0, ingresosEfectivo: 0, totalVentas: 0 };
      this.recentEvents = state.recentEvents || [];
      this.branchPerformance = state.branchPerformance || [];

      this.heroValue = state.gananciaActual || 0;
      this.heroGrowth = state.kpiCards[1]?.change || 0;

      const ventas = state.kpiCards[0]?.value || 0;
      const ganancia = state.kpiCards[1]?.value || 0;
      const tickets = state.currentTickets ?? state.kpiCards[2]?.value ?? 0;
      const preparados = state.kpiCards[3]?.value || 0;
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

      this.miniKpis[4].value = `${preparados}`;
      this.miniKpis[4].change = state.kpiCards[3]?.change || 0;
      this.miniKpis[4].isPositive = state.kpiCards[3]?.isPositive ?? true;

      this.buildSparklinesData();

      this.prevSales = state.prevSales;
      this.currentSales = state.currentSales;
      this.variationPercent = state.variationPercent;
      this.buildVariationSeries();

      this.gananciaActual = state.gananciaActual;
      this.gananciaActualRaw = state.gananciaActualRaw ?? 0;
      this.metaGanancia = state.metaGanancia;
      this.cumplimiento = state.cumplimiento;

      this.ventasPreparados = state.ventasPreparados ?? 0;
      this.ventasEstante = state.ventasEstante ?? 0;
      this.gananciaPreparadosEst = state.gananciaPreparadosEst ?? 0;
      this.gananciaEstante = state.gananciaEstante ?? 0;
      this.penalizacionPreparadosPct = state.penalizacionPreparadosPct ?? 30;

      this.sixMonthData = state.sixMonthData;

    } catch (e) {
      console.error('onDataReceived error:', e);
    } finally {
      this.isLoading = false;
      this.cdr.detectChanges();
      this.scheduleChartsRender();
    }
  }

  // ==================== CHART METHODS ====================

  private initAllCharts(): void {
    const inits = [this.initMainChart, this.initSparklines, this.initVariationChart, this.initHistoryChart, this.initCategoryChart, this.initBranchesChart];
    for (const fn of inits) {
      try { fn.call(this); } catch (e) { console.error('Chart error:', e); }
    }
  }

  private ensureChartsReady(): void {
    if (!this.mainChartInstance) this.initMainChart();
    if (this.sparklineCharts.length < this.miniKpis.length) this.initSparklines();
    if (!this.variationChartInstance) this.initVariationChart();
    if (!this.historyChartInstance) this.initHistoryChart();
    if (!this.categoryChartInstance) this.initCategoryChart();
    if (!this.branchesChartInstance) this.initBranchesChart();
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
    this.mainChartInstance?.resize();
    this.sparklineCharts.forEach(chart => chart.resize());
    this.variationChartInstance?.resize();
    this.historyChartInstance?.resize();
    this.categoryChartInstance?.resize();
    this.branchesChartInstance?.resize();
  }

  private updateAllCharts(): void {
    if (this.mainChartInstance) {
      this.mainChartInstance.data.labels = this.trendData.map(d => d.day);
      this.mainChartInstance.data.datasets[0].data = this.trendData.map(d => d.sales);
      this.mainChartInstance.update('none');
    }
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
      this.historyChartInstance.data.datasets[0].data = this.sixMonthData;
      this.historyChartInstance.update('none');
    }
    if (this.categoryChartInstance) {
      this.categoryChartInstance.data.datasets[0].data = [
        this.doughnutData.estante.value,
        this.doughnutData.preparados.value
      ];
      this.categoryChartInstance.update('none');
    }
    if (this.branchesChartInstance) {
      this.branchesChartInstance.data.labels = this.branchPerformance.map(b => b.sucursalNombre);
      this.branchesChartInstance.data.datasets[0].data = this.branchPerformance.map(b => b.ventas);
      this.branchesChartInstance.data.datasets[1].data = this.branchPerformance.map(b => b.ganancia);
      this.branchesChartInstance.update('none');
    }
  }

  private destroyAllCharts(): void {
    this.mainChartInstance?.destroy();
    this.sparklineCharts.forEach(c => c.destroy());
    this.sparklineCharts = [];
    this.variationChartInstance?.destroy();
    this.historyChartInstance?.destroy();
    this.categoryChartInstance?.destroy();
    this.branchesChartInstance?.destroy();
  }

  private safeGetCanvas(id: string): CanvasRenderingContext2D | null {
    const canvas = document.getElementById(id) as HTMLCanvasElement | null;
    if (!canvas) { console.warn(`Canvas #${id} not found`); return null; }
    return canvas.getContext('2d');
  }

  private initMainChart(): void {
    if (this.mainChartInstance) this.mainChartInstance.destroy();
    const ctx = this.safeGetCanvas('mainEvolChart');
    if (!ctx) return;
    this.mainChartInstance = new Chart(ctx, {
      type: 'line',
      data: { labels: this.trendData.map(d => d.day), datasets: [{ label: 'Ventas', data: this.trendData.map(d => d.sales), borderColor: '#E8000E', backgroundColor: 'transparent', borderWidth: 2.5, tension: 0.4, pointRadius: 4, pointBackgroundColor: '#E8000E', pointBorderColor: '#FFFFFF', pointBorderWidth: 2, fill: false }] },
      options: { responsive: true, maintainAspectRatio: false, plugins: { legend: { display: false } }, scales: { y: { beginAtZero: true, grid: { color: 'rgba(0,0,0,0.05)' }, ticks: { font: { size: 11 } } }, x: { grid: { display: false }, ticks: { font: { size: 11 } } } } }
    });
  }

  private initSparklines(): void {
    this.sparklineCharts.forEach(c => c.destroy());
    this.sparklineCharts = [];
    for (let i = 1; i <= 5; i++) {
      const ctx = this.safeGetCanvas(`spark${i}`);
      if (!ctx) continue;
      const data = this.sparklinesData[i - 1] || [];
      const chart = new Chart(ctx, {
        type: 'line',
        data: { labels: data.map(() => ''), datasets: [{ data, borderColor: '#E8000E', backgroundColor: 'transparent', borderWidth: 1.5, tension: 0.4, pointRadius: 0, fill: false }] },
        options: { responsive: true, maintainAspectRatio: false, plugins: { legend: { display: false }, tooltip: { enabled: false } }, scales: { x: { display: false }, y: { display: false } }, elements: { point: { radius: 0 } } }
      });
      this.sparklineCharts.push(chart);
    }
  }

  private buildSparklinesData(): void {
    this.sparklinesData = [
      this.trendData.map(d => d.sales),
      this.trendData.map(d => d.ganancia),
      this.sixMonthData,
      this.topClientes.map(c => c.volumen),
      this.branchPerformance.map(b => b.ventas),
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
          { label: 'Mes Anterior', data: this.prevMonthTrend, borderColor: '#9CA3AF', backgroundColor: 'transparent', borderWidth: 2, borderDash: [5, 5], tension: 0.4, pointRadius: 3, pointBackgroundColor: '#9CA3AF', fill: false },
          { label: 'Mes Actual', data: this.currentMonthTrend, borderColor: '#E8000E', backgroundColor: 'transparent', borderWidth: 2.5, tension: 0.4, pointRadius: 4, pointBackgroundColor: '#E8000E', pointBorderColor: '#FFFFFF', pointBorderWidth: 2, fill: false }
        ]
      },
      options: {
        responsive: true, maintainAspectRatio: false,
        plugins: { legend: { position: 'bottom', labels: { usePointStyle: true, padding: 16, font: { size: 11 } } } },
        scales: { y: { beginAtZero: true, grid: { color: 'rgba(0,0,0,0.05)' }, ticks: { font: { size: 11 } } }, x: { grid: { display: false }, ticks: { font: { size: 11 } } } }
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
        datasets: [{ label: 'Ventas', data: this.sixMonthData, borderColor: '#E8000E', backgroundColor: 'rgba(232,0,14,0.06)', borderWidth: 2.5, tension: 0, pointRadius: 6, pointBackgroundColor: '#E8000E', pointBorderColor: '#FFFFFF', pointBorderWidth: 2, fill: true }]
      },
      options: { responsive: true, maintainAspectRatio: false, plugins: { legend: { display: false } }, scales: { y: { beginAtZero: true, grid: { color: 'rgba(0,0,0,0.05)' }, ticks: { font: { size: 11 } } }, x: { grid: { display: false }, ticks: { font: { size: 11 } } } } }
    });
  }

  private initCategoryChart(): void {
    if (this.categoryChartInstance) this.categoryChartInstance.destroy();
    const ctx = this.safeGetCanvas('catChart');
    if (!ctx) return;
    this.categoryChartInstance = new Chart(ctx, {
      type: 'doughnut',
      data: {
        labels: ['Ventas de Estante', 'Preparados / Matizados'],
        datasets: [{ data: [this.doughnutData.estante.value, this.doughnutData.preparados.value], backgroundColor: ['#E8000E', '#4B5563'], borderWidth: 0 }]
      },
      options: {
        responsive: true, maintainAspectRatio: false, cutout: '65%',
        plugins: {
          legend: { position: 'bottom', labels: { padding: 16, usePointStyle: true, font: { size: 11 } } },
          tooltip: {
            callbacks: {
              label: (context) => {
                const label = context.label || '';
                const value = context.parsed;
                const total = (context.dataset.data as number[]).reduce((a, b) => a + b, 0);
                return `${label}: Bs ${value.toLocaleString()} (${total > 0 ? ((value / total) * 100).toFixed(1) : '0'}%)`;
              }
            }
          }
        }
      }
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
          { label: 'Ventas', data: this.branchPerformance.map(b => b.ventas), backgroundColor: '#E8000E', borderRadius: 8, maxBarThickness: 26 },
          { label: 'Ganancia', data: this.branchPerformance.map(b => b.ganancia), backgroundColor: '#10B981', borderRadius: 8, maxBarThickness: 26 },
        ]
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        plugins: {
          legend: { position: 'bottom', labels: { usePointStyle: true, padding: 14, font: { size: 11 } } }
        },
        scales: {
          x: { grid: { display: false }, ticks: { font: { size: 11 } } },
          y: { beginAtZero: true, grid: { color: 'rgba(0,0,0,0.05)' }, ticks: { font: { size: 11 } } }
        }
      }
    });
  }
}
