import { Component, OnDestroy, OnInit, ViewChild } from '@angular/core';
import { CommonModule } from '@angular/common';
import { MatCardModule } from '@angular/material/card';
import { MatIconModule } from '@angular/material/icon';
import { MatTableModule, MatTableDataSource } from '@angular/material/table';
import { MatPaginatorModule, MatPaginator } from '@angular/material/paginator';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatInputModule } from '@angular/material/input';
import { MatButtonModule } from '@angular/material/button';
import { MatDialogModule, MatDialog } from '@angular/material/dialog';
import { MatToolbarModule } from '@angular/material/toolbar';
import { MatChipsModule } from '@angular/material/chips';
import { MatMenuModule } from '@angular/material/menu';
import { MatTooltipModule } from '@angular/material/tooltip';
import { FormsModule } from '@angular/forms';
import { MatSelectModule } from '@angular/material/select';
import { MatSnackBar, MatSnackBarModule } from '@angular/material/snack-bar';
import { Usuario, UsuariosService } from '../../services/usuarios.service';
import { UsuarioDialog } from './usuario-dialog';
import { RolesManagerDialog } from './roles-manager-dialog';
import { TempPasswordDialog } from './temp-password-dialog';
import { AuthService } from '../../services/auth.service';
import { getErrorMessage } from '../../utils/http-error';
import { ConfirmDialog } from '../../components/shared/confirm-dialog/confirm-dialog';
import { LiveRefreshService } from '../../services/live-refresh.service';
import { Subscription } from 'rxjs';
import { coincideTodosLosTerminos, normalizarTexto } from '../../utils/normalizar-texto';

