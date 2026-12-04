import { CommonModule } from '@angular/common';
import { Component, ElementRef, OnDestroy, OnInit, ViewChild } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { MatButtonModule } from '@angular/material/button';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatInputModule } from '@angular/material/input';
import { MatSelectModule } from '@angular/material/select';
import { MatSnackBar, MatSnackBarModule } from '@angular/material/snack-bar';
import { MatDialog } from '@angular/material/dialog';
import { MatIconModule } from '@angular/material/icon';
import { finalize } from 'rxjs/operators';

import { CategoriaGlobal, CatalogoProductoGlobal, ProveedorGlobal, SuperadminService } from '../../services/superadmin.service';
import { getErrorMessage } from '../../utils/http-error';
import { BarcodeScannerDialog } from '../../components/shared/barcode-scanner-dialog/barcode-scanner-dialog';
import { ImageLibraryDialog } from '../../components/shared/image-library-dialog/image-library-dialog';
import { coincideTodosLosTerminos, normalizarTexto } from '../../utils/normalizar-texto';


@Component({
  selector: 'app-catalogo-superadmin',
  standalone: true,
  imports: [CommonModule, FormsModule, MatButtonModule, MatFormFieldModule, MatInputModule, MatSelectModule, MatSnackBarModule, MatIconModule],
  template: `
    <section class="sa-page">
      <header class="sa-header">
        <div><h1>Catálogo común</h1><p class="sub">Identidad compartida de productos. Su estado no activa ni desactiva automáticamente los productos de cada cuenta.</p></div>
      </header>

      <div class="import-steps">
        <p class="import-steps-hint">Cargue en este orden: primero la clasificación y los proveedores referenciales, y recién después los productos (que los referencian por nombre).</p>
        <div class="import-step">
          <span class="step-badge">1</span>
          <span class="step-label">Categorías</span>
          <button mat-stroked-button type="button" (click)="descargarPlantillaCategorias()"><mat-icon>download</mat-icon> Plantilla</button>
          <button mat-stroked-button type="button" (click)="exportarCategorias()"><mat-icon>file_download</mat-icon> Exportar</button>
          <button mat-stroked-button type="button" (click)="archivoCategorias.click()"><mat-icon>upload_file</mat-icon> Importar</button>
          <input #archivoCategorias type="file" accept=".xlsx" style="display:none" (change)="importarCategorias($event)">
        </div>
        <div class="import-step">
          <span class="step-badge">2</span>
          <span class="step-label">Proveedores</span>
          <button mat-stroked-button type="button" (click)="descargarPlantillaProveedores()"><mat-icon>download</mat-icon> Plantilla</button>
          <button mat-stroked-button type="button" (click)="exportarProveedores()"><mat-icon>file_download</mat-icon> Exportar</button>
          <button mat-stroked-button type="button" (click)="archivoProveedores.click()"><mat-icon>upload_file</mat-icon> Importar</button>
          <input #archivoProveedores type="file" accept=".xlsx" style="display:none" (change)="importarProveedores($event)">
        </div>
        <div class="import-step">
          <span class="step-badge">3</span>
          <span class="step-label">Productos</span>
          <button mat-stroked-button type="button" (click)="descargarPlantilla()"><mat-icon>download</mat-icon> Plantilla</button>
          <button mat-stroked-button type="button" (click)="exportarProductos()"><mat-icon>file_download</mat-icon> Exportar</button>
          <button mat-stroked-button type="button" (click)="archivoExcel.click()"><mat-icon>upload_file</mat-icon> Importar</button>
          <input #archivoExcel type="file" accept=".xlsx" style="display:none" (change)="importar($event)">
        </div>
        <button mat-raised-button color="primary" type="button" [disabled]="busy" (click)="sincronizarTiendas()"><mat-icon>sync</mat-icon> Sincronizar tiendas</button>
      </div>

      <div class="card taxonomy-card">
        <div class="section-heading"><div><h2>Clasificación global</h2><p class="muted">Organiza el catálogo una sola vez. Los precios, stock y reglas operativas siguen siendo propios de cada tienda.</p></div><span class="section-count">{{ categoriasTablaTotal }} nodos</span></div>
        <div class="form-row">
          <mat-form-field appearance="outline"><mat-label>Nombre</mat-label><input matInput [(ngModel)]="categoriaForm.nombre" maxlength="100"></mat-form-field>
          <mat-form-field appearance="outline"><mat-label>Padre opcional</mat-label><mat-select [(ngModel)]="categoriaForm.padre_id"><mat-option [value]="null">Categoría principal</mat-option><mat-option *ngFor="let cat of categoriasGlobalesRaiz" [value]="cat.id">{{ cat.codigo }} · {{ cat.nombre }}</mat-option></mat-select></mat-form-field>
          <button mat-raised-button color="primary" type="button" [disabled]="busy" (click)="guardarCategoriaGlobal()">{{ categoriaEnEdicionId ? 'Guardar cambios' : 'Crear clasificación' }}</button>
          <button *ngIf="categoriaEnEdicionId" mat-stroked-button type="button" [disabled]="busy" (click)="cancelarEdicionCategoria()">Cancelar</button>
        </div>
        <small class="form-hint">{{ categoriaEnEdicionId ? 'El código interno se conserva para no romper importaciones ni referencias existentes.' : 'El código interno se genera automáticamente y solo se usa para importaciones y sincronización.' }}</small>
        <mat-form-field appearance="outline" class="taxonomy-search"><mat-label>Buscar clasificación</mat-label><input matInput [ngModel]="categoriaGlobalBusqueda" (ngModelChange)="categoriaGlobalBusqueda = $event; onCategoriaBuscarChange()" placeholder="Nombre o código"></mat-form-field>
        <div class="table-wrap"><table><thead><tr><th>Clasificación</th><th>Código interno</th><th>Nivel</th><th>Estado</th><th>Acciones</th></tr></thead><tbody><tr *ngFor="let cat of categoriasTabla"><td><strong>{{ cat.nombre }}</strong><br><span class="muted" *ngIf="cat.padre_id">{{ categoriaGlobalLabel(cat) }}</span></td><td><code>{{ cat.codigo }}</code></td><td>{{ cat.nivel === 0 ? 'Principal' : 'Subcategoría' }}</td><td><span class="status-dot" [class.off]="!cat.esta_activa"></span>{{ cat.esta_activa ? 'Activa' : 'Inactiva' }}</td><td class="category-actions"><button mat-stroked-button type="button" [disabled]="busy" (click)="editarCategoriaGlobal(cat)" [attr.aria-label]="'Editar ' + cat.nombre"><mat-icon>edit</mat-icon> Editar</button><button mat-stroked-button color="warn" type="button" [disabled]="busy" (click)="eliminarCategoriaGlobal(cat)" [attr.aria-label]="'Eliminar ' + cat.nombre"><mat-icon>delete</mat-icon> Eliminar</button></td></tr></tbody></table></div>
        <div class="pager" *ngIf="categoriasTablaTotal > 0">
          <span class="pager-info">Mostrando {{ categoriasTablaDesde }}–{{ categoriasTablaHasta }} de {{ categoriasTablaTotal }}</span>
          <div class="pager-controls">
            <button mat-stroked-button type="button" [disabled]="categoriasTablaPagina <= 1" (click)="irPaginaCategorias(-1)"><mat-icon>chevron_left</mat-icon> Anterior</button>
            <span class="pager-page">Página {{ categoriasTablaPagina }} de {{ categoriasTablaPaginas }}</span>
            <button mat-stroked-button type="button" [disabled]="categoriasTablaPagina >= categoriasTablaPaginas" (click)="irPaginaCategorias(1)">Siguiente <mat-icon>chevron_right</mat-icon></button>
          </div>
        </div>
      </div>

      <div class="card taxonomy-card" style="margin-top:12px">
        <div class="section-heading"><div><h2>Proveedores referenciales</h2><p class="muted">Maestro de nombres de proveedor que los productos comunes pueden referenciar. Es informativo: no crea proveedores dentro de las cuentas.</p></div><span class="section-count">{{ proveedoresGlobales.length }} proveedores</span></div>
        <div class="form-row">
          <mat-form-field appearance="outline"><mat-label>{{ proveedorGlobalEnEdicionId ? 'Editar nombre' : 'Nombre' }}</mat-label><input matInput [(ngModel)]="proveedorGlobalForm.nombre" maxlength="160"></mat-form-field>
          <button mat-raised-button color="primary" type="button" [disabled]="busy" (click)="guardarProveedorGlobal()">{{ proveedorGlobalEnEdicionId ? 'Guardar cambios' : 'Crear proveedor referencial' }}</button>
          <button *ngIf="proveedorGlobalEnEdicionId" mat-stroked-button type="button" [disabled]="busy" (click)="cancelarEdicionProveedorGlobal()">Cancelar</button>
        </div>
        <small class="form-hint">El código interno se genera automáticamente y solo se usa para importaciones.</small>
        <mat-form-field appearance="outline" class="taxonomy-search"><mat-label>Buscar proveedor</mat-label><input matInput [(ngModel)]="proveedorGlobalBusqueda" placeholder="Nombre o código"></mat-form-field>
        <div class="table-wrap"><table><thead><tr><th>Proveedor</th><th>Código interno</th><th>Estado</th><th>Acciones</th></tr></thead><tbody><tr *ngFor="let prov of proveedoresGlobalesFiltrados"><td><strong>{{ prov.nombre }}</strong></td><td><code>{{ prov.codigo }}</code></td><td><span class="status-dot" [class.off]="!prov.esta_activo"></span>{{ prov.esta_activo ? 'Activo' : 'Inactivo' }}</td><td class="category-actions"><button mat-stroked-button type="button" [disabled]="busy" (click)="editarProveedorGlobal(prov)" [attr.aria-label]="'Editar proveedor ' + prov.nombre"><mat-icon>edit</mat-icon> Editar</button><button mat-stroked-button color="warn" type="button" [disabled]="busy" (click)="eliminarProveedorGlobal(prov)" [attr.aria-label]="'Eliminar proveedor ' + prov.nombre"><mat-icon>delete</mat-icon> Eliminar</button></td></tr></tbody></table></div>
      </div>

      <div id="catalogo-editor" class="card" style="margin-bottom:12px">
        <div *ngIf="editando" class="edit-banner">Editando: <strong>{{ editando.nombre }}</strong></div>
        <div class="form-row">
          <mat-form-field appearance="outline"><mat-label>Código de producto</mat-label><input matInput [(ngModel)]="form.codigo" maxlength="50"><mat-hint>Único en el catálogo común.</mat-hint></mat-form-field>
          <mat-form-field appearance="outline"><mat-label>Nombre</mat-label><input matInput [(ngModel)]="form.nombre"></mat-form-field>
          <mat-form-field appearance="outline"><mat-label>Marca</mat-label><input matInput [(ngModel)]="form.marca"></mat-form-field>
          <mat-form-field appearance="outline"><mat-label>Proveedor referencial</mat-label><mat-select [(ngModel)]="form.proveedor_global_id"><mat-option [value]="null">Sin proveedor</mat-option><mat-option *ngFor="let prov of proveedoresGlobales" [value]="prov.id">{{ prov.nombre }}</mat-option></mat-select><mat-hint>Informativo; no crea un proveedor local.</mat-hint></mat-form-field>
          <mat-form-field appearance="outline"><mat-label>Código de barras común</mat-label><input matInput [(ngModel)]="form.codigo_barras_global" maxlength="50"><button mat-icon-button matSuffix type="button" (click)="escanearCodigo()" aria-label="Escanear código"><mat-icon>photo_camera</mat-icon></button></mat-form-field>
        </div>
        <mat-form-field appearance="outline" style="width:100%"><mat-label>Descripción</mat-label><textarea matInput rows="2" [(ngModel)]="form.descripcion"></textarea></mat-form-field>
        <mat-form-field appearance="outline" style="width:100%"><mat-label>Imagen principal (URL)</mat-label><input matInput [(ngModel)]="form.imagen_url" placeholder="/static/productos/..."><mat-hint>Se comparte con todos los administradores vinculados.</mat-hint></mat-form-field>
        <img *ngIf="form.imagen_url" [src]="form.imagen_url" alt="Vista previa" style="display:block;width:120px;height:90px;object-fit:contain;border:1px solid #ddd;border-radius:8px;margin-bottom:10px">
        <input #catalogImageFile type="file" accept="image/*" style="display:none" (change)="seleccionarImagen($event)">
         <div class="form-row image-actions"><button mat-stroked-button type="button" (click)="catalogImageFile.click()"><mat-icon>folder_open</mat-icon>Elegir imagen</button><button mat-stroked-button type="button" (click)="abrirCamaraImagen()"><mat-icon>photo_camera</mat-icon>Tomar foto</button><button mat-stroked-button type="button" (click)="abrirBibliotecaImagenes()"><mat-icon>photo_library</mat-icon>Biblioteca</button></div>
         <div class="camera-panel" *ngIf="camaraImagenAbierta"><video #catalogCameraVideo autoplay playsinline muted></video><div class="camera-actions"><button mat-stroked-button type="button" (click)="cerrarCamaraImagen()">Cancelar</button><button mat-raised-button color="primary" type="button" (click)="capturarImagen()">Capturar foto</button></div></div>
        <div class="form-row">
          <mat-form-field appearance="outline"><mat-label>Estado de revisión</mat-label><mat-select [(ngModel)]="form.estado"><mat-option value="pendiente">Pendiente</mat-option><mat-option value="verificado">Verificado</mat-option><mat-option value="inactivo">Inactivo</mat-option></mat-select></mat-form-field>
          <mat-form-field appearance="outline"><mat-label>Categoría global</mat-label><mat-select [(ngModel)]="form.categoria_global_id"><mat-option [value]="null">Sin clasificar</mat-option><mat-option *ngFor="let cat of categoriasGlobales" [value]="cat.id">{{ categoriaGlobalLabel(cat) }}</mat-option></mat-select></mat-form-field>
        </div>
        <div class="form-row">
          <button mat-raised-button color="primary" [disabled]="busy" (click)="guardar()">{{ editando ? 'Guardar cambios' : 'Crear producto maestro' }}</button>
          <button mat-button *ngIf="editando" [disabled]="busy" (click)="cancelar()">Cancelar</button>
        </div>
      </div>

      <div class="card" style="margin-bottom:12px" *ngIf="activosParaFusion.length > 1">
        <strong>Conciliar duplicados</strong>
        <p class="muted">La fusión solo redirige el vínculo maestro; no cambia IDs, stock, lotes ni movimientos.</p>
        <div class="form-row">
          <mat-form-field appearance="outline"><mat-label>Registro duplicado</mat-label><mat-select [(ngModel)]="fusion.origen"><mat-option *ngFor="let item of activos" [value]="item.id">{{ item.nombre }} · {{ item.total_vinculos }} vínculo(s)</mat-option></mat-select></mat-form-field>
          <mat-form-field appearance="outline"><mat-label>Registro que se conserva</mat-label><mat-select [(ngModel)]="fusion.destino"><mat-option *ngFor="let item of activos" [disabled]="item.id === fusion.origen" [value]="item.id">{{ item.nombre }} · {{ item.total_vinculos }} vínculo(s)</mat-option></mat-select></mat-form-field>
          <button mat-raised-button color="warn" [disabled]="busy || !fusion.origen || !fusion.destino" (click)="fusionar()">Fusionar</button>
        </div>
      </div>

      <div class="card producto-toolbar">
        <mat-form-field appearance="outline" class="taxonomy-search"><mat-label>Buscar producto</mat-label><input matInput [ngModel]="productoBusqueda" (ngModelChange)="productoBusqueda = $event; onProductoBuscarChange()" placeholder="Nombre, código, marca, proveedor o barras"></mat-form-field>
        <mat-form-field appearance="outline"><mat-label>Categoría</mat-label><mat-select [ngModel]="productoFiltroCategoriaId" (ngModelChange)="productoFiltroCategoriaId = $event; onProductoFiltroChange()"><mat-option [value]="null">Todas</mat-option><mat-option *ngFor="let cat of categoriasGlobales" [value]="cat.id">{{ categoriaGlobalLabel(cat) }}</mat-option></mat-select></mat-form-field>
        <mat-form-field appearance="outline"><mat-label>Proveedor</mat-label><mat-select [ngModel]="productoFiltroProveedorId" (ngModelChange)="productoFiltroProveedorId = $event; onProductoFiltroChange()"><mat-option [value]="null">Todos</mat-option><mat-option *ngFor="let prov of proveedoresGlobales" [value]="prov.id">{{ prov.nombre }}</mat-option></mat-select></mat-form-field>
      </div>

      <div class="empty" *ngIf="loading">Cargando catálogo...</div>
      <div class="table-wrap" *ngIf="!loading">
        <table>
          <thead><tr><th>Código</th><th>Producto</th><th>Proveedor referencial</th><th>Código de barras</th><th>Estado</th><th>Vínculos</th><th>Acciones</th></tr></thead>
          <tbody><tr *ngFor="let item of catalogo">
            <td><strong>{{ item.codigo || 'Pendiente de asignar' }}</strong></td>
            <td><strong>{{ item.nombre }}</strong><br><span class="muted">{{ item.marca || 'Sin marca' }}</span></td>
            <td>{{ item.proveedor_global_nombre || '—' }}</td>
            <td>{{ item.codigo_barras_global || '—' }}</td>
            <td><span class="badge" [class.ok]="item.estado === 'verificado'" [class.danger]="item.estado === 'inactivo'">{{ item.estado }}</span></td>
            <td>{{ item.total_vinculos }}</td>
            <td><button mat-button [disabled]="busy" (click)="editar(item)">{{ item.estado === 'inactivo' ? 'Reactivar / editar' : 'Editar' }}</button></td>
          </tr></tbody>
        </table>
        <div class="empty" *ngIf="!catalogo.length">Sin productos maestros.</div>
        <div class="pager" *ngIf="catalogoTotal > 0">
          <span class="pager-info">Mostrando {{ catalogoDesde }}–{{ catalogoHasta }} de {{ catalogoTotal }}</span>
          <div class="pager-controls">
            <button mat-stroked-button type="button" [disabled]="catalogoPagina <= 1" (click)="irPaginaProductos(-1)"><mat-icon>chevron_left</mat-icon> Anterior</button>
            <span class="pager-page">Página {{ catalogoPagina }} de {{ catalogoPaginas }}</span>
            <button mat-stroked-button type="button" [disabled]="catalogoPagina >= catalogoPaginas" (click)="irPaginaProductos(1)">Siguiente <mat-icon>chevron_right</mat-icon></button>
          </div>
        </div>
      </div>
    </section>
  `,
  styles: [`
    .sa-page { max-width: 1480px; margin: 0 auto; padding: 24px; background: var(--fu-bg); color: var(--fu-text-primary); min-height: 100%; }
    .sa-header { display:flex; justify-content:space-between; gap:20px; align-items:flex-start; margin-bottom:18px; }
    .sa-header h1 { margin:0; color:var(--fu-text-primary); letter-spacing:-.02em; }
    .sa-header .sub { margin:6px 0 0; color:var(--fu-text-muted); max-width:720px; }
    .import-steps { display:flex; flex-wrap:wrap; align-items:center; gap:14px; margin-bottom:18px; padding:14px 16px; background:var(--fu-surface-1); border:1px solid var(--fu-border); border-radius:12px; }
    .import-steps-hint { margin:0; width:100%; color:var(--fu-text-muted); font-size:13px; }
    .import-step { display:flex; align-items:center; gap:8px; flex-wrap:wrap; padding-right:14px; border-right:1px solid var(--fu-border); }
    .import-step:last-of-type { border-right:none; }
    .step-badge { display:inline-flex; align-items:center; justify-content:center; width:22px; height:22px; border-radius:50%; background:var(--fu-primary); color:#fff; font-size:12px; font-weight:700; flex:none; }
    .step-label { font-weight:600; color:var(--fu-text-primary); margin-right:4px; }
    .card { background:var(--fu-surface-1); border:1px solid var(--fu-border); border-radius:16px; box-shadow:0 8px 24px rgba(0,0,0,.18); padding:20px; }
    .taxonomy-card { border-top:4px solid var(--fu-primary); }
    .section-heading { display:flex; justify-content:space-between; align-items:flex-start; gap:16px; }
    .section-heading h2 { margin:0; color:var(--fu-text-primary); }
    .section-count { background:var(--fu-primary-soft-bg); color:var(--fu-primary); border-radius:999px; padding:6px 10px; font-size:12px; font-weight:700; white-space:nowrap; }
    .taxonomy-search { width: min(420px, 100%); margin-top:12px; }
    .producto-toolbar { display:flex; flex-wrap:wrap; gap:16px; align-items:flex-start; margin-bottom:12px; }
    .producto-toolbar mat-form-field { flex: 1 1 220px; min-width:180px; margin-top:0 !important; }
    .pager { display:flex; flex-wrap:wrap; justify-content:space-between; align-items:center; gap:12px; padding:12px 14px; border-top:1px solid var(--fu-border); background:var(--fu-surface-1); }
    .pager-info { color:var(--fu-text-muted); font-size:13px; }
    .pager-controls { display:flex; align-items:center; gap:10px; }
    .pager-page { color:var(--fu-text-secondary); font-size:13px; white-space:nowrap; }
    .form-row { gap:16px; margin-top:14px; }
    .form-row + .form-row { margin-top:18px; }
    .image-actions { display:flex; flex-wrap:wrap; align-items:center; padding:14px 0 4px; border-top:1px solid var(--fu-border); }
    .image-actions button { margin:0; }
    .camera-panel { margin-top:16px; padding:12px; border:1px solid var(--fu-border); border-radius:var(--fu-radius-md); background:var(--fu-bg-deep); }
    .camera-panel video { display:block; width:100%; max-height:420px; object-fit:contain; background:#000; border-radius:var(--fu-radius-sm); }
    .camera-actions { display:flex; justify-content:flex-end; gap:10px; margin-top:12px; }
    .form-hint { display:block; margin-top:8px; color:var(--fu-text-muted); }
    .table-wrap { overflow:auto; border:1px solid var(--fu-border); border-radius:12px; }
    .table-wrap table { width:100%; border-collapse:collapse; }
    .table-wrap th { background:var(--fu-surface-2); color:var(--fu-text-muted); font-size:12px; text-transform:uppercase; letter-spacing:.04em; text-align:left; }
    .table-wrap th, .table-wrap td { padding:12px 14px; border-bottom:1px solid var(--fu-border); color:var(--fu-text-secondary); }
    .table-wrap tr:last-child td { border-bottom:0; }
    code { color:var(--fu-text-muted); font-size:12px; }
    .status-dot { display:inline-block; width:8px; height:8px; border-radius:50%; background:var(--fu-success); margin-right:6px; }
    .status-dot.off { background:var(--fu-text-muted); }
    .category-actions { white-space:nowrap; }
    .category-actions button + button { margin-left:8px; }
    @media (max-width: 900px) {
      .sa-page { padding:14px; }
      .sa-header { flex-direction:column; }
      .section-heading { flex-direction:column; }
      .producto-toolbar { flex-direction:column; }
      .producto-toolbar mat-form-field { width:100%; }
      .pager { flex-direction:column; align-items:stretch; text-align:center; }
      .pager-controls { justify-content:space-between; }
      .import-steps { padding:12px; gap:10px; }
      .import-step { width:100%; border-right:none; border-bottom:1px solid var(--fu-border); padding:0 0 12px; }
      .import-step:last-of-type { border-bottom:none; padding-bottom:0; }
      .import-step button { flex:1 1 auto; }
      .import-steps > button { width:100%; }
      .image-actions, .camera-actions { flex-direction:column; align-items:stretch; }
      .image-actions button, .camera-actions button { width:100%; margin:0; }
      .camera-panel video { max-height:60vh; }
    }
  `],
})
export class CatalogoSuperadmin implements OnInit, OnDestroy {
  @ViewChild('catalogImageFile') catalogImageFile!: ElementRef<HTMLInputElement>;
  @ViewChild('catalogCameraVideo') catalogCameraVideo?: ElementRef<HTMLVideoElement>;
  readonly PAGE_SIZE = 100;

