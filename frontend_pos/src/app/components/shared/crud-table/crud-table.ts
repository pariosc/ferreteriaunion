import { Component, Input, Output, EventEmitter, OnInit, ViewChild, AfterViewInit } from '@angular/core';
import { CommonModule } from '@angular/common';
import { MatCardModule } from '@angular/material/card';
import { MatIconModule } from '@angular/material/icon';
import { MatTableModule, MatTableDataSource } from '@angular/material/table';
import { MatPaginatorModule, MatPaginator } from '@angular/material/paginator';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatInputModule } from '@angular/material/input';
import { MatButtonModule } from '@angular/material/button';
import { MatDialogModule, MatDialog } from '@angular/material/dialog';
import { MatMenuModule } from '@angular/material/menu';
import { MatTooltipModule } from '@angular/material/tooltip';
import { MatChipsModule } from '@angular/material/chips';
import { MatSelectModule } from '@angular/material/select';
import { FormsModule } from '@angular/forms';
import { coincideTodosLosTerminos, normalizarTexto } from '../../../utils/normalizar-texto';

export interface ColumnDef {
  key: string;
  header: string;
  type?: 'text' | 'number' | 'currency' | 'boolean' | 'date' | 'chip' | 'actions';
  chipColor?: string;
  chipGetter?: (row: any) => string;
  width?: string;
}

export interface CrudAction {
  icon: string;
  label: string;
  action: 'edit' | 'delete' | 'toggle' | 'custom';
  color?: string;
  customClick?: (row: any) => void;
}