@Component({
  selector: 'app-usuarios',
  standalone: true,
  imports: [
    CommonModule, MatCardModule, MatIconModule, MatTableModule, MatPaginatorModule,
    MatFormFieldModule, MatInputModule, MatButtonModule, MatDialogModule,
    MatToolbarModule, MatChipsModule, MatMenuModule, MatTooltipModule,
    FormsModule, MatSelectModule, MatSnackBarModule
  ],
  template: `
    <div class="page-header">
      <div class="header-left">
        <h1><mat-icon>people</mat-icon> Usuarios</h1>
        <p>Gestión de usuarios, roles y permisos del sistema.</p>
      </div>
      <div class="header-actions">
        <button mat-stroked-button (click)="openRolDialog()">
          <mat-icon>admin_panel_settings</mat-icon>
          Gestionar Roles
        </button>
        <button mat-raised-button color="primary" (click)="openUsuarioDialog()">
          <mat-icon>person_add</mat-icon>
          Nuevo Usuario
        </button>
      </div>
    </div>

    <mat-card class="filter-card">
      <mat-card-content>
        <div class="filters">
          <mat-form-field appearance="outline" class="search-field">
            <mat-label>Buscar usuarios</mat-label>
            <input matInput (keyup)="applyFilter($event)" placeholder="Nombre, correo...">
            <mat-icon matSuffix>search</mat-icon>
          </mat-form-field>

          <mat-form-field appearance="outline">
            <mat-label>Estado</mat-label>
            <mat-select [(value)]="filterEstado" (selectionChange)="applyFilters()">
              <mat-option value="todos">Todos</mat-option>
              <mat-option value="activos">Activos</mat-option>
              <mat-option value="inactivos">Inactivos</mat-option>
            </mat-select>
          </mat-form-field>

          <mat-form-field appearance="outline">
            <mat-label>Rol</mat-label>
            <mat-select [(value)]="filterRol" (selectionChange)="applyFilters()">
              <mat-option value="todos">Todos</mat-option>
              <mat-option *ngFor="let rol of rolesList" [value]="rol">{{ rol | titlecase }}</mat-option>
            </mat-select>
          </mat-form-field>
        </div>
      </mat-card-content>
    </mat-card>

    <mat-card class="table-card">
      <table mat-table [dataSource]="dataSource" matSort>
        <ng-container matColumnDef="nombre_usuario">
          <th mat-header-cell *matHeaderCellDef mat-sort-header>Login</th>
          <td mat-cell *matCellDef="let usuario">
            <span class="login-name">{{ usuario.nombre_usuario }}</span>
          </td>
        </ng-container>

        <ng-container matColumnDef="nombre_completo">
          <th mat-header-cell *matHeaderCellDef mat-sort-header>Nombre Completo</th>
          <td mat-cell *matCellDef="let usuario">{{ usuario.nombre_completo || '-' }}</td>
        </ng-container>

        <ng-container matColumnDef="rol">
          <th mat-header-cell *matHeaderCellDef mat-sort-header>Rol</th>
          <td mat-cell *matCellDef="let usuario">
            <mat-chip [class]="'rol-' + (usuario.rol?.nombre || 'vendedor')">
              {{ usuario.rol?.nombre | titlecase }}
            </mat-chip>
          </td>
        </ng-container>

        <ng-container matColumnDef="sucursal">
          <th mat-header-cell *matHeaderCellDef>Sucursal</th>
          <td mat-cell *matCellDef="let usuario">
            {{ usuario.sucursal?.nombre || 'Todas' }}
          </td>
        </ng-container>

        <ng-container matColumnDef="esta_activo">
          <th mat-header-cell *matHeaderCellDef mat-sort-header>Estado</th>
          <td mat-cell *matCellDef="let usuario">
            <span class="status-badge" [class.active]="usuario.esta_activo" [class.inactive]="!usuario.esta_activo">
              {{ usuario.esta_activo ? 'Activo' : 'Inactivo' }}
            </span>
          </td>
        </ng-container>

        <ng-container matColumnDef="acciones">
          <th mat-header-cell *matHeaderCellDef>Acciones</th>
          <td mat-cell *matCellDef="let usuario">
            <button mat-icon-button (click)="openUsuarioDialog(usuario)" matTooltip="Editar">
              <mat-icon>edit</mat-icon>
            </button>
            <button mat-icon-button *ngIf="isAdmin()" (click)="resetPassword(usuario)" matTooltip="Resetear contraseña">
              <mat-icon>key</mat-icon>
            </button>
            <button mat-icon-button [matMenuTriggerFor]="menu" matTooltip="Más acciones">
              <mat-icon>more_vert</mat-icon>
            </button>
            <mat-menu #menu="matMenu">
              <button mat-menu-item (click)="toggleActivo(usuario)">
                <mat-icon>{{ usuario.esta_activo ? 'block' : 'check_circle' }}</mat-icon>
                <span>{{ usuario.esta_activo ? 'Deshabilitar' : 'Habilitar' }}</span>
              </button>
            </mat-menu>
          </td>
        </ng-container>

        <tr mat-header-row *matHeaderRowDef="displayedColumns"></tr>
        <tr mat-row *matRowDef="let row; columns: displayedColumns;"></tr>
      </table>

      <mat-paginator [pageSizeOptions]="[10, 25, 50]" showFirstLastButtons></mat-paginator>
    </mat-card>
  `,
  styles: [`
    .page-header {
      display: flex;
      justify-content: space-between;
      align-items: flex-start;
      margin-bottom: 24px;
    }
    .header-left h1 {
      display: flex;
      align-items: center;
      gap: 8px;
      margin: 0 0 4px 0;
    }
    .header-left p { margin: 0; color: #888; }
    .header-actions { display: flex; gap: 12px; }
    
    .filter-card { margin-bottom: 16px; }
    .filters {
      display: flex;
      gap: 16px;
      align-items: center;
    }
    .search-field { flex: 1; max-width: 400px; }

    .table-card { overflow: hidden; }
    table { width: 100%; }

    .user-cell {
      display: flex;
      align-items: center;
      gap: 12px;
    }
    .user-avatar {
      width: 40px;
      height: 40px;
      border-radius: 50%;
      background: var(--fu-primary);
      color: #17100c;
      display: flex;
      align-items: center;
      justify-content: center;
      font-weight: 500;
    }
    .user-info { display: flex; flex-direction: column; }
    .user-name { font-weight: 500; }
    .user-email { font-size: 12px; color: #888; }
    .login-name { font-size: 13px; color: #666; }

    .status-badge {
      padding: 4px 12px;
      border-radius: 16px;
      font-size: 12px;
      font-weight: 500;
    }
    .status-badge.active { background: rgba(253, 123, 65, 0.12); color: var(--fu-primary-soft); }
    .status-badge.inactive { background: rgba(100, 100, 100, 0.15); color: #888; }

    .rol-admin { background: rgba(253, 123, 65, 0.12); color: var(--fu-primary-soft); }
    .rol-vendedor { background: rgba(100, 100, 100, 0.15); color: #B0B0B0; }
  `]
})
export class Usuarios implements OnInit, OnDestroy {
  displayedColumns: string[] = ['nombre_usuario', 'nombre_completo', 'rol', 'sucursal', 'esta_activo', 'acciones'];
  dataSource = new MatTableDataSource<Usuario>();
  rolesList: string[] = [];
  
  filterEstado = 'todos';
  filterRol = 'todos';

  @ViewChild(MatPaginator) paginator!: MatPaginator;
  private liveSub?: Subscription;

  constructor(
    private usuariosService: UsuariosService,
    private dialog: MatDialog,
    private snackBar: MatSnackBar,
    public authService: AuthService,
    private liveRefresh: LiveRefreshService
  ) {}

