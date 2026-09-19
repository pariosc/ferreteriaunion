import { Component, OnDestroy, OnInit } from '@angular/core';
import { CommonModule } from '@angular/common';
import { FormsModule } from '@angular/forms';
import { HttpClient } from '@angular/common/http';
import { MatButtonModule } from '@angular/material/button';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatInputModule } from '@angular/material/input';
import { MatSlideToggleModule } from '@angular/material/slide-toggle';
import { MatDialog, MatDialogModule } from '@angular/material/dialog';
import { MatSnackBar, MatSnackBarModule } from '@angular/material/snack-bar';
import { finalize } from 'rxjs/operators';
import { getErrorMessage } from '../../utils/http-error';
import { WebSocketService } from '../../services/websocket.service';
import { Subscription } from 'rxjs';
import { ConfirmDialog } from '../../components/shared/confirm-dialog/confirm-dialog';

@Component({
  selector: 'app-backups-superadmin',
  standalone: true,
  imports: [CommonModule, FormsModule, MatButtonModule, MatFormFieldModule, MatInputModule, MatSlideToggleModule, MatSnackBarModule, MatDialogModule],
  template: `
  <section class="sa-page">
    <header class="sa-header"><div><h1>Backups</h1><p class="sub">Una copia general protege todas las cuentas y sucursales del sistema.</p></div></header>
    <div class="empty" *ngIf="loading">Cargando configuración...</div>
    <div class="empty" *ngIf="!loading && error">{{ error }}</div>

    <ng-container *ngIf="!loading && !error">
      <article class="card">
        <h2>Respaldo automático</h2>
         <p class="muted">Se ejecuta una vez al día (hora de Bolivia) y conserva las 3 copias más recientes de cada formato: DUMP para recuperación rápida y FUBACKUP cifrado con BD + imágenes.</p>
        <div class="form-row">
          <mat-slide-toggle [(ngModel)]="cfg.enabled" [disabled]="!cfg.encryption_configured">Activo diariamente</mat-slide-toggle>
          <mat-form-field appearance="outline"><mat-label>Directorio local</mat-label><input matInput [(ngModel)]="cfg.directory"><mat-hint>En VPS con Docker use /app/backups</mat-hint></mat-form-field>
          <mat-form-field appearance="outline"><mat-label>Hora</mat-label><input matInput type="time" [(ngModel)]="cfg.time"></mat-form-field>
          <button mat-raised-button color="primary" (click)="guardar()" [disabled]="busy">Guardar</button>
        </div>
        <div class="notice" *ngIf="!cfg.encryption_configured">Falta BACKUP_ENCRYPTION_KEY en el VPS. Sin esta clave no se puede activar ni generar el respaldo completo.</div>
        <p class="status">Última ejecución: {{ cfg.last_run_at || 'Pendiente' }} · Estado: {{ estadoGeneral() }}</p>
        <p class="error-text" *ngIf="cfg.stale">Atención: no existe un respaldo correcto reciente dentro de las últimas 26 horas.</p>
        <div class="backup-files" *ngIf="cfg.local_latest_dump || cfg.local_latest_encrypted">
          <span><strong>DUMP:</strong> {{ cfg.local_latest_dump?.name || 'Pendiente' }} <small *ngIf="cfg.local_latest_dump">({{ formatBytes(cfg.local_latest_dump.size) }})</small></span>
          <span><strong>FUBACKUP:</strong> {{ cfg.local_latest_encrypted?.name || 'Pendiente' }} <small *ngIf="cfg.local_latest_encrypted">({{ formatBytes(cfg.local_latest_encrypted.size) }})</small></span>
        </div>
        <p class="muted" *ngIf="cfg.last_status === 'error' || cfg.last_status === 'partial'">Intentos automáticos del día: {{ cfg.attempts_count || 0 }} de 3. Los fallos se reintentan cada 30 minutos.</p>
        <p class="error-text" *ngIf="cfg.last_error">{{ cfg.last_error }}</p>
      </article>

      <article class="card pc-card">
        <div class="card-title"><div><h2>Respaldo automático en esta PC</h2><p class="muted">Requiere Chrome o Edge, HTTPS y mantener abierta esta página. El permiso se recuerda en este navegador.</p></div><span class="badge" [class.ok]="pcBackup.status === 'connected'">{{ pcBackup.statusLabel }}</span></div>
        <div class="form-row"><button mat-raised-button color="primary" (click)="elegirCarpetaPC()" [disabled]="busy">{{ pcBackup.handle ? 'Reactivar acceso' : 'Elegir carpeta en esta PC' }}</button><span class="muted" *ngIf="pcBackup.name">Último archivo: {{ pcBackup.name }}</span></div>
        <p class="muted" *ngIf="pcBackup.lastError">{{ pcBackup.lastError }}</p>
      </article>

      <article class="card drive-card">
        <div class="card-title"><div><h2>Google Drive</h2><p class="muted">Copia externa cifrada con base de datos, imágenes y manifiesto de integridad, subida vía rclone.</p></div><span class="badge" [class.ok]="cfg.google_drive_connected">{{ cfg.google_drive_connected ? 'Configurado' : 'Sin configurar' }}</span></div>

         <div class="drive-credentials">
           <h3>Conectar cuenta (una sola vez)</h3>
           <p class="muted">En tu computadora corré <code>rclone authorize "drive"</code> (instala rclone si hace falta: rclone.org/downloads). Se abre el login de Google en tu navegador; al terminar, pegá acá el bloque de texto (JSON) que la terminal imprime.</p>
           <div class="form-row"><mat-form-field appearance="outline"><mat-label>Nombre del remote</mat-label><input matInput [(ngModel)]="cfg.google_drive_remote" placeholder="gdrive"></mat-form-field><mat-form-field appearance="outline"><mat-label>Carpeta (opcional)</mat-label><input matInput [(ngModel)]="cfg.google_drive_carpeta" placeholder="ferreteria-union-backups"></mat-form-field></div>
           <div class="form-row"><mat-form-field appearance="outline"><mat-label>Token de "rclone authorize"</mat-label><textarea matInput rows="3" [(ngModel)]="driveAuthToken" placeholder="Pega acá el JSON completo"></textarea></mat-form-field></div>
           <div class="form-row">
             <button mat-raised-button color="primary" (click)="autorizarDrive()" [disabled]="busy">Autorizar</button>
             <button mat-stroked-button (click)="guardarDriveConfig()" [disabled]="busy">Guardar remote/carpeta</button>
             <button mat-stroked-button (click)="probarDriveConfig()" [disabled]="busy || !cfg.google_drive_remote">Probar conexión</button>
           </div>
         </div>
        <div class="notice" *ngIf="!cfg.encryption_configured">Falta BACKUP_ENCRYPTION_KEY. Guárdala también fuera del servidor: sin ella no se podrá recuperar la copia cifrada.</div>
        <p class="muted">Retención: 7 diarias + 4 semanales + 3 mensuales. Una misma copia puede cubrir varios periodos, por lo que no se duplica.</p>
        <div class="form-row">
          <mat-slide-toggle [(ngModel)]="cfg.google_drive_enabled" [disabled]="!cfg.google_drive_connected || !cfg.encryption_configured">Subir backups automáticos</mat-slide-toggle>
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

      <article class="card restore-card">
        <h2>Restauración controlada</h2>
        <p class="muted">Valida el archivo, crea un respaldo preventivo, bloquea temporalmente las operaciones y restaura la base en una sola transacción.</p>
        <div class="notice" *ngIf="!cfg.restore_enabled">La restauración está deshabilitada en el VPS. Active temporalmente ENABLE_DB_RESTORE solo durante una recuperación planificada.</div>
        <div class="form-row">
          <mat-form-field appearance="outline"><mat-label>Contraseña de superadmin</mat-label><input matInput type="password" [(ngModel)]="restorePassword"></mat-form-field>
          <label class="file-picker">
            <input type="file" accept=".dump,.backup,.fubackup" (change)="seleccionarRestore($event)">
            <span>{{ restoreFile?.name || 'Seleccionar respaldo' }}</span>
          </label>
          <button mat-raised-button color="warn" (click)="restaurar()" [disabled]="busy || !cfg.restore_enabled || !restorePassword || !restoreFile">Restaurar</button>
        </div>
      </article>
    </ng-container>
  </section>`,
  styles: [`
    .card { padding: 20px; border-radius: 14px; background: var(--fu-surface-3); color: var(--fu-text-primary); border: 1px solid var(--fu-border); box-shadow: var(--fu-shadow-sm); }
    .drive-card, .actions-card, .restore-card { margin-top: 14px; }
    .drive-credentials { margin-top: 16px; padding: 14px; border: 1px solid var(--fu-border); border-radius: 10px; background: var(--fu-surface-2); }
    .drive-credentials h3 { margin: 0 0 4px; font-size: 15px; }
    h2 { margin: 0 0 6px; font-size: 18px; }
    .form-row { display: flex; align-items: center; flex-wrap: wrap; gap: 14px; margin-top: 16px; }
    mat-form-field { min-width: 190px; flex: 1 1 220px; }
    .muted, .status { color: var(--fu-text-muted); }
    .card-title { display: flex; align-items: flex-start; justify-content: space-between; gap: 14px; }
    .badge { white-space: nowrap; padding: 5px 10px; border-radius: 999px; color: var(--fu-text-muted); background: var(--fu-surface-2); font-size: 12px; }
    .badge.ok { color: var(--fu-success); background: var(--fu-success-soft); }
    .notice { padding: 10px 12px; margin-top: 12px; border-radius: 8px; color: var(--fu-warning); background: var(--fu-warning-soft); border: 1px solid rgba(229,164,58,.22); }
    .error-text { color: var(--fu-danger); overflow-wrap: anywhere; }
    .backup-files { display: grid; gap: 6px; padding: 10px 12px; margin-top: 12px; border-radius: 8px; background: var(--fu-surface-2); color: var(--fu-text-secondary); overflow-wrap: anywhere; }
    .file-picker { min-height: 54px; padding: 0 16px; display: inline-flex; align-items: center; border: 1px solid var(--fu-border); border-radius: 8px; cursor: pointer; color: var(--fu-text-primary); }
    .file-picker input { position: absolute; width: 1px; height: 1px; opacity: 0; pointer-events: none; }
    @media (max-width: 700px) { .form-row { align-items: stretch; } .form-row > * { width: 100%; } .card-title { flex-direction: column; } }
  `]
})
export class BackupsSuperadmin implements OnInit, OnDestroy {
  cfg: any = { enabled: false, directory: '/app/backups', time: '22:00', days: [0, 1, 2, 3, 4, 5, 6], google_drive_enabled: false, google_drive_remote: '', google_drive_carpeta: '', restore_enabled: false };
  password = '';
  loading = false;
  busy = false;
  error = '';
  restoreFile: File | null = null;
  restorePassword = '';
  driveAuthToken = '';
  private wsSub?: Subscription;
  private pcPollTimer?: number;
  private copyingToPc = false;
  pcBackup: { handle: any; status: 'unsupported' | 'disconnected' | 'connected'; statusLabel: string; name: string; lastError: string } = { handle: null, status: 'disconnected', statusLabel: 'No configurado', name: '', lastError: '' };

