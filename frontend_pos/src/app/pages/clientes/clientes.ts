import { Component, OnDestroy, OnInit, ViewChild } from '@angular/core';
import { CommonModule } from '@angular/common';
import { FormsModule } from '@angular/forms';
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
import { Cliente, ClientesService } from '../../services/clientes.service';
import { ClienteDialog } from './cliente-dialog';
import { AuthService } from '../../services/auth.service';
import { getErrorMessage } from '../../utils/http-error';
import { ConfirmDialog } from '../../components/shared/confirm-dialog/confirm-dialog';
import { LiveRefreshService } from '../../services/live-refresh.service';
import { Subscription } from 'rxjs';
import { coincideTodosLosTerminos, normalizarTexto } from '../../utils/normalizar-texto';

@Component({
  selector: 'app-clientes',
  standalone: true,
  imports: [
    CommonModule, FormsModule, MatDialogModule, MatSnackBarModule,
    MatButtonModule, MatIconModule, MatCardModule, MatTableModule,
    MatPaginatorModule, MatInputModule, MatFormFieldModule, MatTooltipModule
  ],
  template: `
    <div class="page-header">
      <div class="page-header-left">
        <div class="page-header-icon">
          <mat-icon>people</mat-icon>
        </div>
        <div>
          <h1 class="page-title">Clientes</h1>
          <p class="page-subtitle">Gestión de clientes del sistema</p>
        </div>
      </div>
      <button class="btn-primary" (click)="openDialog()" *ngIf="canCrear()">
        <mat-icon>add</mat-icon>
       Nuevo Cliente
      </button>
    </div>

    <div class="table-toolbar">
      <div class="search-box">
        <mat-icon>search</mat-icon>
        <input matInput (keyup)="applyFilter($event)" placeholder="Buscar clientes..." #input>
      </div>
      <div class="toolbar-spacer"></div>
    </div>

    <div class="crud-card">
      <div class="crud-table-wrap">
        <table class="crud-table mobile-cards" mat-table [dataSource]="dataSource">
          
          <ng-container matColumnDef="nombre_completo">
            <th mat-header-cell *matHeaderCellDef>Nombre</th>
            <td mat-cell *matCellDef="let row" data-label="Nombre">
              <span class="cell-primary">{{ row.nombre_completo }}</span>
            </td>
          </ng-container>

          <ng-container matColumnDef="nit">
            <th mat-header-cell *matHeaderCellDef>NIT</th>
            <td mat-cell *matCellDef="let row" data-label="NIT">{{ row.nit || '-' }}</td>
          </ng-container>

          <ng-container matColumnDef="telefono">
            <th mat-header-cell *matHeaderCellDef>Teléfono</th>
            <td mat-cell *matCellDef="let row" data-label="Teléfono">{{ row.telefono || '-' }}</td>
          </ng-container>

          <ng-container matColumnDef="estado">
            <th mat-header-cell *matHeaderCellDef>Estado</th>
            <td mat-cell *matCellDef="let row" data-label="Estado">{{ row.esta_activo ? 'Activo' : 'Inactivo' }}</td>
          </ng-container>

          <ng-container matColumnDef="acciones">
            <th mat-header-cell *matHeaderCellDef class="col-actions"></th>
            <td mat-cell *matCellDef="let row" class="col-actions" data-label="Acciones">
              <div class="row-actions">
                <button class="action-btn edit" (click)="openDialog(row)" matTooltip="Editar">
                  <mat-icon>edit</mat-icon>
                </button>
                <button class="action-btn delete" (click)="onDelete(row)" matTooltip="{{ row.esta_activo ? 'Desactivar' : 'Activar' }}">
                  <mat-icon>{{ row.esta_activo ? 'block' : 'check' }}</mat-icon>
                </button>
              </div>
            </td>
          </ng-container>

          <tr mat-header-row *matHeaderRowDef="displayedColumns"></tr>
          <tr mat-row *matRowDef="let row; columns: displayedColumns;"></tr>
          
          <tr class="mat-row" *matNoDataRow>
            <td class="mat-cell" [attr.colspan]="displayedColumns.length">
              <div class="empty-state">
                <div class="empty-icon-wrap">
                  <mat-icon>person_search</mat-icon>
                </div>
                <p class="empty-title">No se encontraron clientes</p>
                <p class="empty-subtitle">Comienza agregando un nuevo cliente</p>
                <button class="btn-primary empty-action" (click)="openDialog()" *ngIf="canCrear()">
                  <mat-icon>add</mat-icon>
                  Nuevo Cliente
                </button>
              </div>
            </td>
          </tr>
        </table>
        
        <mat-paginator 
          [pageSizeOptions]="[10, 25, 50]"
          [pageSize]="25"
          showFirstLastButtons>
        </mat-paginator>
      </div>
    </div>
  `,
  styles: [`
    :host { display: block; }

    .page-header {
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 12px;
      flex-wrap: wrap;
      margin-bottom: 16px;
    }

    .page-header-left {
      display: flex;
      align-items: center;
      gap: 12px;
    }

    .page-header-icon {
      width: 40px;
      height: 40px;
      border-radius: 10px;
      background: rgba(253, 123, 65, 0.12);
      display: flex;
      align-items: center;
      justify-content: center;
    }

    .page-header-icon mat-icon { color: var(--fu-primary); }
    .page-title { margin: 0; font-size: 1.4rem; }
    .page-subtitle { margin: 2px 0 0; color: #6B7280; }

    .btn-primary {
      display: inline-flex;
      align-items: center;
      gap: 6px;
      padding: 10px 16px;
      border: none;
      border-radius: 8px;
      background: #111827;
      color: white;
      font-weight: 600;
      cursor: pointer;
    }

    .table-toolbar {
      display: flex;
      gap: 12px;
      align-items: center;
      flex-wrap: wrap;
      margin-bottom: 12px;
    }

    .search-box {
      display: flex;
      align-items: center;
      gap: 8px;
      padding: 0 12px;
      min-height: 42px;
      border: 1.5px solid #E5E7EB;
      border-radius: 8px;
      background: #fff;
      flex: 1;
      min-width: 220px;
    }

    .search-box input {
      flex: 1;
      border: none;
      outline: none;
      background: transparent;
    }

    .crud-card {
      border: 1px solid #E5E7EB;
      border-radius: 10px;
      overflow: hidden;
      background: #fff;
    }

    .crud-table-wrap { overflow-x: auto; }
    .crud-table { width: 100%; }
    .cell-primary { font-weight: 600; }
    .row-actions { display: flex; justify-content: flex-end; gap: 6px; }
    .action-btn {
      width: 32px; height: 32px; border: none; border-radius: 6px; background: transparent; cursor: pointer;
      display:flex; align-items:center; justify-content:center;
    }
    .action-btn.edit:hover { background: #DBEAFE; }
    .action-btn.delete:hover { background: #FEE2E2; }
    .col-actions { text-align: right; }

    .mobile-cards {
      --mat-table-row-item-container-height: auto;
    }

    @media (max-width: 768px) {
      .btn-primary { width: 100%; justify-content: center; }
      .search-box { width: 100%; min-width: 0; }
      .mobile-cards .mat-mdc-header-row { display: none; }
      .mobile-cards .mat-mdc-row {
        display: block;
        margin: 12px;
        border: 1px solid #E5E7EB;
        border-radius: 12px;
        overflow: hidden;
      }
      .mobile-cards .mat-mdc-cell {
        display: flex;
        width: 100%;
        box-sizing: border-box;
        justify-content: space-between;
        gap: 12px;
        align-items: flex-start;
        padding: 10px 12px;
        border-bottom: 1px solid #F3F4F6;
      }
      .mobile-cards .mat-mdc-cell:last-child { border-bottom: none; }
      .mobile-cards .mat-mdc-cell::before {
        content: attr(data-label);
        flex: 0 0 88px;
        font-size: 0.8rem;
        font-weight: 700;
        color: #6B7280;
        text-transform: uppercase;
        letter-spacing: 0.05em;
      }
      .row-actions { width: 100%; justify-content: flex-end; }
    }
  `]
})
export class Clientes implements OnInit, OnDestroy {
  displayedColumns = ['nombre_completo', 'nit', 'telefono', 'estado', 'acciones'];
  dataSource = new MatTableDataSource<Cliente>();