@Component({
  selector: 'app-crud-table',
  standalone: true,
  imports: [
    CommonModule, MatCardModule, MatIconModule, MatTableModule, MatPaginatorModule,
    MatFormFieldModule, MatInputModule, MatButtonModule, MatDialogModule,
    MatMenuModule, MatTooltipModule, MatChipsModule, MatSelectModule, FormsModule
  ],
  template: `
    <div class="page-header">
      <div class="header-left">
        <h1>
          <mat-icon>{{ pageIcon }}</mat-icon>
          {{ pageTitle }}
        </h1>
        <p>{{ pageDescription }}</p>
      </div>
      <div class="header-actions">
        <button mat-raised-button color="primary" (click)="openDialog()">
          <mat-icon>add</mat-icon>
          {{ addButtonText }}
        </button>
      </div>
    </div>

    <mat-card class="filter-card">
      <mat-card-content>
        <div class="filters">
          <mat-form-field appearance="outline" class="search-field">
            <mat-label>Buscar</mat-label>
            <input matInput (keyup)="applyFilter($event)" placeholder="Escribe para buscar..." #input>
            <mat-icon matSuffix>search</mat-icon>
          </mat-form-field>
        </div>
      </mat-card-content>
    </mat-card>

    <mat-card class="table-card">
      <div class="table-container">
        <table mat-table [dataSource]="dataSource" matSort>
          
          <!-- Columnas dinámicas -->
          <ng-container *ngFor="let col of columns" [matColumnDef]="col.key">
            <th mat-header-cell *matHeaderCellDef mat-sort-header [style.width]="col.width">
              {{ col.header }}
            </th>
            <td mat-cell *matCellDef="let row">
              
              <!-- Texto normal -->
              <span *ngIf="!col.type || col.type === 'text' || col.type === 'number' || col.type === 'date'">
                {{ getCellValue(row, col) }}
              </span>
              
              <!-- Moneda -->
              <span *ngIf="col.type === 'currency'">
                {{ getCellValue(row, col) | currency:'GTQ':'Q' }}
              </span>
              
              <!-- Boolean como chip -->
              <mat-chip *ngIf="col.type === 'boolean'" [color]="getCellValue(row, col) ? 'primary' : 'warn'" selected>
                {{ getCellValue(row, col) ? 'Sí' : 'No' }}
              </mat-chip>
              
              <!-- Chip personalizado -->
              <mat-chip *ngIf="col.type === 'chip'" [style.background-color]="col.chipGetter ? col.chipGetter(row) : '#666'" selected>
                {{ getCellValue(row, col) }}
              </mat-chip>
              
              <!-- Acciones -->
              <span *ngIf="col.type === 'actions'" class="actions-cell">
                <button mat-icon-button [matMenuTriggerFor]="menu" matTooltip="Acciones">
                  <mat-icon>more_vert</mat-icon>
                </button>
                <mat-menu #menu="matMenu">
                  <button mat-menu-item (click)="onEdit(row)" *ngIf="actions.includes('edit')">
                    <mat-icon>edit</mat-icon>
                    <span>Editar</span>
                  </button>
                  <button mat-menu-item (click)="onToggle(row)" *ngIf="actions.includes('toggle')">
                    <mat-icon>{{ getCellValue(row, {key: 'esta_activo', header: ''}) ? 'block' : 'check_circle' }}</mat-icon>
                    <span>{{ getCellValue(row, {key: 'esta_activo', header: ''}) ? 'Desactivar' : 'Activar' }}</span>
                  </button>
                  <button mat-menu-item (click)="onDelete(row)" *ngIf="actions.includes('delete')">
                    <mat-icon color="warn">delete</mat-icon>
                    <span>Eliminar</span>
                  </button>
                </mat-menu>
              </span>
              
            </td>
          </ng-container>

          <tr mat-header-row *matHeaderRowDef="displayedColumns"></tr>
          <tr mat-row *matRowDef="let row; columns: displayedColumns;"></tr>
          
          <!-- Fila cuando no hay datos -->
          <tr class="mat-row" *matNoDataRow>
            <td class="mat-cell" [attr.colspan]="displayedColumns.length">
              <div class="no-data">
                <mat-icon>inbox</mat-icon>
                <p>No se encontraron registros</p>
              </div>
            </td>
          </tr>
        </table>
        
        <mat-paginator 
          [pageSizeOptions]="[10, 25, 50, 100]"
          [pageSize]="25"
          showFirstLastButtons>
        </mat-paginator>
      </div>
    </mat-card>
  `,
  styles: [`
    .page-header {
      display: flex;
      justify-content: space-between;
      align-items: center;
      margin-bottom: 20px;
      flex-wrap: wrap;
      gap: 16px;
    }

    .header-left h1 {
      display: flex;
      align-items: center;
      gap: 10px;
      margin: 0;
      font-size: 1.5rem;
      font-weight: 500;
      color: #fff;
      
      mat-icon {
        color: #FD7B41;
      }
    }

    .header-left p {
      margin: 4px 0 0 32px;
      color: rgba(255,255,255,0.5);
      font-size: 0.875rem;
    }

    .header-actions {
      display: flex;
      gap: 12px;
    }

    .header-actions button {
      background: linear-gradient(135deg, #FD7B41 0%, #E66A32 100%);
      color: white;
    }

    .filter-card {
      background: rgba(30, 30, 30, 0.8);
      border: 1px solid rgba(255,255,255,0.08);
      margin-bottom: 16px;
    }

    .filters {
      display: flex;
      gap: 16px;
      flex-wrap: wrap;
    }

    .search-field {
      flex: 1;
      min-width: 250px;
    }

    ::ng-deep .search-field .mat-mdc-text-field-wrapper {
      background: rgba(20, 20, 20, 0.6) !important;
    }

    ::ng-deep .search-field input {
      color: #fff !important;
    }

    ::ng-deep .search-field .mat-mdc-form-field-label,
    ::ng-deep .search-field .mdc-floating-label {
      color: rgba(255,255,255,0.6) !important;
    }

    ::ng-deep .search-field mat-icon {
      color: rgba(255,255,255,0.5) !important;
    }

    .table-card {
      background: rgba(30, 30, 30, 0.8);
      border: 1px solid rgba(255,255,255,0.08);
    }

    .table-container {
      overflow-x: auto;
    }

    table {
      width: 100%;
    }

    ::ng-deep .mat-mdc-header-cell {
      background: rgba(20, 20, 20, 0.9) !important;
      color: rgba(255,255,255,0.8) !important;
      font-weight: 600;
      border-bottom: 1px solid rgba(253, 123, 65, 0.12) !important;
    }

    ::ng-deep .mat-mdc-cell {
      color: rgba(255,255,255,0.9) !important;
      border-bottom: 1px solid rgba(255,255,255,0.05) !important;
      background: transparent !important;
    }

    ::ng-deep .mat-mdc-row:hover .mat-mdc-cell {
      background: rgba(253, 123, 65, 0.12) !important;
    }

    ::ng-deep .mat-mdc-paginator {
      background: transparent !important;
      color: rgba(255,255,255,0.7) !important;
    }

    ::ng-deep .mat-mdc-paginator-icon {
      fill: rgba(255,255,255,0.7) !important;
    }

    ::ng-deep .mat-mdc-select-value {
      color: rgba(255,255,255,0.7) !important;
    }

    ::ng-deep .mat-mdc-form-field-subscript-wrapper {
      display: none;
    }

    .actions-cell {
      display: flex;
      justify-content: flex-end;
    }

    .actions-cell button {
      color: rgba(255,255,255,0.7) !important;
    }

    .actions-cell button:hover {
      color: #FD7B41 !important;
    }

    .no-data {
      display: flex;
      flex-direction: column;
      align-items: center;
      justify-content: center;
      padding: 40px;
      color: rgba(255,255,255,0.4);

      mat-icon {
        font-size: 48px;
        width: 48px;
        height: 48px;
        margin-bottom: 12px;
      }
    }

    ::ng-deep .mat-mdc-chip {
      font-size: 0.75rem !important;
    }

    @media (max-width: 768px) {
      .page-header {
        flex-direction: column;
        align-items: flex-start;
      }

      .header-actions {
        width: 100%;
      }

      .header-actions button {
        width: 100%;
      }
    }
  `]
})
export class CrudTable implements OnInit, AfterViewInit {
  @Input() pageTitle = 'Gestión';
  @Input() pageDescription = 'Administración de registros del sistema.';
  @Input() pageIcon = 'list';
  @Input() addButtonText = 'Nuevo Registro';
  @Input() columns: ColumnDef[] = [];
  @Input() actions: ('edit' | 'delete' | 'toggle')[] = ['edit', 'delete'];
  @Input() dialogComponent: any = null;
  @Input() service: any = null;
  @Input() data: any[] = [];