  constructor(private http: HttpClient, private snack: MatSnackBar, private webSocket: WebSocketService, private dialog: MatDialog) {}

  ngOnInit() {
    this.wsSub = this.webSocket.on('config_actualizada').subscribe(message => {
      if (String(message.data?.tipo || '').startsWith('backup_')) this.copiarUltimoBackupPC();
    });
    this.restaurarCarpetaPC();
    this.pcPollTimer = window.setInterval(() => this.copiarUltimoBackupPC(), 60_000);
    this.cargar();
  }

  ngOnDestroy() {
    this.wsSub?.unsubscribe();
    if (this.pcPollTimer) window.clearInterval(this.pcPollTimer);
  }

  async elegirCarpetaPC() {
    const picker = (window as any).showDirectoryPicker;
    if (!picker) { this.pcBackup = { ...this.pcBackup, status: 'unsupported', statusLabel: 'Use Chrome o Edge', lastError: 'Este navegador no soporta selección segura de carpetas.' }; return; }
    try {
      const handle = await picker({ mode: 'readwrite' });
      const permission = await handle.requestPermission({ mode: 'readwrite' });
      if (permission !== 'granted') throw new Error('Permiso de escritura no concedido');
      await this.guardarCarpetaPC(handle);
      this.pcBackup = { ...this.pcBackup, handle, status: 'connected', statusLabel: 'Carpeta conectada', lastError: '' };
      await this.copiarUltimoBackupPC();
    } catch (error: any) {
      if (error?.name === 'AbortError') return;
      this.pcBackup = { ...this.pcBackup, status: 'disconnected', statusLabel: 'Permiso pendiente', lastError: error?.message || 'No se pudo conectar la carpeta' };
    }
  }

