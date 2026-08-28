import { Component, OnInit } from '@angular/core';
import { CommonModule } from '@angular/common';
import { MatIconModule } from '@angular/material/icon';
import { MatSnackBar, MatSnackBarModule } from '@angular/material/snack-bar';
import { finalize } from 'rxjs/operators';
import { SuperadminService } from '../../services/superadmin.service';
import { getErrorMessage } from '../../utils/http-error';

@Component({ selector: 'app-asignaciones-superadmin', standalone: true, imports: [CommonModule, MatIconModule, MatSnackBarModule], template: `
  <section class="sa-page"><header class="sa-header"><div><h1>Asignaciones</h1><p class="sub">Relación entre admins, sucursales, almacenes y usuarios.</p></div></header>
    <div class="empty" *ngIf="loading">Cargando asignaciones...</div>
    <div class="empty" *ngIf="!loading && error">{{ error }}</div>
    <article class="card" *ngFor="let cuenta of cuentas" style="margin-bottom:12px">
      <h2>{{ cuenta.nombre }} <span class="badge" [class.ok]="cuenta.esta_activo">{{ cuenta.codigo }}</span></h2>
      <p class="muted" *ngIf="cuenta.usuarios_sin_sucursal?.length">Usuarios sin sucursal: {{ cuenta.usuarios_sin_sucursal.length }}</p>
      <div class="grid-2"><div class="card" *ngFor="let s of cuenta.sucursales"><strong><mat-icon>store</mat-icon> {{ s.nombre }}</strong><p class="muted">Almacenes: {{ s.almacenes.length }} · Usuarios: {{ s.usuarios.length }}</p><p><span class="badge" *ngFor="let a of s.almacenes" style="margin-right:4px">{{ a.nombre }}</span></p></div></div>
    </article><div class="empty" *ngIf="!loading && !error && !cuentas.length">Sin asignaciones.</div>
  </section>` })
export class AsignacionesSuperadmin implements OnInit {
  cuentas: any[] = [];
  loading = false;
  error = '';

  constructor(private superadmin: SuperadminService, private snack: MatSnackBar) {}

  ngOnInit() {
    this.loading = true;
    this.error = '';
    this.superadmin.getAsignaciones().pipe(finalize(() => this.loading = false)).subscribe({
      next: r => this.cuentas = r || [],
      error: error => {
        this.cuentas = [];
        this.error = getErrorMessage(error, 'Error cargando asignaciones');
        this.snack.open(this.error, 'Cerrar', { duration: 3000 });
      }
    });
  }
}
