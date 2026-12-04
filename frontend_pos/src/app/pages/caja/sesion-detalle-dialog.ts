import { Component, inject, signal } from '@angular/core';
import { CommonModule } from '@angular/common';
import { FormsModule } from '@angular/forms';
import { MatDialogModule, MAT_DIALOG_DATA, MatDialogRef } from '@angular/material/dialog';
import { MatTabsModule } from '@angular/material/tabs';
import { MatIconModule } from '@angular/material/icon';
import { MatButtonModule } from '@angular/material/button';
import { MatTooltipModule } from '@angular/material/tooltip';
import { MatTableModule } from '@angular/material/table';
import { CajaService, MovimientoCajaSchema, ReporteZ, SesionCaja, TicketVenta } from '../../services/caja.service';
import { ReportingService } from '../../services/reporting.service';
import { AuthService } from '../../services/auth.service';
import { MatSnackBar, MatSnackBarModule } from '@angular/material/snack-bar';

@Component({
  selector: 'app-sesion-detalle-dialog',
  standalone: true,
  imports: [
    CommonModule, FormsModule, MatDialogModule, MatTabsModule,
    MatIconModule, MatButtonModule, MatTooltipModule,
    MatTableModule, MatSnackBarModule
  ],
  templateUrl: './sesion-detalle-dialog.html',
  styleUrl: './sesion-detalle-dialog.scss'
})
export class SesionDetalleDialog {
  public data = inject(MAT_DIALOG_DATA) as { reporteZ: ReporteZ, sesion: SesionCaja };
  private dialogRef = inject(MatDialogRef<SesionDetalleDialog>);
  private reportingService = inject(ReportingService);
  private cajaService = inject(CajaService);
  private authService = inject(AuthService);
  private snackBar = inject(MatSnackBar);

  activeTabIndex = signal(0);
  displayedColumns: string[] = ['numero_nota', 'fecha', 'cliente', 'metodo_pago', 'total'];
  innerDisplayedColumns = ['cantidad', 'producto_nombre', 'subtotal'];
  expandedElement: TicketVenta | null = null;
  editingMovementId: string | null = null;
  savingMovement = false;
  editMovement = { tipo: 'ingreso' as 'ingreso' | 'egreso', monto: 0, concepto: '', comprobante: '', motivo: '' };

  get rz() { return this.data.reporteZ; }
  get sesion() { return this.data.sesion; }
  get totalProductosNeto(): number {
    return (this.rz.productos_vendidos || []).reduce((sum, row) => sum + Number(row.subtotal_total || 0), 0);
  }
  canEditCashMovements(): boolean { return this.authService.isAdmin() || this.authService.isSuperadmin(); }

  iniciarEdicion(movimiento: MovimientoCajaSchema) {
    if (!this.canEditCashMovements()) return;
    this.editingMovementId = movimiento.id;
    this.editMovement = {
      tipo: movimiento.tipo,
      monto: Number(movimiento.monto),
      concepto: movimiento.concepto,
      comprobante: movimiento.comprobante || '',
      motivo: '',
    };
  }

  cancelarEdicion() { this.editingMovementId = null; }

  guardarEdicion(movimiento: MovimientoCajaSchema) {
    if (!this.canEditCashMovements() || !this.editMovement.motivo.trim() || this.savingMovement) return;
    this.savingMovement = true;
    this.cajaService.actualizarMovimiento(movimiento.id, {
      ...this.editMovement,
      concepto: this.editMovement.concepto.trim(),
      comprobante: this.editMovement.comprobante.trim() || undefined,
      motivo: this.editMovement.motivo.trim(),
    }).subscribe({
      next: updated => {
        const index = this.rz.movimientos.findIndex(row => row.id === updated.id);
        if (index >= 0) this.rz.movimientos[index] = { ...this.rz.movimientos[index], ...updated };
        this.rz.resumen_movimientos_caja = this.rz.resumen_movimientos_caja || { ingresos_manuales: 0, egresos: 0, flujo_neto_manual: 0 };
        this.rz.resumen_movimientos_caja.ingresos_manuales = this.rz.movimientos.filter(row => row.tipo === 'ingreso').reduce((sum, row) => sum + Number(row.monto || 0), 0);
        this.rz.resumen_movimientos_caja.egresos = this.rz.movimientos.filter(row => row.tipo === 'egreso').reduce((sum, row) => sum + Number(row.monto || 0), 0);
        this.rz.resumen_movimientos_caja.flujo_neto_manual = this.rz.resumen_movimientos_caja.ingresos_manuales - this.rz.resumen_movimientos_caja.egresos;
        this.editingMovementId = null;
        this.snackBar.open('Movimiento corregido y auditado', 'Cerrar', { duration: 3500 });
      },
      error: () => {
        this.savingMovement = false;
        this.snackBar.open('No se pudo corregir el movimiento', 'Cerrar', { duration: 4000 });
      },
      complete: () => { this.savingMovement = false; },
    });
  }

  onTabChange(index: number) {
    this.activeTabIndex.set(index);
  }

  imprimir(formato: 'ticket' | 'carta') {
    const tabKey = this.activeTabIndex() === 0 ? 'resumen' : 'detalle';
    
    if (formato === 'ticket') {
      this.reportingService.imprimirArqueoTicket(this.rz, tabKey);
    } else {
      this.reportingService.imprimirArqueoCarta(this.rz, tabKey);
    }
  }

  formatMoney(amount: any): string {
    const num = Number(amount) || 0;
    return num.toLocaleString('es-BO', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  }

  formatCantidad(value: any): string {
    const numero = Number(value);
    if (!Number.isFinite(numero)) return '-';
    return numero.toFixed(2).replace(/\.?0+$/, '');
  }

  formatDate(d: any): string {
    if (!d) return '-';
    return new Date(d).toLocaleString('es-BO', { timeZone: 'America/La_Paz' });
  }

  getPrecioUnitario(detalle: any): string {
    const cantidad = Number(detalle.cantidad) || 0;
    const subtotal = Number(detalle.subtotal) || 0;
    if (cantidad === 0) return this.formatMoney(0);
    return this.formatMoney(subtotal / cantidad);
  }
}