  // Tabla de productos maestros: página actual, no todo el catálogo (puede ser miles).
  catalogo: CatalogoProductoGlobal[] = [];
  catalogoTotal = 0;
  catalogoPagina = 1;
  productoBusqueda = '';
  productoFiltroCategoriaId: string | null = null;
  productoFiltroProveedorId: string | null = null;
  private productoBuscarTimeout: ReturnType<typeof setTimeout> | null = null;

  // Lista completa (sin paginar) solo para dropdowns/resolución de nombres --
  // no se usa para pintar la tabla de categorías.
  categoriasGlobales: CategoriaGlobal[] = [];
  categoriaForm: Partial<CategoriaGlobal> = { nombre: '', padre_id: null, esta_activa: true, orden_visual: 0 };
  categoriaEnEdicionId: string | null = null;

  // Tabla de categorías: página actual.
  categoriasTabla: CategoriaGlobal[] = [];
  categoriasTablaTotal = 0;
  categoriasTablaPagina = 1;
  categoriaGlobalBusqueda = '';
  private categoriaBuscarTimeout: ReturnType<typeof setTimeout> | null = null;

  proveedoresGlobales: ProveedorGlobal[] = [];
  proveedorGlobalForm: Partial<ProveedorGlobal> = { nombre: '', esta_activo: true };
  proveedorGlobalEnEdicionId: string | null = null;
  proveedorGlobalBusqueda = '';
  loading = false;
  busy = false;
  editando: CatalogoProductoGlobal | null = null;
  form: Partial<CatalogoProductoGlobal> = this.formVacio();
  fusion = { origen: '', destino: '' };
  // Para "Conciliar duplicados": productos activos hasta un límite razonable,
  // independiente de la paginación de la tabla (fusionar exige verlos todos
  // en los mismos dos selects, no solo los de la página actual).
  activosParaFusion: CatalogoProductoGlobal[] = [];
  imagenPendiente: File | null = null;
  camaraImagenAbierta = false;
  private camaraStream: MediaStream | null = null;
  @ViewChild('archivoExcel') archivoExcel!: ElementRef<HTMLInputElement>;
  @ViewChild('archivoCategorias') archivoCategorias!: ElementRef<HTMLInputElement>;
  @ViewChild('archivoProveedores') archivoProveedores!: ElementRef<HTMLInputElement>;

