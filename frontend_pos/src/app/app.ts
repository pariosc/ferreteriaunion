import { Component, inject, signal } from '@angular/core';
import { RouterOutlet } from '@angular/router';
import { SwUpdate, VersionReadyEvent } from '@angular/service-worker';
import { filter } from 'rxjs';
import { ProductStateSyncService } from './services/product-state-sync.service';

@Component({
  selector: 'app-root',
  imports: [RouterOutlet],
  templateUrl: './app.html',
  styleUrl: './app.scss'
})
export class App {
  protected readonly title = signal('frontend_pos');
  private readonly swUpdate = inject(SwUpdate);
  private readonly productStateSync = inject(ProductStateSyncService);

  constructor() {
    void this.productStateSync;
    if (!this.swUpdate.isEnabled) return;

    this.swUpdate.versionUpdates
      .pipe(filter((event): event is VersionReadyEvent => event.type === 'VERSION_READY'))
      .subscribe(() => {
        this.swUpdate.activateUpdate().then(() => window.location.reload());
      });

    this.swUpdate.unrecoverable.subscribe(() => window.location.reload());
    this.swUpdate.checkForUpdate().catch(() => undefined);
  }
}
