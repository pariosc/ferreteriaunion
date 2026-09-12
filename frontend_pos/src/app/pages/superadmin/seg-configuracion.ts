import { Component, OnInit } from '@angular/core';
import { CommonModule } from '@angular/common';
import { DomSanitizer, SafeHtml } from '@angular/platform-browser';
import { FormsModule } from '@angular/forms';
import { MatButtonModule } from '@angular/material/button';
import { MatCardModule } from '@angular/material/card';
import { MatInputModule } from '@angular/material/input';
import { MatSelectModule } from '@angular/material/select';
import { MatIconModule } from '@angular/material/icon';
import { MatSnackBar, MatSnackBarModule } from '@angular/material/snack-bar';
import { finalize } from 'rxjs/operators';
import { SuperadminService } from '../../services/superadmin.service';
import { getErrorMessage } from '../../utils/http-error';

interface PoliticaPassword {
  min_longitud: number;
  requerir_mayusculas: boolean;
  requerir_numeros: boolean;
  requerir_especiales: boolean;
}

@Component({
  selector: 'app-seg-configuracion',
  standalone: true,
  imports: [CommonModule, FormsModule, MatButtonModule, MatCardModule, MatInputModule, MatSelectModule, MatIconModule, MatSnackBarModule],
  template: `
    <article class="card">
      <h2>Configuración de Seguridad</h2>
      <div *ngIf="loading" class="empty">Cargando configuración...</div>
      <div *ngIf="!loading && error" class="empty">{{ error }}</div>
      <p class="muted" *ngIf="!loading && !error">
        IP detectada: <strong>{{ config.ip_detectada || 'No disponible' }}</strong>.
        La whitelist protege a todos los usuarios excepto al superadmin, que conserva el acceso de emergencia con contraseña y 2FA cuando corresponda.
      </p>
      <div class="form-row" style="gap: 16px 24px;" *ngIf="!loading && !error">
        <mat-form-field appearance="outline">
          <mat-label>Estado whitelist</mat-label>
          <mat-select [(ngModel)]="config.whitelist_habilitada">
            <mat-option [value]="true">Activa</mat-option>
            <mat-option [value]="false">Desactivada</mat-option>
          </mat-select>
        </mat-form-field>
        <mat-form-field appearance="outline">
          <mat-label>IPs o redes CIDR (una por línea)</mat-label>
          <textarea matInput rows="3" [ngModel]="whitelistTexto" (ngModelChange)="actualizarWhitelist($event)" placeholder="192.168.1.25&#10;192.168.1.0/24"></textarea>
        </mat-form-field>
        <mat-form-field appearance="outline">
          <mat-label>Max duración sesión (min)</mat-label>
          <input matInput type="number" [(ngModel)]="config.sesion_max_duracion">
        </mat-form-field>
      </div>
      <div class="form-row" style="gap: 16px 24px; margin-top: 16px;" *ngIf="!loading && !error">
        <mat-form-field appearance="outline">
          <mat-label>2FA Requerido</mat-label>
          <mat-select [(ngModel)]="config['2fa_requerido']">
            <mat-option [value]="true">Sí</mat-option>
            <mat-option [value]="false">No</mat-option>
          </mat-select>
        </mat-form-field>
        <mat-form-field appearance="outline">
          <mat-label>Política de contraseña</mat-label>
          <mat-select [(ngModel)]="config.politica_password">
            <mat-option *ngFor="let p of politicas" [value]="p">
              Mín {{ p.min_longitud }} car {{ p.requerir_mayusculas ? '+ Mayús' : '' }} {{ p.requerir_numeros ? '+ Num' : '' }} {{ p.requerir_especiales ? '+ Esp' : '' }}
            </mat-option>
          </mat-select>
        </mat-form-field>
      </div>
      <div style="margin-top: 24px;" *ngIf="!loading">
        <button mat-raised-button color="primary" (click)="guardar()" [disabled]="saving || !!error">Guardar Configuración</button>
        <button mat-stroked-button (click)="cargar()" [disabled]="saving">Cargar Configuración Actual</button>
      </div>
    </article>

    <article class="card" style="margin-top: 16px;">
      <h2>Verificación en dos pasos (tu cuenta)</h2>

      <ng-container *ngIf="paso2fa === 'inicial'">
        <p class="muted">
          Estado: <strong [style.color]="estado2fa?.habilitado ? '#2e7d32' : '#b91c1c'">{{ estado2fa?.habilitado ? 'Activado' : 'Desactivado' }}</strong>
        </p>
        <button mat-raised-button color="primary" *ngIf="!estado2fa?.habilitado" [disabled]="busy2fa" (click)="iniciarActivacion()">Activar 2FA</button>

        <div *ngIf="estado2fa?.habilitado" class="form-row" style="gap: 16px; align-items: flex-end; margin-top: 8px;">
          <mat-form-field appearance="outline">
            <mat-label>Código actual (o de respaldo)</mat-label>
            <input matInput [(ngModel)]="codigoDesactivar" placeholder="123456">
          </mat-form-field>
          <button mat-stroked-button color="warn" [disabled]="busy2fa || !codigoDesactivar.trim()" (click)="desactivar()">Desactivar 2FA</button>
        </div>
      </ng-container>

      <ng-container *ngIf="paso2fa === 'confirmar'">
        <p class="muted">Escanea este código con Google Authenticator, Authy u otra app similar, o ingresa el secreto manualmente.</p>
        <div [innerHTML]="qrSvgSafe" style="width:200px; margin: 8px 0;"></div>
        <p class="muted">Secreto: <code>{{ secret2fa }}</code></p>
        <div class="form-row" style="gap: 16px; align-items: flex-end;">
          <mat-form-field appearance="outline">
            <mat-label>Código de la app</mat-label>
            <input matInput [(ngModel)]="codigoConfirmar" placeholder="123456">
          </mat-form-field>
          <button mat-raised-button color="primary" [disabled]="busy2fa || !codigoConfirmar.trim()" (click)="confirmar()">Confirmar</button>
          <button mat-button [disabled]="busy2fa" (click)="paso2fa = 'inicial'">Cancelar</button>
        </div>
      </ng-container>

      <ng-container *ngIf="paso2fa === 'codigos'">
        <p class="muted"><strong>2FA activado.</strong> Guarda estos códigos de respaldo en un lugar seguro — cada uno sirve una sola vez y no se van a volver a mostrar.</p>
        <ul class="backup-codes">
          <li *ngFor="let c of codigosRespaldo"><code>{{ c }}</code></li>
        </ul>
        <button mat-raised-button color="primary" (click)="paso2fa = 'inicial'">Listo</button>
      </ng-container>
    </article>
  `,
  styles: [`.backup-codes { display: grid; grid-template-columns: repeat(auto-fill, minmax(110px, 1fr)); gap: 8px; list-style: none; padding: 0; margin: 12px 0; } .backup-codes code { display: block; text-align: center; padding: 6px 8px; background: #f3f4f6; border-radius: 6px; font-size: 0.95rem; }`]
})
export class SegConfiguracion implements OnInit {
  config: any = {
    whitelist_habilitada: false,
    whitelist_ips: [],
    '2fa_requerido': false,
    politica_password: { min_longitud: 8, requerir_mayusculas: true, requerir_numeros: true, requerir_especiales: false },
    sesion_max_duracion: 60
  };
  politicas = [
    { min_longitud: 8, requerir_mayusculas: true, requerir_numeros: true, requerir_especiales: false },
    { min_longitud: 10, requerir_mayusculas: true, requerir_numeros: true, requerir_especiales: true },
    { min_longitud: 12, requerir_mayusculas: true, requerir_numeros: true, requerir_especiales: true }
  ];
  loading = false;
  saving = false;
  error = '';