  get activos() { return this.activosParaFusion; }
  get categoriasGlobalesRaiz() {
    return this.categoriasGlobales.filter(cat => !cat.padre_id && cat.id !== this.categoriaEnEdicionId);
  }
  get proveedoresGlobalesFiltrados() {
    const query = normalizarTexto(this.proveedorGlobalBusqueda.trim());
    if (!query) return this.proveedoresGlobales;
    return this.proveedoresGlobales.filter(prov => coincideTodosLosTerminos(query, [prov.codigo, prov.nombre]));
  }

  get catalogoPaginas() { return Math.max(1, Math.ceil(this.catalogoTotal / this.PAGE_SIZE)); }
  get catalogoDesde() { return this.catalogoTotal === 0 ? 0 : (this.catalogoPagina - 1) * this.PAGE_SIZE + 1; }
  get catalogoHasta() { return Math.min(this.catalogoPagina * this.PAGE_SIZE, this.catalogoTotal); }

  get categoriasTablaPaginas() { return Math.max(1, Math.ceil(this.categoriasTablaTotal / this.PAGE_SIZE)); }
  get categoriasTablaDesde() { return this.categoriasTablaTotal === 0 ? 0 : (this.categoriasTablaPagina - 1) * this.PAGE_SIZE + 1; }
  get categoriasTablaHasta() { return Math.min(this.categoriasTablaPagina * this.PAGE_SIZE, this.categoriasTablaTotal); }

