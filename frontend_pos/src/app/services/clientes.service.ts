import { Injectable } from '@angular/core';
import { HttpClient } from '@angular/common/http';
import { Observable, shareReplay, tap } from 'rxjs';
import { CacheInvalidationService } from './cache-invalidation.service';

export interface Cliente {
  id: string;
  nombre_completo: string;
  nit?: string;
  telefono?: string;
  esta_activo: boolean;
}

@Injectable({
  providedIn: 'root'
})
export class ClientesService {
  private apiUrl = '/sales/clientes';
  private clientesCache = new Map<boolean, Observable<Cliente[]>>();

  constructor(private http: HttpClient, private cacheInvalidation: CacheInvalidationService) {
    this.cacheInvalidation.events$.subscribe(scope => {
      if (scope === 'clientes') this.clientesCache.clear();
    });
  }

  getClientes(incluirInactivos = false): Observable<Cliente[]> {
    if (!this.clientesCache.has(incluirInactivos)) {
      this.clientesCache.set(incluirInactivos, this.http.get<Cliente[]>(`${this.apiUrl}?incluir_inactivos=${incluirInactivos}`).pipe(shareReplay(1)));
    }
    return this.clientesCache.get(incluirInactivos)!;
  }

  getCliente(id: string): Observable<Cliente> {
    return this.http.get<Cliente>(`${this.apiUrl}/${id}`);
  }

  createCliente(cliente: Partial<Cliente>): Observable<Cliente> {
    return this.http.post<Cliente>(this.apiUrl, cliente).pipe(tap(() => this.invalidateClientes()));
  }

  updateCliente(id: string, cliente: Partial<Cliente>): Observable<Cliente> {
    return this.http.put<Cliente>(`${this.apiUrl}/${id}`, cliente).pipe(tap(() => this.invalidateClientes()));
  }

  deleteCliente(id: string): Observable<void> {
    return this.http.delete<void>(`${this.apiUrl}/${id}`).pipe(tap(() => this.invalidateClientes()));
  }

  toggleActivo(id: string): Observable<Cliente> {
    return this.http.patch<Cliente>(`${this.apiUrl}/${id}/toggle-activo`, {}).pipe(tap(() => this.invalidateClientes()));
  }

  invalidateClientes(): void {
    this.clientesCache.clear();
    this.cacheInvalidation.invalidate('clientes');
  }
}