  estado2fa: { habilitado: boolean } | null = null;
  paso2fa: 'inicial' | 'confirmar' | 'codigos' = 'inicial';
  busy2fa = false;
  secret2fa = '';
  qrSvgSafe: SafeHtml = '';
  codigoConfirmar = '';
  codigoDesactivar = '';
  codigosRespaldo: string[] = [];

  constructor(private superadmin: SuperadminService, private snack: MatSnackBar, private sanitizer: DomSanitizer) {}

  ngOnInit() {
    this.cargar();
    this.cargarEstado2FA();
  }

  cargarEstado2FA() {
    this.superadmin.obtenerEstado2FA().subscribe({
      next: (r) => this.estado2fa = r,
      error: () => this.estado2fa = null,
    });
  }

  iniciarActivacion() {
    this.busy2fa = true;
    this.superadmin.iniciar2FA().pipe(finalize(() => this.busy2fa = false)).subscribe({
      next: (r) => {
        this.secret2fa = r.secret;
        this.qrSvgSafe = this.sanitizer.bypassSecurityTrustHtml(r.qr_svg);
        this.codigoConfirmar = '';
        this.paso2fa = 'confirmar';
      },
      error: (e) => this.snack.open(getErrorMessage(e, 'Error iniciando la activación de 2FA'), 'Cerrar', { duration: 3000 })
    });
  }

