import { Component, Inject, OnInit } from '@angular/core';
import { FormBuilder, FormGroup, Validators, ReactiveFormsModule } from '@angular/forms';
import { MatDialogRef, MAT_DIALOG_DATA, MatDialogModule } from '@angular/material/dialog';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatInputModule } from '@angular/material/input';
import { MatButtonModule } from '@angular/material/button';
import { MatSelectModule } from '@angular/material/select';
import { MatCheckboxModule } from '@angular/material/checkbox';
import { CommonModule } from '@angular/common';
import { InventarioService, Categoria } from '../../services/inventario.service';
import { Producto } from '../../services/inventario.service';

@Component({
  selector: 'app-inventario-dialog',
  standalone: true,
  imports: [
    CommonModule, ReactiveFormsModule, MatDialogModule, MatFormFieldModule,
    MatInputModule, MatButtonModule, MatSelectModule, MatCheckboxModule
  ],
  template: `
    <h2 mat-dialog-title>{{ data ? 'Editar' : 'Nuevo' }} Producto</h2>
    <mat-dialog-content>
      <form [formGroup]="form" class="product-form">
        <mat-form-field appearance="outline" class="full-width">
          <mat-label>Nombre</mat-label>
          <input matInput formControlName="nombre" required>
        </mat-form-field>

        <mat-form-field appearance="outline" class="full-width">
          <mat-label>Marca</mat-label>
          <mat-select formControlName="marca" required>
            <mat-option value="Sherwin-Williams">Sherwin-Williams</mat-option>
            <mat-option value="PPG">PPG</mat-option>
            <mat-option value="Basf">Basf</mat-option>
            <mat-option value="Axalta">Axalta</mat-option>
            <mat-option value="Otro">Otro</mat-option>
          </mat-select>
        </mat-form-field>

        <mat-form-field appearance="outline" class="full-width">
          <mat-label>Categoría</mat-label>
          <mat-select formControlName="categoria_id" (selectionChange)="onCategoriaChange($event.value)">
            <mat-optgroup *ngIf="categoriasSinPadre.length > 0" label="Categorías Principales">
              <mat-option *ngFor="let cat of categoriasSinPadre" [value]="cat.id">
                {{ cat.nombre }}
              </mat-option>
            </mat-optgroup>
            <mat-optgroup *ngFor="let padre of categoriasConHijos" [label]="padre.nombre">
              <mat-option *ngFor="let hijo of padre.hijos" [value]="hijo.id">
                → {{ hijo.nombre }}
              </mat-option>
            </mat-optgroup>
          </mat-select>
        </mat-form-field>

        <div class="row">
          <mat-form-field appearance="outline">
            <mat-label>Stock Mínimo</mat-label>
            <input matInput type="number" formControlName="stock_minimo">
          </mat-form-field>

          <mat-form-field appearance="outline">
            <mat-label>Precio Venta</mat-label>
            <input matInput type="number" formControlName="precio_venta" required>
            <span matPrefix>Bs.&nbsp;</span>
          </mat-form-field>

          <mat-form-field appearance="outline">
            <mat-label>Precio Compra</mat-label>
            <input matInput type="number" formControlName="precio_compra" required>
            <span matPrefix>Bs.&nbsp;</span>
          </mat-form-field>
        </div>

        <div class="row">
          <mat-form-field appearance="outline">
            <mat-label>Equivalencia Litros</mat-label>
            <input matInput type="number" formControlName="equivalencia_litros" step="0.001">
            <span matSuffix>L</span>
          </mat-form-field>
        </div>

        <div class="controlar-stock-row">
          <mat-checkbox formControlName="controlar_stock">Controlar Stock (Desmarcar para servicios o colores preparados)</mat-checkbox>
        </div>

        <mat-form-field appearance="outline" class="full-width">
          <mat-label>URL de Imagen</mat-label>
          <input matInput type="url" formControlName="imagen_url" placeholder="https://...">
          <mat-hint>Pega la URL de la imagen del producto</mat-hint>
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
    .product-form { display: flex; flex-direction: column; gap: 8px; min-width: 350px; }
    .full-width { width: 100%; }
    .row { display: flex; gap: 16px; }
    .row mat-form-field { flex: 1; }
    .controlar-stock-row { margin-top: 8px; }
  `]
})
export class InventarioDialog implements OnInit {
  form: FormGroup;
  categoriasSinPadre: Categoria[] = [];
  categoriasConHijos: any[] = [];
  
  constructor(
    private fb: FormBuilder,
    private dialogRef: MatDialogRef<InventarioDialog>,
    @Inject(MAT_DIALOG_DATA) public data: Producto | null,
    private inventarioService: InventarioService
  ) {
    this.form = this.fb.group({
      id: [data?.id || null],
      nombre: [data?.nombre || '', Validators.required],
      codigo: [data?.codigo || '', Validators.required],
      categoria_id: [data?.categoria_id || null],
      proveedor_id: [data?.proveedor_id || null],
      precio_venta: [data?.precio_venta || 0, [Validators.required, Validators.min(0)]],
      precio_compra: [data?.precio_compra || 0, [Validators.required, Validators.min(0)]],
      unidad: [data?.unidad || 'unidad'],
      stock_minimo: [data?.stock_minimo || 0],
      controlar_stock: [data?.controlar_stock !== undefined ? data.controlar_stock : true],
      equivalencia_litros: [data?.equivalencia_litros || 1.0],
      imagen_url: [data?.imagen_url || '']
    });
  }
  
  ngOnInit() {
    this.cargarCategorias();
  }
  
  cargarCategorias() {
    this.inventarioService.getCategorias().subscribe({
      next: (categorias) => {
        this.procesarCategorias(categorias);
      },
      error: () => {
        console.error('Error cargando categorías');
      }
    });
  }
  
  procesarCategorias(categorias: Categoria[]) {
    // Separar categorías sin padre y con padre
    this.categoriasSinPadre = categorias.filter(c => !c.padre_id);
    const categoriasConPadre = categorias.filter(c => c.padre_id);
    
    // Agrupar por padre
    this.categoriasConHijos = this.categoriasSinPadre
      .map(padre => ({
        ...padre,
        hijos: categoriasConPadre.filter(hijo => hijo.padre_id === padre.id)
      }))
       .filter(padre => padre.hijos && padre.hijos.length > 0);
  }

  onCategoriaChange(categoriaId: string) {
    const todasCats = [...this.categoriasSinPadre, ...this.categoriasConHijos.flatMap(p => p.hijos || [])];
    const selectedCat = todasCats.find(c => c.id === categoriaId);
    if (selectedCat && selectedCat.controlar_stock_default !== undefined) {
      this.form.patchValue({ controlar_stock: selectedCat.controlar_stock_default });
    }
  }

  onSubmit() {
    if (this.form.valid) {
      this.dialogRef.close(this.form.value);
    }
  }
}