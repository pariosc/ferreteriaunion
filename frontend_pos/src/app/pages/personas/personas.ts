import { Component, OnDestroy, OnInit, ViewChild, ChangeDetectorRef } from '@angular/core';
import { CommonModule } from '@angular/common';
import { FormsModule } from '@angular/forms';
import { MatDialog, MatDialogModule } from '@angular/material/dialog';
import { MatSnackBar, MatSnackBarModule } from '@angular/material/snack-bar';
import { MatButtonModule } from '@angular/material/button';
import { MatIconModule } from '@angular/material/icon';
import { MatCardModule } from '@angular/material/card';
import { MatTableModule, MatTableDataSource } from '@angular/material/table';
import { MatInputModule } from '@angular/material/input';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatChipsModule } from '@angular/material/chips';
import { MatMenuModule } from '@angular/material/menu';
import { MatTooltipModule } from '@angular/material/tooltip';
import { MatSelectModule } from '@angular/material/select';
import { MatToolbarModule } from '@angular/material/toolbar';
import { MatTabsModule } from '@angular/material/tabs';
import { Usuario, UsuariosService } from '../../services/usuarios.service';
import { Cliente, ClientesService } from '../../services/clientes.service';
import { InventarioService, Proveedor } from '../../services/inventario.service';
import { UsuarioDialog } from '../usuarios/usuario-dialog';
import { TempPasswordDialog } from '../usuarios/temp-password-dialog';
import { ClienteDialog } from '../clientes/cliente-dialog';
import { ProveedorDialog } from './proveedor-dialog';
import { AuthService } from '../../services/auth.service';
import { getErrorMessage } from '../../utils/http-error';
import { ConfirmDialog } from '../../components/shared/confirm-dialog/confirm-dialog';
import { LiveRefreshService } from '../../services/live-refresh.service';
import { Subscription } from 'rxjs';
import { coincideTodosLosTerminos, normalizarTexto } from '../../utils/normalizar-texto';

@Component({
  selector: 'app-personas',
  standalone: true,
  imports: [
    CommonModule, FormsModule, MatDialogModule, MatSnackBarModule,
    MatButtonModule, MatIconModule, MatCardModule, MatTableModule,
    MatInputModule, MatFormFieldModule,
    MatChipsModule, MatMenuModule, MatTooltipModule,
    MatSelectModule, MatToolbarModule, MatTabsModule
  ],
  templateUrl: './personas.html',
  styleUrls: ['./personas.scss']
})
export class Personas implements OnInit, OnDestroy {
  selectedTab = 0;
  searchFocused = false;
  searchText = '';
  currentUserRole: string = '';
  private liveSub?: Subscription;

  private _allUsuarios: Usuario[] = [];
  usuariosDataSource = new MatTableDataSource<Usuario>();
  rolesList: string[] = [];
  filterEstado = 'todos';
  filterRol = 'todos';

  private _allClientes: Cliente[] = [];
  clientesDataSource = new MatTableDataSource<Cliente>();

  private _allProveedores: Proveedor[] = [];
  proveedoresDataSource = new MatTableDataSource<Proveedor>();

  constructor(
    private usuariosService: UsuariosService,
    private clientesService: ClientesService,
    private inventarioService: InventarioService,
    private dialog: MatDialog,
    private snackBar: MatSnackBar,
    private cdRef: ChangeDetectorRef,
    public authService: AuthService,
    private liveRefresh: LiveRefreshService
  ) {}

  canEditar(): boolean { return this.authService.canModuleAction('personas', 'editar'); }
  canEditarProveedor(): boolean {
    return this.authService.canModuleAction('personas', 'editar')
      || this.authService.canModuleAction('inventario', 'editar');
  }
  canEliminar(): boolean { return this.authService.canModuleAction('personas', 'eliminar'); }
  canEliminarProveedor(): boolean {
    return this.authService.canModuleAction('personas', 'eliminar')
      || this.authService.canModuleAction('inventario', 'eliminar');
  }
  canVerUsuarios(): boolean { return this.authService.canAccess(['personas']); }
  canVerClientes(): boolean { return this.authService.canAccess(['personas', 'clientes']); }
  canVerProveedores(): boolean { return this.authService.canAccess(['personas']); }
  canCrearUsuarios(): boolean { return this.authService.canModuleAction('personas', 'editar'); }
  canCrearClientes(): boolean { return this.authService.canModuleAction(['personas', 'clientes'], 'editar'); }

  private openTempPasswordDialog(title: string, username: string | undefined, password: string) {
    this.dialog.open(TempPasswordDialog, {
      width: '460px',
      disableClose: true,
      data: { title, username, password }
    });
  }

  isAdminUser(): boolean {
    return this.authService.isAdmin();
  }

