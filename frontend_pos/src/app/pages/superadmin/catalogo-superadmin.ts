import { CommonModule } from '@angular/common';
import { Component, ElementRef, OnInit, ViewChild } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { MatButtonModule } from '@angular/material/button';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatInputModule } from '@angular/material/input';
import { MatSelectModule } from '@angular/material/select';
import { MatSnackBar, MatSnackBarModule } from '@angular/material/snack-bar';
import { MatDialog } from '@angular/material/dialog';
import { MatIconModule } from '@angular/material/icon';
import { finalize } from 'rxjs/operators';

import { CatalogoProductoGlobal, SuperadminService } from '../../services/superadmin.service';
import { getErrorMessage } from '../../utils/http-error';
import { BarcodeScannerDialog } from '../../components/shared/barcode-scanner-dialog/barcode-scanner-dialog';
import { ImageLibraryDialog } from '../../components/shared/image-library-dialog/image-library-dialog';


@Component({
  selector: 'app-catalogo-superadmin',
  standalone: true,
  imports: [CommonModule, FormsModule, MatButtonModule, MatFormFieldModule, MatInputModule, MatSelectModule, MatSnackBarModule, MatIconModule],
  template: `
    <section class="sa-page">
      <header class="sa-header">
        <div><h1>Catálogo común</h1><p class="sub">Identidad compartida de productos. Su estado no activa ni desactiva automáticamente los productos de cada cuenta.</p></div>
        <div><button mat-stroked-button type="button" (click)="descargarPlantilla()"><mat-icon>download</mat-icon> Plantilla Excel</button><button mat-stroked-button type="button" (click)="archivoExcel.click()"><mat-icon>upload_file</mat-icon> Importar</button><input #archivoExcel type="file" accept=".xlsx" style="display:none" (change)="importar($event)"></div>
      </header>

      <div id="catalogo-editor" class="card" style="margin-bottom:12px">
        <div *ngIf="editando" class="edit-banner">Editando: <strong>{{ editando.nombre }}</strong></div>
        <div class="form-row">
          <mat-form-field appearance="outline"><mat-label>Código de producto</mat-label><input matInput [(ngModel)]="form.codigo" maxlength="50"><mat-hint>Único en el catálogo común.</mat-hint></mat-form-field>
          <mat-form-field appearance="outline"><mat-label>Nombre</mat-label><input matInput [(ngModel)]="form.nombre"></mat-form-field>
          <mat-form-field appearance="outline"><mat-label>Marca</mat-label><input matInput [(ngModel)]="form.marca"></mat-form-field>
          <mat-form-field appearance="outline"><mat-label>Código de barras común</mat-label><input matInput [(ngModel)]="form.codigo_barras_global" maxlength="50"><button mat-icon-button matSuffix type="button" (click)="escanearCodigo()" aria-label="Escanear código"><mat-icon>photo_camera</mat-icon></button></mat-form-field>
        </div>
        <mat-form-field appearance="outline" style="width:100%"><mat-label>Descripción</mat-label><textarea matInput rows="2" [(ngModel)]="form.descripcion"></textarea></mat-form-field>
        <mat-form-field appearance="outline" style="width:100%"><mat-label>Imagen principal (URL)</mat-label><input matInput [(ngModel)]="form.imagen_url" placeholder="/static/productos/..."><mat-hint>Se comparte con todos los administradores vinculados.</mat-hint></mat-form-field>
        <img *ngIf="form.imagen_url" [src]="form.imagen_url" alt="Vista previa" style="display:block;width:120px;height:90px;object-fit:contain;border:1px solid #ddd;border-radius:8px;margin-bottom:10px">
        <input #catalogImageFile type="file" accept="image/*" style="display:none" (change)="seleccionarImagen($event)">
        <input #catalogImageCamera type="file" accept="image/*" capture="environment" style="display:none" (change)="seleccionarImagen($event)">
        <div class="form-row"><button mat-stroked-button type="button" (click)="catalogImageFile.click()"><mat-icon>folder_open</mat-icon>Elegir imagen</button><button mat-stroked-button type="button" (click)="catalogImageCamera.click()"><mat-icon>photo_camera</mat-icon>Tomar foto</button><button mat-stroked-button type="button" (click)="abrirBibliotecaImagenes()"><mat-icon>photo_library</mat-icon>Biblioteca</button></div>
        <div class="form-row">
          <mat-form-field appearance="outline"><mat-label>Estado de revisión</mat-label><mat-select [(ngModel)]="form.estado"><mat-option value="pendiente">Pendiente</mat-option><mat-option value="verificado">Verificado</mat-option><mat-option value="inactivo">Inactivo</mat-option></mat-select></mat-form-field>
        </div>
        <div class="form-row">
          <button mat-raised-button color="primary" [disabled]="busy" (click)="guardar()">{{ editando ? 'Guardar cambios' : 'Crear producto maestro' }}</button>
          <button mat-button *ngIf="editando" [disabled]="busy" (click)="cancelar()">Cancelar</button>
        </div>
      </div>

      <div class="card" style="margin-bottom:12px" *ngIf="catalogo.length > 1">
        <strong>Conciliar duplicados</strong>
        <p class="muted">La fusión solo redirige el vínculo maestro; no cambia IDs, stock, lotes ni movimientos.</p>
        <div class="form-row">
          <mat-form-field appearance="outline"><mat-label>Registro duplicado</mat-label><mat-select [(ngModel)]="fusion.origen"><mat-option *ngFor="let item of activos" [value]="item.id">{{ item.nombre }} · {{ item.total_vinculos }} vínculo(s)</mat-option></mat-select></mat-form-field>
          <mat-form-field appearance="outline"><mat-label>Registro que se conserva</mat-label><mat-select [(ngModel)]="fusion.destino"><mat-option *ngFor="let item of activos" [disabled]="item.id === fusion.origen" [value]="item.id">{{ item.nombre }} · {{ item.total_vinculos }} vínculo(s)</mat-option></mat-select></mat-form-field>
          <button mat-raised-button color="warn" [disabled]="busy || !fusion.origen || !fusion.destino" (click)="fusionar()">Fusionar</button>
        </div>
      </div>

      <div class="empty" *ngIf="loading">Cargando catálogo...</div>
      <div class="table-wrap" *ngIf="!loading">
        <table>
          <thead><tr><th>Código</th><th>Producto</th><th>Código de barras</th><th>Estado</th><th>Vínculos</th><th>Acciones</th></tr></thead>
          <tbody><tr *ngFor="let item of catalogo">
            <td><strong>{{ item.codigo || 'Pendiente de asignar' }}</strong></td>
            <td><strong>{{ item.nombre }}</strong><br><span class="muted">{{ item.marca || 'Sin marca' }}</span></td>
            <td>{{ item.codigo_barras_global || '—' }}</td>
            <td><span class="badge" [class.ok]="item.estado === 'verificado'" [class.danger]="item.estado === 'inactivo'">{{ item.estado }}</span></td>
            <td>{{ item.total_vinculos }}</td>
            <td><button mat-button [disabled]="busy" (click)="editar(item)">{{ item.estado === 'inactivo' ? 'Reactivar / editar' : 'Editar' }}</button></td>
          </tr></tbody>
        </table>
        <div class="empty" *ngIf="!catalogo.length">Sin productos maestros.</div>
      </div>
    </section>
  `,
})
export class CatalogoSuperadmin implements OnInit {
  @ViewChild('catalogImageFile') catalogImageFile!: ElementRef<HTMLInputElement>;
  @ViewChild('catalogImageCamera') catalogImageCamera!: ElementRef<HTMLInputElement>;
  catalogo: CatalogoProductoGlobal[] = [];
  loading = false;
  busy = false;
  editando: CatalogoProductoGlobal | null = null;
  form: Partial<CatalogoProductoGlobal> = this.formVacio();
  fusion = { origen: '', destino: '' };
  imagenPendiente: File | null = null;
  @ViewChild('archivoExcel') archivoExcel!: ElementRef<HTMLInputElement>;

