import { Component, inject, signal } from '@angular/core';
import { CommonModule } from '@angular/common';
import { ActivatedRoute, Router } from '@angular/router';
import { MatIconModule } from '@angular/material/icon';
import { DeliveryProformasPage } from '../delivery-proformas/delivery-proformas';
import { DeliveryMapaPage } from '../delivery-mapa/delivery-mapa';

type DeliveryAdminTab = 'asignar' | 'mapa';

@Component({
  selector: 'app-delivery-admin',
  standalone: true,
  imports: [CommonModule, MatIconModule, DeliveryProformasPage, DeliveryMapaPage],
  template: `
    <section class="delivery-admin-page">
      <header class="delivery-admin-header">
        <div class="header-left">
          <div class="header-icon"><mat-icon>two_wheeler</mat-icon></div>
          <div>
            <h1 class="page-title">Delivery</h1>
            <p class="page-sub">Administra asignaciones y revisa el mapa de visitas desde un solo lugar.</p>
          </div>
        </div>
      </header>

      <nav class="delivery-tabs" aria-label="Secciones delivery">
        <button type="button" [class.active]="tab() === 'asignar'" (click)="setTab('asignar')">
          <mat-icon>assignment_ind</mat-icon>
          <span>Asignar entregas</span>
        </button>
        <button type="button" [class.active]="tab() === 'mapa'" (click)="setTab('mapa')">
          <mat-icon>map</mat-icon>
          <span>Mapa delivery</span>
        </button>
      </nav>

      <app-delivery-proformas *ngIf="tab() === 'asignar'"></app-delivery-proformas>
      <app-delivery-mapa *ngIf="tab() === 'mapa'"></app-delivery-mapa>
    </section>
  `,
  styles: [`
    :host{--red:var(--ds-red,#E8000E);--red-dim:var(--ds-red-dim,rgba(232,0,14,.08));--border:var(--ds-border,#E5E7EB);--bg:var(--ds-bg,#F3F4F6);--white:var(--ds-white,#fff);--text:var(--ds-text,#111827);--muted:var(--ds-muted,#6B7280);display:block;background:var(--bg);min-height:100%}.delivery-admin-page{background:var(--bg);min-height:100%;padding-bottom:24px;font-family:var(--font-sans,'Barlow','Inter',sans-serif)}.delivery-admin-header{display:flex;align-items:center;justify-content:space-between;gap:12px;flex-wrap:wrap;padding:22px 24px 10px}.header-left{display:flex;align-items:center;gap:12px;min-width:0}.header-icon{width:40px;height:40px;border-radius:10px;background:var(--red-dim);display:flex;align-items:center;justify-content:center;flex-shrink:0}.header-icon mat-icon{color:var(--red);font-size:22px;width:22px;height:22px}.page-title{margin:0;color:var(--text);font-size:1.4rem;font-weight:700;letter-spacing:-.02em;line-height:1.15}.page-sub{margin:2px 0 0;color:var(--muted);font-size:.8rem}.delivery-tabs{display:flex;gap:8px;margin:0 24px 14px;padding:6px;background:#fff;border:1px solid var(--border);border-radius:12px;overflow-x:auto}.delivery-tabs button{height:38px;padding:0 14px;border:0;border-radius:9px;background:transparent;color:#374151;display:inline-flex;align-items:center;gap:7px;font-weight:700;font-size:.86rem;white-space:nowrap;cursor:pointer}.delivery-tabs button:hover{background:#F9FAFB}.delivery-tabs button.active{background:var(--red);color:#fff;box-shadow:0 8px 18px rgba(232,0,14,.18)}.delivery-tabs mat-icon{font-size:19px;width:19px;height:19px}:host ::ng-deep app-delivery-proformas .page-header,:host ::ng-deep app-delivery-mapa .page-header{display:none}:host ::ng-deep app-delivery-proformas .main-card,:host ::ng-deep app-delivery-mapa .main-card{margin-top:0}@media(max-width:760px){.delivery-admin-header{padding:16px 14px 8px}.delivery-tabs{margin:0 14px 12px}}
  `]
})
export class DeliveryAdminPage {
  private route = inject(ActivatedRoute);
  private router = inject(Router);
  tab = signal<DeliveryAdminTab>('asignar');

  constructor() {
    const routeTab = this.route.snapshot.data['tab'];
    const queryTab = this.route.snapshot.queryParamMap.get('tab');
    this.tab.set(this.normalizeTab(queryTab || routeTab));
  }

  setTab(tab: DeliveryAdminTab) {
    this.tab.set(tab);
    this.router.navigate([], {
      relativeTo: this.route,
      queryParams: tab === 'mapa' ? { tab } : {},
      queryParamsHandling: '',
      replaceUrl: true,
    });
  }

  private normalizeTab(value: unknown): DeliveryAdminTab {
    return value === 'mapa' ? 'mapa' : 'asignar';
  }
}
