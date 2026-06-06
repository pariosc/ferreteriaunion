import { Component, Inject, OnInit } from '@angular/core';
import { FormBuilder, FormGroup, Validators, ReactiveFormsModule } from '@angular/forms';
import { MatDialogRef, MAT_DIALOG_DATA, MatDialogModule } from '@angular/material/dialog';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatInputModule } from '@angular/material/input';
import { MatButtonModule } from '@angular/material/button';
import { MatSelectModule } from '@angular/material/select';
import { CommonModule } from '@angular/common';
import { Sucursal, Almacen, SucursalesService } from '../../services/sucursales.service';

export interface SucursalDialogData {
  type: 'sucursal' | 'almacen';
  data?: Sucursal | Almacen;
  sucursales?: Sucursal[];
}

@Component({
  selector: 'app-sucursal-dialog',
  standalone: true,
  imports: [
    CommonModule, ReactiveFormsModule, MatDialogModule, MatFormFieldModule,
    MatInputModule, MatButtonModule, MatSelectModule
  ],
  templateUrl: './sucursal-dialog.html',
  styleUrl: './sucursal-dialog.scss'
})
export class SucursalDialog implements OnInit {
  form: FormGroup;
  sucursales: Sucursal[] = [];
  
  constructor(
    private fb: FormBuilder,
    private sucursalesService: SucursalesService,
    private dialogRef: MatDialogRef<SucursalDialog>,
    @Inject(MAT_DIALOG_DATA) public data: SucursalDialogData
  ) {
    const isAlmacen = data.type === 'almacen';
    const currentData = data.data as any;
    
    this.form = this.fb.group({
      id: [currentData?.id || null],
      nombre: [currentData?.nombre || '', Validators.required],
      direccion: [currentData?.direccion || ''],
      telefono: [currentData?.telefono || ''],
      sucursal_id: [currentData?.sucursal_id || '', isAlmacen ? Validators.required : null]
    });
  }

  ngOnInit() {
    if (this.data?.type === 'almacen') {
      // Solo cargar sucursales activas
      this.sucursalesService.getSucursales(false).subscribe(s => {
        this.sucursales = s;
      });
    }
  }

  onSubmit() {
    if (this.form.valid) {
      this.dialogRef.close(this.form.value);
    }
  }
}