  constructor(private service: SuperadminService, private snack: MatSnackBar, private dialog: MatDialog) {}

  ngOnInit() { this.cargar(); }

  ngOnDestroy() { this.cerrarCamaraImagen(); }

  cargar() {
    this.cargarProductos();
    this.cargarCategoriasTabla();
    this.cargarActivosParaFusion();
    this.service.getTodasCategoriasGlobales(true).subscribe({ next: rows => this.categoriasGlobales = rows || [], error: err => this.toast(getErrorMessage(err, 'No se pudo cargar la clasificación global')) });
    this.service.getProveedoresGlobales(true).subscribe({ next: rows => this.proveedoresGlobales = rows || [], error: err => this.toast(getErrorMessage(err, 'No se pudo cargar los proveedores referenciales')) });
  }

  cargarProductos() {
    this.loading = true;
    this.service.getCatalogoProductos({
      skip: (this.catalogoPagina - 1) * this.PAGE_SIZE,
      limit: this.PAGE_SIZE,
      q: this.productoBusqueda,
      categoriaGlobalId: this.productoFiltroCategoriaId,
      proveedorGlobalId: this.productoFiltroProveedorId,
      incluirInactivos: true,
    }).pipe(finalize(() => this.loading = false)).subscribe({
      next: r => { this.catalogo = r.items || []; this.catalogoTotal = r.total || 0; },
      error: err => this.toast(getErrorMessage(err, 'No se pudo cargar el catálogo')),
    });
  }