  private async copiarUltimoBackupPC() {
    if (!this.pcBackup.handle || this.copyingToPc) return;
    this.copyingToPc = true;
    try {
      const permission = await this.pcBackup.handle.queryPermission({ mode: 'readwrite' });
      if (permission !== 'granted') {
        this.pcBackup = { ...this.pcBackup, status: 'disconnected', statusLabel: 'Reactivar acceso', lastError: 'El navegador requiere confirmar nuevamente el permiso de la carpeta.' };
        return;
      }
      const latest = await this.http.get<any>('/config/backup/latest').toPromise();
      if (!latest?.name) return;
      if (latest.name === this.pcBackup.name) return;
      const blob = await this.http.get(`/config/backup/download/${encodeURIComponent(latest.name)}`, { responseType: 'blob' }).toPromise();
      if (!blob) throw new Error('El servidor no devolvió el archivo de backup');
      if (Number(latest.size) !== blob.size) throw new Error('El tamaño descargado no coincide con el backup del servidor');
      const file = await this.pcBackup.handle.getFileHandle(latest.name, { create: true });
      const writable = await file.createWritable();
      await writable.write(blob);
      await writable.close();
      this.pcBackup = { ...this.pcBackup, name: latest.name, lastError: '' };
    } catch (error: any) {
      this.pcBackup = { ...this.pcBackup, lastError: error?.message || 'No se pudo copiar el backup a esta PC' };
    } finally {
      this.copyingToPc = false;
    }
  }

