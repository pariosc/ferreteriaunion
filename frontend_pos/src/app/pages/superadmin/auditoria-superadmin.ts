import { Component, OnInit } from '@angular/core';
import { CommonModule } from '@angular/common';
import { FormsModule } from '@angular/forms';
import { MatButtonModule } from '@angular/material/button';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatInputModule } from '@angular/material/input';
import { MatSelectModule } from '@angular/material/select';
import { MatSnackBar, MatSnackBarModule } from '@angular/material/snack-bar';
import { finalize } from 'rxjs/operators';
import { SuperadminService } from '../../services/superadmin.service';
import { getErrorMessage } from '../../utils/http-error';

@Component({ selector: 'app-auditoria-superadmin', standalone: true, imports: [CommonModule, FormsModule, MatButtonModule, MatFormFieldModule, MatInputModule, MatSelectModule, MatSnackBarModule], template: `
  <section class="sa-page"><header class="sa-header"><div><h1>Auditoría</h1><p class="sub">Trazabilidad general del sistema.</p></div></header>
    <div class="toolbar"><mat-form-field appearance="outline"><mat-label>Inicio</mat-label><input matInput type="date" [(ngModel)]="filters.fecha_inicio"></mat-form-field><mat-form-field appearance="outline"><mat-label>Fin</mat-label><input matInput type="date" [(ngModel)]="filters.fecha_fin"></mat-form-field><mat-form-field appearance="outline"><mat-label>Tabla</mat-label><input matInput [(ngModel)]="filters.tabla"></mat-form-field><mat-form-field appearance="outline"><mat-label>Acción</mat-label><mat-select [(ngModel)]="filters.accion"><mat-option value="">Todas</mat-option><mat-option value="INSERT">INSERT</mat-option><mat-option value="UPDATE">UPDATE</mat-option><mat-option value="DELETE">DELETE</mat-option></mat-select></mat-form-field><button mat-raised-button color="primary" (click)="cargar()" [disabled]="loading">Filtrar</button></div>
    <div class="empty" *ngIf="loading">Cargando auditoría...</div>
    <div class="empty" *ngIf="!loading && error">{{ error }}</div>
    <div class="table-wrap" *ngIf="!loading && !error"><table><thead><tr><th>Fecha</th><th>Usuario</th><th>Acción</th><th>Tabla</th><th>Registro</th><th>Detalle</th></tr></thead><tbody><tr *ngFor="let row of items"><td>{{ row.fecha | date:'short' }}</td><td>{{ row.usuario_nombre || '-' }}</td><td><span class="badge">{{ row.accion }}</span></td><td>{{ row.tabla_afectada }}</td><td>{{ row.registro_id }}</td><td><details><summary>Ver JSON</summary><pre>{{ row | json }}</pre></details></td></tr></tbody></table><div class="empty" *ngIf="!items.length">Sin registros.</div></div>
  </section>` })
export class AuditoriaSuperadmin implements OnInit {
  filters: any = {};
  items: any[] = [];
  loading = false;
  error = '';

  constructor(private superadmin: SuperadminService, private snack: MatSnackBar) {}

  ngOnInit() { this.cargar(); }

  cargar() {
    this.loading = true;
    this.error = '';
    this.superadmin.getAuditoria(this.filters).pipe(finalize(() => this.loading = false)).subscribe({
      next: r => this.items = r?.items || [],
      error: e => {
        this.items = [];
        this.error = getErrorMessage(e, 'Error cargando auditoría');
        this.snack.open(this.error, 'Cerrar', { duration: 3000 });
      }
    });
  }
}