  cargarActivosParaFusion() {
    this.service.getCatalogoProductos({ limit: 500, incluirInactivos: false }).subscribe({
      next: r => this.activosParaFusion = r.items || [],
      error: () => undefined,
    });
  }

  onProductoBuscarChange() {
    if (this.productoBuscarTimeout) clearTimeout(this.productoBuscarTimeout);
    this.productoBuscarTimeout = setTimeout(() => { this.catalogoPagina = 1; this.cargarProductos(); }, 300);
  }

  onProductoFiltroChange() {
    this.catalogoPagina = 1;
    this.cargarProductos();
  }

  irPaginaProductos(delta: number) {
    const nueva = this.catalogoPagina + delta;
    if (nueva < 1 || nueva > this.catalogoPaginas) return;
    this.catalogoPagina = nueva;
    this.cargarProductos();
  }

  cargarCategoriasTabla() {
    this.service.getCategoriasGlobales({
      skip: (this.categoriasTablaPagina - 1) * this.PAGE_SIZE,
      limit: this.PAGE_SIZE,
      q: this.categoriaGlobalBusqueda,
      incluirInactivas: true,
    }).subscribe({
      next: r => { this.categoriasTabla = r.items || []; this.categoriasTablaTotal = r.total || 0; },
      error: err => this.toast(getErrorMessage(err, 'No se pudo cargar la clasificación global')),
    });
  }

