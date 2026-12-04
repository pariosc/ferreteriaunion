import { Component, OnDestroy, OnInit } from '@angular/core';
import { CommonModule } from '@angular/common';
import { FormsModule } from '@angular/forms';
import { forkJoin } from 'rxjs';
import { MatDialog, MatDialogModule } from '@angular/material/dialog';
import { MatSnackBar, MatSnackBarModule } from '@angular/material/snack-bar';
import { MatButtonModule } from '@angular/material/button';
import { MatIconModule } from '@angular/material/icon';
import { MatCardModule } from '@angular/material/card';
import { MatTableModule, MatTableDataSource } from '@angular/material/table';
import { MatPaginatorModule, MatPaginator } from '@angular/material/paginator';
import { MatInputModule } from '@angular/material/input';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatTooltipModule } from '@angular/material/tooltip';
import { Sucursal, Almacen, SucursalesService } from '../../services/sucursales.service';
import { SucursalDialog } from './sucursal-dialog';
import { AuthService } from '../../services/auth.service';
import { getErrorMessage } from '../../utils/http-error';
import { ConfirmDialog } from '../../components/shared/confirm-dialog/confirm-dialog';
import { LiveRefreshService } from '../../services/live-refresh.service';
import { Subscription } from 'rxjs';
import { coincideTodosLosTerminos, normalizarTexto } from '../../utils/normalizar-texto';

@Component({
  selector: 'app-sucursales',
  standalone: true,
  imports: [
    CommonModule, FormsModule, MatDialogModule, MatSnackBarModule,
    MatButtonModule, MatIconModule, MatCardModule, MatTableModule,
    MatPaginatorModule, MatInputModule, MatFormFieldModule,
    MatTooltipModule
  ],
  templateUrl: './sucursales.html',
  styleUrl: './sucursales.scss'
})
export class SucursalesPage implements OnInit, OnDestroy {
  selectedTab = 0;
  sucursalColumns = ['nombre', 'direccion', 'telefono', 'principal', 'estado', 'acciones'];
  almacenColumns = ['nombre', 'sucursal', 'principal', 'estado', 'acciones'];
  private almacenesPorId = new Map<string, string>();
  private liveSub?: Subscription;

  sucursalesDataSource = new MatTableDataSource<Sucursal>();
  almacenesDataSource = new MatTableDataSource<Almacen>();

  constructor(
    private sucursalesService: SucursalesService,
    private dialog: MatDialog,
    private snackBar: MatSnackBar,
    public authService: AuthService,
    private liveRefresh: LiveRefreshService
  ) {}

  canCrear(): boolean { return this.authService.isAdmin(); }

  canEditar(): boolean {
    return this.authService.isAdmin();
  }

  canDesactivar(): boolean {
    return this.authService.isAdmin();
  }

  ngOnInit() {
    const predicate = (row: object, filter: string) => coincideTodosLosTerminos(filter, [JSON.stringify(row)]);
    this.sucursalesDataSource.filterPredicate = predicate;
    this.almacenesDataSource.filterPredicate = predicate;
    this.loadData();
    this.liveSub = this.liveRefresh.register({
      events: ['sucursal_creada', 'sucursal_actualizada', 'sucursal_eliminada', 'almacen_creado', 'almacen_actualizado', 'almacen_eliminado'],
      scopes: ['sucursales', 'almacenes'],
      refresh: () => this.loadData(),
    });
  }

  ngOnDestroy() {
    this.liveSub?.unsubscribe();
  }

  loadData() {
    forkJoin({
      sucursales: this.sucursalesService.getSucursales(),
      almacenes: this.sucursalesService.getAlmacenes()
    }).subscribe({
      next: ({ sucursales, almacenes }) => {
        this.almacenesPorId = new Map(almacenes.map(a => [a.id, a.nombre]));
        this.sucursalesDataSource.data = sucursales;
        this.almacenesDataSource.data = almacenes;
      },
      error: (err) => this.snackBar.open(getErrorMessage(err, 'Error al cargar sucursales y almacenes'), 'Cerrar', { duration: 3000 })
    });
  }

  applyFilter(event: Event, type: 'sucursales' | 'almacenes') {
    const filterValue = normalizarTexto((event.target as HTMLInputElement).value.trim());
    if (type === 'sucursales') {
      this.sucursalesDataSource.filter = filterValue;
    } else {
      this.almacenesDataSource.filter = filterValue;
    }
  }

  getAlmacenPrincipalNombre(sucursal: Sucursal): string {
    if (!sucursal.almacen_principal_id) return '-';
    return this.almacenesPorId.get(sucursal.almacen_principal_id) || '-';
  }

  isAlmacenPrincipal(almacen: Almacen): boolean {
    return this.sucursalesDataSource.data.some(s => s.id === almacen.sucursal_id && s.almacen_principal_id === almacen.id);
  }

  setAlmacenPrincipal(almacen: Almacen) {
    if (!almacen.esta_activo) {
      this.snackBar.open('No se puede asignar un almacén inactivo como principal', 'Cerrar', { duration: 3000 });
      return;
    }

    this.sucursalesService.updateSucursal(almacen.sucursal_id, { almacen_principal_id: almacen.id }).subscribe({
      next: () => { this.loadData(); this.snackBar.open('Almacén principal actualizado', 'Cerrar', { duration: 3000 }); },
      error: (err) => this.snackBar.open(getErrorMessage(err, 'Error al actualizar almacén principal'), 'Cerrar', { duration: 3000 })
    });
  }

