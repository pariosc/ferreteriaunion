import { Injectable } from '@angular/core';
import { Subject } from 'rxjs';

export type CacheScope = 'productos' | 'categorias' | 'proveedores' | 'almacenes' | 'sucursales' | 'stock' | 'clientes' | 'ventas' | 'usuarios' | 'roles' | 'configuracion' | 'precios' | 'preparados' | 'solicitudes';

@Injectable({ providedIn: 'root' })
export class CacheInvalidationService {
  private eventsSubject = new Subject<CacheScope>();
  events$ = this.eventsSubject.asObservable();

  invalidate(scope: CacheScope): void {
    this.eventsSubject.next(scope);
  }

  invalidateMany(scopes: CacheScope[]): void {
    for (const scope of scopes) this.invalidate(scope);
  }
}
