import { Injectable, inject } from '@angular/core';
import { HttpClient, HttpParams } from '@angular/common/http';
import { Observable } from 'rxjs';
import { KPICard, TrendData, ClientData, DoughnutData, RankingItem, ProductRanking, ProveedorRanking, DashboardAlert, CriticalProduct, NoRotationProduct, CashStatus, RecentEvent, BranchPerformance, VendedoresReportResponse } from './dashboard.models';

export interface DashboardState {
  kpiCards: KPICard[];
  trendData: TrendData[];
  prevTrendData?: TrendData[];
  prevTickets?: number;
  currentTickets?: number;
  topClientes: ClientData[];
  doughnutData: DoughnutData;
  marginPercent: number;
  topProveedores: RankingItem[];
  topProductsVolumen: ProductRanking[];
  topProductsGanancia: ProductRanking[];
  topProveedoresVolumen: ProveedorRanking[];
  topProveedoresGanancia: ProveedorRanking[];
  prevSales: number;
  currentSales: number;
  variationPercent: number;
  gananciaActual: number;
  gananciaActualRaw?: number;
  ventasPreparados?: number;
  ventasEstante?: number;
  gananciaPreparadosEst?: number;
  gananciaEstante?: number;
  penalizacionPreparadosPct?: number;
  metaGanancia: number;
  cumplimiento: number;
  sixMonthData: number[];
  operationalAlerts: DashboardAlert[];
  criticalProducts: CriticalProduct[];
  noRotationProducts: NoRotationProduct[];
  cashStatus: CashStatus;
  recentEvents: RecentEvent[];
  branchPerformance: BranchPerformance[];
}

@Injectable({ providedIn: 'root' })
export class DashboardService {
  private http = inject(HttpClient);
  private apiUrl = '/dashboard';
  private inventoryApi = '/inventory';

  getDashboardData(period: string, desde?: string, hasta?: string, sucursalId?: string): Observable<DashboardState> {
    let params = new HttpParams().set('period', period);
    if (desde) params = params.set('desde', desde);
    if (hasta) params = params.set('hasta', hasta);
    if (sucursalId) params = params.set('sucursal_id', sucursalId);
    return this.http.get<DashboardState>(this.apiUrl, { params });
  }

  guardarMeta(sucursalId: string, metaGanancia: number): Observable<void> {
    return this.http.put<void>(`${this.inventoryApi}/sucursales/${sucursalId}`, { meta_ganancia: metaGanancia });
  }

  guardarPenalizacionPreparados(sucursalId: string, penalizacionPct: number): Observable<void> {
    return this.http.put<void>(`${this.inventoryApi}/sucursales/${sucursalId}`, { penalizacion_preparados_pct: penalizacionPct });
  }

  getVendedoresReport(desde: string, hasta: string, sucursalId?: string): Observable<VendedoresReportResponse> {
    let params = new HttpParams().set('desde', desde).set('hasta', hasta).set('top_n', '20');
    if (sucursalId) params = params.set('sucursal_id', sucursalId);
    return this.http.get<VendedoresReportResponse>('/reports/vendedores', { params });
  }
}
