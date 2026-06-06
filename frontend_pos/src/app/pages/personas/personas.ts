import { Component, OnInit, ViewChild, ChangeDetectorRef } from '@angular/core';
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
import { Usuario, Rol, Permiso, UsuariosService } from '../../services/usuarios.service';
import { Cliente, ClientesService } from '../../services/clientes.service';
import { InventarioService, Proveedor } from '../../services/inventario.service';
import { UsuarioDialog } from '../usuarios/usuario-dialog';
import { RolDialog } from '../usuarios/rol-dialog';
import { ClienteDialog } from '../clientes/cliente-dialog';
import { ProveedorDialog } from './proveedor-dialog';
import { AuthService } from '../../services/auth.service';
import { getErrorMessage } from '../../utils/http-error';
import { ConfirmDialog } from '../../components/shared/confirm-dialog/confirm-dialog';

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
export class Personas implements OnInit {
  selectedTab = 0;
  searchFocused = false;
  searchText = '';
  currentUserRole: string = '';

  private _allUsuarios: Usuario[] = [];
  usuariosDataSource = new MatTableDataSource<Usuario>();
  rolesList: string[] = [];
  filterEstado = 'todos';
  filterRol = 'todos';
  roles: Rol[] = [];
  permisos: Permiso[] = [];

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
    public authService: AuthService
  ) {}

  canEditar(): boolean { return this.authService.canModuleAction('personas', 'editar'); }
  canEliminar(): boolean { return this.authService.canModuleAction('personas', 'eliminar'); }
  canVerUsuarios(): boolean { return this.authService.canAccess(['personas']); }
  canVerClientes(): boolean { return this.authService.canAccess(['personas', 'clientes']); }
  canVerProveedores(): boolean { return this.authService.canAccess(['personas']); }
  canVerRoles(): boolean { return this.authService.canAccess(['personas']); }
  canCrearUsuarios(): boolean { return this.authService.canModuleAction('personas', 'editar'); }
  canCrearClientes(): boolean { return this.authService.canModuleAction(['personas', 'clientes'], 'editar'); }
  canCrearRoles(): boolean { return this.authService.canModuleAction('personas', 'editar'); }

  canEditarRol(rol: Rol): boolean {
    return this.canEditar() && rol.nombre !== 'admin';
  }

  isAdminUser(): boolean {
    return this.authService.isAdmin();
  }

  canEditUser(usuario: Usuario): boolean {
    // Solo bloquear edición del usuario admin si el usuario actual no es admin
    if (usuario.rol?.nombre === 'admin') {
      return this.isAdminUser();
    }
    return this.canEditar();
  }

  ngOnInit() {
    this.currentUserRole = localStorage.getItem('user_role') || '';
    if (this.canVerUsuarios()) {
      this.loadUsuarios();
    }
    if (this.canVerUsuarios() || this.canVerRoles()) {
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
    } else if (this.canVerRoles()) {
      this.selectedTab = 3;
      this.loadRolesAndPermisos();
    }
  }

  onTabChange(index: number) {
    this.selectedTab = index;
    if (index === 0 && this.canVerUsuarios()) {
      this.loadUsuarios();
    } else if (index === 1 && this.canVerClientes()) {
      this.loadClientes();
    } else if (index === 2 && this.canVerProveedores()) {
      this.loadProveedores();
    } else if (index === 3 && this.canVerRoles()) {
      this.loadRolesAndPermisos();
    }
  }

  loadRolesAndPermisos() {
    this.usuariosService.getRoles().subscribe({
      next: (roles) => {
        this.roles = roles;
        this.rolesList = roles.map(r => r.nombre);
        this.cdRef.detectChanges();
      },
      error: (err) => {
        console.error('Error loading roles:', err);
        this.snackBar.open('Error al cargar roles', 'Cerrar', { duration: 3000 });
      }
    });
    this.usuariosService.getPermisos().subscribe({
      next: (permisos) => {
        this.permisos = permisos;
        this.cdRef.detectChanges();
      },
      error: (err) => {
        console.error('Error loading permisos:', err);
        this.snackBar.open('Error al cargar permisos', 'Cerrar', { duration: 3000 });
      }
    });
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
    this.searchText = (event.target as HTMLInputElement).value.trim().toLowerCase();
    this.applyUserFilters();
  }

  applyUserFilters() {
    let filtered = [...this._allUsuarios];

    if (this.searchText) {
      filtered = filtered.filter(u =>
        u.nombre_usuario.toLowerCase().includes(this.searchText) ||
        u.correo?.toLowerCase().includes(this.searchText)
      );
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
    this.searchText = (event.target as HTMLInputElement).value.trim().toLowerCase();
    this.applyClienteFilters();
  }

  applyClienteFilters() {
    let filtered = [...this._allClientes];

    if (this.searchText) {
      filtered = filtered.filter(c =>
        c.nombre_completo.toLowerCase().includes(this.searchText) ||
        c.nit?.toLowerCase().includes(this.searchText) ||
        c.telefono?.includes(this.searchText)
      );
    }

    if (this.filterEstado !== 'todos') {
      const activos = this.filterEstado === 'activos';
      filtered = filtered.filter(c => c.esta_activo === activos);
    }

    this.clientesDataSource.data = filtered;
  }

  applyProveedorFilter(event: Event) {
    this.searchText = (event.target as HTMLInputElement).value.trim().toLowerCase();
    this.applyProveedorFilters();
  }

  applyProveedorFilters() {
    let filtered = [...this._allProveedores];

    if (this.searchText) {
      filtered = filtered.filter(p =>
        p.nombre.toLowerCase().includes(this.searchText) ||
        (p.nit || '').toLowerCase().includes(this.searchText) ||
        (p.telefono || '').includes(this.searchText)
      );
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
                  this.snackBar.open(`Usuario creado. Temporal: ${usuarioCreado.temp_password}`, 'Cerrar', { duration: 10000 });
                  this.snackBar.open(`Usuario creado. Contraseña temporal: ${usuarioCreado.temp_password}. Debe cambiarla al ingresar.`, 'Cerrar', { duration: 12000 });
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

  deleteProveedor(proveedor: Proveedor) {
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

  openRolDialog(rol?: Rol) {
    if (rol && !this.canEditarRol(rol)) return;
    setTimeout(() => {
      const dialogRef = this.dialog.open(RolDialog, {
        width: '600px',
        data: { rol: rol || null, permisos: this.permisos }
      });

      dialogRef.afterClosed().subscribe(result => {
        if (result) {
          if (rol && rol.id) {
            this.usuariosService.updateRol(rol.id, result).subscribe({
              next: () => {
                this.snackBar.open('Rol actualizado', 'Cerrar', { duration: 3000 });
                this.loadRolesAndPermisos();
              },
              error: (err) => {
                console.error('Error updating role:', err);
                this.snackBar.open(getErrorMessage(err, 'Error al actualizar rol'), 'Cerrar', { duration: 3000 });
              }
            });
          } else {
            this.usuariosService.createRol(result).subscribe({
              next: () => {
                this.snackBar.open('Rol creado', 'Cerrar', { duration: 3000 });
                this.loadRolesAndPermisos();
              },
              error: (err) => {
                console.error('Error creating role:', err);
                this.snackBar.open(getErrorMessage(err, 'Error al crear rol'), 'Cerrar', { duration: 3000 });
              }
            });
          }
        }
      });
    }, 0);
  }

  deleteRol(rol: Rol) {
    if (rol.nombre === 'admin') {
      this.snackBar.open('No se puede eliminar el rol de Administrador', 'Cerrar', { duration: 3000 });
      return;
    }
    this.dialog.open(ConfirmDialog, {
      width: '420px',
      data: {
        title: 'Eliminar rol',
        message: `¿Eliminar el rol "${rol.nombre}"?`,
        confirmText: 'Eliminar',
        tone: 'danger',
        icon: 'delete'
      }
    }).afterClosed().subscribe(confirmed => {
      if (!confirmed) return;
      this.usuariosService.deleteRol(rol.id).subscribe({
        next: () => {
          this.snackBar.open('Rol eliminado', 'Cerrar', { duration: 3000 });
          this.loadRolesAndPermisos();
        },
        error: (err) => {
          console.error('Error deleting role:', err);
          this.snackBar.open(getErrorMessage(err, 'Error al eliminar rol'), 'Cerrar', { duration: 3000 });
        }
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
          this.snackBar.open(`Contraseña reseteada. Temporal: ${res.temp_password}. Debe cambiarla al ingresar.`, 'Cerrar', { duration: 12000 });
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
