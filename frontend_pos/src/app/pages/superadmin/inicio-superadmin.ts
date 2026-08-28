import { Component, OnInit } from '@angular/core';
import { CommonModule } from '@angular/common';
import { MatIconModule } from '@angular/material/icon';
import { MatProgressSpinnerModule } from '@angular/material/progress-spinner';
import { MatSnackBar, MatSnackBarModule } from '@angular/material/snack-bar';
import { finalize } from 'rxjs/operators';
import { SuperadminService } from '../../services/superadmin.service';
import { getErrorMessage } from '../../utils/http-error';

@Component({
  selector: 'app-inicio-superadmin',
  standalone: true,
  imports: [CommonModule, MatIconModule, MatProgressSpinnerModule, MatSnackBarModule],
  template: `
    <section class="sa-page">
      <header class="sa-header"><div><h1>Inicio</h1><p class="sub">Indicadores mínimos del sistema global.</p></div></header>
      <div *ngIf="loading" class="empty"><mat-spinner diameter="34"></mat-spinner></div>
      <div *ngIf="!loading && error" class="empty">{{ error }}</div>
      <ng-container *ngIf="!loading">
        <div class="grid-4">
          <article class="card kpi"><mat-icon>verified_user</mat-icon><span>Admins activos</span><strong>{{ data?.admins_activos || 0 }}</strong></article>
          <article class="card kpi"><mat-icon>block</mat-icon><span>Admins suspendidos</span><strong>{{ data?.admins_suspendidos || 0 }}</strong></article>
          <article class="card kpi"><mat-icon>swap_horiz</mat-icon><span>Transferencias pendientes</span><strong>{{ data?.transferencias_pendientes || 0 }}</strong></article>
          <article class="card kpi"><mat-icon>warning</mat-icon><span>Alertas críticas</span><strong>{{ data?.alertas_criticas || 0 }}</strong></article>
        </div>
        <div class="grid-2" style="margin-top:12px">
          <article class="card">
            <h2>Último backup</h2>
            <p><span class="badge" [class.ok]="data?.ultimo_backup?.last_status === 'ok'" [class.danger]="data?.ultimo_backup?.last_status === 'error'">{{ data?.ultimo_backup?.last_status || 'Sin ejecución' }}</span></p>
            <p class="muted">Automático: {{ data?.ultimo_backup?.enabled ? 'activo' : 'inactivo' }}</p>
            <p class="muted">Última ejecución: {{ data?.ultimo_backup?.last_run_at || 'Pendiente' }}</p>
          </article>
          <article class="card">
            <h2>Alertas</h2>
            <div *ngIf="!data?.alertas?.length" class="muted">Sin alertas relevantes.</div>
            <p *ngFor="let alerta of data?.alertas"><span class="badge" [class.danger]="alerta.nivel === 'critical'" [class.warn]="alerta.nivel !== 'critical'">{{ alerta.nivel }}</span> {{ alerta.mensaje }}</p>
          </article>
        </div>
      </ng-container>
    </section>
  `
})
export class InicioSuperadmin implements OnInit {
  loading = false;
  error = '';
  data: any;
  constructor(private superadmin: SuperadminService, private snack: MatSnackBar) {}
  ngOnInit() {
    this.loading = true;
    this.error = '';
    this.superadmin.getInicio().pipe(finalize(() => this.loading = false)).subscribe({
      next: data => this.data = data || {},
      error: e => {
        this.error = getErrorMessage(e, 'Error cargando inicio');
        this.snack.open(this.error, 'Cerrar', { duration: 3000 });
      }
    });
  }
}
