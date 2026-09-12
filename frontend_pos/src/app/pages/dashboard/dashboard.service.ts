import { Injectable, inject } from '@angular/core';
import { HttpClient, HttpParams } from '@angular/common/http';
import { Observable } from 'rxjs';
import { KPICard, TrendData, ClientData, RankingItem, ProductRanking, ProveedorRanking, DashboardAlert, CriticalProduct, NoRotationProduct, CashStatus, RecentEvent, BranchPerformance, VendedoresReportResponse } from './dashboard.models';

export interface DashboardState {
  kpiCards: KPICard[];
  trendData: TrendData[];
  prevTrendData?: TrendData[];
  prevTickets?: number;
  currentTickets?: number;
  topClientes: ClientData[];
  marginPercent: number;
  topProveedores: RankingItem[];
  topProductsVolumen: ProductRanking[];
  topProductsGanancia: ProductRanking[];
  topProveedoresVolumen: ProveedorRanking[];
  topProveedoresGanancia: ProveedorRanking[];
  rentabilidadMarcas: { name: string; ventas: number; ganancia: number; margen: number; percentage: number }[];
  prevSales: number;
  currentSales: number;
  variationPercent: number;
  gananciaActual: number;
  metaGanancia: number;
  cumplimiento: number;
  sixMonthData: number[];
  sixMonthLabels?: string[];
  operationalAlerts: DashboardAlert[];
  criticalProducts: CriticalProduct[];
  noRotationProducts: NoRotationProduct[];
  inventoryValuation: { cost: number; sale: number };
  reorderSummary: { items: number; estimatedCost: number };
  paymentSummary: { method: string; total: number }[];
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

  getVendedoresReport(
    range: { period?: string; desde?: string; hasta?: string },
    sucursalId?: string,
  ): Observable<VendedoresReportResponse> {
    let params = new HttpParams().set('top_n', '20');
    if (range.period) {
      params = params.set('period', range.period);
    } else if (range.desde && range.hasta) {
      params = params.set('desde', range.desde).set('hasta', range.hasta);
    }
    if (sucursalId) params = params.set('sucursal_id', sucursalId);
    return this.http.get<VendedoresReportResponse>('/reports/vendedores', { params });
  }
}