  confirmar() {
    this.busy2fa = true;
    this.superadmin.activar2FA(this.codigoConfirmar.trim()).pipe(finalize(() => this.busy2fa = false)).subscribe({
      next: (r) => {
        this.codigosRespaldo = r.codigos_respaldo;
        this.paso2fa = 'codigos';
        this.cargarEstado2FA();
      },
      error: (e) => this.snack.open(getErrorMessage(e, 'Código inválido'), 'Cerrar', { duration: 3000 })
    });
  }

  desactivar() {
    this.busy2fa = true;
    this.superadmin.desactivar2FA(this.codigoDesactivar.trim()).pipe(finalize(() => this.busy2fa = false)).subscribe({
      next: () => {
        this.codigoDesactivar = '';
        this.snack.open('2FA desactivado', 'Cerrar', { duration: 3000 });
        this.cargarEstado2FA();
      },
      error: (e) => this.snack.open(getErrorMessage(e, 'Código inválido'), 'Cerrar', { duration: 3000 })
    });
  }

  cargar() {
    this.loading = true;
    this.error = '';
    this.superadmin.getConfiguracionSeguridad().pipe(finalize(() => this.loading = false)).subscribe({
      next: (data: any) => {
        this.config = { ...this.config, ...data };
      },
      error: (e) => {
        this.error = getErrorMessage(e, 'Error cargando configuración');
        this.snack.open(this.error, 'Cerrar', { duration: 3000 });
      }
    });
  }

  get whitelistTexto() {
    return (this.config.whitelist_ips || []).join('\n');
  }

  actualizarWhitelist(value: string) {
    this.config.whitelist_ips = value.split('\n').map(ip => ip.trim()).filter(ip => ip.length > 0);
  }

  guardar() {
    if (this.config.whitelist_habilitada && !(this.config.whitelist_ips || []).length) {
      this.snack.open('Agrega al menos una IP o red CIDR antes de activar la whitelist', 'Cerrar', { duration: 4000 });
      return;
    }
    this.saving = true;
    this.superadmin.updateConfiguracionSeguridad(this.config).pipe(finalize(() => this.saving = false)).subscribe({
      next: () => {
        this.snack.open('Configuración guardada exitosamente', 'Cerrar', { duration: 3000 });
      },
      error: (e) => {
        this.snack.open(getErrorMessage(e, 'Error guardando configuración'), 'Cerrar', { duration: 3000 });
      }
    });
  }
}