  ngOnInit() {
    this.dataSource.filterPredicate = (usuario, filter) => coincideTodosLosTerminos(filter, [JSON.stringify(usuario)]);
    this.loadUsuarios();
    this.loadRoles();
    this.liveSub = this.liveRefresh.register({
      events: ['usuario_creado', 'usuario_actualizado', 'usuario_eliminado', 'rol_creado', 'rol_actualizado', 'rol_eliminado'],
      scopes: ['usuarios', 'roles'],
      refresh: () => {
        this.loadUsuarios();
        this.loadRoles();
      },
    });
  }

  ngOnDestroy() {
    this.liveSub?.unsubscribe();
  }

  loadUsuarios() {
    this.usuariosService.getUsuarios().subscribe({
      next: (data) => {
        this.dataSource.data = data;
        this.dataSource.paginator = this.paginator;
        this.applyFilters();
      },
      error: () => this.dataSource.data = []
    });
  }

  loadRoles() {
    this.usuariosService.getRoles().subscribe(roles => {
      this.rolesList = roles.map(r => r.nombre);
    });
  }

  private openTempPasswordDialog(title: string, username: string | undefined, password: string) {
    this.dialog.open(TempPasswordDialog, {
      width: '460px',
      disableClose: true,
      data: { title, username, password }
    });
  }

  applyFilter(event: Event) {
    const filterValue = (event.target as HTMLInputElement).value;
    this.dataSource.filter = normalizarTexto(filterValue.trim());
    this.applyFilters();
  }

  applyFilters() {
    let filtered = this.dataSource.data;
    
    if (this.filterEstado !== 'todos') {
      const activos = this.filterEstado === 'activos';
      filtered = filtered.filter(u => u.esta_activo === activos);
    }
    
    if (this.filterRol !== 'todos') {
      filtered = filtered.filter(u => u.rol?.nombre === this.filterRol);
    }

    this.dataSource.data = filtered;
  }

  openUsuarioDialog(usuario?: Usuario) {
    const dialogRef = this.dialog.open(UsuarioDialog, {
      width: '450px',
      data: usuario || null
    });

    dialogRef.afterClosed().subscribe(result => {
      if (result) {
        if (result.id) {
          this.usuariosService.updateUsuario(result.id, result).subscribe(() => this.loadUsuarios());
        } else {
          this.usuariosService.createUsuario(result).subscribe((usuarioCreado) => {
            this.loadUsuarios();
            this.openTempPasswordDialog('Usuario creado', usuarioCreado.nombre_usuario, usuarioCreado.temp_password);
          });
        }
      }
    });
  }

  openRolDialog(rol?: any) {
    this.dialog.open(RolesManagerDialog, {
      width: '800px'
    });
  }

  resetPassword(usuario: Usuario) {
    if (!this.isAdmin()) return;
    this.dialog.open(ConfirmDialog, {
      width: '420px',
      data: {
        title: 'Resetear contraseña',
        message: `¿Resetear la contraseña de ${usuario.nombre_usuario}?`,
        confirmText: 'Resetear',
        tone: 'danger',
        icon: 'key'
      }
    }).afterClosed().subscribe(confirmed => {
      if (!confirmed) return;
      this.usuariosService.resetPassword(usuario.id).subscribe({
        next: (res) => {
          this.openTempPasswordDialog('Contraseña reseteada', usuario.nombre_usuario, res.temp_password);
        },
        error: (err) => this.snackBar.open(getErrorMessage(err, 'Error al resetear la contraseña'), 'Cerrar', { duration: 4000 })
      });
    });
  }

  isAdmin(): boolean {
    return this.authService.isAdmin();
  }

  toggleActivo(usuario: Usuario) {
    const accion = usuario.esta_activo ? 'deshabilitar' : 'habilitar';
    this.dialog.open(ConfirmDialog, {
      width: '420px',
      data: {
        title: `${accion.charAt(0).toUpperCase() + accion.slice(1)} usuario`,
        message: `¿${accion.charAt(0).toUpperCase() + accion.slice(1)} al usuario ${usuario.nombre_usuario}?`,
        confirmText: accion.charAt(0).toUpperCase() + accion.slice(1),
        tone: usuario.esta_activo ? 'danger' : 'default',
        icon: usuario.esta_activo ? 'block' : 'check_circle'
      }
    }).afterClosed().subscribe(confirmed => {
      if (!confirmed) return;
      this.usuariosService.toggleActivo(usuario.id).subscribe({
        next: () => this.loadUsuarios(),
        error: (err) => this.snackBar.open(getErrorMessage(err, 'Error al cambiar el estado del usuario'), 'Cerrar', { duration: 4000 })
      });
    });
  }
}