  private async restaurarCarpetaPC() {
    if (!(window as any).showDirectoryPicker) {
      this.pcBackup = { ...this.pcBackup, status: 'unsupported', statusLabel: 'Use Chrome o Edge' };
      return;
    }
    try {
      const handle = await this.leerCarpetaPC();
      if (!handle) return;
      const permission = await handle.queryPermission({ mode: 'readwrite' });
      this.pcBackup = {
        ...this.pcBackup,
        handle,
        status: permission === 'granted' ? 'connected' : 'disconnected',
        statusLabel: permission === 'granted' ? 'Carpeta conectada' : 'Reactivar acceso',
      };
      if (permission === 'granted') await this.copiarUltimoBackupPC();
    } catch (error: any) {
      this.pcBackup = { ...this.pcBackup, status: 'disconnected', statusLabel: 'Configurar carpeta', lastError: error?.message || 'No se pudo recuperar la carpeta guardada' };
    }
  }

  private abrirDbPC(): Promise<IDBDatabase> {
    return new Promise((resolve, reject) => {
      const request = indexedDB.open('ferreteria-union-backups', 1);
      request.onupgradeneeded = () => request.result.createObjectStore('handles');
      request.onsuccess = () => resolve(request.result);
      request.onerror = () => reject(request.error);
    });
  }

  private async guardarCarpetaPC(handle: any) {
    const db = await this.abrirDbPC();
    await new Promise<void>((resolve, reject) => {
      const transaction = db.transaction('handles', 'readwrite');
      transaction.objectStore('handles').put(handle, 'backup-directory');
      transaction.oncomplete = () => resolve();
      transaction.onerror = () => reject(transaction.error);
    });
    db.close();
  }

