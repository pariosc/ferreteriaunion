import { Injectable, signal } from '@angular/core';
import { Subject } from 'rxjs';

@Injectable({ providedIn: 'root' })
export class SyncStatusService {
  private refreshSubject = new Subject<void>();
  private resetTimer: ReturnType<typeof setTimeout> | null = null;

  readonly refreshRequested$ = this.refreshSubject.asObservable();
  readonly syncing = signal(false);
  readonly lastSyncAt = signal<Date | null>(null);

  requestRefresh() {
    this.syncing.set(true);
    this.refreshSubject.next();
    this.markSyncedSoon();
  }

  markSynced() {
    this.lastSyncAt.set(new Date());
    this.syncing.set(false);
    if (this.resetTimer) {
      clearTimeout(this.resetTimer);
      this.resetTimer = null;
    }
  }

  private markSyncedSoon() {
    if (this.resetTimer) clearTimeout(this.resetTimer);
    this.resetTimer = setTimeout(() => this.markSynced(), 1200);
  }
}
