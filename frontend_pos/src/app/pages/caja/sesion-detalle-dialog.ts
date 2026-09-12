import { Component, inject, signal } from '@angular/core';
import { CommonModule } from '@angular/common';
import { MatDialogModule, MAT_DIALOG_DATA, MatDialogRef } from '@angular/material/dialog';
import { MatTabsModule } from '@angular/material/tabs';
import { MatIconModule } from '@angular/material/icon';
import { MatButtonModule } from '@angular/material/button';
import { MatTooltipModule } from '@angular/material/tooltip';
import { MatTableModule } from '@angular/material/table';
import { ReporteZ, SesionCaja, TicketVenta } from '../../services/caja.service';
import { ReportingService } from '../../services/reporting.service';

@Component({
  selector: 'app-sesion-detalle-dialog',
  standalone: true,
  imports: [
    CommonModule, MatDialogModule, MatTabsModule, 
    MatIconModule, MatButtonModule, MatTooltipModule,
    MatTableModule
  ],
  templateUrl: './sesion-detalle-dialog.html',
  styleUrl: './sesion-detalle-dialog.scss'
})
export class SesionDetalleDialog {
  public data = inject(MAT_DIALOG_DATA) as { reporteZ: ReporteZ, sesion: SesionCaja };
  private dialogRef = inject(MatDialogRef<SesionDetalleDialog>);
  private reportingService = inject(ReportingService);

  activeTabIndex = signal(0);
  displayedColumns: string[] = ['numero_nota', 'fecha', 'cliente', 'metodo_pago', 'total'];
  innerDisplayedColumns = ['cantidad', 'producto_nombre', 'subtotal'];
  expandedElement: TicketVenta | null = null;

  get rz() { return this.data.reporteZ; }
  get sesion() { return this.data.sesion; }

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