  onCategoriaBuscarChange() {
    if (this.categoriaBuscarTimeout) clearTimeout(this.categoriaBuscarTimeout);
    this.categoriaBuscarTimeout = setTimeout(() => { this.categoriasTablaPagina = 1; this.cargarCategoriasTabla(); }, 300);
  }

  irPaginaCategorias(delta: number) {
    const nueva = this.categoriasTablaPagina + delta;
    if (nueva < 1 || nueva > this.categoriasTablaPaginas) return;
    this.categoriasTablaPagina = nueva;
    this.cargarCategoriasTabla();
  }

  categoriaGlobalLabel(cat: CategoriaGlobal): string {
    const padre = cat.padre_id ? this.categoriasGlobales.find(item => item.id === cat.padre_id) : null;
    return padre ? `${padre.nombre} / ${cat.nombre}` : cat.nombre;
  }

  guardarCategoriaGlobal() {
    const nombre = (this.categoriaForm.nombre || '').trim();
    if (!nombre) { this.toast('El nombre es requerido'); return; }
    this.busy = true;
    const editId = this.categoriaEnEdicionId;
    const payload: Partial<CategoriaGlobal> = {
      nombre,
      padre_id: this.categoriaForm.padre_id || null,
      orden_visual: this.categoriaForm.orden_visual ?? 0,
    };
    if (this.categoriaForm.color_pastel !== undefined) payload.color_pastel = this.categoriaForm.color_pastel;
    const request = editId
      ? this.service.updateCategoriaGlobal(editId, payload)
      : this.service.createCategoriaGlobal(payload);
    request.pipe(finalize(() => this.busy = false)).subscribe({
      next: row => {
        this.categoriaEnEdicionId = null;
        this.categoriaForm = { nombre: '', padre_id: null, esta_activa: true, orden_visual: 0 };
        this.cargarCategoriasTabla();
        this.service.getTodasCategoriasGlobales(true).subscribe({ next: rows => this.categoriasGlobales = rows || [] });
        this.toast(editId ? 'Clasificación global actualizada' : 'Clasificación global creada');
      },
      error: err => this.toast(getErrorMessage(err, editId ? 'No se pudo actualizar la clasificación global' : 'No se pudo crear la clasificación global')),
    });
  }

