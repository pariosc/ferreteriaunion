import { Injectable } from '@angular/core';
import { CacheInvalidationService } from './cache-invalidation.service';
import { WebSocketService } from './websocket.service';

/** Mantiene coherentes las cachés de productos entre dispositivos abiertos. */
@Injectable({ providedIn: 'root' })
export class ProductStateSyncService {
  constructor(
    private websocket: WebSocketService,
    private cacheInvalidation: CacheInvalidationService,
  ) {
    this.websocket.on('productos_estado_actualizado').subscribe(() => {
      this.cacheInvalidation.invalidateMany(['productos', 'stock']);
    });
  }
}
