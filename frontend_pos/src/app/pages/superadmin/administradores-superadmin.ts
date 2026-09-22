import { Component, OnInit } from '@angular/core';
import { CommonModule } from '@angular/common';
import { FormsModule } from '@angular/forms';
import { MatButtonModule } from '@angular/material/button';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatInputModule } from '@angular/material/input';
import { MatSlideToggleModule } from '@angular/material/slide-toggle';
import { MatSnackBar, MatSnackBarModule } from '@angular/material/snack-bar';
import { MatDialog, MatDialogModule } from '@angular/material/dialog';
import { of } from 'rxjs';
import { finalize, switchMap } from 'rxjs/operators';
import {
  CuentaAdminResumen,
  DuenoCuentaCreate,
  EstadoLicencia,
  SuperadminService,
} from '../../services/superadmin.service';
import { getErrorMessage } from '../../utils/http-error';
import { ConfirmDialog } from '../../components/shared/confirm-dialog/confirm-dialog';
import { TempPasswordDialog } from '../usuarios/temp-password-dialog';

@Component({
  selector: 'app-administradores-superadmin',
  standalone: true,
  imports: [
    CommonModule,
    FormsModule,
    MatButtonModule,
    MatFormFieldModule,
    MatInputModule,
    MatSlideToggleModule,
    MatSnackBarModule,
    MatDialogModule,
  ],
  template: `
    <section class="sa-page">
      <header class="sa-header">
        <div>
          <h1>Administradores</h1>
          <p class="sub">Cuentas administrativas y acceso del dueño principal.</p>
        </div>
      </header>

      <div class="empty" *ngIf="loading">Cargando administradores...</div>
      <div class="empty" *ngIf="!loading && error">{{ error }}</div>

      <div class="card account-form">
        <div class="section-heading">
          <div>
            <h2>{{ editando ? 'Editar cuenta' : 'Nueva cuenta y administrador dueño' }}</h2>
            <p class="muted" *ngIf="!editando">El dueño recibirá una contraseña temporal y deberá cambiarla al ingresar.</p>
          </div>
        </div>

        <div class="form-grid">
          <mat-form-field appearance="outline">
            <mat-label>Nombre de la cuenta</mat-label>
            <input matInput [(ngModel)]="form.nombre" placeholder="Ej. Ferretería Central">
          </mat-form-field>
          <mat-form-field appearance="outline">
            <mat-label>Código</mat-label>
            <input matInput [(ngModel)]="form.codigo" placeholder="ferreteria-central">
          </mat-form-field>
          <mat-slide-toggle [(ngModel)]="form.esta_activo">Cuenta activa</mat-slide-toggle>
        </div>

        <div class="owner-block" *ngIf="!editando || editando.dueno">
          <h3>Administrador dueño</h3>
          <p class="muted" *ngIf="editando">Cambiar usuario o correo no reinicia su contraseña; para eso usá "Recuperar acceso".</p>
          <div class="form-grid owner-grid">
            <mat-form-field appearance="outline">
              <mat-label>Nombre completo</mat-label>
              <input matInput [(ngModel)]="duenoForm.nombre_completo">
            </mat-form-field>
            <mat-form-field appearance="outline">
              <mat-label>Usuario para ingresar</mat-label>
              <input matInput [(ngModel)]="duenoForm.nombre_usuario" autocomplete="off">
            </mat-form-field>
            <mat-form-field appearance="outline">
              <mat-label>Correo</mat-label>
              <input matInput type="email" [(ngModel)]="duenoForm.correo">
            </mat-form-field>
            <mat-form-field appearance="outline">
              <mat-label>Teléfono (opcional)</mat-label>
              <input matInput [(ngModel)]="duenoForm.telefono">
            </mat-form-field>
          </div>
        </div>

        <div class="license-block" *ngIf="!editando && licencia?.requiere_clave">
          <p class="muted">
            Ya existen {{ licencia?.cuentas_registradas }} de {{ licencia?.max_cuentas }} cuentas administradoras permitidas.
            <ng-container *ngIf="licencia?.clave_configurada; else sinClave">Para crear otra ingrese la clave del propietario del sistema.</ng-container>
            <ng-template #sinClave>Solo el propietario puede ampliar este límite en la configuración del servidor.</ng-template>
          </p>
          <mat-form-field appearance="outline" *ngIf="licencia?.clave_configurada">
            <mat-label>Clave del propietario</mat-label>
            <input matInput type="password" [(ngModel)]="clavePropietario" autocomplete="off">
          </mat-form-field>
        </div>

        <div class="form-actions">
          <button mat-raised-button color="primary" [disabled]="busy" (click)="guardar()">
            {{ editando ? 'Guardar cambios' : 'Crear cuenta y dueño' }}
          </button>
          <button mat-button *ngIf="editando" [disabled]="busy" (click)="cancelarEdicion()">Cancelar</button>
        </div>
      </div>

      <div class="card owner-repair" *ngIf="creandoDuenoPara">
        <div class="section-heading">
          <div>
            <h2>Crear dueño para {{ creandoDuenoPara.nombre }}</h2>
            <p class="muted">Esta cuenta existe, pero todavía no tiene un administrador principal.</p>
          </div>
        </div>
        <div class="form-grid owner-grid">
          <mat-form-field appearance="outline">
            <mat-label>Nombre completo</mat-label>
            <input matInput [(ngModel)]="duenoExistenteForm.nombre_completo">
          </mat-form-field>
          <mat-form-field appearance="outline">
            <mat-label>Usuario para ingresar</mat-label>
            <input matInput [(ngModel)]="duenoExistenteForm.nombre_usuario" autocomplete="off">
          </mat-form-field>
          <mat-form-field appearance="outline">
            <mat-label>Correo</mat-label>
            <input matInput type="email" [(ngModel)]="duenoExistenteForm.correo">
          </mat-form-field>
          <mat-form-field appearance="outline">
            <mat-label>Teléfono (opcional)</mat-label>
            <input matInput [(ngModel)]="duenoExistenteForm.telefono">
          </mat-form-field>
        </div>
        <div class="form-actions">
          <button mat-raised-button color="primary" [disabled]="busy" (click)="guardarDuenoExistente()">Crear administrador dueño</button>
          <button mat-button [disabled]="busy" (click)="cancelarDuenoExistente()">Cancelar</button>
        </div>
      </div>

      <div class="table-wrap">
        <table>
          <thead>
            <tr>
              <th>Cuenta</th>
              <th>Administrador dueño</th>
              <th>Estado</th>
              <th>Usuarios</th>
              <th>Sucursales</th>
              <th>Almacenes</th>
              <th>Acciones</th>
            </tr>
          </thead>
          <tbody>
            <tr *ngFor="let c of cuentas">
              <td><strong>{{ c.nombre }}</strong><br><span class="muted">{{ c.codigo }}</span></td>
              <td>
                <ng-container *ngIf="c.dueno; else sinDueno">
                  <strong>{{ c.dueno.nombre_completo || c.dueno.nombre_usuario }}</strong><br>
                  <span class="muted">{{ c.dueno.nombre_usuario }} · {{ c.dueno.correo }}</span><br>
                  <span class="badge" [class.ok]="c.dueno.esta_activo" [class.danger]="!c.dueno.esta_activo">
                    {{ c.dueno.esta_activo ? 'Activo' : 'Inactivo' }}
                  </span>
                  <span class="badge pending" *ngIf="c.dueno.debe_cambiar_password">Cambio de clave pendiente</span>
                </ng-container>
                <ng-template #sinDueno><span class="badge danger">Sin dueño</span></ng-template>
              </td>
              <td><span class="badge" [class.ok]="c.esta_activo" [class.danger]="!c.esta_activo">{{ c.esta_activo ? 'Activa' : 'Suspendida' }}</span></td>
              <td>{{ c.usuarios }}</td>
              <td>{{ c.sucursales }}</td>
              <td>{{ c.almacenes }}</td>
              <td class="actions-cell">
                <button mat-button [disabled]="busy" (click)="editar(c)">Editar</button>
                <button mat-button color="primary" *ngIf="!c.dueno" [disabled]="busy" (click)="iniciarDuenoExistente(c)">Crear dueño</button>
                <button mat-button *ngIf="c.dueno" [disabled]="busy" (click)="recuperarDueno(c)">Recuperar acceso</button>
                <button mat-button color="warn" [disabled]="busy" (click)="toggle(c)">{{ c.esta_activo ? 'Suspender' : 'Activar' }}</button>
              </td>
            </tr>
          </tbody>
        </table>
        <div class="empty" *ngIf="!loading && !error && !cuentas.length">Sin cuentas registradas.</div>
      </div>
    </section>
  `,
  styles: [`
    .account-form, .owner-repair { margin-bottom: 16px; }
    .section-heading { display: flex; align-items: flex-start; justify-content: space-between; gap: 16px; margin-bottom: 14px; }
    .section-heading h2, .owner-block h3 { margin: 0 0 4px; }
    .section-heading h2 { font-size: 1.08rem; }
    .owner-block { border-top: 1px solid var(--fu-border); margin-top: 4px; padding-top: 16px; }
    .owner-block h3 { font-size: .98rem; }
    .license-block { border-top: 1px solid var(--fu-border); margin-top: 4px; padding: 16px 0 4px; }
    .license-block mat-form-field { max-width: 320px; }
    .form-grid { display: grid; grid-template-columns: minmax(220px, 2fr) minmax(180px, 1fr) auto; gap: 12px; align-items: center; }
    .owner-grid { grid-template-columns: repeat(2, minmax(220px, 1fr)); }
    .form-actions { display: flex; justify-content: flex-end; gap: 8px; }
    .actions-cell { min-width: 260px; }
    .badge + .badge { margin-left: 6px; }
    .badge.pending { color: #f59e0b; border-color: color-mix(in srgb, #f59e0b 45%, transparent); }
    @media (max-width: 900px) {
      .form-grid, .owner-grid { grid-template-columns: 1fr; }
      .actions-cell { min-width: 220px; }
    }
  `],
})
export class AdministradoresSuperadmin implements OnInit {
  cuentas: CuentaAdminResumen[] = [];
  loading = false;
  busy = false;
  error = '';
  editando: CuentaAdminResumen | null = null;
  creandoDuenoPara: CuentaAdminResumen | null = null;
  form = { nombre: '', codigo: '', esta_activo: true };
  licencia: EstadoLicencia | null = null;
  clavePropietario = '';
  duenoForm = this.nuevoDueno();
  duenoExistenteForm = this.nuevoDueno();

