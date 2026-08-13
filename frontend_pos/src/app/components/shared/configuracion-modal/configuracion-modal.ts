import { Component, signal, inject, OnDestroy, OnInit } from '@angular/core';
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
import { LiveRefreshService } from '../../../services/live-refresh.service';
import { Subscription } from 'rxjs';
import { AutoSelectDirective } from '../../../directives/auto-select.directive';

@Component({
  selector: 'app-configuracion-modal',
  standalone: true,
  imports: [
    CommonModule, FormsModule,
    MatIconModule, MatButtonModule,
    MatTabsModule, MatSlideToggleModule,
    MatSelectModule, MatSnackBarModule, AutoSelectDirective,
  ],
  templateUrl: './configuracion-modal.html',
  styleUrl: './configuracion-modal.scss',
})
export class ConfiguracionModalComponent implements OnInit, OnDestroy {
  private http = inject(HttpClient);
  private dialog = inject(MatDialog);
  private snackBar = inject(MatSnackBar);
  private reportingService = inject(ReportingService);
  private authService = inject(AuthService);
  private liveRefresh = inject(LiveRefreshService);
  private liveSub?: Subscription;

  showModal = signal(false);
  selectedTab = signal(0);
  loadingBackup = signal(false);
  loadingRestore = signal(false);
  loadingBackupSettings = signal(false);
  loadingConfiguredBackup = signal(false);
  restoreFile: File | null = null;
  backupPassword = '';
  configuredBackupPassword = '';
  restorePassword = '';
  loadingWhatsApp = signal(false);
  loadingPrecios = signal(false);
  politicaPrecios = signal({
    descuento_maximo_porcentaje: 0,
    margen_minimo_global_porcentaje: 0,
  });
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
  backupConfig = signal({
    enabled: false,
    directory: '/app/backups',
    time: '22:00',
    days: [0, 1, 2, 3, 4, 5, 6] as number[],
    last_run_date: null as string | null,
    last_run_at: null as string | null,
    last_status: null as string | null,
    last_error: null as string | null,
    server_now: null as string | null,
    server_time: null as string | null,
    server_weekday: null as number | null,
  });
  backupDays = [
    { value: 0, label: 'Lun' },
    { value: 1, label: 'Mar' },
    { value: 2, label: 'Mié' },
    { value: 3, label: 'Jue' },
    { value: 4, label: 'Vie' },
    { value: 5, label: 'Sáb' },
    { value: 6, label: 'Dom' },
  ];

  posConfig = signal<ConfigPOS>({
    formatoImpresion: 'ticket',
    impresionAlCobrar: 'auto_ticket',
    limpiarCarritoAutomaticamente: true,
  });

  ngOnInit() {
    this.cargarConfig();
    this.liveSub = this.liveRefresh.register({
      events: ['config_actualizada', 'politica_precios_actualizada', 'precios_actualizados'],
      scopes: ['configuracion', 'precios'],
      refresh: () => this.cargarConfig(),
    });
  }

  ngOnDestroy() {
    this.liveSub?.unsubscribe();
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
    if (this.authService.isAdmin()) {
      this.cargarWhatsAppConfig();
      this.cargarPoliticaPrecios();
      this.cargarBackupConfig();
    }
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

  cargarPoliticaPrecios() {
    this.http.get<any>('/config/precios').subscribe({
      next: (cfg) => this.politicaPrecios.set(cfg),
      error: () => {}
    });
  }

  guardarPoliticaPrecios() {
    const cfg = this.politicaPrecios();
    this.loadingPrecios.set(true);
    this.http.put<any>('/config/precios', cfg).subscribe({
      next: (saved) => {
        this.loadingPrecios.set(false);
        this.politicaPrecios.set(saved);
        this.toast('Política de precios guardada');
      },
      error: (err) => {
        this.loadingPrecios.set(false);
        this.toast(getErrorMessage(err, 'Error al guardar política de precios'), 'error');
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
        a.download = `ferreteria_union_backup_${this.formatLocalDate(new Date())}.dump`;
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

  cargarBackupConfig() {
    this.http.get<any>('/config/backup/settings').subscribe({
      next: (cfg) => this.backupConfig.update(current => ({ ...current, ...cfg, days: cfg.days || current.days })),
      error: () => {}
    });
  }

  toggleBackupDay(day: number) {
    this.backupConfig.update(cfg => {
      const exists = cfg.days.includes(day);
      const days = exists ? cfg.days.filter(d => d !== day) : [...cfg.days, day].sort((a, b) => a - b);
      return { ...cfg, days };
    });
  }

  guardarBackupConfig() {
    const cfg = this.backupConfig();
    if (!cfg.directory.trim()) {
      this.toast('Ingrese una ruta para guardar respaldos automáticos', 'error');
      return;
    }
    if (cfg.days.length === 0) {
      this.toast('Seleccione al menos un día para el respaldo automático', 'error');
      return;
    }
    this.loadingBackupSettings.set(true);
    this.http.put<any>('/config/backup/settings', {
      enabled: cfg.enabled,
      directory: cfg.directory.trim(),
      time: cfg.time,
      days: cfg.days,
    }).subscribe({
      next: (saved) => {
        this.loadingBackupSettings.set(false);
        this.backupConfig.update(current => ({ ...current, ...saved, days: saved.days || current.days }));
        this.toast('Configuración de respaldos guardada');
      },
      error: (err) => {
        this.loadingBackupSettings.set(false);
        this.toast(getErrorMessage(err, 'Error al guardar configuración de respaldos'), 'error');
      }
    });
  }

  generarBackupConfigurado() {
    if (!this.configuredBackupPassword.trim()) {
      this.toast('Ingresa tu contraseña de administrador para generar el respaldo', 'error');
      return;
    }
    this.loadingConfiguredBackup.set(true);
    this.http.post<any>('/config/backup/run-configured', { password: this.configuredBackupPassword }).subscribe({
      next: (res) => {
        this.loadingConfiguredBackup.set(false);
        this.configuredBackupPassword = '';
        this.cargarBackupConfig();
        this.toast(`Respaldo generado en ${res.path}`);
      },
      error: (err) => {
        this.loadingConfiguredBackup.set(false);
        this.toast(getErrorMessage(err, 'Error al generar respaldo configurado'), 'error');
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
