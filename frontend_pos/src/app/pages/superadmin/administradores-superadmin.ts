import { Component, OnInit } from '@angular/core';
import { CommonModule } from '@angular/common';
import { FormsModule } from '@angular/forms';
import { MatButtonModule } from '@angular/material/button';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatInputModule } from '@angular/material/input';
import { MatSlideToggleModule } from '@angular/material/slide-toggle';
import { MatSnackBar, MatSnackBarModule } from '@angular/material/snack-bar';
import { MatDialog, MatDialogModule } from '@angular/material/dialog';
import { finalize } from 'rxjs/operators';
import { CuentaAdminResumen, SuperadminService } from '../../services/superadmin.service';
import { getErrorMessage } from '../../utils/http-error';
import { ConfirmDialog } from '../../components/shared/confirm-dialog/confirm-dialog';

@Component({
  selector: 'app-administradores-superadmin', standalone: true,
  imports: [CommonModule, FormsModule, MatButtonModule, MatFormFieldModule, MatInputModule, MatSlideToggleModule, MatSnackBarModule, MatDialogModule],
  template: `
    <section class="sa-page">
      <header class="sa-header"><div><h1>Administradores</h1><p class="sub">Gestión de cuentas administrativas.</p></div></header>
      <div class="empty" *ngIf="loading">Cargando administradores...</div>
      <div class="empty" *ngIf="!loading && error">{{ error }}</div>
      <div class="card" style="margin-bottom:12px">
        <div class="form-row">
          <mat-form-field appearance="outline"><mat-label>Nombre</mat-label><input matInput [(ngModel)]="form.nombre"></mat-form-field>
          <mat-form-field appearance="outline"><mat-label>Código</mat-label><input matInput [(ngModel)]="form.codigo"></mat-form-field>
          <mat-slide-toggle [(ngModel)]="form.esta_activo">Activo</mat-slide-toggle>
          <button mat-raised-button color="primary" [disabled]="busy" (click)="guardar()">{{ editando ? 'Guardar' : 'Crear' }}</button>
          <button mat-button *ngIf="editando" [disabled]="busy" (click)="cancelarEdicion()">Cancelar</button>
        </div>
      </div>
      <div class="table-wrap">
        <table><thead><tr><th>Cuenta</th><th>Estado</th><th>Usuarios</th><th>Sucursales</th><th>Almacenes</th><th>Acciones</th></tr></thead>
        <tbody><tr *ngFor="let c of cuentas"><td><strong>{{ c.nombre }}</strong><br><span class="muted">{{ c.codigo }}</span></td><td><span class="badge" [class.ok]="c.esta_activo" [class.danger]="!c.esta_activo">{{ c.esta_activo ? 'Activa' : 'Suspendida' }}</span></td><td>{{ c.usuarios }}</td><td>{{ c.sucursales }}</td><td>{{ c.almacenes }}</td><td><button mat-button [disabled]="busy" (click)="editar(c)">Editar</button><button mat-button color="warn" [disabled]="busy" (click)="toggle(c)">{{ c.esta_activo ? 'Suspender' : 'Activar' }}</button></td></tr></tbody></table>
        <div class="empty" *ngIf="!loading && !error && !cuentas.length">Sin cuentas registradas.</div>
      </div>
    </section>
  `
})
export class AdministradoresSuperadmin implements OnInit {
  cuentas: CuentaAdminResumen[] = [];
  loading = false;
  busy = false;
  error = '';
  editando: CuentaAdminResumen | null = null;
  form = { nombre: '', codigo: '', esta_activo: true };
  constructor(private superadmin: SuperadminService, private snack: MatSnackBar, private dialog: MatDialog) {}
  ngOnInit() { this.cargar(); }
  cargar() {
    this.loading = true;
    this.error = '';
    this.superadmin.getCuentasAdmin().pipe(finalize(() => this.loading = false)).subscribe({
      next: r => this.cuentas = r || [],
      error: e => {
        this.cuentas = [];
        this.error = getErrorMessage(e, 'Error cargando cuentas');
        this.toast(this.error);
      }
    });
  }
  editar(c: CuentaAdminResumen) { this.editando = c; this.form = { nombre: c.nombre, codigo: c.codigo, esta_activo: c.esta_activo }; }
  cancelarEdicion() { this.editando = null; this.form = { nombre: '', codigo: '', esta_activo: true }; }
  guardar() {
    const nombre = this.form.nombre.trim();
    const codigo = this.form.codigo.trim();
    if (!nombre || !codigo) {
      this.toast('Nombre y código son obligatorios');
      return;
    }
    this.busy = true;
    const req = this.editando
      ? this.superadmin.updateCuentaAdmin(this.editando.id, { ...this.form, nombre, codigo })
      : this.superadmin.createCuentaAdmin({ ...this.form, nombre, codigo });
    req.pipe(finalize(() => this.busy = false)).subscribe({
      next: () => { this.cancelarEdicion(); this.cargar(); },
      error: e => this.toast(getErrorMessage(e, 'Error al guardar'))
    });
  }
  toggle(c: CuentaAdminResumen) {
    const impacto = c.usuarios > 0 || c.sucursales > 0;
    if (c.esta_activo && impacto) {
      this.dialog.open(ConfirmDialog, {
        width: '480px',
        data: {
          title: 'Suspender cuenta administrativa',
          message: `"${c.nombre}" tiene ${c.usuarios} usuario${c.usuarios !== 1 ? 's' : ''} y ${c.sucursales} sucursal${c.sucursales !== 1 ? 'es' : ''} activos. Al suspenderla, nadie de esa cuenta podrá operar hasta reactivarla.`,
          confirmText: 'Suspender de todas formas',
          cancelText: 'Cancelar',
          tone: 'danger',
          icon: 'warning',
        }
      }).afterClosed().subscribe(ok => { if (ok) this.confirmarToggle(c); });
      return;
    }
    this.confirmarToggle(c);
  }
  private confirmarToggle(c: CuentaAdminResumen) {
    this.busy = true;
    this.superadmin.updateCuentaAdmin(c.id, { esta_activo: !c.esta_activo }).pipe(finalize(() => this.busy = false)).subscribe({
      next: () => this.cargar(),
      error: e => this.toast(getErrorMessage(e, 'Error al cambiar estado'))
    });
  }
  toast(msg: string) { this.snack.open(msg, 'Cerrar', { duration: 3000 }); }
}
