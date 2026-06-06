import { Component, Inject, OnInit } from '@angular/core';
import { CommonModule } from '@angular/common';
import { MatDialog, MatDialogModule, MatDialogRef, MAT_DIALOG_DATA } from '@angular/material/dialog';
import { MatButtonModule } from '@angular/material/button';
import { MatIconModule } from '@angular/material/icon';
import { MatSnackBar, MatSnackBarModule } from '@angular/material/snack-bar';
import { MatTableModule } from '@angular/material/table';
import { MatTooltipModule } from '@angular/material/tooltip';
import { UsuariosService, Rol, Permiso } from '../../services/usuarios.service';
import { RolDialog } from './rol-dialog';
import { getErrorMessage } from '../../utils/http-error';
import { ConfirmDialog } from '../../components/shared/confirm-dialog/confirm-dialog';

@Component({
  selector: 'app-roles-manager-dialog',
  standalone: true,
  imports: [
    CommonModule,
    MatDialogModule,
    MatButtonModule,
    MatIconModule,
    MatSnackBarModule,
    MatTableModule,
    MatTooltipModule,
  ],
  template: `
    <h2 mat-dialog-title>Roles y permisos</h2>

    <mat-dialog-content>
      <div class="toolbar">
        <button mat-raised-button color="primary" (click)="createRole()">
          <mat-icon>add</mat-icon>
          Nuevo rol
        </button>
      </div>

      <table mat-table [dataSource]="roles" class="roles-table">
        <ng-container matColumnDef="nombre">
          <th mat-header-cell *matHeaderCellDef>Rol</th>
          <td mat-cell *matCellDef="let rol">
            <span class="role-name">{{ rol.nombre | titlecase }}</span>
            <span class="role-desc" *ngIf="rol.descripcion">{{ rol.descripcion }}</span>
          </td>
        </ng-container>

        <ng-container matColumnDef="permisos">
          <th mat-header-cell *matHeaderCellDef>Permisos</th>
          <td mat-cell *matCellDef="let rol">
            {{ (rol.permisos || []).length }}
          </td>
        </ng-container>

        <ng-container matColumnDef="acciones">
          <th mat-header-cell *matHeaderCellDef class="acciones">Acciones</th>
          <td mat-cell *matCellDef="let rol" class="acciones">
            <button mat-icon-button matTooltip="Editar" (click)="editRole(rol)" [disabled]="isAdminRole(rol)">
              <mat-icon>edit</mat-icon>
            </button>
            <button mat-icon-button matTooltip="Eliminar" (click)="deleteRole(rol)" [disabled]="isAdminRole(rol)">
              <mat-icon>delete</mat-icon>
            </button>
          </td>
        </ng-container>

        <tr mat-header-row *matHeaderRowDef="displayedColumns"></tr>
        <tr mat-row *matRowDef="let row; columns: displayedColumns;"></tr>
      </table>

      <div class="empty" *ngIf="roles.length === 0">
        No hay roles para mostrar.
      </div>
    </mat-dialog-content>

    <mat-dialog-actions align="end">
      <button mat-button mat-dialog-close>Cerrar</button>
    </mat-dialog-actions>
  `,
  styles: [`
    .toolbar { display: flex; justify-content: flex-end; margin-bottom: 12px; }
    .roles-table { width: 100%; }
    .acciones { width: 120px; text-align: right; }
    .role-name { font-weight: 600; display: block; }
    .role-desc { color: #666; font-size: 12px; display: block; }
    .empty { padding: 16px 0; color: #777; }
  `]
})
export class RolesManagerDialog implements OnInit {
  roles: Rol[] = [];
  permisos: Permiso[] = [];
  displayedColumns: string[] = ['nombre', 'permisos', 'acciones'];

  constructor(
    private usuariosService: UsuariosService,
    private dialog: MatDialog,
    private dialogRef: MatDialogRef<RolesManagerDialog>,
    private snackBar: MatSnackBar,
    @Inject(MAT_DIALOG_DATA) public data: any,
  ) {}

  ngOnInit() {
    this.loadRoles();
    this.loadPermisos();
  }

  loadRoles() {
    this.usuariosService.getRoles().subscribe({
      next: (roles) => {
        this.roles = roles || [];
      },
      error: () => {
        this.roles = [];
      }
    });
  }

  loadPermisos() {
    this.usuariosService.getPermisos().subscribe({
      next: (permisos) => this.permisos = permisos || [],
      error: () => this.permisos = []
    });
  }

  isAdminRole(rol: Rol): boolean {
    return (rol?.nombre || '').toLowerCase() === 'admin';
  }

  createRole() {
    const ref = this.dialog.open(RolDialog, { width: '500px', data: { rol: null, permisos: this.permisos } });
    ref.afterClosed().subscribe(result => {
      if (!result) return;
      this.usuariosService.createRol(result).subscribe({
        next: () => this.loadRoles(),
        error: (err) => this.snackBar.open(getErrorMessage(err, 'Error al crear rol'), 'Cerrar', { duration: 4000 })
      });
    });
  }

  editRole(rol: Rol) {
    const ref = this.dialog.open(RolDialog, { width: '500px', data: { rol, permisos: this.permisos } });
    ref.afterClosed().subscribe(result => {
      if (!result) return;
      this.usuariosService.updateRol(rol.id, result).subscribe({
        next: () => this.loadRoles(),
        error: (err) => this.snackBar.open(getErrorMessage(err, 'Error al actualizar rol'), 'Cerrar', { duration: 4000 })
      });
    });
  }

  deleteRole(rol: Rol) {
    if (this.isAdminRole(rol)) return;
    this.dialog.open(ConfirmDialog, {
      width: '420px',
      data: {
        title: 'Eliminar rol',
        message: `¿Eliminar el rol ${rol.nombre}?`,
        confirmText: 'Eliminar',
        tone: 'danger',
        icon: 'delete'
      }
    }).afterClosed().subscribe(confirmed => {
      if (!confirmed) return;
      this.usuariosService.deleteRol(rol.id).subscribe({
        next: () => this.loadRoles(),
        error: (err) => this.snackBar.open(getErrorMessage(err, 'Error al eliminar rol'), 'Cerrar', { duration: 4000 })
      });
    });
  }
}
