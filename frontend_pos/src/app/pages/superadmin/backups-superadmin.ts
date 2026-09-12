import { Component, OnDestroy, OnInit } from '@angular/core';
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

@Component({
  selector: 'app-backups-superadmin',
  standalone: true,
  imports: [CommonModule, FormsModule, MatButtonModule, MatFormFieldModule, MatInputModule, MatSlideToggleModule, MatSnackBarModule],
  template: `
  <section class="sa-page">
    <header class="sa-header"><div><h1>Backups</h1><p class="sub">Una copia general protege todas las cuentas y sucursales del sistema.</p></div></header>
    <div class="empty" *ngIf="loading">Cargando configuración...</div>
    <div class="empty" *ngIf="!loading && error">{{ error }}</div>

    <ng-container *ngIf="!loading && !error">
      <article class="card">
        <h2>Respaldo automático</h2>
        <p class="muted">Se ejecuta una vez al día (hora de Bolivia) y conserva las 3 copias locales más recientes.</p>
        <div class="form-row">
          <mat-slide-toggle [(ngModel)]="cfg.enabled">Activo diariamente</mat-slide-toggle>
          <mat-form-field appearance="outline"><mat-label>Directorio local</mat-label><input matInput [(ngModel)]="cfg.directory"></mat-form-field>
          <mat-form-field appearance="outline"><mat-label>Hora</mat-label><input matInput type="time" [(ngModel)]="cfg.time"></mat-form-field>
          <button mat-raised-button color="primary" (click)="guardar()" [disabled]="busy">Guardar</button>
        </div>
        <p class="status">Última ejecución: {{ cfg.last_run_at || 'Pendiente' }} · Estado: {{ estadoGeneral() }}</p>
        <p class="error-text" *ngIf="cfg.last_error">{{ cfg.last_error }}</p>
      </article>

      <article class="card drive-card">
        <div class="card-title"><div><h2>Google Drive</h2><p class="muted">Copia externa cifrada con base de datos, imágenes y manifiesto de integridad.</p></div><span class="badge" [class.ok]="cfg.google_drive_connected">{{ cfg.google_drive_connected ? 'Conectado' : 'Sin conectar' }}</span></div>

        <div class="notice" *ngIf="!cfg.google_drive_available">Faltan GOOGLE_DRIVE_CLIENT_ID y GOOGLE_DRIVE_CLIENT_SECRET en el servidor.</div>
        <div class="notice" *ngIf="!cfg.encryption_configured">Falta BACKUP_ENCRYPTION_KEY. Guárdala también fuera del servidor: sin ella no se podrá recuperar la copia cifrada.</div>
        <p *ngIf="cfg.google_drive_account"><strong>Cuenta:</strong> {{ cfg.google_drive_account }}</p>
        <p class="muted">Retención: 7 diarias + 4 semanales + 3 mensuales. Una misma copia puede cubrir varios periodos, por lo que no se duplica.</p>
        <div class="form-row">
          <button mat-raised-button color="primary" (click)="conectarDrive()" [disabled]="busy || !cfg.google_drive_available">{{ cfg.google_drive_connected ? 'Reconectar cuenta' : 'Conectar Google Drive' }}</button>
          <mat-slide-toggle [(ngModel)]="cfg.google_drive_enabled" [disabled]="!cfg.google_drive_connected || !cfg.encryption_configured">Subir backups automáticos</mat-slide-toggle>
          <button mat-stroked-button color="warn" *ngIf="cfg.google_drive_connected" (click)="desconectarDrive()" [disabled]="busy || !password">Desconectar</button>
        </div>
        <p class="status">Última subida: {{ cfg.google_drive_last_upload_at || 'Pendiente' }} · Estado: {{ cfg.google_drive_last_status || 'Sin ejecución' }}</p>
        <p class="error-text" *ngIf="cfg.google_drive_last_error">{{ cfg.google_drive_last_error }}</p>
      </article>

      <article class="card actions-card">
        <h2>Acciones manuales</h2>
        <div class="form-row">
          <mat-form-field appearance="outline"><mat-label>Contraseña de superadmin</mat-label><input matInput type="password" [(ngModel)]="password"></mat-form-field>
          <button mat-raised-button color="primary" (click)="generar()" [disabled]="busy || !password">Ejecutar ahora</button>
          <button mat-stroked-button (click)="descargar()" [disabled]="busy || !password">Descargar solo BD</button>
        </div>
        <p class="muted">“Ejecutar ahora” aplica la misma retención y sube a Drive si está activado. La descarga manual no se guarda en el servidor.</p>
      </article>
    </ng-container>
  </section>`,
  styles: [`
    .card { padding: 20px; border-radius: 14px; background: var(--mat-sys-surface, #fff); border: 1px solid rgba(0,0,0,.1); }
    .drive-card, .actions-card { margin-top: 14px; }
    h2 { margin: 0 0 6px; font-size: 18px; }
    .form-row { display: flex; align-items: center; flex-wrap: wrap; gap: 14px; margin-top: 16px; }
    mat-form-field { min-width: 190px; flex: 1 1 220px; }
    .muted, .status { color: rgba(0,0,0,.62); }
    .card-title { display: flex; align-items: flex-start; justify-content: space-between; gap: 14px; }
    .badge { white-space: nowrap; padding: 5px 10px; border-radius: 999px; background: #eee; font-size: 12px; }
    .badge.ok { color: #176b37; background: #e4f6e9; }
    .notice { padding: 10px 12px; margin-top: 12px; border-radius: 8px; color: #704d00; background: #fff3cd; }
    .error-text { color: #b3261e; overflow-wrap: anywhere; }
    @media (max-width: 700px) { .form-row { align-items: stretch; } .form-row > * { width: 100%; } .card-title { flex-direction: column; } }
  `]
})
export class BackupsSuperadmin implements OnInit, OnDestroy {
  cfg: any = { enabled: false, directory: '/app/backups', time: '22:00', days: [0, 1, 2, 3, 4, 5, 6], google_drive_enabled: false };
  password = '';
  loading = false;
  busy = false;
  error = '';
  private drivePopup: Window | null = null;
  private readonly driveMessage = (event: MessageEvent) => {
    if (event.source !== this.drivePopup || event.data?.type !== 'ferreteria-google-drive') return;
    if (event.data.success) this.toast('Google Drive conectado correctamente');
    else this.toast('No se pudo completar la conexión con Google Drive');
    this.cargar();
  };