  constructor(
    private superadmin: SuperadminService,
    private snack: MatSnackBar,
    private dialog: MatDialog,
  ) {}

  ngOnInit() { this.cargar(); }

  cargar() {
    this.loading = true;
    this.error = '';
    this.superadmin.getLicencia().subscribe({
      next: l => this.licencia = l,
      error: () => this.licencia = null,
    });
    this.superadmin.getCuentasAdmin().pipe(finalize(() => this.loading = false)).subscribe({
      next: r => this.cuentas = r || [],
      error: e => {
        this.cuentas = [];
        this.error = getErrorMessage(e, 'Error cargando cuentas');
        this.toast(this.error);
      },
    });
  }

  editar(c: CuentaAdminResumen) {
    this.creandoDuenoPara = null;
    this.editando = c;
    this.form = { nombre: c.nombre, codigo: c.codigo, esta_activo: c.esta_activo };
    this.duenoForm = c.dueno
      ? {
          nombre_usuario: c.dueno.nombre_usuario,
          nombre_completo: c.dueno.nombre_completo || '',
          correo: c.dueno.correo,
          telefono: c.dueno.telefono || '',
        }
      : this.nuevoDueno();
  }

  cancelarEdicion() {
    this.editando = null;
    this.clavePropietario = '';
    this.form = { nombre: '', codigo: '', esta_activo: true };
    this.duenoForm = this.nuevoDueno();
  }

