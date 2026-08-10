export interface KPICard {
  label: string;
  value: number;
  change: number;
  isPositive: boolean;
  icon: string;
  currency: boolean;
  subtext?: string;
}

export interface DoughnutData {
  estante: { value: number; percent: number };
  preparados: { value: number; percent: number };
}

export interface TrendData {
  day: string;
  sales: number;
  ganancia: number;
  tickets?: number;
  preparedSales?: number;
}

export interface ClientData {
  position: number;
  name: string;
  notasVenta: number;
  volumen: number;
  percentage: number;
  color: string;
}

export interface InventoryAlert {
  product: string;
  stock: number;
  min: number;
}

export interface RankingItem {
  name: string;
  percentage: number;
}

export interface ProductRanking {
  name: string;
  unidades: number;
  ganancia: number;
  percentage: number;
}

export interface ProveedorRanking {
  name: string;
  volumen: number;
  ganancia: number;
  percentage: number;
}

export interface DashboardAlert {
  icon: string;
  title: string;
  detail: string;
  tone: 'danger' | 'warn' | 'info' | 'success';
}

export interface CriticalProduct {
  producto: string;
  codigo?: string;
  stock: number;
  min: number;
  estado: 'agotado' | 'critico';
}

export interface NoRotationProduct {
  producto: string;
  codigo?: string;
  stock: number;
}

export interface CashStatus {
  abierta: boolean;
  efectivoEsperado: number;
  ingresosEfectivo: number;
  totalVentas: number;
}

export interface RecentEvent {
  tipo: string;
  titulo: string;
  detalle: string;
  fecha?: string | null;
}

export interface BranchPerformance {
  sucursalId: string;
  sucursalNombre: string;
  ventas: number;
  ganancia: number;
}

export interface VendedorRendimiento {
  vendedor_id: string;
  vendedor_nombre: string;
  tickets: number;
  ventas_bs: number;
  ganancia_bs: number;
  ticket_promedio_bs: number;
  margen_pct: number;
}

export interface VendedoresReportResponse {
  desde: string;
  hasta: string;
  rows: VendedorRendimiento[];
}