  editarCategoriaGlobal(categoria: CategoriaGlobal) {
    this.categoriaEnEdicionId = categoria.id;
    this.categoriaForm = {
      nombre: categoria.nombre,
      padre_id: categoria.padre_id || null,
      orden_visual: categoria.orden_visual,
      color_pastel: categoria.color_pastel,
    };
  }

  cancelarEdicionCategoria() {
    this.categoriaEnEdicionId = null;
    this.categoriaForm = { nombre: '', padre_id: null, esta_activa: true, orden_visual: 0 };
  }

  eliminarCategoriaGlobal(categoria: CategoriaGlobal) {
    const confirmado = window.confirm(
      `¿Eliminar la clasificación «${categoria.nombre}»? Esta opción solo funciona si no tiene subcategorías ni productos maestros asociados.`,
    );
    if (!confirmado) return;
    this.busy = true;
    this.service.deleteCategoriaGlobal(categoria.id).pipe(finalize(() => this.busy = false)).subscribe({
      next: () => {
        if (this.categoriaEnEdicionId === categoria.id) this.cancelarEdicionCategoria();
        this.cargarCategoriasTabla();
        this.service.getTodasCategoriasGlobales(true).subscribe({ next: rows => this.categoriasGlobales = rows || [] });
        this.toast('Clasificación global eliminada');
      },
      error: err => this.toast(getErrorMessage(err, 'No se pudo eliminar. Si tiene productos o subcategorías, corrija su nombre o reasigne primero sus referencias.')),
    });
  }

  guardarProveedorGlobal() {
    const nombre = (this.proveedorGlobalForm.nombre || '').trim();
    if (!nombre) { this.toast('El nombre es requerido'); return; }
    const editandoId = this.proveedorGlobalEnEdicionId;
    this.busy = true;
    const guardado = editandoId
      ? this.service.updateProveedorGlobal(editandoId, { nombre })
      : this.service.createProveedorGlobal({ ...this.proveedorGlobalForm, nombre });
    guardado.pipe(finalize(() => this.busy = false)).subscribe({
      next: row => {
        this.proveedoresGlobales = editandoId
          ? this.proveedoresGlobales.map(proveedor => proveedor.id === row.id ? row : proveedor)
          : [...this.proveedoresGlobales, row];
        this.cancelarEdicionProveedorGlobal();
        this.toast(editandoId ? 'Proveedor referencial actualizado' : 'Proveedor referencial creado');
      },
      error: err => this.toast(getErrorMessage(err, editandoId ? 'No se pudo actualizar el proveedor referencial' : 'No se pudo crear el proveedor referencial')),
    });
  }

  editarProveedorGlobal(proveedor: ProveedorGlobal) {
    this.proveedorGlobalEnEdicionId = proveedor.id;
    this.proveedorGlobalForm = { nombre: proveedor.nombre, esta_activo: proveedor.esta_activo };
  }

  cancelarEdicionProveedorGlobal() {
    this.proveedorGlobalEnEdicionId = null;
    this.proveedorGlobalForm = { nombre: '', esta_activo: true };
  }

  eliminarProveedorGlobal(proveedor: ProveedorGlobal) {
    const confirmado = window.confirm(
      `¿Eliminar el proveedor referencial «${proveedor.nombre}»? Solo se puede eliminar si ningún producto del catálogo común lo está usando.`,
    );
    if (!confirmado) return;
    this.busy = true;
    this.service.deleteProveedorGlobal(proveedor.id).pipe(finalize(() => this.busy = false)).subscribe({
      next: () => {
        this.proveedoresGlobales = this.proveedoresGlobales.filter(item => item.id !== proveedor.id);
        if (this.proveedorGlobalEnEdicionId === proveedor.id) this.cancelarEdicionProveedorGlobal();
        this.toast('Proveedor referencial eliminado');
      },
      error: err => this.toast(getErrorMessage(err, 'No se pudo eliminar. Si tiene productos maestros asociados, reasigne primero sus referencias.')),
    });
  }

  descargarPlantilla() {
    this.service.descargarPlantillaCatalogo().subscribe(blob => { const url = URL.createObjectURL(blob); const a = document.createElement('a'); a.href = url; a.download = 'plantilla_catalogo_comun.xlsx'; a.click(); URL.revokeObjectURL(url); });
  }

