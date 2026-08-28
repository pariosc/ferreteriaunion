import { Component, OnInit } from '@angular/core';
import { CommonModule } from '@angular/common';
import { FormsModule } from '@angular/forms';
import { HttpClient } from '@angular/common/http';
import { MatButtonModule } from '@angular/material/button';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatInputModule } from '@angular/material/input';
import { MatSlideToggleModule } from '@angular/material/slide-toggle';
import { MatSnackBar, MatSnackBarModule } from '@angular/material/snack-bar';
import { finalize } from 'rxjs/operators';
import { getErrorMessage } from '../../utils/http-error';

@Component({ selector: 'app-backups-superadmin', standalone: true, imports: [CommonModule, FormsModule, MatButtonModule, MatFormFieldModule, MatInputModule, MatSlideToggleModule, MatSnackBarModule], template: `
  <section class="sa-page"><header class="sa-header"><div><h1>Backups</h1><p class="sub">Continuidad y recuperación.</p></div></header>
    <div class="empty" *ngIf="loading">Cargando configuración...</div>
    <div class="empty" *ngIf="!loading && error">{{ error }}</div>
    <ng-container *ngIf="!loading && !error">
      <article class="card"><div class="form-row"><mat-slide-toggle [(ngModel)]="cfg.enabled">Automático</mat-slide-toggle><mat-form-field appearance="outline"><mat-label>Directorio</mat-label><input matInput [(ngModel)]="cfg.directory"></mat-form-field><mat-form-field appearance="outline"><mat-label>Hora</mat-label><input matInput type="time" [(ngModel)]="cfg.time"></mat-form-field><button mat-raised-button color="primary" (click)="guardar()" [disabled]="busy">Guardar</button></div><p class="muted">Último: {{ cfg.last_run_at || 'Pendiente' }} · Estado: {{ cfg.last_status || 'Sin ejecución' }}</p></article>
      <article class="card" style="margin-top:12px"><div class="form-row"><mat-form-field appearance="outline"><mat-label>Contraseña</mat-label><input matInput type="password" [(ngModel)]="password"></mat-form-field><button mat-raised-button color="primary" (click)="generar()" [disabled]="busy || !password">Generar configurado</button><button mat-stroked-button (click)="descargar()" [disabled]="busy || !password">Descargar</button></div></article>
    </ng-container>
  </section>` })
export class BackupsSuperadmin implements OnInit {
  cfg: any = { enabled: false, directory: '/app/backups', time: '22:00', days: [0, 1, 2, 3, 4, 5, 6] };
  password = '';
  loading = false;
  busy = false;
  error = '';

  constructor(private http: HttpClient, private snack: MatSnackBar) {}

  ngOnInit() { this.cargar(); }

  cargar() {
    this.loading = true;
    this.error = '';
    this.http.get<any>('/config/backup/settings').pipe(finalize(() => this.loading = false)).subscribe({
      next: r => this.cfg = { ...this.cfg, ...r },
      error: e => {
        this.error = getErrorMessage(e, 'Error cargando configuración de backup');
        this.toast(this.error);
      }
    });
  }

  guardar() {
    this.busy = true;
    this.http.put('/config/backup/settings', this.cfg).pipe(finalize(() => this.busy = false)).subscribe({
      next: () => { this.toast('Configuración guardada'); this.cargar(); },
      error: e => this.toast(getErrorMessage(e, 'Error al guardar'))
    });
  }

  generar() {
    this.busy = true;
    this.http.post<any>('/config/backup/run-configured', { password: this.password }).pipe(finalize(() => this.busy = false)).subscribe({
      next: r => { this.password = ''; this.toast(`Backup generado: ${r.path}`); this.cargar(); },
      error: e => this.toast(getErrorMessage(e, 'Error al generar'))
    });
  }

  descargar() {
    this.busy = true;
    this.http.post('/config/backup', { password: this.password }, { responseType: 'blob' }).pipe(finalize(() => this.busy = false)).subscribe({
      next: blob => {
        const url = URL.createObjectURL(blob);
        const a = document.createElement('a');
        a.href = url;
        a.download = `ferreteria_union_backup_${this.localDate()}.dump`;
        a.click();
        URL.revokeObjectURL(url);
        this.password = '';
      },
      error: e => this.toast(getErrorMessage(e, 'Error al descargar'))
    });
  }

  localDate() {
    const d = new Date();
    return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
  }

  toast(msg: string) { this.snack.open(msg, 'Cerrar', { duration: 3000 }); }
}