  @Output() onEditRow = new EventEmitter<any>();
  @Output() onDeleteRow = new EventEmitter<any>();
  @Output() onToggleRow = new EventEmitter<any>();

  displayedColumns: string[] = [];
  dataSource = new MatTableDataSource<any>();

  @ViewChild(MatPaginator) paginator!: MatPaginator;

  constructor(private dialog: MatDialog) {}

  ngOnInit() {
    this.displayedColumns = this.columns.map(col => col.key);
    this.dataSource.filterPredicate = (row, filter) => coincideTodosLosTerminos(filter, [JSON.stringify(row)]);
  }

  ngAfterViewInit() {
    this.dataSource.paginator = this.paginator;
  }

  ngOnChanges() {
    this.dataSource.data = this.data;
  }

  applyFilter(event: Event) {
    const filterValue = (event.target as HTMLInputElement).value;
    this.dataSource.filter = normalizarTexto(filterValue.trim());
  }

  getCellValue(row: any, col: ColumnDef): any {
    const keys = col.key.split('.');
    let value: any = row;
    for (const key of keys) {
      value = value?.[key];
    }
    return value;
  }

  openDialog(data?: any) {
    if (!this.dialogComponent) return;

    const dialogRef = this.dialog.open(this.dialogComponent, {
      width: '500px',
      maxHeight: '90vh',
      data: data || null,
      panelClass: 'custom-dialog'
    });

    dialogRef.afterClosed().subscribe(result => {
      if (result) {
        this.refreshData();
      }
    });
  }

  onEdit(row: any) {
    this.onEditRow.emit(row);
    this.openDialog(row);
  }

  onDelete(row: any) {
    this.onDeleteRow.emit(row);
  }

  onToggle(row: any) {
    this.onToggleRow.emit(row);
  }

  refreshData() {
    if (this.service?.refresh) {
      this.service.refresh();
    }
  }
}