  canEditUser(usuario: Usuario): boolean {
    // El admin dueño es inmutable para todos salvo el mismo (solo campos de perfil).
    if (usuario.es_dueno) {
      return this.esPropioUsuario(usuario);
    }
    // Solo bloquear edición del usuario admin si el usuario actual no es admin
    if (usuario.rol?.nombre === 'admin') {
      return this.isAdminUser();
    }
    return this.canEditar();
  }

  esPropioUsuario(usuario: Usuario): boolean {
    return this.authService.getUser()?.id === usuario.id;
  }

  ngOnInit() {
    this.currentUserRole = sessionStorage.getItem('user_role') || '';
    if (this.canVerUsuarios()) {
      this.loadUsuarios();
    }
    if (this.canVerUsuarios()) {
      this.loadRoles();
    }
    if (this.canVerClientes()) {
      this.loadClientes();
    }
    if (this.canVerProveedores()) {
      this.loadProveedores();
    }

    if (this.canVerUsuarios()) {
      this.selectedTab = 0;
    } else if (this.canVerClientes()) {
      this.selectedTab = 1;
    } else if (this.canVerProveedores()) {
      this.selectedTab = 2;
    }

    this.liveSub = this.liveRefresh.register({
      events: [
        'usuario_creado', 'usuario_actualizado', 'usuario_eliminado',
        'rol_creado', 'rol_actualizado', 'rol_eliminado',
        'cliente_creado', 'cliente_actualizado', 'cliente_estado_actualizado', 'cliente_eliminado',
        'proveedor_creado', 'proveedor_actualizado', 'proveedor_eliminado',
      ],
      scopes: ['usuarios', 'roles', 'clientes', 'proveedores'],
      refresh: () => this.refreshLive(),
    });
  }

  ngOnDestroy() {
    this.liveSub?.unsubscribe();
  }

  private refreshLive() {
    if (this.canVerUsuarios()) {
      this.loadUsuarios();
      this.loadRoles();
    }
    if (this.canVerClientes()) this.loadClientes();
    if (this.canVerProveedores()) this.loadProveedores();
  }

  onTabChange(index: number) {
    this.selectedTab = index;
    if (index === 0 && this.canVerUsuarios()) {
      this.loadUsuarios();
    } else if (index === 1 && this.canVerClientes()) {
      this.loadClientes();
    } else if (index === 2 && this.canVerProveedores()) {
      this.loadProveedores();
    }
  }

  loadUsuarios() {
    this.usuariosService.getUsuarios().subscribe({
      next: (data) => {
        this._allUsuarios = data;
        this.usuariosDataSource.data = data;
        this.applyUserFilters();
        this.cdRef.detectChanges();
      },
      error: (err) => {
        console.error('Error loading users:', err);
        this._allUsuarios = [];
        this.usuariosDataSource.data = [];
        this.snackBar.open('Error al cargar usuarios', 'Cerrar', { duration: 3000 });
      }
    });
  }

  loadRoles() {
    this.usuariosService.getRoles().subscribe({
      next: (roles) => {
        this.rolesList = roles.map(r => r.nombre);
        this.cdRef.detectChanges();
      },
      error: (err) => {
        console.error('Error loading roles:', err);
        this.snackBar.open('Error al cargar roles', 'Cerrar', { duration: 3000 });
      }
    });
  }

  loadClientes() {
    this.clientesService.getClientes(true).subscribe({
      next: (data) => {
        this._allClientes = data;
        this.clientesDataSource.data = data;
        this.applyClienteFilters();
        this.cdRef.detectChanges();
      },
      error: (err) => {
        console.error('Error loading clientes:', err);
        this._allClientes = [];
        this.clientesDataSource.data = [];
        this.snackBar.open('Error al cargar clientes', 'Cerrar', { duration: 3000 });
      }
    });
  }

  loadProveedores() {
    this.inventarioService.getProveedores(true).subscribe({
      next: (data) => {
        this._allProveedores = data;
        this.proveedoresDataSource.data = data;
        this.applyProveedorFilters();
        this.cdRef.detectChanges();
      },
      error: (err) => {
        console.error('Error loading proveedores:', err);
        this._allProveedores = [];
        this.proveedoresDataSource.data = [];
        this.snackBar.open('Error al cargar proveedores', 'Cerrar', { duration: 3000 });
      }
    });
  }

  applyUserFilter(event: Event) {
    this.searchText = normalizarTexto((event.target as HTMLInputElement).value.trim());
    this.applyUserFilters();
  }

  applyUserFilters() {
    let filtered = [...this._allUsuarios];

    if (this.searchText) {
      filtered = filtered.filter(u => coincideTodosLosTerminos(this.searchText, [u.nombre_usuario, u.correo, u.nombre_completo]));
    }

    if (this.filterEstado !== 'todos') {
      const activos = this.filterEstado === 'activos';
      filtered = filtered.filter(u => u.esta_activo === activos);
    }

    if (this.filterRol !== 'todos') {
      filtered = filtered.filter(u => u.rol?.nombre === this.filterRol);
    }

    this.usuariosDataSource.data = filtered;
  }