  private async leerCarpetaPC(): Promise<any | null> {
    const db = await this.abrirDbPC();
    const handle = await new Promise<any | null>((resolve, reject) => {
      const request = db.transaction('handles', 'readonly').objectStore('handles').get('backup-directory');
      request.onsuccess = () => resolve(request.result || null);
      request.onerror = () => reject(request.error);
    });
    db.close();
    return handle;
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

  autorizarDrive() {
    const remote = (this.cfg.google_drive_remote || '').trim();
    const token = this.driveAuthToken.trim();
    if (!remote) { this.toast('Ingresa primero el nombre del remote (ej: gdrive)'); return; }
    if (!token) { this.toast('Pega el token que te dio "rclone authorize"'); return; }
    this.busy = true;
    this.http.post('/config/backup/drive/authorize', { remote, token }).pipe(finalize(() => this.busy = false)).subscribe({
      next: () => { this.driveAuthToken = ''; this.toast('Google Drive autorizado correctamente'); this.cargar(); },
      error: e => this.toast(getErrorMessage(e, 'No se pudo autorizar Google Drive'))
    });
  }

  guardarDriveConfig() {
    const remote = (this.cfg.google_drive_remote || '').trim();
    if (!remote) { this.toast('Ingresa el nombre del remote de rclone (ej: gdrive)'); return; }
    this.busy = true;
    this.http.put<any>('/config/backup/drive', {
      enabled: !!this.cfg.google_drive_enabled,
      remote,
      carpeta: (this.cfg.google_drive_carpeta || '').trim(),
    }).pipe(finalize(() => this.busy = false)).subscribe({
      next: r => { this.cfg = { ...this.cfg, ...r }; this.toast('Configuración de Google Drive guardada'); },
      error: e => this.toast(getErrorMessage(e, 'Error al guardar configuración de Drive'))
    });
  }

  probarDriveConfig() {
    this.busy = true;
    this.http.post('/config/backup/drive/test', {}).pipe(finalize(() => this.busy = false)).subscribe({
      next: () => this.toast('Conexión correcta con Google Drive'),
      error: e => this.toast(getErrorMessage(e, 'No se pudo conectar con Google Drive'))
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

  seleccionarRestore(event: Event) {
    const input = event.target as HTMLInputElement;
    this.restoreFile = input.files?.[0] || null;
  }

  restaurar() {
    if (!this.restoreFile || !this.restorePassword) return;
    this.dialog.open(ConfirmDialog, {
      width: '500px',
      data: {
        title: 'Restaurar respaldo completo',
        message: `Se pondrá el sistema en mantenimiento y se reemplazarán los datos con “${this.restoreFile.name}”. Se creará primero una copia de seguridad. ¿Desea continuar?`,
        confirmText: 'Restaurar ahora',
        tone: 'danger',
        icon: 'restore',
      },
    }).afterClosed().subscribe(confirmed => {
      if (!confirmed || !this.restoreFile) return;
      const form = new FormData();
      form.append('file', this.restoreFile);
      form.append('password', this.restorePassword);
      this.busy = true;
      this.http.post<any>('/config/restore', form).pipe(finalize(() => this.busy = false)).subscribe({
        next: result => {
          this.restoreFile = null;
          this.restorePassword = '';
          this.toast(`Restauración completada. Copia preventiva: ${result.safety_backup?.path || 'creada'}`);
          this.cargar();
        },
        error: e => this.toast(getErrorMessage(e, 'No se pudo restaurar el respaldo')),
      });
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

  formatBytes(value: number) {
    const bytes = Number(value || 0);
    if (bytes < 1024) return `${bytes} B`;
    if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
    if (bytes < 1024 * 1024 * 1024) return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
    return `${(bytes / (1024 * 1024 * 1024)).toFixed(2)} GB`;
  }

  toast(msg: string) { this.snack.open(msg, 'Cerrar', { duration: 4000 }); }
}
