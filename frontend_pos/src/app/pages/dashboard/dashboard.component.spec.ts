import { TestBed } from '@angular/core/testing';
import { provideHttpClient } from '@angular/common/http';
import { provideHttpClientTesting } from '@angular/common/http/testing';
import { of } from 'rxjs';
import { DashboardComponent } from './dashboard.component';
import { DashboardService, DashboardState } from './dashboard.service';

function buildMockState(overrides?: Partial<DashboardState>): DashboardState {
  return {
    kpiCards: [
      { label: 'Ventas totales', value: 24580, change: 12.5, isPositive: true, icon: 'trending_up', currency: true },
      { label: 'Ganancia real neto', value: 8420, change: 8.3, isPositive: true, icon: 'trending_up', currency: true, subtext: 'Margen: 34%' },
      { label: 'Notas de venta', value: 342, change: 5.2, isPositive: true, icon: 'receipt_long', currency: false },
      { label: 'Preparados realizados', value: 86, change: 3.1, isPositive: false, icon: 'palette', currency: false },
    ],
    trendData: [
      { day: 'Sem 1', sales: 5800, ganancia: 2000 },
      { day: 'Sem 2', sales: 6200, ganancia: 2100 },
      { day: 'Sem 3', sales: 6500, ganancia: 2200 },
      { day: 'Sem 4', sales: 6080, ganancia: 2120 },
    ],
    topClientes: [
      { position: 1, name: 'Taller Pintura El Dorado', notasVenta: 47, volumen: 6240, percentage: 25.4, color: 'warn' },
    ],
    doughnutData: { estante: { value: 14748, percent: 60 }, preparados: { value: 9832, percent: 40 } },
    marginPercent: 34,
    topProveedores: [
      { name: 'Pinturas Monopol', percentage: 35 },
      { name: 'Sinteplast', percentage: 25 },
    ],
    topProductsVolumen: [
      { name: 'Látex Blanco 20L', unidades: 342, ganancia: 12450, percentage: 100 },
      { name: 'Esmalte Sintético Rojo 1L', unidades: 215, ganancia: 8320, percentage: 63 },
    ],
    topProductsGanancia: [
      { name: 'Látex Vinílico Premium 20L', unidades: 187, ganancia: 12450, percentage: 100 },
    ],
    topProveedoresVolumen: [
      { name: 'Pinturas Monopol', volumen: 18450, ganancia: 6420, percentage: 100 },
    ],
    topProveedoresGanancia: [
      { name: 'Pinturas Monopol', volumen: 18450, ganancia: 6420, percentage: 100 },
    ],
    prevSales: 20000,
    currentSales: 24580,
    variationPercent: 22.9,
    gananciaActual: 8420,
    metaGanancia: 10000,
    cumplimiento: 84.2,
    sixMonthData: [18435, 20156, 19660, 22368, 23843, 24580],
    operationalAlerts: [],
    criticalProducts: [],
    noRotationProducts: [],
    cashStatus: { abierta: false, efectivoEsperado: 0, ingresosEfectivo: 0, totalVentas: 0 },
    recentEvents: [],
    branchPerformance: [],
    ...overrides,
  };
}