  constructor(private http: HttpClient, private snack: MatSnackBar) {}

  ngOnInit() {
    window.addEventListener('message', this.driveMessage);
    this.cargar();
  }

  ngOnDestroy() {
    window.removeEventListener('message', this.driveMessage);
    if (this.drivePopup && !this.drivePopup.closed) this.drivePopup.close();
  }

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
    const payload = {
      enabled: !!this.cfg.enabled,
      directory: this.cfg.directory,
      time: this.cfg.time,
      days: [0, 1, 2, 3, 4, 5, 6],
      google_drive_enabled: !!this.cfg.google_drive_enabled,
    };
    this.http.put('/config/backup/settings', payload).pipe(finalize(() => this.busy = false)).subscribe({
      next: () => { this.toast('Configuración guardada'); this.cargar(); },
      error: e => this.toast(getErrorMessage(e, 'Error al guardar'))
    });
  }

  conectarDrive() {
    this.drivePopup = window.open('', 'google-drive-backup', 'width=620,height=760');
    if (!this.drivePopup) {
      this.toast('El navegador bloqueó la ventana de Google. Habilite ventanas emergentes.');
      return;
    }
    this.drivePopup.document.write('<p style="font-family:sans-serif;padding:2rem">Preparando conexión segura con Google...</p>');
    this.busy = true;
    this.http.get<any>('/config/backup/google-drive/connect').pipe(finalize(() => this.busy = false)).subscribe({
      next: r => {
        if (this.drivePopup) this.drivePopup.location.href = r.authorization_url;
      },
      error: e => {
        this.drivePopup?.close();
        this.toast(getErrorMessage(e, 'No se pudo iniciar la conexión'));
      }
    });
  }

  desconectarDrive() {
    this.busy = true;
    this.http.post('/config/backup/google-drive/disconnect', { password: this.password }).pipe(finalize(() => this.busy = false)).subscribe({
      next: () => { this.password = ''; this.toast('Google Drive desconectado; los archivos existentes no se borraron'); this.cargar(); },
      error: e => this.toast(getErrorMessage(e, 'No se pudo desconectar'))
    });
  }

  generar() {
    this.busy = true;
    this.http.post<any>('/config/backup/run-configured', { password: this.password }).pipe(finalize(() => this.busy = false)).subscribe({
      next: r => {
        this.password = '';
        const suffix = r.google_drive?.status === 'error' ? ' (guardado localmente; falló Drive)' : '';
        this.toast(`Backup generado${suffix}`);
        this.cargar();
      },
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

  estadoGeneral() {
    if (this.cfg.last_status === 'partial') return 'Local correcto, Drive con error';
    return this.cfg.last_status || 'Sin ejecución';
  }

  localDate() {
    const d = new Date();
    return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
  }

  toast(msg: string) { this.snack.open(msg, 'Cerrar', { duration: 4000 }); }
}
