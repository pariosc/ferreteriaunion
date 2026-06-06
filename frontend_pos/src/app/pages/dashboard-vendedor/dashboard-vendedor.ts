import { Component, inject, signal } from '@angular/core';
import { CommonModule } from '@angular/common';
import { FormsModule } from '@angular/forms';
import { MatCardModule } from '@angular/material/card';
import { MatIconModule } from '@angular/material/icon';
import { MatButtonModule } from '@angular/material/button';
import { MatTableModule } from '@angular/material/table';
import { MatPaginatorModule } from '@angular/material/paginator';
import { MatChipsModule } from '@angular/material/chips';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatInputModule } from '@angular/material/input';
import { MatProgressBarModule } from '@angular/material/progress-bar';
import { MatTooltipModule } from '@angular/material/tooltip';
import { BreakpointObserver, Breakpoints } from '@angular/cdk/layout';
import { KpiCard } from '../../components/shared/kpi-card/kpi-card';

interface Venta {
  id: string;
  hora: string;
  cliente: string;
  productos: number;
  metodoPago: 'efectivo' | 'qr' | 'tarjeta';
  total: number;
}

@Component({
  selector: 'app-dashboard-vendedor',
  standalone: true,
  imports: [
    CommonModule, FormsModule, MatCardModule, MatIconModule, MatButtonModule,
    MatTableModule, MatPaginatorModule, MatChipsModule, MatFormFieldModule,
    MatInputModule, MatProgressBarModule, MatTooltipModule, KpiCard
  ],
  template: `
    <div class="dashboard animate-fade-in">
      <!-- Caja Banner -->
      <section class="caja-banner-section">
        <mat-card class="caja-banner" [class.abierta]="cajaAbierta" [class.cerrada]="!cajaAbierta">
          <div class="caja-info">
            <mat-icon>{{ cajaAbierta ? 'check_circle' : 'warning' }}</mat-icon>
            <div class="caja-text">
              <span class="caja-title">{{ cajaAbierta ? '✓ Caja abierta' : '⚠ No has abierto la caja hoy' }}</span>
              <span class="caja-details" *ngIf="cajaAbierta">
                Bs {{ montoApertura }} de apertura · desde {{ horaApertura }}
              </span>
            </div>
          </div>
          <button mat-flat-button [color]="cajaAbierta ? 'warn' : 'primary'">
            {{ cajaAbierta ? 'Cerrar caja' : 'Abrir caja' }}
          </button>
        </mat-card>
      </section>

      <!-- KPI Cards -->
      <section class="kpi-section">
        <div class="kpi-grid stagger-children">
          <app-kpi-card 
            titulo="Mis ventas hoy" 
            subvalor="12 transacciones"
            [valor]="2340"
            icono="point_of_sale"
            [variacion]="14.3"
            color="blue"
            formato="Bs">
          </app-kpi-card>
          <app-kpi-card 
            titulo="Meta mensual" 
            subvalor="Bs 18,200 / Bs 25,000"
            [valor]="72.8"
            icono="flag"
            color="blue"
            formatoProgress="true">
            <mat-progress-bar mode="determinate" value="72.8"></mat-progress-bar>
          </app-kpi-card>
          <app-kpi-card 
            titulo="Clientes hoy" 
            subvalor="3 clientes nuevos"
            [valor]="12"
            icono="person_add"
            [variacion]="9.1"
            color="green">
          </app-kpi-card>
          <app-kpi-card 
            titulo="Ticket promedio" 
            subvalor="vs Bs 167 ayer"
            [valor]="195"
            icono="receipt"
            [variacion]="16.8"
            color="blue"
            formato="Bs">
          </app-kpi-card>
        </div>
      </section>

      <!-- Chart + Quick Actions -->
      <section class="chart-actions-section">
        <div class="chart-actions-grid">
          <!-- My Performance Chart -->
          <mat-card class="chart-card">
            <mat-card-header>
              <mat-card-title>Mi rendimiento — últimos 7 días</mat-card-title>
            </mat-card-header>
            <mat-card-content>
              <div class="mini-chart">
                <div *ngFor="let day of ultimosDias; let i = index" class="mini-bar" 
                     [style.height.%]="day.porcentaje"
                     [class.today]="i === 6">
                  <span class="bar-value">Bs {{ day.monto }}</span>
                  <span class="bar-label">{{ day.dia }}</span>
                </div>
              </div>
              <div class="chart-meta">
                <span>Línea de meta diaria: Bs 1,500</span>
              </div>
            </mat-card-content>
          </mat-card>

          <!-- Quick Actions -->
          <mat-card class="actions-card">
            <mat-card-header>
              <mat-card-title>Acceso rápido</mat-card-title>
            </mat-card-header>
            <mat-card-content>
              <div class="quick-actions">
                <button mat-stroked-button class="quick-action accion-primary">
                  <mat-icon>add_shopping_cart</mat-icon>
                  <span>Nueva Venta</span>
                </button>
                <button mat-stroked-button class="quick-action">
                  <mat-icon>person_add</mat-icon>
                  <span>Nuevo Cliente</span>
                </button>
                <button mat-stroked-button class="quick-action">
                  <mat-icon>inventory</mat-icon>
                  <span>Consultar Stock</span>
                </button>
                <button mat-stroked-button class="quick-action">
                  <mat-icon>receipt</mat-icon>
                  <span>Mis Reportes</span>
                </button>
              </div>
            </mat-card-content>
          </mat-card>
        </div>
      </section>

      <!-- My Sales Table -->
      <section class="table-section">
        <mat-card class="sales-card">
          <mat-card-header>
            <mat-card-title>
              Mis ventas de hoy
              <span class="badge">{{ misVentas.length }}</span>
            </mat-card-title>
            <button mat-button color="primary">Ver todo</button>
          </mat-card-header>
          <mat-card-content>
            <table mat-table [dataSource]="misVentas" class="sales-table">
              <ng-container matColumnDef="id">
                <th mat-header-cell *matHeaderCellDef>#</th>
                <td mat-cell *matCellDef="let row">{{ row.id }}</td>
              </ng-container>

              <ng-container matColumnDef="hora">
                <th mat-header-cell *matHeaderCellDef>Hora</th>
                <td mat-cell *matCellDef="let row">{{ row.hora }}</td>
              </ng-container>

              <ng-container matColumnDef="cliente">
                <th mat-header-cell *matHeaderCellDef>Cliente</th>
                <td mat-cell *matCellDef="let row">{{ row.cliente }}</td>
              </ng-container>

              <ng-container matColumnDef="productos">
                <th mat-header-cell *matHeaderCellDef>Productos</th>
                <td mat-cell *matCellDef="let row">{{ row.productos }}</td>
              </ng-container>

              <ng-container matColumnDef="metodoPago">
                <th mat-header-cell *matHeaderCellDef>Método</th>
                <td mat-cell *matCellDef="let row">
                  <mat-chip [class]="'chip-' + row.metodoPago">{{ row.metodoPago }}</mat-chip>
                </td>
              </ng-container>

              <ng-container matColumnDef="total">
                <th mat-header-cell *matHeaderCellDef>Total</th>
                <td mat-cell *matCellDef="let row" class="mono">Bs {{ row.total }}</td>
              </ng-container>

              <ng-container matColumnDef="acciones">
                <th mat-header-cell *matHeaderCellDef></th>
                <td mat-cell *matCellDef="let row">
                  <button mat-icon-button matTooltip="Ver">
                    <mat-icon>visibility</mat-icon>
                  </button>
                </td>
              </ng-container>

              <tr mat-header-row *matHeaderRowDef="displayedColumns"></tr>
              <tr mat-row *matRowDef="let row; columns: displayedColumns;"></tr>
            </table>
          </mat-card-content>
        </mat-card>
      </section>

      <!-- FAB -->
      <button mat-fab extended class="fab-button" color="primary" matTooltip="Nueva Venta (Ctrl+N)">
        <mat-icon>add_shopping_cart</mat-icon>
        <span class="fab-text">Nueva Venta</span>
      </button>
    </div>
  `,
  styles: [`
    .dashboard {
      padding: 24px;
      padding-bottom: 100px;
      max-width: 1600px;
      margin: 0 auto;

      @media (max-width: 600px) {
        padding: 12px;
        padding-bottom: 90px;
      }
    }

    .caja-banner-section {
      margin-bottom: 20px;
    }

    .caja-banner {
      display: flex;
      align-items: center;
      justify-content: space-between;
      padding: 16px 20px;
      border-left: 4px solid;

      &.abierta {
        border-color: var(--accent);
        background: rgba(63, 185, 80, 0.1) !important;

        mat-icon {
          color: var(--accent);
        }

        .caja-title {
          color: var(--accent);
        }
      }

      &.cerrada {
        border-color: var(--warning);
        background: rgba(210, 153, 34, 0.1) !important;

        mat-icon {
          color: var(--warning);
        }

        .caja-title {
          color: var(--warning);
        }
      }

      .caja-info {
        display: flex;
        align-items: center;
        gap: 12px;

        mat-icon {
          font-size: 28px;
          width: 28px;
          height: 28px;
        }

        .caja-text {
          display: flex;
          flex-direction: column;
        }

        .caja-title {
          font-weight: 600;
          font-size: 1rem;
        }

        .caja-details {
          font-size: 0.8rem;
          color: var(--text-secondary);
        }
      }

      @media (max-width: 600px) {
        flex-direction: column;
        gap: 12px;
        align-items: flex-start;

        .caja-info {
          width: 100%;
        }
      }
    }

    .section-title {
      font-size: 0.7rem;
      font-weight: 600;
      text-transform: uppercase;
      letter-spacing: 0.08em;
      color: var(--text-muted);
      margin-bottom: 12px;
    }

    .kpi-section {
      margin-bottom: 24px;
    }

    .kpi-grid {
      display: grid;
      grid-template-columns: repeat(4, 1fr);
      gap: 16px;

      @media (max-width: 1200px) {
        grid-template-columns: repeat(2, 1fr);
      }

      @media (max-width: 600px) {
        grid-template-columns: 1fr;
      }
    }

    .chart-actions-section {
      margin-bottom: 24px;
    }

    .chart-actions-grid {
      display: grid;
      grid-template-columns: 3fr 2fr;
      gap: 16px;

      @media (max-width: 960px) {
        grid-template-columns: 1fr;
      }
    }

    .chart-card, .actions-card {
      mat-card-header {
        margin-bottom: 16px;
      }

      mat-card-title {
        font-family: var(--font-display);
        font-size: 1rem;
        font-weight: 600;
      }
    }

    .mini-chart {
      display: flex;
      align-items: flex-end;
      gap: 8px;
      height: 140px;
      padding: 0 8px;
    }

    .mini-bar {
      flex: 1;
      background: linear-gradient(180deg, var(--primary) 0%, rgba(47, 129, 247, 0.3) 100%);
      border-radius: 4px 4px 0 0;
      min-height: 16px;
      position: relative;
      transition: all var(--transition);
      cursor: pointer;

      &:hover, &.today {
        background: linear-gradient(180deg, var(--accent) 0%, rgba(63, 185, 80, 0.3) 100%);
      }

      .bar-value {
        position: absolute;
        top: -18px;
        left: 50%;
        transform: translateX(-50%);
        font-family: var(--font-mono);
        font-size: 0.55rem;
        font-weight: 600;
        color: var(--text-primary);
        white-space: nowrap;
      }

      .bar-label {
        position: absolute;
        bottom: -16px;
        left: 50%;
        transform: translateX(-50%);
        font-size: 0.55rem;
        color: var(--text-muted);
      }
    }

    .chart-meta {
      margin-top: 20px;
      text-align: center;
      font-size: 0.75rem;
      color: var(--text-muted);

      &::before {
        content: '';
        display: block;
        width: 100%;
        height: 1px;
        background: var(--border);
        margin-bottom: 12px;
      }
    }

    .quick-actions {
      display: grid;
      grid-template-columns: repeat(2, 1fr);
      gap: 12px;
    }

    .quick-action {
      display: flex;
      flex-direction: column;
      align-items: center;
      gap: 8px;
      padding: 20px 16px;
      height: auto;
      border: 1px solid var(--border);

      mat-icon {
        font-size: 28px;
        width: 28px;
        height: 28px;
        color: var(--primary);
      }

      span {
        font-size: 0.8rem;
        color: var(--text-secondary);
      }

      &:hover {
        background: rgba(47, 129, 247, 0.1);
        border-color: var(--primary);

        mat-icon, span {
          color: var(--primary);
        }
      }

      &.accion-primary {
        background: var(--primary);
        border-color: var(--primary);

        mat-icon, span {
          color: white;
        }
      }
    }

    .table-section {
      margin-bottom: 24px;
    }

    .sales-card {
      mat-card-header {
        display: flex;
        justify-content: space-between;
        align-items: center;
        margin-bottom: 12px;
      }

      mat-card-title {
        font-family: var(--font-display);
        font-size: 1rem;
        font-weight: 600;
        display: flex;
        align-items: center;
        gap: 8px;

        .badge {
          background: var(--primary);
          color: white;
          font-size: 0.7rem;
          padding: 2px 8px;
          border-radius: 10px;
          font-weight: 600;
        }
      }
    }

    .sales-table {
      width: 100%;

      .mono {
        font-family: var(--font-mono);
      }
    }

    .chip-efectivo {
      background: var(--bg-surface-hover) !important;
      color: var(--text-secondary) !important;
    }

    .chip-qr {
      background: rgba(47, 129, 247, 0.15) !important;
      color: var(--primary) !important;
    }

    .chip-tarjeta {
      background: rgba(163, 113, 247, 0.15) !important;
      color: #A371F7 !important;
    }

    .fab-button {
      position: fixed;
      bottom: 24px;
      right: 24px;
      background: linear-gradient(135deg, var(--primary) 0%, #58A6FF 100%) !important;
      box-shadow: 0 4px 16px rgba(47, 129, 247, 0.4) !important;
      animation: fabEnter 400ms cubic-bezier(0.34, 1.56, 0.64, 1) forwards;

      .fab-text {
        margin-left: 8px;
      }

      @media (max-width: 600px) {
        bottom: 16px;
        right: 16px;

        .fab-text {
          display: none;
        }
      }
    }

    @keyframes fabEnter {
      from {
        transform: scale(0);
        opacity: 0;
      }
      to {
        transform: scale(1);
        opacity: 1;
      }
    }
  `]
})
export class DashboardVendedor {
  breakpointObserver = inject(BreakpointObserver);

