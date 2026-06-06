import { Component, Inject, OnInit, ChangeDetectorRef } from '@angular/core';
import { FormBuilder, FormGroup, Validators, ReactiveFormsModule } from '@angular/forms';
import { MatDialogRef, MAT_DIALOG_DATA, MatDialogModule } from '@angular/material/dialog';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatInputModule } from '@angular/material/input';
import { MatButtonModule } from '@angular/material/button';
import { CommonModule } from '@angular/common';
import { Cliente, ClientesService } from '../../services/clientes.service';

@Component({
  selector: 'app-cliente-dialog',
  standalone: true,
  imports: [
    CommonModule, ReactiveFormsModule, MatDialogModule, MatFormFieldModule,
    MatInputModule, MatButtonModule
  ],
  template: `
    <h2 mat-dialog-title>{{ data ? 'Editar' : 'Nuevo' }} Cliente</h2>
    <mat-dialog-content>
      <form [formGroup]="form" class="cliente-form">
        <mat-form-field appearance="outline" class="full-width">
          <mat-label>Nombre completo</mat-label>
          <input matInput formControlName="nombre_completo" required>
        </mat-form-field>

        <mat-form-field appearance="outline" class="full-width">
          <mat-label>NIT</mat-label>
          <input matInput formControlName="nit">
        </mat-form-field>

        <mat-form-field appearance="outline" class="full-width">
          <mat-label>Teléfono</mat-label>
          <input matInput formControlName="telefono">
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
    .cliente-form { 
      display: flex; 
      flex-direction: column; 
      gap: 8px; 
      min-width: 350px; 
      padding-top: 8px;
    }
    .full-width { width: 100%; }
  `]
})
export class ClienteDialog implements OnInit {
  form: FormGroup;

  constructor(
    private fb: FormBuilder,
    private dialogRef: MatDialogRef<ClienteDialog>,
    private cdRef: ChangeDetectorRef,
    @Inject(MAT_DIALOG_DATA) public data: Cliente | null
  ) {
    this.form = this.fb.group({
      id: [data?.id || null],
      nombre_completo: [data?.nombre_completo || '', Validators.required],
      nit: [data?.nit || ''],
      telefono: [data?.telefono || '']
    });
  }

  ngOnInit() {
    // Trigger change detection to avoid NG0100 error
    this.cdRef.detectChanges();
  }

  onSubmit() {
    if (this.form.valid) {
      const formValue = this.form.value;
      // Remove id field if null (for creation)
      if (!formValue.id) {
        delete formValue.id;
      }
      this.dialogRef.close(formValue);
    }
  }
}
