import { Component, inject, signal } from '@angular/core';
import { CommonModule } from '@angular/common';
import { ActivatedRoute, Router } from '@angular/router';
import { MatIconModule } from '@angular/material/icon';
import { AuthService } from '../../services/auth.service';
import { Personas } from '../personas/personas';
import { SucursalesPage } from '../sucursales/sucursales';

type AdministracionTab = 'personas' | 'sucursales';

@Component({
  selector: 'app-administracion',
  standalone: true,
  imports: [CommonModule, MatIconModule, Personas, SucursalesPage],
  template: `
    <section class="admin-page">
      <header class="admin-header">
        <div class="header-left">
          <div class="header-icon"><mat-icon>admin_panel_settings</mat-icon></div>
          <div>
            <h1 class="page-title">Administración</h1>
            <p class="page-sub">Gestiona personas, clientes, proveedores, sucursales y almacenes.</p>
          </div>
        </div>
      </header>

      <nav class="admin-tabs" aria-label="Secciones de administración">
        <button type="button" *ngIf="canVerPersonas()" [class.active]="tab() === 'personas'" (click)="setTab('personas')">
          <mat-icon>people</mat-icon>
          <span>Personas</span>
        </button>
        <button type="button" *ngIf="canVerSucursales()" [class.active]="tab() === 'sucursales'" (click)="setTab('sucursales')">
          <mat-icon>store</mat-icon>
          <span>Sucursales</span>
        </button>
      </nav>

      <app-personas *ngIf="tab() === 'personas' && canVerPersonas()"></app-personas>
      <app-sucursales *ngIf="tab() === 'sucursales' && canVerSucursales()"></app-sucursales>
    </section>
  `,
  styles: [`
    :host{--red:var(--ds-red,#E8000E);--red-dim:var(--ds-red-dim,rgba(232,0,14,.08));--border:var(--ds-border,#E5E7EB);--bg:var(--ds-bg,#F3F4F6);--white:var(--ds-white,#fff);--text:var(--ds-text,#111827);--muted:var(--ds-muted,#6B7280);display:block;background:var(--bg);min-height:100%}.admin-page{background:var(--bg);min-height:100%;padding-bottom:24px;font-family:var(--font-sans,'Barlow','Inter',sans-serif);position:relative}.admin-header{display:flex;align-items:center;justify-content:space-between;gap:12px;flex-wrap:wrap;padding:22px 24px 10px;padding-right:220px}.header-left{display:flex;align-items:center;gap:12px;min-width:0}.header-icon{width:40px;height:40px;border-radius:10px;background:var(--red-dim);display:flex;align-items:center;justify-content:center;flex-shrink:0}.header-icon mat-icon{color:var(--red);font-size:22px;width:22px;height:22px}.page-title{margin:0;color:var(--text);font-size:1.4rem;font-weight:700;letter-spacing:-.02em;line-height:1.15}.page-sub{margin:2px 0 0;color:var(--muted);font-size:.8rem}.admin-tabs{display:flex;gap:8px;margin:0 24px 14px;padding:6px;background:#fff;border:1px solid var(--border);border-radius:12px;overflow-x:auto}.admin-tabs button{height:38px;padding:0 14px;border:0;border-radius:9px;background:transparent;color:#374151;display:inline-flex;align-items:center;gap:7px;font-weight:700;font-size:.86rem;white-space:nowrap;cursor:pointer}.admin-tabs button:hover{background:#F9FAFB}.admin-tabs button.active{background:var(--red);color:#fff;box-shadow:0 8px 18px rgba(232,0,14,.18)}.admin-tabs mat-icon{font-size:19px;width:19px;height:19px}:host ::ng-deep app-personas .page-header,:host ::ng-deep app-sucursales .page-header{position:absolute;top:22px;right:24px;display:flex;justify-content:flex-end;padding:0;z-index:2}:host ::ng-deep app-personas .page-header .header-left,:host ::ng-deep app-sucursales .page-header .header-left{display:none}:host ::ng-deep app-personas .main-card,:host ::ng-deep app-sucursales .main-card{margin-top:0}@media(max-width:760px){.admin-header{padding:16px 14px 8px;padding-right:14px}.admin-tabs{margin:0 14px 12px}:host ::ng-deep app-personas .page-header,:host ::ng-deep app-sucursales .page-header{position:static;justify-content:flex-start;padding:0 14px 10px}}
  `]
})
export class AdministracionPage {
  private route = inject(ActivatedRoute);
  private router = inject(Router);
  private auth = inject(AuthService);
  tab = signal<AdministracionTab>('personas');

  constructor() {
    const routeTab = this.route.snapshot.data['tab'];
    const queryTab = this.route.snapshot.queryParamMap.get('tab');
    const requested = this.normalizeTab(queryTab || routeTab);
    this.tab.set(this.canOpen(requested) ? requested : this.defaultTab());
  }

  canVerPersonas(): boolean {
    return this.auth.canAccess(['personas', 'clientes']);
  }

  canVerSucursales(): boolean {
    return this.auth.canAccess(['sucursales']);
  }

  setTab(tab: AdministracionTab) {
    if (!this.canOpen(tab)) return;
    this.tab.set(tab);
    this.router.navigate([], {
      relativeTo: this.route,
      queryParams: tab === 'sucursales' ? { tab } : {},
      queryParamsHandling: '',
      replaceUrl: true,
    });
  }

  private canOpen(tab: AdministracionTab): boolean {
    return tab === 'sucursales' ? this.canVerSucursales() : this.canVerPersonas();
  }

  private defaultTab(): AdministracionTab {
    return this.canVerPersonas() ? 'personas' : 'sucursales';
  }

  private normalizeTab(value: unknown): AdministracionTab {
    return value === 'sucursales' ? 'sucursales' : 'personas';
  }
}