describe('DashboardComponent', () => {
  let mockService: Partial<DashboardService>;

  beforeEach(async () => {
    mockService = {
      getDashboardData: () => of(buildMockState()),
    };

    await TestBed.configureTestingModule({
      imports: [DashboardComponent],
      providers: [
        provideHttpClient(),
        provideHttpClientTesting(),
        { provide: DashboardService, useValue: mockService },
      ],
    }).compileComponents();
  });

  it('should create the component', () => {
    const fixture = TestBed.createComponent(DashboardComponent);
    const component = fixture.componentInstance;
    expect(component).toBeTruthy();
  });

  it('should start with isLoading true', () => {
    const fixture = TestBed.createComponent(DashboardComponent);
    const component = fixture.componentInstance;
    expect(component.isLoading).toBe(true);
  });

  it('should load data on init and set isLoading false', () => {
    const fixture = TestBed.createComponent(DashboardComponent);
    const component = fixture.componentInstance;
    fixture.detectChanges();

    expect(component.isLoading).toBe(false);
    expect(component.heroValue).toBe(8420);
    expect(component.heroGrowth).toBe(8.3);
    expect(component.miniKpis[0].value).toMatch(/^Bs.*24/);
    expect(component.trendData.length).toBe(4);
    expect(component.topClientes.length).toBe(1);
    expect(component.topProveedores.length).toBe(2);
    expect(component.topProductsVolumen.length).toBe(2);
    expect(component.topProductsGanancia.length).toBe(1);
    expect(component.topProveedoresVolumen.length).toBe(1);
    expect(component.topProveedoresGanancia.length).toBe(1);
    expect(component.doughnutData.estante.value).toBe(14748);
    expect(component.prevSales).toBe(20000);
    expect(component.currentSales).toBe(24580);
    expect(component.variationPercent).toBe(22.9);
    expect(component.gananciaActual).toBe(8420);
    expect(component.cumplimiento).toBe(84.2);
    expect(component.sixMonthData.length).toBe(6);
  });

  it('should render hero value in the template', () => {
    const fixture = TestBed.createComponent(DashboardComponent);
    fixture.detectChanges();

    const compiled = fixture.nativeElement as HTMLElement;
    const heroValueEl = compiled.querySelector('.ops-sales-summary .summary-box:nth-child(3) strong');
    expect(heroValueEl).toBeTruthy();
    expect(heroValueEl?.textContent).toContain('8,420');
  });

  it('should render mini-kpi grid items', () => {
    const fixture = TestBed.createComponent(DashboardComponent);
    fixture.detectChanges();

    const compiled = fixture.nativeElement as HTMLElement;
    const miniKpiEls = compiled.querySelectorAll('.mini-kpi');
    expect(miniKpiEls.length).toBe(5);
    expect(miniKpiEls[0].textContent).toContain('VENTAS');
  });

  it('should have canvas elements for charts', () => {
    const fixture = TestBed.createComponent(DashboardComponent);
    fixture.detectChanges();

    const compiled = fixture.nativeElement as HTMLElement;
    expect(compiled.querySelector('#mainEvolChart')).toBeTruthy();
    expect(compiled.querySelector('#varMesChart')).toBeTruthy();
    expect(compiled.querySelector('#histChart')).toBeTruthy();
    expect(compiled.querySelector('#catChart')).toBeTruthy();
    expect(compiled.querySelector('#spark1')).toBeTruthy();
    expect(compiled.querySelector('#spark5')).toBeTruthy();
  });

  it('should render Block 5 card titles', () => {
    const fixture = TestBed.createComponent(DashboardComponent);
    fixture.componentInstance.showAdvancedAnalysis = true;
    fixture.detectChanges();

    const compiled = fixture.nativeElement as HTMLElement;
    const blockTitles = compiled.querySelectorAll('.block-title');
    const titleTexts = Array.from(blockTitles).map(el => (el.textContent || '').replace(/\s+/g, ' ').trim());

    const rankingTitles = Array.from(compiled.querySelectorAll('.dual-ranking-title')).map(el => (el.textContent || '').replace(/\s+/g, ' ').trim());

    expect(titleTexts.some(text => text.includes('Top Productos'))).toBe(true);
    expect(rankingTitles.some(text => text.includes('Más vendidos'))).toBe(true);
    expect(rankingTitles.some(text => text.includes('Mayor ganancia'))).toBe(true);
    expect(titleTexts.some(text => text.includes('Proveedores (Más Vendidos)'))).toBe(true);
    expect(titleTexts.some(text => text.includes('Proveedores (Mayor Ganancia)'))).toBe(true);
    expect(titleTexts.some(text => text.includes('Top Proveedores'))).toBe(true);
    expect(titleTexts.some(text => text.includes('Top Clientes'))).toBe(true);
  });
});
