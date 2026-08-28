import { Component, OnInit } from '@angular/core';
import { CommonModule } from '@angular/common';
import { MatButtonModule } from '@angular/material/button';
import { MatTableModule } from '@angular/material/table';
import { MatIconModule } from '@angular/material/icon';
import { MatProgressSpinnerModule } from '@angular/material/progress-spinner';
import { MatSnackBar, MatSnackBarModule } from '@angular/material/snack-bar';
import { finalize } from 'rxjs/operators';
import { SuperadminService } from '../../services/superadmin.service';
import { getErrorMessage } from '../../utils/http-error';

@Component({
  selector: 'app-seg-sesiones',
  standalone: true,
  imports: [CommonModule, MatButtonModule, MatTableModule, MatIconModule, MatProgressSpinnerModule, MatSnackBarModule],
  template: `
    <article class="card">
      <h2>Sesiones Activas</h2>
      <div *ngIf="loading" class="empty"><mat-spinner diameter="34"></mat-spinner></div>
      <div *ngIf="!loading && error" class="empty">{{ error }}</div>
      <ng-container *ngIf="!loading && !error">
      <div class="table-wrap">
        <table mat-table [dataSource]="sesiones" class="mat-elevation-z8">
          <ng-container matColumnDef="usuario">
            <th mat-header-cell *matHeaderCellDef>Usuario</th>
            <td mat-cell *matCellDef="let row">{{ row.nombre_usuario || 'N/A' }}</td>
          </ng-container>
          <ng-container matColumnDef="ip">
            <th mat-header-cell *matHeaderCellDef>IP Origen</th>
            <td mat-cell *matCellDef="let row">{{ row.ip_origen || 'N/A' }}</td>
          </ng-container>
          <ng-container matColumnDef="agente">
            <th mat-header-cell *matHeaderCellDef>Agente</th>
            <td mat-cell *matCellDef="let row">{{ row.agente_usuario || 'N/A' }}</td>
          </ng-container>
          <ng-container matColumnDef="ultima-actividad">
            <th mat-header-cell *matHeaderCellDef>Última Actividad</th>
            <td mat-cell *matCellDef="let row">{{ row.ultima_actividad || 'N/A' }}</td>
          </ng-container>
          <ng-container matColumnDef="acciones">
            <th mat-header-cell *matHeaderCellDef>Acciones</th>
            <td mat-cell *matCellDef="let row">
              <button mat-button color="primary" (click)="cerrarSesion(row.id)">Cerrar sesión</button>
            </td>
          </ng-container>
          <tr mat-header-row *matHeaderRowDef="displayedColumns"></tr>
          <tr mat-row *matRowDef="let row; columns: displayedColumns"></tr>
        </table>
      </div>
        <div class="empty" *ngIf="sesiones.length === 0">No hay sesiones activas.</div>
      </ng-container>
    </article>
  `
})
export class SegSesiones implements OnInit {
  sesiones: any[] = [];
  displayedColumns = ['usuario', 'ip', 'agente', 'ultima-actividad', 'acciones'];
  loading = true;
  error = '';

  constructor(private superadmin: SuperadminService, private snack: MatSnackBar) {}

  ngOnInit() {
    this.cargar();
  }

  cargar() {
    this.loading = true;
    this.error = '';
    this.superadmin.getSesionesActivas().pipe(finalize(() => this.loading = false)).subscribe({
      next: (data: any) => {
        this.sesiones = data || [];
      },
      error: (e) => {
        this.sesiones = [];
        this.error = getErrorMessage(e, 'Error cargando sesiones');
        this.snack.open(this.error, 'Cerrar', { duration: 3000 });
      }
    });
  }

  cerrarSesion(sessionId: string) {
    this.superadmin.cerrarSesion(sessionId).subscribe({
      next: () => {
        this.snack.open('Sesión cerrada', 'Cerrar', { duration: 3000 });
        this.cargar();
      },
      error: (e) => this.snack.open(getErrorMessage(e, 'Error al cerrar la sesión'), 'Cerrar', { duration: 3000 })
    });
  }
}