  displayedColumns = ['id', 'hora', 'cliente', 'productos', 'metodoPago', 'total', 'acciones'];

  cajaAbierta = true;
  montoApertura = 500;
  horaApertura = '08:30';

  ultimosDias = [
    { dia: 'Lun', monto: 4500, porcentaje: 45 },
    { dia: 'Mar', monto: 3200, porcentaje: 32 },
    { dia: 'Mié', monto: 5800, porcentaje: 58 },
    { dia: 'Jue', monto: 4100, porcentaje: 41 },
    { dia: 'Vie', monto: 6900, porcentaje: 69 },
    { dia: 'Sáb', monto: 8200, porcentaje: 82 },
    { dia: 'Dom', monto: 9500, porcentaje: 95 },
  ];

  misVentas: Venta[] = [
    { id: 'V-001', hora: '14:32', cliente: 'Juan Mamani', productos: 3, metodoPago: 'efectivo', total: 340 },
    { id: 'V-002', hora: '13:15', cliente: 'Consumidor final', productos: 1, metodoPago: 'qr', total: 89 },
    { id: 'V-003', hora: '12:48', cliente: 'Empresa XYZ S.R.L.', productos: 5, metodoPago: 'tarjeta', total: 1250 },
    { id: 'V-004', hora: '11:22', cliente: 'Rosa Condori', productos: 2, metodoPago: 'efectivo', total: 420 },
    { id: 'V-005', hora: '10:05', cliente: 'Consumidor final', productos: 1, metodoPago: 'qr', total: 215 },
  ];
}