import { Component, OnInit } from '@angular/core';
import { CommonModule } from '@angular/common';
import { FormsModule } from '@angular/forms';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatSelectModule } from '@angular/material/select';
import { MatSnackBar, MatSnackBarModule } from '@angular/material/snack-bar';
import { finalize } from 'rxjs/operators';
import { InteradminService } from '../../services/interadmin.service';
import { getErrorMessage } from '../../utils/http-error';

@Component({ selector: 'app-transferencias-superadmin', standalone: true, imports: [CommonModule, FormsModule, MatFormFieldModule, MatSelectModule, MatSnackBarModule], template: `
  <section class="sa-page"><header class="sa-header"><div><h1>Transferencias</h1><p class="sub">Supervisión global de transferencias interadministrador.</p></div></header>
    <div class="toolbar"><mat-form-field appearance="outline"><mat-label>Estado</mat-label><mat-select [(ngModel)]="estado" (selectionChange)="cargar()"><mat-option value="">Todos</mat-option><mat-option value="borrador">Borrador</mat-option><mat-option value="enviada">Enviada</mat-option><mat-option value="aceptada">Aceptada</mat-option><mat-option value="rechazada">Rechazada</mat-option><mat-option value="cancelada">Cancelada</mat-option></mat-select></mat-form-field></div>
    <div class="empty" *ngIf="loading">Cargando transferencias...</div>
    <div class="empty" *ngIf="!loading && error">{{ error }}</div>
    <div class="table-wrap" *ngIf="!loading && !error"><table><thead><tr><th>Número</th><th>Origen</th><th>Destino</th><th>Estado</th><th>Fecha</th><th>Items</th></tr></thead><tbody><tr *ngFor="let t of transferencias"><td>{{ t.numero || '-' }}</td><td>{{ t.cuenta_origen_nombre || '-' }}</td><td>{{ t.cuenta_destino_nombre || '-' }}</td><td><span class="badge">{{ t.estado }}</span></td><td>{{ t.creado_en | date:'short' }}</td><td>{{ t.items?.length || 0 }}</td></tr></tbody></table><div class="empty" *ngIf="!transferencias.length">Sin transferencias.</div></div>
  </section>` })
export class TransferenciasSuperadmin implements OnInit {
  estado = '';
  transferencias: any[] = [];
  loading = false;
  error = '';
  private requestId = 0;

  constructor(private interadmin: InteradminService, private snack: MatSnackBar) {}

  ngOnInit() { this.cargar(); }

  cargar() {
    const requestId = ++this.requestId;
    this.loading = true;
    this.error = '';
    this.interadmin.getTransferencias(undefined, this.estado || undefined, 0, 100).pipe(finalize(() => { if (requestId === this.requestId) this.loading = false; })).subscribe({
      next: r => {
        if (requestId !== this.requestId) return;
        this.transferencias = Array.isArray(r) ? r : r?.items || r?.transferencias || [];
      },
      error: e => {
        if (requestId !== this.requestId) return;
        this.transferencias = [];
        this.error = getErrorMessage(e, 'Error cargando transferencias');
        this.snack.open(this.error, 'Cerrar', { duration: 3000 });
      }
    });
  }
}
