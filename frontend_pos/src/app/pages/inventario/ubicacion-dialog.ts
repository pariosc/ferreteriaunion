import { Component, Inject } from '@angular/core';
import { CommonModule } from '@angular/common';
import { FormBuilder, FormGroup, ReactiveFormsModule, Validators } from '@angular/forms';
import { MAT_DIALOG_DATA, MatDialogModule, MatDialogRef } from '@angular/material/dialog';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatInputModule } from '@angular/material/input';
import { MatButtonModule } from '@angular/material/button';
import { Ubicacion } from '../../services/inventario.service';

@Component({
  selector: 'app-ubicacion-dialog',
  standalone: true,
  imports: [
    CommonModule,
    ReactiveFormsModule,
    MatDialogModule,
    MatFormFieldModule,
    MatInputModule,
    MatButtonModule,
  ],
  template: `
    <h2 mat-dialog-title>{{ data ? 'Editar' : 'Nueva' }} Ubicación</h2>
    <mat-dialog-content>
      <form [formGroup]="form" class="ubicacion-form">
        <mat-form-field appearance="outline" class="full-width">
          <mat-label>Nombre</mat-label>
          <input matInput formControlName="nombre" required maxlength="50" placeholder="Ej. Mostrador, Depósito">
        </mat-form-field>

        <mat-form-field appearance="outline" class="full-width">
          <mat-label>Prioridad</mat-label>
          <input matInput type="number" formControlName="prioridad" required>
          <mat-hint>Menor número se consume primero (1 = primera opción)</mat-hint>
        </mat-form-field>
      </form>
    </mat-dialog-content>
    <mat-dialog-actions align="end">
      <button mat-button mat-dialog-close>Cancelar</button>
      <button mat-raised-button color="primary" [disabled]="!form.valid" (click)="onSubmit()">
        {{ data ? 'Actualizar' : 'Crear' }}
      </button>
    </mat-dialog-actions>
  `,
  styles: [`
    .ubicacion-form {
      display: flex;
      flex-direction: column;
      gap: 8px;
      min-width: 350px;
      padding-top: 8px;
    }
    .full-width { width: 100%; }
  `]
})
export class UbicacionDialog {
  form: FormGroup;

  constructor(
    private fb: FormBuilder,
    private dialogRef: MatDialogRef<UbicacionDialog>,
    @Inject(MAT_DIALOG_DATA) public data: Ubicacion | null,
  ) {
    this.form = this.fb.group({
      id: [data?.id || null],
      nombre: [data?.nombre || '', Validators.required],
      prioridad: [data?.prioridad ?? 0, Validators.required],
    });
  }

  onSubmit() {
    if (!this.form.valid) return;
    const value = this.form.value;
    if (!value.id) {
      delete value.id;
    }
    this.dialogRef.close(value);
  }
}