  descargarPlantillaCategorias() {
    this.service.descargarPlantillaCategoriasGlobales().subscribe(blob => { const url = URL.createObjectURL(blob); const a = document.createElement('a'); a.href = url; a.download = 'plantilla_categorias_globales.xlsx'; a.click(); URL.revokeObjectURL(url); });
  }

  descargarPlantillaProveedores() {
    this.service.descargarPlantillaProveedoresGlobales().subscribe(blob => { const url = URL.createObjectURL(blob); const a = document.createElement('a'); a.href = url; a.download = 'plantilla_proveedores_globales.xlsx'; a.click(); URL.revokeObjectURL(url); });
  }

  exportarCategorias() {
    this.service.exportarCategoriasGlobales().subscribe(blob => this.descargarBlob(blob, 'categorias_globales.xlsx'));
  }

  exportarProveedores() {
    this.service.exportarProveedoresGlobales().subscribe(blob => this.descargarBlob(blob, 'proveedores_globales.xlsx'));
  }

  exportarProductos() {
    this.service.exportarCatalogoProductos().subscribe(blob => this.descargarBlob(blob, 'catalogo_productos.xlsx'));
  }

  private descargarBlob(blob: Blob, nombre: string) {
    const url = URL.createObjectURL(blob); const a = document.createElement('a'); a.href = url; a.download = nombre; a.click(); URL.revokeObjectURL(url);
  }

  importarCategorias(event: Event) {
    const input = event.target as HTMLInputElement; const file = input.files?.[0]; if (!file) return;
    this.busy = true;
    this.service.importarCategoriasGlobales(file).pipe(finalize(() => { this.busy = false; input.value = ''; })).subscribe({
      next: r => { this.toast(`${r.creadas} creadas, ${r.actualizadas} actualizadas${r.total_errores ? `, ${r.total_errores} errores` : ''}`); this.cargar(); },
      error: e => this.toast(getErrorMessage(e, 'No se pudo importar la clasificación global')),
    });
  }

  importarProveedores(event: Event) {
    const input = event.target as HTMLInputElement; const file = input.files?.[0]; if (!file) return;
    this.busy = true;
    this.service.importarProveedoresGlobales(file).pipe(finalize(() => { this.busy = false; input.value = ''; })).subscribe({
      next: r => { this.toast(`${r.creados} creados, ${r.actualizados} actualizados${r.total_errores ? `, ${r.total_errores} errores` : ''}`); this.cargar(); },
      error: e => this.toast(getErrorMessage(e, 'No se pudo importar los proveedores referenciales')),
    });
  }

  sincronizarTiendas() {
    this.busy = true;
    this.service.sincronizarCategoriasGlobales().pipe(finalize(() => this.busy = false)).subscribe({
      next: r => { this.toast(`${r.asignados} productos revisados, ${r.categorias_locales_creadas} categorías locales creadas${r.excepciones ? `, ${r.excepciones} excepciones` : ''}`); this.cargar(); },
      error: e => this.toast(getErrorMessage(e, 'No se pudo sincronizar las tiendas')),
    });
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
    this.procesarImagen(file);
    input.value = '';
  }

  private procesarImagen(file: File) {
    const reader = new FileReader(); reader.onload = () => this.form.imagen_url = String(reader.result); reader.readAsDataURL(file);
    this.imagenPendiente = file;
    if (this.editando) this.service.uploadCatalogoImagen(this.editando.id, file).subscribe({ next: r => this.form.imagen_url = r.imagen_url, error: e => this.toast(getErrorMessage(e, 'No se pudo subir la imagen')) });
  }

  async abrirCamaraImagen() {
    if (!navigator.mediaDevices?.getUserMedia) { this.toast('Este navegador no permite usar la cámara'); return; }
    try {
      this.camaraStream = await navigator.mediaDevices.getUserMedia({ video: { facingMode: { ideal: 'environment' }, width: { ideal: 1280 }, height: { ideal: 720 } }, audio: false });
      this.camaraImagenAbierta = true;
      setTimeout(() => { if (this.catalogCameraVideo) { this.catalogCameraVideo.nativeElement.srcObject = this.camaraStream; this.catalogCameraVideo.nativeElement.play().catch(() => undefined); } });
    } catch { this.toast('No se pudo acceder a la cámara. Verifica el permiso del navegador'); }
  }

  capturarImagen() {
    const video = this.catalogCameraVideo?.nativeElement;
    if (!video || !video.videoWidth) { this.toast('La cámara todavía no está lista'); return; }
    const canvas = document.createElement('canvas');
    canvas.width = video.videoWidth; canvas.height = video.videoHeight;
    canvas.getContext('2d')?.drawImage(video, 0, 0, canvas.width, canvas.height);
    canvas.toBlob(blob => { if (blob) { this.procesarImagen(new File([blob], `catalogo-${Date.now()}.jpg`, { type: 'image/jpeg' })); this.cerrarCamaraImagen(); } }, 'image/jpeg', 0.9);
  }

  cerrarCamaraImagen() {
    this.camaraStream?.getTracks().forEach(track => track.stop());
    this.camaraStream = null;
    this.camaraImagenAbierta = false;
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
    return { codigo: '', nombre: '', marca: '', proveedor_global_id: null, descripcion: '', codigo_barras_global: '', imagen_url: '', estado: 'pendiente' };
  }

  private toast(message: string) { this.snack.open(message, 'Cerrar', { duration: 4000 }); }
}