  get activos() { return this.catalogo.filter(item => item.estado !== 'inactivo'); }

  constructor(private service: SuperadminService, private snack: MatSnackBar, private dialog: MatDialog) {}

  ngOnInit() { this.cargar(); }

  cargar() {
    this.loading = true;
    this.service.getCatalogoProductos(true).pipe(finalize(() => this.loading = false)).subscribe({
      next: rows => this.catalogo = rows || [],
      error: err => this.toast(getErrorMessage(err, 'No se pudo cargar el catálogo')),
    });
  }

  descargarPlantilla() {
    this.service.descargarPlantillaCatalogo().subscribe(blob => { const url = URL.createObjectURL(blob); const a = document.createElement('a'); a.href = url; a.download = 'plantilla_catalogo_comun.xlsx'; a.click(); URL.revokeObjectURL(url); });
  }

  importar(event: Event) {
    const input = event.target as HTMLInputElement; const file = input.files?.[0]; if (!file) return;
    this.busy = true; this.service.importarCatalogo(file).pipe(finalize(() => { this.busy = false; input.value = ''; })).subscribe({ next: r => { this.toast(`${r.creados} creados, ${r.actualizados} actualizados${r.total_errores ? `, ${r.total_errores} errores` : ''}`); this.cargar(); }, error: e => this.toast(getErrorMessage(e, 'No se pudo importar')) });
  }