  applyClienteFilter(event: Event) {
    this.searchText = normalizarTexto((event.target as HTMLInputElement).value.trim());
    this.applyClienteFilters();
  }

  applyClienteFilters() {
    let filtered = [...this._allClientes];

    if (this.searchText) {
      filtered = filtered.filter(c => coincideTodosLosTerminos(this.searchText, [c.nombre_completo, c.nit, c.telefono]));
    }

    if (this.filterEstado !== 'todos') {
      const activos = this.filterEstado === 'activos';
      filtered = filtered.filter(c => c.esta_activo === activos);
    }

    this.clientesDataSource.data = filtered;
  }

  applyProveedorFilter(event: Event) {
    this.searchText = normalizarTexto((event.target as HTMLInputElement).value.trim());
    this.applyProveedorFilters();
  }

  applyProveedorFilters() {
    let filtered = [...this._allProveedores];

    if (this.searchText) {
      filtered = filtered.filter(p => coincideTodosLosTerminos(this.searchText, [p.nombre, p.nit, p.telefono]));
    }

    if (this.filterEstado !== 'todos') {
      const activos = this.filterEstado === 'activos';
      filtered = filtered.filter(p => !!p.esta_activo === activos);
    }

    this.proveedoresDataSource.data = filtered;
  }

  private syncProveedoresData(proveedores: Proveedor[]) {
    this._allProveedores = proveedores;
    this.applyProveedorFilters();
    this.cdRef.detectChanges();
  }

  openUsuarioDialog(usuario?: Usuario) {
    // Small delay to avoid change detection issues
    setTimeout(() => {
      const dialogRef = this.dialog.open(UsuarioDialog, {
        width: '450px',
        data: usuario || null
      });

      dialogRef.afterClosed().subscribe(result => {
        if (result) {
          if (result.id) {
             this.usuariosService.updateUsuario(result.id, result).subscribe({
               next: () => {
                 this.snackBar.open('Usuario actualizado', 'Cerrar', { duration: 3000 });
                 this.loadUsuarios();
              },
              error: (err) => {
                console.error('Error updating user:', err);
                this.snackBar.open(getErrorMessage(err, 'Error al actualizar usuario'), 'Cerrar', { duration: 3000 });
              }
            });
          } else {
             this.usuariosService.createUsuario(result).subscribe({
               next: (usuarioCreado) => {
                  this.openTempPasswordDialog('Usuario creado', usuarioCreado.nombre_usuario, usuarioCreado.temp_password);
                  this.loadUsuarios();
                },
               error: (err) => {
                 console.error('Error creating user:', err);
                 this.snackBar.open(getErrorMessage(err, 'Error al crear usuario'), 'Cerrar', { duration: 3000 });
               }
             });
           }
         }
       });
     }, 0);
  }

  openClienteDialog(cliente?: Cliente) {
    // Small delay to avoid change detection issues
    setTimeout(() => {
      const dialogRef = this.dialog.open(ClienteDialog, {
        width: '500px',
        data: cliente
      });

      dialogRef.afterClosed().subscribe(result => {
        if (result) {
          if (cliente) {
            this.clientesService.updateCliente(cliente.id, result).subscribe({
              next: () => {
                this.loadClientes();
                this.snackBar.open('Cliente actualizado', 'Cerrar', { duration: 3000 });
              },
              error: (err) => {
                console.error('Error updating client:', err);
                this.snackBar.open(getErrorMessage(err, 'Error al actualizar cliente'), 'Cerrar', { duration: 3000 });
              }
            });
          } else {
            this.clientesService.createCliente(result).subscribe({
              next: () => {
                this.loadClientes();
                this.snackBar.open('Cliente creado', 'Cerrar', { duration: 3000 });
              },
              error: (err) => {
                console.error('Error creating client:', err);
                this.snackBar.open(getErrorMessage(err, 'Error al crear cliente'), 'Cerrar', { duration: 3000 });
              }
            });
          }
        }
      });
    }, 0);
  }