  @ViewChild(MatPaginator) paginator!: MatPaginator;
  private liveSub?: Subscription;

  constructor(
    private clientesService: ClientesService,
    private dialog: MatDialog,
    private snackBar: MatSnackBar,
    public authService: AuthService,
    private liveRefresh: LiveRefreshService
  ) {}

  canCrear(): boolean { return this.authService.canPage('ventas') || this.authService.canModuleAction('clientes', 'editar'); }

  canEditar(): boolean {
    return this.authService.canModuleAction('clientes', 'editar');
  }

  canEliminar(): boolean {
    return this.authService.canModuleAction('clientes', 'eliminar');
  }

  ngOnInit() {
    this.dataSource.filterPredicate = (cliente, filter) => coincideTodosLosTerminos(filter, [
      cliente.nombre_completo, cliente.nit, cliente.telefono,
    ]);
    this.loadClientes();
    this.liveSub = this.liveRefresh.register({
      events: ['cliente_creado', 'cliente_actualizado', 'cliente_estado_actualizado', 'cliente_eliminado'],
      scopes: ['clientes'],
      refresh: () => this.loadClientes(),
    });
  }

  ngOnDestroy() {
    this.liveSub?.unsubscribe();
  }

  ngAfterViewInit() {
    this.dataSource.paginator = this.paginator;
  }

  loadClientes() {
    this.clientesService.getClientes(true).subscribe({
      next: (data) => this.dataSource.data = data,
      error: () => this.dataSource.data = []
    });
  }

  applyFilter(event: Event) {
    const filterValue = (event.target as HTMLInputElement).value;
    this.dataSource.filter = normalizarTexto(filterValue.trim());
  }

  openDialog(cliente?: Cliente) {
    if (!cliente && !this.canCrear()) return;
    if (cliente && !this.canEditar()) return;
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
            error: (err) => this.snackBar.open(getErrorMessage(err, 'Error al actualizar cliente'), 'Cerrar', { duration: 3000 })
          });
        } else {
          this.clientesService.createCliente(result).subscribe({
            next: () => {
              this.loadClientes();
              this.snackBar.open('Cliente creado', 'Cerrar', { duration: 3000 });
            },
            error: (err) => this.snackBar.open(getErrorMessage(err, 'Error al crear cliente'), 'Cerrar', { duration: 3000 })
          });
        }
      }
    });
  }

  onDelete(cliente: Cliente) {
    if (!this.canEliminar()) return;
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
}
