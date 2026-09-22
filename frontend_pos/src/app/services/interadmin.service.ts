import { Injectable } from '@angular/core';
import { HttpClient, HttpParams } from '@angular/common/http';
import { Observable } from 'rxjs';
import { shareReplay, tap } from 'rxjs/operators';
import { CacheInvalidationService } from './cache-invalidation.service';

export interface StockAjenoItem {
  producto_id: string;
  producto_nombre: string;
  producto_codigo: string;
  categoria_nombre: string | null;
  unidad: string | null;
  almacen_id: string;
  almacen_nombre: string;
  sucursal_nombre: string;
  stock_fisico: number;
  reservado: number;
  disponible: number;
}

@Injectable({ providedIn: 'root' })
export class InteradminService {
  private apiUrl = '/inventory/interadmin';

  constructor(private http: HttpClient, private cacheInvalidation: CacheInvalidationService) {}

  getCuentasDisponibles(): Observable<any[]> {
    return this.http.get<any[]>(`${this.apiUrl}/cuentas-disponibles`);
  }

  getStockCuenta(cuentaId: string): Observable<StockAjenoItem[]> {
    return this.http.get<StockAjenoItem[]>(`${this.apiUrl}/cuentas/${cuentaId}/stock`);
  }

  crearTransferencia(data: any): Observable<any> {
    return this.http.post(`${this.apiUrl}/transferencias`, data).pipe(
      tap(() => this.invalidateCache())
    );
  }

  enviarTransferencia(id: string): Observable<any> {
    return this.http.post(`${this.apiUrl}/transferencias/${id}/enviar`, {}).pipe(
      tap(() => this.invalidateCache())
    );
  }

  cancelarTransferencia(id: string): Observable<any> {
    return this.http.post(`${this.apiUrl}/transferencias/${id}/cancelar`, {}).pipe(
      tap(() => this.invalidateCache())
    );
  }

  rechazarTransferencia(id: string, motivo: string): Observable<any> {
    return this.http.post(`${this.apiUrl}/transferencias/${id}/rechazar`, { motivo_rechazo: motivo }).pipe(
      tap(() => this.invalidateCache())
    );
  }

  aceptarTransferencia(id: string, almacenDestinoId: string): Observable<any> {
    return this.http.post(`${this.apiUrl}/transferencias/${id}/aceptar`, { almacen_destino_id: almacenDestinoId }).pipe(
      tap(() => this.invalidateCache())
    );
  }

  mapearItem(transferenciaId: string, itemId: string, data: { producto_destino_id?: string; crear_producto?: boolean }): Observable<any> {
    return this.http.post(`${this.apiUrl}/transferencias/${transferenciaId}/items/${itemId}/mapear`, data).pipe(
      tap(() => this.invalidateCache())
    );
  }

  getTransferencias(direccion?: string, estado?: string, skip = 0, limit = 50): Observable<any> {
    let params = new HttpParams().set('skip', skip).set('limit', limit);
    if (direccion) params = params.set('direccion', direccion);
    if (estado) params = params.set('estado', estado);
    return this.http.get<any>(`${this.apiUrl}/transferencias`, { params });
  }

  getTransferencia(id: string): Observable<any> {
    return this.http.get(`${this.apiUrl}/transferencias/${id}`);
  }

  getDisponibilidad(transferenciaId: string, productoId: string): Observable<any> {
    return this.http.get(`${this.apiUrl}/transferencias/${transferenciaId}/disponibilidad/${productoId}`);
  }

  private invalidateCache(): void {
    this.cacheInvalidation.invalidate('stock');
  }
}