  deleteCliente(cliente: Cliente) {
    const accion = cliente.esta_activo ? 'desactivar' : 'activar';
    this.dialog.open(ConfirmDialog, {
      width: '420px',
      data: {
        title: `${accion.charAt(0).toUpperCase() + accion.slice(1)} cliente`,
        message: `¿${accion.charAt(0).toUpperCase() + accion.slice(1)} cliente "${cliente.nombre_completo}"?`,
        confirmText: accion.charAt(0).toUpperCase() + accion.slice(1),
        tone: cliente.esta_activo ? 'danger' : 'default',
        icon: cliente.esta_activo ? 'block' : 'check_circle'
      }
    }).afterClosed().subscribe(confirmed => {
      if (!confirmed) return;
      this.clientesService.toggleActivo(cliente.id).subscribe({
        next: () => {
          this.loadClientes();
          this.snackBar.open(`Cliente ${cliente.esta_activo ? 'desactivado' : 'activado'}`, 'Cerrar', { duration: 3000 });
        },
        error: (err) => this.snackBar.open(getErrorMessage(err, 'Error al cambiar estado del cliente'), 'Cerrar', { duration: 3000 })
      });
    });
  }

  openProveedorDialog(proveedor?: Proveedor) {
    setTimeout(() => {
      const dialogRef = this.dialog.open(ProveedorDialog, {
        width: '500px',
        data: proveedor || null
      });

      dialogRef.afterClosed().subscribe(result => {
        if (!result) return;

        if (proveedor) {
          this.inventarioService.updateProveedor(proveedor.id, result).subscribe({
            next: (actualizado) => {
              this.syncProveedoresData(
                this._allProveedores.map(p => p.id === proveedor.id ? actualizado : p)
              );
              this.snackBar.open('Proveedor actualizado', 'Cerrar', { duration: 3000 });
            },
            error: (err) => {
              this.snackBar.open(getErrorMessage(err, 'Error al actualizar proveedor'), 'Cerrar', { duration: 3000 });
            }
          });
        } else {
          this.inventarioService.createProveedor(result).subscribe({
            next: (nuevo) => {
              this.searchText = '';
              this.syncProveedoresData([nuevo, ...this._allProveedores]);
              this.snackBar.open('Proveedor creado', 'Cerrar', { duration: 3000 });
            },
            error: (err) => {
              this.snackBar.open(getErrorMessage(err, 'Error al crear proveedor'), 'Cerrar', { duration: 3000 });
            }
          });
        }
      });
    }, 0);
  }

  toggleProveedorActivo(proveedor: Proveedor) {
    this.dialog.open(ConfirmDialog, {
      width: '420px',
      data: {
        title: `${proveedor.esta_activo ? 'Desactivar' : 'Activar'} proveedor`,
        message: `¿${proveedor.esta_activo ? 'Desactivar' : 'Activar'} proveedor "${proveedor.nombre}"?`,
        confirmText: proveedor.esta_activo ? 'Desactivar' : 'Activar',
        tone: proveedor.esta_activo ? 'danger' : 'default',
        icon: proveedor.esta_activo ? 'block' : 'check_circle'
      }
    }).afterClosed().subscribe(confirmed => {
      if (!confirmed) return;
      this.inventarioService.toggleActivoProveedor(proveedor.id).subscribe({
        next: () => {
          this.loadProveedores();
          this.snackBar.open(`Proveedor ${proveedor.esta_activo ? 'desactivado' : 'activado'}`, 'Cerrar', { duration: 3000 });
        },
        error: (err) => {
          this.snackBar.open(getErrorMessage(err, 'Error al cambiar estado del proveedor'), 'Cerrar', { duration: 3000 });
        }
      });
    });
  }

  eliminarProveedor(proveedor: Proveedor) {
    this.dialog.open(ConfirmDialog, {
      width: '440px',
      data: {
        title: 'Eliminar proveedor',
        message: `¿Quitar a "${proveedor.nombre}" de los proveedores activos? Se conservarán las compras históricas. No se podrá eliminar mientras tenga productos activos asociados.`,
        confirmText: 'Eliminar proveedor',
        tone: 'danger',
        icon: 'delete',
      },
    }).afterClosed().subscribe(confirmed => {
      if (!confirmed) return;
      this.inventarioService.deleteProveedor(proveedor.id).subscribe({
        next: () => {
          this.loadProveedores();
          this.snackBar.open('Proveedor eliminado; se conservó su historial', 'Cerrar', { duration: 3500 });
        },
        error: err => this.snackBar.open(getErrorMessage(err, 'No se pudo eliminar el proveedor'), 'Cerrar', { duration: 4000 }),
      });
    });
  }

  resetPassword(usuario: Usuario) {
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
        error: (err) => {
          this.snackBar.open(getErrorMessage(err, 'Error al resetear la contraseña'), 'Cerrar', { duration: 3000 });
        }
      });
    });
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
        next: () => {
          this.loadUsuarios();
          this.snackBar.open(`Usuario ${accion === 'deshabilitar' ? 'deshabilitado' : 'habilitado'}`, 'Cerrar', { duration: 3000 });
        },
        error: (err) => {
          this.snackBar.open(getErrorMessage(err, 'Error al cambiar el estado del usuario'), 'Cerrar', { duration: 3000 });
        }
      });
    });
  }
}
