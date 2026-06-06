import { TestBed } from '@angular/core/testing';
import { provideHttpClient } from '@angular/common/http';
import { provideHttpClientTesting, HttpTestingController } from '@angular/common/http/testing';
import { DashboardService } from './dashboard.service';

describe('DashboardService', () => {
  let service: DashboardService;
  let httpTesting: HttpTestingController;

  beforeEach(() => {
    TestBed.configureTestingModule({
      providers: [
        provideHttpClient(),
        provideHttpClientTesting(),
      ]
    });
    service = TestBed.inject(DashboardService);
    httpTesting = TestBed.inject(HttpTestingController);
  });

  afterEach(() => {
    httpTesting.verify();
  });

  it('should be created', () => {
    expect(service).toBeTruthy();
  });

  it('should fetch DashboardState from backend', () => {
    let state: any;
    service.getDashboardData('month').subscribe(s => state = s);
    const req = httpTesting.expectOne('/dashboard?period=month');
    expect(req.request.method).toBe('GET');
    req.flush({
      kpiCards: [],
      trendData: [],
      topClientes: [],
      doughnutData: { estante: { value: 0, percent: 0 }, preparados: { value: 0, percent: 0 } },
      marginPercent: 0,
      topProveedores: [],
      topProductsVolumen: [],
      topProductsGanancia: [],
      topProveedoresVolumen: [],
      topProveedoresGanancia: [],
      prevSales: 0,
      currentSales: 0,
      variationPercent: 0,
      gananciaActual: 0,
      metaGanancia: 0,
      cumplimiento: 0,
      sixMonthData: [],
    });
    expect(state!.kpiCards).toBeDefined();
    expect(state!.topProveedores).toBeDefined();
    expect(state!.topProductsVolumen).toBeDefined();
    expect(state!.topProveedoresVolumen).toBeDefined();
    expect(state!.prevSales).toBe(0);
    expect(state!.sixMonthData).toBeDefined();
  });

  it('should propagate HTTP errors', () => {
    let errorReceived = false;
    service.getDashboardData('week').subscribe({
      error: () => errorReceived = true
    });
    const req = httpTesting.expectOne('/dashboard?period=week');
    req.error(new ProgressEvent('Network error'));
    expect(errorReceived).toBe(true);
  });

  it('should send period param correctly', () => {
    service.getDashboardData('year').subscribe();
    const req = httpTesting.expectOne('/dashboard?period=year');
    expect(req.request.params.get('period')).toBe('year');
    req.flush({
      kpiCards: [], trendData: [], topClientes: [],
      doughnutData: { estante: { value: 0, percent: 0 }, preparados: { value: 0, percent: 0 } },
      marginPercent: 0, topProveedores: [],
      topProductsVolumen: [], topProductsGanancia: [],
      topProveedoresVolumen: [], topProveedoresGanancia: [],
      prevSales: 0, currentSales: 0, variationPercent: 0,
      gananciaActual: 0, metaGanancia: 0, cumplimiento: 0, sixMonthData: [],
    });
  });
});
