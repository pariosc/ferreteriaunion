import { Injectable } from '@angular/core';

@Injectable({ providedIn: 'root' })
export class FilterPersistenceService {
  private readonly PREFIX = 'pos_filtros_';

  save(key: string, data: Record<string, any>): void {
    try {
      sessionStorage.setItem(this.PREFIX + key, JSON.stringify(data));
    } catch { /* storage full or unavailable */ }
  }

  restore(key: string): Record<string, any> | null {
    try {
      const raw = sessionStorage.getItem(this.PREFIX + key);
      if (!raw) return null;
      return JSON.parse(raw);
    } catch {
      return null;
    }
  }

  clear(key: string): void {
    sessionStorage.removeItem(this.PREFIX + key);
  }

  clearAll(): void {
    const keysToRemove: string[] = [];
    for (let i = 0; i < sessionStorage.length; i++) {
      const k = sessionStorage.key(i);
      if (k?.startsWith(this.PREFIX)) keysToRemove.push(k);
    }
    keysToRemove.forEach(k => sessionStorage.removeItem(k));
  }
}
