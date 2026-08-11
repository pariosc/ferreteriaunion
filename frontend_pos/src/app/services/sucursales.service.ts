import { Injectable } from '@angular/core';
import { HttpClient } from '@angular/common/http';
import { Observable, shareReplay, tap } from 'rxjs';
import { CacheInvalidationService } from './cache-invalidation.service';

export interface Sucursal {
  id: string;
  nombre: string;
  direccion?: string;
  telefono?: string;
  almacen_principal_id?: string | null;
  esta_activo?: boolean;
  creado_en?: string;
}

export interface Almacen {
  id: string;
  sucursal_id: string;
  nombre: string;
  esta_activo?: boolean;
  sucursal?: Sucursal;
  creado_en?: string;
}

@Injectable({
  providedIn: 'root'
})
export class SucursalesService {
  private apiUrl = '/inventory';
  private sucursalesCache = new Map<boolean, Observable<Sucursal[]>>();
  private almacenesCache = new Map<boolean, Observable<Almacen[]>>();

  constructor(private http: HttpClient, private cacheInvalidation: CacheInvalidationService) {
    this.cacheInvalidation.events$.subscribe(scope => {
      if (scope === 'sucursales') this.sucursalesCache.clear();
      if (scope === 'almacenes') this.almacenesCache.clear();
    });
  }

  // Sucursales
  getSucursales(incluirInactivos: boolean = true): Observable<Sucursal[]> {
    if (!this.sucursalesCache.has(incluirInactivos)) {
      this.sucursalesCache.set(incluirInactivos, this.http.get<Sucursal[]>(`${this.apiUrl}/sucursales`, {
        params: { incluir_inactivos: incluirInactivos }
      }).pipe(shareReplay(1)));
    }
    return this.sucursalesCache.get(incluirInactivos)!;
  }

  getSucursal(id: string): Observable<Sucursal> {
    return this.http.get<Sucursal>(`${this.apiUrl}/sucursales/${id}`);
  }

  createSucursal(sucursal: Partial<Sucursal>): Observable<Sucursal> {
    return this.http.post<Sucursal>(`${this.apiUrl}/sucursales`, sucursal).pipe(tap(() => this.invalidateSucursales()));
  }

  updateSucursal(id: string, sucursal: Partial<Sucursal>): Observable<Sucursal> {
    return this.http.put<Sucursal>(`${this.apiUrl}/sucursales/${id}`, sucursal).pipe(tap(() => this.invalidateSucursales()));
  }

  deleteSucursal(id: string): Observable<void> {
    return this.http.delete<void>(`${this.apiUrl}/sucursales/${id}`).pipe(tap(() => this.invalidateSucursales()));
  }

  // Almacenes
  getAlmacenes(incluirInactivos: boolean = true): Observable<Almacen[]> {
    if (!this.almacenesCache.has(incluirInactivos)) {
      this.almacenesCache.set(incluirInactivos, this.http.get<Almacen[]>(`${this.apiUrl}/almacenes`, {
        params: { incluir_inactivos: incluirInactivos }
      }).pipe(shareReplay(1)));
    }
    return this.almacenesCache.get(incluirInactivos)!;
  }

  getAlmacen(id: string): Observable<Almacen> {
    return this.http.get<Almacen>(`${this.apiUrl}/almacenes/${id}`);
  }

  createAlmacen(almacen: Partial<Almacen>): Observable<Almacen> {
    return this.http.post<Almacen>(`${this.apiUrl}/almacenes`, almacen).pipe(tap(() => this.invalidateAlmacenes()));
  }

  updateAlmacen(id: string, almacen: Partial<Almacen>): Observable<Almacen> {
    return this.http.put<Almacen>(`${this.apiUrl}/almacenes/${id}`, almacen).pipe(tap(() => this.invalidateAlmacenes()));
  }

  deleteAlmacen(id: string): Observable<void> {
    return this.http.delete<void>(`${this.apiUrl}/almacenes/${id}`).pipe(tap(() => this.invalidateAlmacenes()));
  }

  invalidateSucursales(): void {
    this.sucursalesCache.clear();
    this.almacenesCache.clear();
    this.cacheInvalidation.invalidateMany(['sucursales', 'almacenes']);
  }

  invalidateAlmacenes(): void {
    this.almacenesCache.clear();
    this.sucursalesCache.clear();
    this.cacheInvalidation.invalidateMany(['almacenes', 'sucursales', 'stock']);
  }
}
