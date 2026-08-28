import { CommonModule } from '@angular/common';
import { Component, Inject } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { MAT_DIALOG_DATA, MatDialogRef } from '@angular/material/dialog';
import { MatIconModule } from '@angular/material/icon';

export interface ArqueoEfectivoDesglose {
  billetes: Record<string, number>;
  monedas: Record<string, number>;
}

export interface ContadorEfectivoResultado {
  total: number;
  totalBilletes: number;
  totalMonedas: number;
  arqueo: ArqueoEfectivoDesglose;
}

interface Denominacion {
  key: string;
  label: string;
  centavos: number;
  cantidad: number;
}

@Component({
  selector: 'app-contador-efectivo-dialog',
  standalone: true,
  imports: [CommonModule, FormsModule, MatIconModule],
  templateUrl: './contador-efectivo-dialog.html',
  styleUrls: ['./contador-efectivo-dialog.scss'],
})
export class ContadorEfectivoDialog {
  billetes: Denominacion[] = [
    { key: '200', label: 'Bs 200', centavos: 20000, cantidad: 0 },
    { key: '100', label: 'Bs 100', centavos: 10000, cantidad: 0 },
    { key: '50', label: 'Bs 50', centavos: 5000, cantidad: 0 },
    { key: '20', label: 'Bs 20', centavos: 2000, cantidad: 0 },
    { key: '10', label: 'Bs 10', centavos: 1000, cantidad: 0 },
  ];
  monedas: Denominacion[] = [
    { key: '5', label: 'Bs 5', centavos: 500, cantidad: 0 },
    { key: '2', label: 'Bs 2', centavos: 200, cantidad: 0 },
    { key: '1', label: 'Bs 1', centavos: 100, cantidad: 0 },
    { key: '0.50', label: '50 ctvs.', centavos: 50, cantidad: 0 },
    { key: '0.20', label: '20 ctvs.', centavos: 20, cantidad: 0 },
    { key: '0.10', label: '10 ctvs.', centavos: 10, cantidad: 0 },
  ];

  constructor(
    public dialogRef: MatDialogRef<ContadorEfectivoDialog>,
    @Inject(MAT_DIALOG_DATA) public data: { arqueo?: ArqueoEfectivoDesglose } | null,
  ) {
    if (data?.arqueo) {
      for (const item of this.billetes) item.cantidad = this.cantidadInicial(data.arqueo.billetes[item.key]);
      for (const item of this.monedas) item.cantidad = this.cantidadInicial(data.arqueo.monedas[item.key]);
    }
  }

  private cantidadInicial(value: unknown): number {
    const cantidad = Number(value || 0);
    return Number.isInteger(cantidad) && cantidad >= 0 ? cantidad : 0;
  }

  normalizarCantidad(item: Denominacion) {
    const cantidad = Math.floor(Number(item.cantidad) || 0);
    item.cantidad = Math.max(0, cantidad);
  }

  cambiar(item: Denominacion, delta: number) {
    this.normalizarCantidad(item);
    item.cantidad = Math.max(0, item.cantidad + delta);
  }

  subtotalCentavos(item: Denominacion): number {
    return item.centavos * item.cantidad;
  }

  totalGrupoCentavos(items: Denominacion[]): number {
    return items.reduce((total, item) => total + this.subtotalCentavos(item), 0);
  }

  get totalBilletesCentavos(): number { return this.totalGrupoCentavos(this.billetes); }
  get totalMonedasCentavos(): number { return this.totalGrupoCentavos(this.monedas); }
  get totalCentavos(): number { return this.totalBilletesCentavos + this.totalMonedasCentavos; }

  formatCentavos(centavos: number): string {
    return (centavos / 100).toLocaleString('es-BO', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  }

  limpiar() {
    for (const item of [...this.billetes, ...this.monedas]) item.cantidad = 0;
  }

  aplicar() {
    const toRecord = (items: Denominacion[]) => Object.fromEntries(items.map(item => [item.key, item.cantidad]));
    this.dialogRef.close({
      total: this.totalCentavos / 100,
      totalBilletes: this.totalBilletesCentavos / 100,
      totalMonedas: this.totalMonedasCentavos / 100,
      arqueo: { billetes: toRecord(this.billetes), monedas: toRecord(this.monedas) },
    } satisfies ContadorEfectivoResultado);
  }
}
