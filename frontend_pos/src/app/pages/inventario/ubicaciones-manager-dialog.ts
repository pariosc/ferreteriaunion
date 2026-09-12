import { Component, Inject, OnInit, signal } from '@angular/core';
import { CommonModule } from '@angular/common';
import { MAT_DIALOG_DATA, MatDialog, MatDialogModule, MatDialogRef } from '@angular/material/dialog';
import { MatButtonModule } from '@angular/material/button';
import { MatIconModule } from '@angular/material/icon';
import { MatTooltipModule } from '@angular/material/tooltip';
import { MatSnackBar, MatSnackBarModule } from '@angular/material/snack-bar';
import { InventarioService, Ubicacion } from '../../services/inventario.service';
import { UbicacionDialog } from './ubicacion-dialog';
import { getErrorMessage } from '../../utils/http-error';

export interface UbicacionesManagerDialogData {
  almacenId: string;
  almacenNombre: string;
}

@Component({
  selector: 'app-ubicaciones-manager-dialog',
  standalone: true,
  imports: [
    CommonModule,
    MatDialogModule,
    MatButtonModule,
    MatIconModule,
    MatTooltipModule,
    MatSnackBarModule,
  ],
  template: `
    <h2 mat-dialog-title>Ubicaciones — {{ data.almacenNombre }}</h2>
    <mat-dialog-content>
      <p class="hint">Orden de prioridad = orden de consumo automático al vender o salir stock.</p>

      <div class="ubicaciones-list" *ngIf="ubicaciones().length; else vacio">
        <div class="ubicacion-row" *ngFor="let u of ubicaciones()" [class.inactiva]="!u.esta_activo">
          <span class="prio">{{ u.prioridad }}</span>
          <span class="nombre">{{ u.nombre }}</span>
          <span class="estado" [class.ok]="u.esta_activo" [class.off]="!u.esta_activo">
            {{ u.esta_activo ? 'Activa' : 'Inactiva' }}
          </span>
          <span class="acciones">
            <button mat-icon-button matTooltip="Editar" (click)="editar(u)">
              <mat-icon>edit</mat-icon>
            </button>
            <button mat-icon-button [matTooltip]="u.esta_activo ? 'Desactivar' : 'Activar'" (click)="toggleActivo(u)">
              <mat-icon>{{ u.esta_activo ? 'block' : 'check_circle' }}</mat-icon>
            </button>
          </span>
        </div>
      </div>
      <ng-template #vacio>
        <p class="text-muted">Este almacén todavía no tiene ubicaciones. Mientras no crees ninguna, el sistema sigue usando el texto libre de ubicación de siempre.</p>
      </ng-template>
    </mat-dialog-content>
    <mat-dialog-actions align="end">
      <button mat-button (click)="nueva()">
        <mat-icon>add</mat-icon> Nueva ubicación
      </button>
      <button mat-raised-button color="primary" mat-dialog-close>Cerrar</button>
    </mat-dialog-actions>
  `,
  styles: [`
    .hint { color: var(--text-muted, #888); font-size: 0.85rem; margin-top: 0; }
    .ubicaciones-list { min-width: 420px; display: flex; flex-direction: column; gap: 4px; }
    .ubicacion-row {
      display: grid;
      grid-template-columns: 32px 1fr auto auto;
      align-items: center;
      gap: 12px;
      padding: 6px 4px;
      border-bottom: 1px solid rgba(128,128,128,0.15);
    }
    .ubicacion-row.inactiva { opacity: 0.55; }
    .prio {
      display: inline-flex; align-items: center; justify-content: center;
      width: 24px; height: 24px; border-radius: 50%;
      background: rgba(128,128,128,0.15); font-size: 0.75rem; font-weight: 600;
    }
    .nombre { font-weight: 500; }
    .estado { font-size: 0.75rem; padding: 2px 8px; border-radius: 10px; }
    .estado.ok { background: rgba(46,160,67,0.15); color: #2ea043; }
    .estado.off { background: rgba(200,60,60,0.15); color: #c83c3c; }
    .acciones { display: flex; gap: 2px; }
  `]
})
export class UbicacionesManagerDialog implements OnInit {
  ubicaciones = signal<Ubicacion[]>([]);

  constructor(
    private dialogRef: MatDialogRef<UbicacionesManagerDialog>,
    private dialog: MatDialog,
    private inventarioService: InventarioService,
    private snackBar: MatSnackBar,
    @Inject(MAT_DIALOG_DATA) public data: UbicacionesManagerDialogData,
  ) {}

  ngOnInit() {
    this.cargar();
  }

  cargar() {
    this.inventarioService.getUbicaciones(this.data.almacenId, true).subscribe(lista => {
      this.ubicaciones.set(lista);
    });
  }

  nueva() {
    setTimeout(() => {
      const ref = this.dialog.open(UbicacionDialog, { width: '420px', data: null });
      ref.afterClosed().subscribe(result => {
        if (!result) return;
        this.inventarioService.crearUbicacion(this.data.almacenId, result).subscribe({
          next: () => {
            this.snackBar.open('Ubicación creada', 'Cerrar', { duration: 3000 });
            this.cargar();
          },
          error: (err) => this.snackBar.open(getErrorMessage(err, 'Error al crear ubicación'), 'Cerrar', { duration: 3000 }),
        });
      });
    }, 0);
  }

  editar(u: Ubicacion) {
    setTimeout(() => {
      const ref = this.dialog.open(UbicacionDialog, { width: '420px', data: u });
      ref.afterClosed().subscribe(result => {
        if (!result) return;
        this.inventarioService.actualizarUbicacion(u.id, result).subscribe({
          next: () => {
            this.snackBar.open('Ubicación actualizada', 'Cerrar', { duration: 3000 });
            this.cargar();
          },
          error: (err) => this.snackBar.open(getErrorMessage(err, 'Error al actualizar ubicación'), 'Cerrar', { duration: 3000 }),
        });
      });
    }, 0);
  }

  toggleActivo(u: Ubicacion) {
    this.inventarioService.toggleActivoUbicacion(u.id).subscribe({
      next: () => this.cargar(),
      error: (err) => this.snackBar.open(getErrorMessage(err, 'Error al cambiar estado'), 'Cerrar', { duration: 3000 }),
    });
  }
}
