import { Component, Inject, OnInit } from '@angular/core';
import { FormBuilder, FormGroup, Validators, ReactiveFormsModule } from '@angular/forms';
import { MatDialogRef, MAT_DIALOG_DATA, MatDialogModule } from '@angular/material/dialog';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatInputModule } from '@angular/material/input';
import { MatButtonModule } from '@angular/material/button';
import { MatCheckboxModule } from '@angular/material/checkbox';
import { CommonModule } from '@angular/common';
import { Permiso, Rol } from '../../services/usuarios.service';
import { UsuariosService } from '../../services/usuarios.service';

interface RolDialogData {
  rol: Rol | null;
  permisos: Permiso[];
}

type RolDialogInput = RolDialogData | Rol | null;

@Component({
  selector: 'app-rol-dialog',
  standalone: true,
  imports: [
    CommonModule, ReactiveFormsModule, MatDialogModule, MatFormFieldModule,
    MatInputModule, MatButtonModule, MatCheckboxModule,
  ],
  template: `
    <h2 mat-dialog-title>{{ rol ? 'Editar' : 'Nuevo' }} Rol</h2>
    <mat-dialog-content>
      <form [formGroup]="form" class="rol-form">
        <mat-form-field appearance="outline" class="full-width">
          <mat-label>Nombre del rol</mat-label>
          <input matInput formControlName="nombre" required>
        </mat-form-field>

        <mat-form-field appearance="outline" class="full-width">
          <mat-label>Descripción</mat-label>
          <input matInput formControlName="descripcion">
        </mat-form-field>

        <div class="permisos-section">
          <label class="section-label">Acceso a páginas</label>
          <div class="permisos-grid">
            <mat-checkbox *ngFor="let p of pagePermisos"
              [checked]="isPermisoSelected(p.id)"
              (change)="togglePermiso(p.id, $event.checked)">
              {{ p.nombre }}
            </mat-checkbox>
          </div>
        </div>

        <div class="permisos-section">
          <label class="section-label">Acciones</label>
          <div class="permisos-grid">
            <mat-checkbox *ngFor="let p of actionPermisos"
              [checked]="isPermisoSelected(p.id)"
              (change)="togglePermiso(p.id, $event.checked)">
              {{ p.nombre }}
            </mat-checkbox>
          </div>
        </div>

        <div class="permisos-section" *ngIf="otherPermisos.length > 0">
          <label class="section-label">Otros permisos</label>
          <div class="permisos-grid">
            <mat-checkbox *ngFor="let p of otherPermisos"
              [checked]="isPermisoSelected(p.id)"
              (change)="togglePermiso(p.id, $event.checked)">
              {{ p.nombre }}
            </mat-checkbox>
          </div>
        </div>
      </form>
    </mat-dialog-content>
    <mat-dialog-actions align="end">
      <button mat-button mat-dialog-close>Cancelar</button>
      <button mat-raised-button color="primary" [disabled]="!form.valid" (click)="onSubmit()">
        {{ rol ? 'Actualizar' : 'Crear' }}
      </button>
    </mat-dialog-actions>
  `,
  styles: [`
    .rol-form { display: flex; flex-direction: column; gap: 8px; min-width: 400px; }
    .full-width { width: 100%; }
    .permisos-section { margin-top: 16px; }
    .section-label { font-weight: 500; margin-bottom: 8px; display: block; color: rgba(0,0,0,0.87); }
    .permisos-grid { display: grid; grid-template-columns: 1fr 1fr; gap: 8px; }
  `]
})
export class RolDialog implements OnInit {
  private readonly visiblePageCodes = new Set([
    'dashboard', 'ventas', 'clientes', 'ventas_historial', 'inventario',
    'personas', 'sucursales', 'caja', 'operaciones', 'configuracion', 'reportes', 'calculadora', 'preparados'
  ]);

  private readonly visibleActionCodes = new Set([
    'editar', 'eliminar', 'stock_ajustar', 'caja_abrir', 'caja_cerrar', 'ventas_anular'
  ]);

  form: FormGroup;
  rol: Rol | null = null;
  providedPermisos: Permiso[] = [];
  allPermisos: Permiso[] = [];
  selectedPermisoIds: string[] = [];

  pagePermisos: Permiso[] = [];
  actionPermisos: Permiso[] = [];
  otherPermisos: Permiso[] = [];

  constructor(
    private fb: FormBuilder,
    private dialogRef: MatDialogRef<RolDialog>,
    private usuariosService: UsuariosService,
    @Inject(MAT_DIALOG_DATA) public data: RolDialogInput
  ) {
    this.rol = this.resolveRol(data);
    this.providedPermisos = this.resolvePermisos(data);
    this.form = this.fb.group({
      id: [this.rol?.id || null],
      nombre: [this.rol?.nombre || '', Validators.required],
      descripcion: [this.rol?.descripcion || '']
    });

    if (this.rol?.permisos) {
      this.selectedPermisoIds = this.rol.permisos.map(p => p.id);
    }
  }

  ngOnInit() {
    if (this.providedPermisos.length > 0) {
      this.setPermisos(this.providedPermisos);
      return;
    }

    this.usuariosService.getPermisos().subscribe({
      next: (permisos) => this.setPermisos(permisos || []),
      error: () => this.setPermisos([])
    });
  }

  setPermisos(permisos: Permiso[]) {
    this.allPermisos = permisos.filter(p => this.visiblePageCodes.has(p.codigo) || this.visibleActionCodes.has(p.codigo));
    this.pagePermisos = this.allPermisos.filter(p => this.visiblePageCodes.has(p.codigo));
    this.actionPermisos = this.allPermisos.filter(p => this.visibleActionCodes.has(p.codigo));
    this.otherPermisos = permisos.filter(p => !this.visiblePageCodes.has(p.codigo) && !this.visibleActionCodes.has(p.codigo));
  }

  private resolveRol(data: RolDialogInput): Rol | null {
    if (!data) return null;
    if ('rol' in data) return data.rol || null;
    return data;
  }

  private resolvePermisos(data: RolDialogInput): Permiso[] {
    if (!data || !('rol' in data)) return [];
    const permisos = data.permisos;
    return Array.isArray(permisos) ? permisos : [];
  }

  isPermisoSelected(id: string): boolean {
    return this.selectedPermisoIds.includes(id);
  }

  togglePermiso(id: string, checked: boolean) {
    if (checked) {
      if (!this.selectedPermisoIds.includes(id)) this.selectedPermisoIds.push(id);
    } else {
      this.selectedPermisoIds = this.selectedPermisoIds.filter(p => p !== id);
    }
  }

  onSubmit() {
    if (this.form.valid) {
      this.dialogRef.close({
        ...this.form.value,
        permisos: this.selectedPermisoIds
      });
    }
  }
}
