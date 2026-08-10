import { Injectable } from '@angular/core';
import { Subscription } from 'rxjs';
import { CacheInvalidationService, CacheScope } from './cache-invalidation.service';
import { WebSocketService, WsMessage } from './websocket.service';

export interface LiveRefreshOptions {
  events: string[];
  delay?: number;
  refresh: (message?: WsMessage) => void;
  scopes?: CacheScope[];
}

@Injectable({ providedIn: 'root' })
export class LiveRefreshService {
  constructor(
    private ws: WebSocketService,
    private cacheInvalidation: CacheInvalidationService,
  ) {}

  register(options: LiveRefreshOptions): Subscription {
    const sub = new Subscription();
    let timer: ReturnType<typeof setTimeout> | null = null;
    const delay = options.delay ?? 400;

    const run = (message?: WsMessage) => {
      if (timer) clearTimeout(timer);
      timer = setTimeout(() => {
        if (options.scopes?.length) this.cacheInvalidation.invalidateMany(options.scopes);
        options.refresh(message);
      }, delay);
    };

    for (const event of options.events) {
      sub.add(this.ws.on(event).subscribe(run));
    }
    sub.add(() => { if (timer) clearTimeout(timer); });
    return sub;
  }
}
