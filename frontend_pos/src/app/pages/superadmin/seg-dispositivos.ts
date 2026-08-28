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
  selector: 'app-seg-dispositivos',
  standalone: true,
  imports: [CommonModule, MatButtonModule, MatTableModule, MatIconModule, MatProgressSpinnerModule, MatSnackBarModule],
  template: `
    <article class="card">
      <h2>Dispositivos Conectados</h2>
      <button mat-stroked-button type="button" (click)="cargar()" [disabled]="loading">
        <mat-icon>refresh</mat-icon>
        Actualizar
      </button>
      <div *ngIf="loading" class="empty"><mat-spinner diameter="34"></mat-spinner></div>
      <div *ngIf="!loading && error" class="empty">{{ error }}</div>
      <ng-container *ngIf="!loading && !error">
      <div class="table-wrap">
        <table mat-table [dataSource]="dispositivos" class="mat-elevation-z8">
          <ng-container matColumnDef="nombre">
            <th mat-header-cell *matHeaderCellDef>Nombre</th>
            <td mat-cell *matCellDef="let row">{{ row.nombre || 'N/A' }}</td>
          </ng-container>
          <ng-container matColumnDef="tipo">
            <th mat-header-cell *matHeaderCellDef>Tipo</th>
            <td mat-cell *matCellDef="let row">{{ row.tipo || 'N/A' }}</td>
          </ng-container>
          <ng-container matColumnDef="ultima-actividad">
            <th mat-header-cell *matHeaderCellDef>Última Actividad</th>
            <td mat-cell *matCellDef="let row">{{ row.ultima_actividad | date:'short' }}</td>
          </ng-container>
          <ng-container matColumnDef="ip">
            <th mat-header-cell *matHeaderCellDef>IP</th>
            <td mat-cell *matCellDef="let row">{{ row.ip || 'N/A' }}</td>
          </ng-container>
          <ng-container matColumnDef="usuario">
            <th mat-header-cell *matHeaderCellDef>Usuario</th>
            <td mat-cell *matCellDef="let row">{{ row.usuario || 'N/A' }}</td>
          </ng-container>
          <ng-container matColumnDef="acciones">
            <th mat-header-cell *matHeaderCellDef>Acciones</th>
            <td mat-cell *matCellDef="let row">
              <button mat-button color="warn" (click)="desvincular(row.id)" [disabled]="unlinkingId === row.id">
                {{ unlinkingId === row.id ? 'Desvinculando...' : 'Desvincular' }}
              </button>
            </td>
          </ng-container>
          <tr mat-header-row *matHeaderRowDef="displayedColumns"></tr>
          <tr mat-row *matRowDef="let row; columns: displayedColumns"></tr>
        </table>
      </div>
        <div class="empty" *ngIf="dispositivos.length === 0">No hay dispositivos registrados.</div>
      </ng-container>
    </article>
  `
})
export class SegDispositivos implements OnInit {
  dispositivos: any[] = [];
  displayedColumns = ['nombre', 'tipo', 'ultima-actividad', 'ip', 'usuario', 'acciones'];
  loading = true;
  error = '';
  unlinkingId = '';

  constructor(private superadmin: SuperadminService, private snack: MatSnackBar) {}

  ngOnInit() {
    this.cargar();
  }

  cargar() {
    this.loading = true;
    this.error = '';
    this.superadmin.getDispositivos().pipe(finalize(() => this.loading = false)).subscribe({
      next: (data: any[]) => {
        this.dispositivos = data || [];
      },
      error: (e) => {
        this.dispositivos = [];
        this.error = getErrorMessage(e, 'Error cargando dispositivos');
        this.snack.open(this.error, 'Cerrar', { duration: 3000 });
      }
    });
  }

  desvincular(deviceId: string) {
    if (!deviceId || this.unlinkingId) return;
    this.unlinkingId = deviceId;
    this.superadmin.desvincularDispositivo(deviceId).pipe(finalize(() => this.unlinkingId = '')).subscribe({
      next: () => {
        this.dispositivos = this.dispositivos.filter(device => device.id !== deviceId);
        this.snack.open('Dispositivo desvinculado', 'Cerrar', { duration: 2500 });
      },
      error: e => this.snack.open(getErrorMessage(e, 'Error desvinculando dispositivo'), 'Cerrar', { duration: 3000 })
    });
  }
}