  guardar() {
    const nombre = this.form.nombre.trim();
    const codigo = this.form.codigo.trim();
    if (!nombre || !codigo) {
      this.toast('Nombre y código son obligatorios');
      return;
    }

    if (this.editando) {
      const cuentaId = this.editando.id;
      let duenoPayload: DuenoCuentaCreate | null = null;
      if (this.editando.dueno) {
        duenoPayload = this.normalizarDueno(this.duenoForm);
        if (!this.duenoValido(duenoPayload)) return;
      }
      this.busy = true;
      this.superadmin.updateCuentaAdmin(cuentaId, { ...this.form, nombre, codigo })
        .pipe(
          switchMap(() => duenoPayload ? this.superadmin.updateDuenoCuenta(cuentaId, duenoPayload) : of(null)),
          finalize(() => this.busy = false),
        )
        .subscribe({
          next: () => { this.cancelarEdicion(); this.cargar(); },
          error: e => this.toast(getErrorMessage(e, 'Error al guardar')),
        });
      return;
    }

    const dueno = this.normalizarDueno(this.duenoForm);
    if (!this.duenoValido(dueno)) return;
    const clave = this.licencia?.requiere_clave ? this.clavePropietario : '';
    if (this.licencia?.requiere_clave && this.licencia.clave_configurada && !clave) {
      this.toast('Ingrese la clave del propietario para crear otra cuenta');
      return;
    }
    this.busy = true;
    this.superadmin.createCuentaAdminConDueno({ ...this.form, nombre, codigo, dueno, ...(clave ? { clave_propietario: clave } : {}) })
      .pipe(finalize(() => this.busy = false))
      .subscribe({
        next: res => {
          this.mostrarPassword('Cuenta y administrador dueño creados', res.dueno.nombre_usuario, res.temp_password);
          this.cancelarEdicion();
          this.cargar();
        },
        error: e => this.toast(getErrorMessage(e, 'Error al crear la cuenta y su dueño')),
      });
  }

