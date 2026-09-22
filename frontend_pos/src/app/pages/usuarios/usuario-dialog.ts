import { Component, Inject, OnInit, ChangeDetectorRef } from '@angular/core';
import { FormBuilder, FormGroup, Validators, ReactiveFormsModule } from '@angular/forms';
import { MatDialogRef, MAT_DIALOG_DATA, MatDialogModule } from '@angular/material/dialog';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatInputModule } from '@angular/material/input';
import { MatButtonModule } from '@angular/material/button';
import { MatSelectModule } from '@angular/material/select';
import { CommonModule } from '@angular/common';
import { Usuario, Rol, Sucursal, UsuariosService } from '../../services/usuarios.service';
import { MatCheckboxModule } from '@angular/material/checkbox';

@Component({
  selector: 'app-usuario-dialog',
  standalone: true,
  imports: [
    CommonModule, ReactiveFormsModule, MatDialogModule, MatFormFieldModule,
    MatInputModule, MatButtonModule, MatSelectModule, MatCheckboxModule
  ],
  template: `
    <h2 mat-dialog-title>{{ data ? 'Editar' : 'Nuevo' }} Usuario</h2>
    <mat-dialog-content>
      <form [formGroup]="form" class="usuario-form">
        <mat-form-field appearance="outline" class="full-width">
          <mat-label>Nombre de usuario (login)</mat-label>
          <input matInput formControlName="nombre_usuario" required>
          @if (form.get('nombre_usuario')?.invalid && form.get('nombre_usuario')?.touched) {
            <mat-error>Nombre de usuario requerido</mat-error>
          }
        </mat-form-field>

        <mat-form-field appearance="outline" class="full-width">
          <mat-label>Nombre completo</mat-label>
          <input matInput formControlName="nombre_completo" placeholder="Ej: Oscar Pari">
        </mat-form-field>

        <mat-form-field appearance="outline" class="full-width">
          <mat-label>Correo electrónico</mat-label>
          <input matInput type="email" formControlName="correo" required>
          @if (form.get('correo')?.invalid && form.get('correo')?.touched) {
            <mat-error>Correo inválido</mat-error>
          }
        </mat-form-field>

        <mat-form-field appearance="outline" class="full-width">
          <mat-label>Teléfono</mat-label>
          <input matInput formControlName="telefono">
        </mat-form-field>

        <mat-form-field appearance="outline" class="full-width">
          <mat-label>Dirección</mat-label>
          <input matInput formControlName="direccion">
        </mat-form-field>

        <mat-form-field appearance="outline" class="full-width">
          <mat-label>Rol</mat-label>
          <mat-select formControlName="rol_id" required>
            <mat-option *ngFor="let rol of roles" [value]="rol.id">
              {{ rol.nombre === 'vendedor_cajero' ? 'Vendedor cajero (autorizado para cobrar)' : (rol.nombre | titlecase) }}
            </mat-option>
          </mat-select>
          @if (form.get('rol_id')?.invalid && form.get('rol_id')?.touched) {
            <mat-error>Rol requerido</mat-error>
          }
        </mat-form-field>

        <mat-form-field appearance="outline" class="full-width" *ngIf="showSucursal">
          <mat-label>Sucursal</mat-label>
          <mat-select formControlName="sucursal_id">
            <mat-option [value]="null">Sin sucursal</mat-option>
            <mat-option *ngFor="let s of sucursales" [value]="s.id">
              {{ s.nombre }}
            </mat-option>
          </mat-select>
        </mat-form-field>
      </form>
    </mat-dialog-content>
    <mat-dialog-actions align="end">
      <button mat-button mat-dialog-close>Cancelar</button>
      <button mat-raised-button color="primary" [disabled]="!form.valid" (click)="onSubmit()">
        {{ data ? 'Actualizar' : 'Crear' }}
      </button>
    </mat-dialog-actions>
  `,
  styles: [`
    .usuario-form { display: flex; flex-direction: column; gap: 8px; min-width: 350px; }
    .full-width { width: 100%; }
  `]
})
export class UsuarioDialog implements OnInit {
  form: FormGroup;
  roles: Rol[] = [];
  sucursales: Sucursal[] = [];
  showSucursal = false;

  constructor(
    private fb: FormBuilder,
    private usuariosService: UsuariosService,
    private dialogRef: MatDialogRef<UsuarioDialog>,
    private cdRef: ChangeDetectorRef,
    @Inject(MAT_DIALOG_DATA) public data: Usuario | null
  ) {
    // Get sucursal_id correctly - handle both string and object
    let sucursalId = null;
    if (data?.sucursal_id) {
      sucursalId = typeof data.sucursal_id === 'string' ? data.sucursal_id : data.sucursal_id;
    } else if (data?.sucursal?.id) {
      sucursalId = data.sucursal.id;
    }
    
      this.form = this.fb.group({
        id: [data?.id || null],
        nombre_usuario: [data?.nombre_usuario || '', Validators.required],
        nombre_completo: [data?.nombre_completo || ''],
        correo: [data?.correo || '', [Validators.required, Validators.email]],
        telefono: [data?.telefono || ''],
        direccion: [data?.direccion || ''],
        rol_id: [{ value: data?.rol_id || data?.rol?.id || '', disabled: !!data?.es_dueno }, Validators.required],
        sucursal_id: [sucursalId]
      });
  }

  ngOnInit() {
    this.usuariosService.getRoles().subscribe(roles => {
      // Un admin de cuenta nunca debe poder asignar el rol superadmin (global,
      // fuera del alcance de una cuenta_admin) a nadie.
      this.roles = roles.filter(r => r.nombre !== 'superadmin');
      this.cdRef.detectChanges();
      this.updateSucursalVisibility();
    });
    this.usuariosService.getSucursales().subscribe(s => {
      this.sucursales = s;
      this.cdRef.detectChanges();
    });
    
    this.form.get('rol_id')?.valueChanges.subscribe(() => this.updateSucursalVisibility());
  }

  updateSucursalVisibility() {
    const rolId = this.form.get('rol_id')?.value;
    const rol = this.roles.find(r => r.id === rolId);
    const nombreRol = (rol?.nombre || '').toLowerCase();
    // Los roles personalizados y vendedor_cajero también operan en una sucursal.
    this.showSucursal = !!rol && nombreRol !== 'superadmin';
    if (!this.showSucursal) {
      this.form.get('sucursal_id')?.setValue(null);
    }
  }

  onSubmit() {
    if (this.form.valid) {
      const formValue = this.form.value;
      // Handle null sucursal_id correctly
      if (formValue.sucursal_id === 'null' || formValue.sucursal_id === null) {
        formValue.sucursal_id = null;
      }
      // Remove id field for creation (only send id for updates)
      if (!formValue.id) {
        delete formValue.id;
      }
      this.dialogRef.close(formValue);
    }
  }
}