  openSucursalDialog(sucursal?: Sucursal) {
    const dialogRef = this.dialog.open(SucursalDialog, {
      width: '500px',
      data: { type: 'sucursal', data: sucursal }
    });
    dialogRef.afterClosed().subscribe(result => {
      if (result) {
        if (sucursal) {
          this.sucursalesService.updateSucursal(sucursal.id, result).subscribe({
            next: () => { this.loadData(); this.snackBar.open('Sucursal actualizada', 'Cerrar', { duration: 3000 }); },
            error: (err) => this.snackBar.open(getErrorMessage(err, 'Error al actualizar sucursal'), 'Cerrar', { duration: 3000 })
          });
        } else {
          this.sucursalesService.createSucursal(result).subscribe({
            next: () => { this.loadData(); this.snackBar.open('Sucursal creada', 'Cerrar', { duration: 3000 }); },
            error: (err) => this.snackBar.open(getErrorMessage(err, 'Error al crear sucursal'), 'Cerrar', { duration: 3000 })
          });
        }
      }
    });
  }

  toggleSucursal(sucursal: Sucursal) {
    const esActivo = sucursal.esta_activo;
    const accion = esActivo ? 'desactivar' : 'reactivar';
    const mensaje = esActivo ? 'Sucursal desactivada' : 'Sucursal reactivada';
    
    this.dialog.open(ConfirmDialog, {
      width: '420px',
      data: {
        title: `${accion.charAt(0).toUpperCase() + accion.slice(1)} sucursal`,
        message: `¿${accion.charAt(0).toUpperCase() + accion.slice(1)} sucursal "${sucursal.nombre}"?`,
        confirmText: accion.charAt(0).toUpperCase() + accion.slice(1),
        tone: esActivo ? 'danger' : 'default',
        icon: esActivo ? 'block' : 'check_circle'
      }
    }).afterClosed().subscribe(confirmed => {
      if (!confirmed) return;
      if (esActivo) {
        // Desactivar
        this.sucursalesService.deleteSucursal(sucursal.id).subscribe({
          next: () => { this.loadData(); this.snackBar.open(mensaje, 'Cerrar', { duration: 3000 }); },
          error: (err) => this.snackBar.open(getErrorMessage(err, 'Error al desactivar sucursal'), 'Cerrar', { duration: 3000 })
        });
      } else {
        // Reactivar
        this.sucursalesService.updateSucursal(sucursal.id, { esta_activo: true }).subscribe({
          next: () => { this.loadData(); this.snackBar.open(mensaje, 'Cerrar', { duration: 3000 }); },
          error: (err) => this.snackBar.open(getErrorMessage(err, 'Error al reactivar sucursal'), 'Cerrar', { duration: 3000 })
        });
      }
    });
  }

  openAlmacenDialog(almacen?: Almacen) {
    const dialogRef = this.dialog.open(SucursalDialog, {
      width: '500px',
      data: { type: 'almacen', data: almacen }
    });
    dialogRef.afterClosed().subscribe(result => {
      if (result) {
        if (almacen) {
          this.sucursalesService.updateAlmacen(almacen.id, result).subscribe({
            next: () => { this.loadData(); this.snackBar.open('Almacén actualizado', 'Cerrar', { duration: 3000 }); },
            error: (err) => this.snackBar.open(getErrorMessage(err, 'Error al actualizar almacén'), 'Cerrar', { duration: 3000 })
          });
        } else {
          this.sucursalesService.createAlmacen(result).subscribe({
            next: () => { this.loadData(); this.snackBar.open('Almacén creado', 'Cerrar', { duration: 3000 }); },
            error: (err) => this.snackBar.open(getErrorMessage(err, 'Error al crear almacén'), 'Cerrar', { duration: 3000 })
          });
        }
      }
    });
  }

  toggleAlmacen(almacen: Almacen) {
    const esActivo = almacen.esta_activo;
    const accion = esActivo ? 'desactivar' : 'reactivar';
    const mensaje = esActivo ? 'Almacén desactivado' : 'Almacén reactivado';
    
    this.dialog.open(ConfirmDialog, {
      width: '420px',
      data: {
        title: `${accion.charAt(0).toUpperCase() + accion.slice(1)} almacén`,
        message: `¿${accion.charAt(0).toUpperCase() + accion.slice(1)} almacén "${almacen.nombre}"?`,
        confirmText: accion.charAt(0).toUpperCase() + accion.slice(1),
        tone: esActivo ? 'danger' : 'default',
        icon: esActivo ? 'block' : 'check_circle'
      }
    }).afterClosed().subscribe(confirmed => {
      if (!confirmed) return;
      if (esActivo) {
        // Desactivar
        this.sucursalesService.deleteAlmacen(almacen.id).subscribe({
          next: () => { this.loadData(); this.snackBar.open(mensaje, 'Cerrar', { duration: 3000 }); },
          error: (err) => this.snackBar.open(getErrorMessage(err, 'Error al desactivar almacén'), 'Cerrar', { duration: 3000 })
        });
      } else {
        // Reactivar
        this.sucursalesService.updateAlmacen(almacen.id, { esta_activo: true }).subscribe({
          next: () => { this.loadData(); this.snackBar.open(mensaje, 'Cerrar', { duration: 3000 }); },
          error: (err) => this.snackBar.open(getErrorMessage(err, 'Error al reactivar almacén'), 'Cerrar', { duration: 3000 })
        });
      }
    });
  }
}