  iniciarDuenoExistente(cuenta: CuentaAdminResumen) {
    this.cancelarEdicion();
    this.creandoDuenoPara = cuenta;
    this.duenoExistenteForm = this.nuevoDueno();
  }

  cancelarDuenoExistente() {
    this.creandoDuenoPara = null;
    this.duenoExistenteForm = this.nuevoDueno();
  }

  guardarDuenoExistente() {
    if (!this.creandoDuenoPara) return;
    const dueno = this.normalizarDueno(this.duenoExistenteForm);
    if (!this.duenoValido(dueno)) return;
    this.busy = true;
    this.superadmin.createDuenoCuenta(this.creandoDuenoPara.id, dueno)
      .pipe(finalize(() => this.busy = false))
      .subscribe({
        next: res => {
          this.mostrarPassword('Administrador dueño creado', res.dueno.nombre_usuario, res.temp_password);
          this.cancelarDuenoExistente();
          this.cargar();
        },
        error: e => this.toast(getErrorMessage(e, 'Error al crear el administrador dueño')),
      });
  }

  recuperarDueno(cuenta: CuentaAdminResumen) {
    if (!cuenta.dueno) return;
    this.dialog.open(ConfirmDialog, {
      width: '480px',
      data: {
        title: 'Recuperar acceso del administrador dueño',
        message: `Se invalidará la contraseña actual de ${cuenta.dueno.nombre_usuario} y se generará una temporal. ¿Desea continuar?`,
        confirmText: 'Generar contraseña temporal',
        cancelText: 'Cancelar',
        tone: 'danger',
        icon: 'key',
      },
    }).afterClosed().subscribe(ok => {
      if (!ok || !cuenta.dueno) return;
      this.busy = true;
      this.superadmin.recuperarAcceso(cuenta.dueno.nombre_usuario, true)
        .pipe(finalize(() => this.busy = false))
        .subscribe({
          next: res => {
            this.mostrarPassword('Contraseña temporal generada', res.username, res.temp_password);
            this.cargar();
          },
          error: e => this.toast(getErrorMessage(e, 'Error al recuperar el acceso')),
        });
    });
  }

  toggle(c: CuentaAdminResumen) {
    const impacto = c.usuarios > 0 || c.sucursales > 0;
    if (c.esta_activo && impacto) {
      this.dialog.open(ConfirmDialog, {
        width: '480px',
        data: {
          title: 'Suspender cuenta administrativa',
          message: `"${c.nombre}" tiene ${c.usuarios} usuario${c.usuarios !== 1 ? 's' : ''} y ${c.sucursales} sucursal${c.sucursales !== 1 ? 'es' : ''}. Al suspenderla, nadie de esa cuenta podrá operar hasta reactivarla.`,
          confirmText: 'Suspender de todas formas',
          cancelText: 'Cancelar',
          tone: 'danger',
          icon: 'warning',
        },
      }).afterClosed().subscribe(ok => { if (ok) this.confirmarToggle(c); });
      return;
    }
    this.confirmarToggle(c);
  }

  private confirmarToggle(c: CuentaAdminResumen) {
    this.busy = true;
    this.superadmin.updateCuentaAdmin(c.id, { esta_activo: !c.esta_activo })
      .pipe(finalize(() => this.busy = false))
      .subscribe({
        next: () => this.cargar(),
        error: e => this.toast(getErrorMessage(e, 'Error al cambiar estado')),
      });
  }

  private nuevoDueno(): DuenoCuentaCreate {
    return { nombre_usuario: '', nombre_completo: '', correo: '', telefono: '' };
  }

  private normalizarDueno(data: DuenoCuentaCreate): DuenoCuentaCreate {
    return {
      nombre_usuario: data.nombre_usuario.trim(),
      nombre_completo: data.nombre_completo.trim(),
      correo: data.correo.trim().toLowerCase(),
      telefono: data.telefono?.trim() || '',
    };
  }

  private duenoValido(data: DuenoCuentaCreate): boolean {
    if (!data.nombre_completo || data.nombre_usuario.length < 3 || !data.correo.includes('@')) {
      this.toast('Complete nombre, usuario de al menos 3 caracteres y correo válido del dueño');
      return false;
    }
    return true;
  }

  private mostrarPassword(title: string, username: string, password: string) {
    this.dialog.open(TempPasswordDialog, {
      width: '520px',
      disableClose: true,
      data: { title, username, password },
    });
  }

  private toast(msg: string) {
    this.snack.open(msg, 'Cerrar', { duration: 4000 });
  }
}