  editar(item: CatalogoProductoGlobal) {
    this.editando = item;
    this.form = { ...item };
    setTimeout(() => document.getElementById('catalogo-editor')?.scrollIntoView({ behavior: 'smooth', block: 'start' }));
  }

  escanearCodigo() {
    this.dialog.open(BarcodeScannerDialog, { panelClass: 'scanner-dialog-panel', autoFocus: false }).afterClosed().subscribe((code?: string) => {
      if (code?.trim()) this.form.codigo_barras_global = code.trim();
    });
  }

  seleccionarImagen(event: Event) {
    const input = event.target as HTMLInputElement;
    const file = input.files?.[0];
    if (!file) return;
    if (!['image/jpeg', 'image/png', 'image/webp'].includes(file.type) || file.size > 5 * 1024 * 1024) {
      this.toast('Usa una imagen JPG, PNG o WebP de máximo 5 MB'); input.value = ''; return;
    }
    const reader = new FileReader(); reader.onload = () => this.form.imagen_url = String(reader.result); reader.readAsDataURL(file);
    this.imagenPendiente = file;
    if (this.editando) this.service.uploadCatalogoImagen(this.editando.id, file).subscribe({ next: r => this.form.imagen_url = r.imagen_url, error: e => this.toast(getErrorMessage(e, 'No se pudo subir la imagen')) });
    input.value = '';
  }

  abrirBibliotecaImagenes() {
    this.dialog.open(ImageLibraryDialog, {
      width: '920px',
      maxWidth: '96vw',
      maxHeight: '92vh',
      autoFocus: false,
      data: { currentUrl: this.form.imagen_url || null },
    }).afterClosed().subscribe((imageUrl?: string) => {
      if (!imageUrl) return;
      this.imagenPendiente = null;
      this.form = { ...this.form, imagen_url: imageUrl };
    });
  }

  cancelar() {
    this.editando = null;
    this.form = this.formVacio();
    this.imagenPendiente = null;
  }

  guardar() {
    const codigo = (this.form.codigo || '').trim().toUpperCase();
    const nombre = (this.form.nombre || '').trim();
    if (!codigo) { this.toast('Código de producto requerido'); return; }
    if (!nombre) { this.toast('Nombre requerido'); return; }
    const payload = { ...this.form, codigo, nombre, imagen_url: this.form.imagen_url?.startsWith('data:') ? null : this.form.imagen_url };
    this.busy = true;
    const request = this.editando
      ? this.service.updateCatalogoProducto(this.editando.id, payload)
      : this.service.createCatalogoProducto(payload);
    request.pipe(finalize(() => this.busy = false)).subscribe({
      next: (saved) => {
        if (this.imagenPendiente && !this.editando) {
          this.service.uploadCatalogoImagen(saved.id, this.imagenPendiente).subscribe({ next: () => { this.cancelar(); this.cargar(); }, error: e => this.toast(getErrorMessage(e, 'Producto creado, pero no se pudo subir la imagen')) });
        } else { this.cancelar(); this.cargar(); }
      },
      error: err => this.toast(getErrorMessage(err, 'No se pudo guardar')),
    });
  }

  fusionar() {
    if (!this.fusion.origen || !this.fusion.destino || this.fusion.origen === this.fusion.destino) return;
    this.busy = true;
    this.service.fusionarCatalogoProductos(this.fusion.origen, this.fusion.destino).pipe(finalize(() => this.busy = false)).subscribe({
      next: response => { this.toast(`${response.fusionados} vínculo(s) conciliados`); this.fusion = { origen: '', destino: '' }; this.cargar(); },
      error: err => this.toast(getErrorMessage(err, 'No se pudo fusionar')),
    });
  }

  private formVacio(): Partial<CatalogoProductoGlobal> {
    return { codigo: '', nombre: '', marca: '', descripcion: '', codigo_barras_global: '', imagen_url: '', estado: 'pendiente' };
  }

  private toast(message: string) { this.snack.open(message, 'Cerrar', { duration: 4000 }); }
}
