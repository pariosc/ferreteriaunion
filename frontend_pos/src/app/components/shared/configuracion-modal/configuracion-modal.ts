import { Component, signal, inject, OnInit } from '@angular/core';
import { CommonModule } from '@angular/common';
import { FormsModule } from '@angular/forms';
import { MatIconModule } from '@angular/material/icon';
import { MatButtonModule } from '@angular/material/button';
import { MatTabsModule } from '@angular/material/tabs';
import { MatSlideToggleModule } from '@angular/material/slide-toggle';
import { MatSelectModule } from '@angular/material/select';
import { MatDialog } from '@angular/material/dialog';
import { MatSnackBar, MatSnackBarModule } from '@angular/material/snack-bar';
import { HttpClient } from '@angular/common/http';
import { ReportingService, ConfigPOS } from '../../../services/reporting.service';
import { AuthService } from '../../../services/auth.service';
import { getErrorMessage } from '../../../utils/http-error';
import { ConfirmDialog } from '../confirm-dialog/confirm-dialog';

@Component({
  selector: 'app-configuracion-modal',
  standalone: true,
  imports: [
    CommonModule, FormsModule,
    MatIconModule, MatButtonModule,
    MatTabsModule, MatSlideToggleModule,
    MatSelectModule, MatSnackBarModule,
  ],
  templateUrl: './configuracion-modal.html',
  styleUrl: './configuracion-modal.scss',
})
export class ConfiguracionModalComponent implements OnInit {
  private http = inject(HttpClient);
  private dialog = inject(MatDialog);
  private snackBar = inject(MatSnackBar);
  private reportingService = inject(ReportingService);
  private authService = inject(AuthService);

  showModal = signal(false);
  selectedTab = signal(0);
  loadingBackup = signal(false);
  loadingRestore = signal(false);
  restoreFile: File | null = null;
  backupPassword = '';
  restorePassword = '';
  loadingWhatsApp = signal(false);
  whatsappConfig = signal({
    enabled: false,
    mode: 'manual',
    access_token: '',
    access_token_masked: '',
    has_access_token: false,
    phone_number_id: '',
    api_version: 'v20.0',
    template_preparado_listo: 'preparado_listo',
    template_language: 'es',
    default_country_code: '591',
  });

  posConfig = signal<ConfigPOS>({
    formatoImpresion: 'ticket',
    impresionAlCobrar: 'auto_ticket',
    limpiarCarritoAutomaticamente: true,
  });

  ngOnInit() {
    this.cargarConfig();
  }

  abrir(tabIndex = 0) {
    this.selectedTab.set(tabIndex);
    this.showModal.set(true);
    this.cargarConfig();
  }

  cerrar() {
    this.showModal.set(false);
  }

  private cargarConfig() {
    this.posConfig.set(this.reportingService.getConfig());
    if (this.authService.isAdmin()) this.cargarWhatsAppConfig();
  }

  private formatLocalDate(d: Date): string {
    const ye = d.getFullYear();
    const mo = String(d.getMonth() + 1).padStart(2, '0');
    const da = String(d.getDate()).padStart(2, '0');
    return `${ye}-${mo}-${da}`;
  }

  guardarConfigPOS() {
    this.reportingService.saveConfig(this.posConfig());
    this.toast('Configuración guardada correctamente');
  }

  cargarWhatsAppConfig() {
    this.http.get<any>('/config/whatsapp').subscribe({
      next: (cfg) => this.whatsappConfig.update(current => ({
        ...current,
        ...cfg,
        access_token: '',
      })),
      error: () => {}
    });
  }

  guardarWhatsAppConfig() {
    const cfg = this.whatsappConfig();
    this.loadingWhatsApp.set(true);
    this.http.put<any>('/config/whatsapp', {
      enabled: cfg.enabled,
      mode: cfg.mode,
      access_token: cfg.access_token?.trim() || undefined,
      phone_number_id: cfg.phone_number_id,
      api_version: cfg.api_version,
      template_preparado_listo: cfg.template_preparado_listo,
      template_language: cfg.template_language,
      default_country_code: cfg.default_country_code,
    }).subscribe({
      next: (saved) => {
        this.loadingWhatsApp.set(false);
        this.whatsappConfig.update(current => ({ ...current, ...saved, access_token: '' }));
        this.toast('Configuración de WhatsApp guardada');
      },
      error: (err) => {
        this.loadingWhatsApp.set(false);
        this.toast(getErrorMessage(err, 'Error al guardar WhatsApp'), 'error');
      }
    });
  }

  descargarBackup() {
    if (!this.backupPassword.trim()) {
      this.toast('Ingresa tu contraseña de administrador para descargar el respaldo', 'error');
      return;
    }
    this.loadingBackup.set(true);
    this.http.post('/config/backup', { password: this.backupPassword }, { responseType: 'blob' }).subscribe({
      next: (blob) => {
        this.loadingBackup.set(false);
        this.backupPassword = '';
        const url = URL.createObjectURL(blob);
        const a = document.createElement('a');
        a.href = url;
        a.download = `saavedra_colors_backup_${this.formatLocalDate(new Date())}.dump`;
        a.click();
        URL.revokeObjectURL(url);
        this.toast('Respaldo descargado correctamente');
      },
      error: (err) => {
        this.loadingBackup.set(false);
        this.toast(getErrorMessage(err, 'Error al generar respaldo'), 'error');
      }
    });
  }

  onRestoreFileSelected(event: Event) {
    const input = event.target as HTMLInputElement;
    if (input.files && input.files[0]) {
      this.restoreFile = input.files[0];
    }
  }

  restaurarBackup() {
    if (!this.restoreFile) {
      this.toast('Selecciona un archivo de respaldo primero', 'error');
      return;
    }
    if (!this.restorePassword.trim()) {
      this.toast('Ingresa tu contraseña de administrador para restaurar el respaldo', 'error');
      return;
    }
    this.dialog.open(ConfirmDialog, {
      width: '460px',
      data: {
        title: 'Restaurar respaldo',
        message: `¿Restaurar desde "${this.restoreFile!.name}"? Esto podría sobrescribir datos.`,
        confirmText: 'Restaurar',
        tone: 'danger',
        icon: 'restore'
      }
    }).afterClosed().subscribe(confirmed => {
      if (!confirmed) return;

      this.loadingRestore.set(true);
      const formData = new FormData();
      formData.append('file', this.restoreFile!);
      formData.append('password', this.restorePassword);

      this.http.post('/config/restore', formData).subscribe({
        next: () => {
          this.loadingRestore.set(false);
          this.restoreFile = null;
          this.restorePassword = '';
          this.toast('Respaldo restaurado correctamente');
        },
        error: (err) => {
          this.loadingRestore.set(false);
          this.toast(getErrorMessage(err, 'Error al restaurar respaldo'), 'error');
        }
      });
    });
  }

  private toast(msg: string, tipo: 'success' | 'error' = 'success') {
    this.snackBar.open(msg, 'Cerrar', {
      duration: 3500,
      panelClass: tipo === 'error' ? ['snack-error'] : ['snack-success'],
    });
  }
}
