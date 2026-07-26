import { Injectable } from '@angular/core';
import { HttpClient, HttpParams } from '@angular/common/http';
import { Observable, tap } from 'rxjs';
import { CacheInvalidationService } from './cache-invalidation.service';

export interface ConsumoBaseItem {
  producto_id: string;
  cantidad_ingresada: number;
  unidad_ingreso: string;
}

export interface ConsumoBaseCreate {
  almacen_id: string;
  fecha?: string;
  items: ConsumoBaseItem[];
  nota?: string;
}

export interface ConsumoBaseResponse {
  id: string;
  producto_id: string;
  producto_codigo?: string;
  producto_nombre?: string;
  almacen_id: string;
  almacen_nombre?: string;
  usuario_nombre?: string;
  cantidad: number;
  unidad_ingreso: string;
  cantidad_ingresada: number;
  equivalencia_litros: number;
  nota?: string;
  creado_en: string;
  anulado: boolean;
  anulado_motivo?: string;
}

export interface ConsumoBulkResponse {
  exitosos: number;
  fallidos: number;
  mensajes: string[];
  detalles: ConsumoBaseResponse[];
}

export interface CuadreProductoRow {
  producto_id: string;
  producto_codigo?: string;
  producto_nombre: string;
  stock_sistema: number;
  stock_sistema_litros: number;
  pasado_maquina: number;
  pasado_maquina_litros: number;
}

export interface CuaDia {
  fecha: string;
  preparados_litros: number;
  consumo_litros: number;
}

export interface CuadreResponse {
  desde: string;
  hasta: string;
  resumen_preparados_litros: number;
  resumen_consumo_litros: number;
  diferencia_litros: number;
  cobertura_pct: number;
  stock_bodega_litros: number;
  stock_bodega_unidades: number;
  productos: CuadreProductoRow[];
  serie_diaria: CuaDia[];
}

@Injectable({
  providedIn: 'root'
})
export class CalculadoraService {
  private apiUrl = '/calculator';

  constructor(
    private http: HttpClient,
    private cacheInvalidation: CacheInvalidationService
  ) {}

  registrarConsumo(data: ConsumoBaseCreate): Observable<ConsumoBulkResponse> {
    return this.http.post<ConsumoBulkResponse>(`${this.apiUrl}/consumo-maquina`, data).pipe(
      tap(() => this.cacheInvalidation.invalidate('stock'))
    );
  }

  listarConsumos(params?: {
    almacen_id?: string;
    desde?: string;
    hasta?: string;
    incluir_anulados?: boolean;
    limit?: number;
  }): Observable<ConsumoBaseResponse[]> {
    let httpParams = new HttpParams();
    if (params?.almacen_id) httpParams = httpParams.set('almacen_id', params.almacen_id);
    if (params?.desde) httpParams = httpParams.set('desde', params.desde);
    if (params?.hasta) httpParams = httpParams.set('hasta', params.hasta);
    if (params?.incluir_anulados) httpParams = httpParams.set('incluir_anulados', 'true');
    if (params?.limit) httpParams = httpParams.set('limit', params.limit.toString());
    return this.http.get<ConsumoBaseResponse[]>(`${this.apiUrl}/consumo-maquina`, { params: httpParams });
  }

  anularConsumo(consumoId: string, motivo: string): Observable<ConsumoBaseResponse> {
    let params = new HttpParams().set('motivo', motivo);
    return this.http.post<ConsumoBaseResponse>(`${this.apiUrl}/consumo-maquina/${consumoId}/anular`, null, { params });
  }

  obtenerCuadre(params: {
    desde: string;
    hasta: string;
    sucursal_id?: string;
    almacen_id?: string;
    categoria_ids?: string[];
  }): Observable<CuadreResponse> {
    let httpParams = new HttpParams().set('desde', params.desde).set('hasta', params.hasta);
    if (params.sucursal_id) httpParams = httpParams.set('sucursal_id', params.sucursal_id);
    if (params.almacen_id) httpParams = httpParams.set('almacen_id', params.almacen_id);
    if (params.categoria_ids?.length) {
      params.categoria_ids.forEach(cid => {
        httpParams = httpParams.append('categoria_ids', cid);
      });
    }
    return this.http.get<CuadreResponse>(`${this.apiUrl}/cuadre`, { params: httpParams });
  }
}
