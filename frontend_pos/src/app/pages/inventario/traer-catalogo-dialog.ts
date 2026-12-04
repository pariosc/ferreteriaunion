import { Component, OnInit, computed, signal } from '@angular/core';
import { CommonModule } from '@angular/common';
import { FormsModule } from '@angular/forms';
import { MatDialogModule, MatDialogRef } from '@angular/material/dialog';
import { MatButtonModule } from '@angular/material/button';
import { MatIconModule } from '@angular/material/icon';
import { MatSnackBar, MatSnackBarModule } from '@angular/material/snack-bar';
import { finalize } from 'rxjs/operators';
import { CategoriaGlobal, CatalogoProductoResumen, InventarioService } from '../../services/inventario.service';
import { getErrorMessage } from '../../utils/http-error';

@Component({
  selector: 'app-traer-catalogo-dialog',
  standalone: true,
  imports: [CommonModule, FormsModule, MatDialogModule, MatButtonModule, MatIconModule, MatSnackBarModule],
  template: `
    <h2 mat-dialog-title>Traer del catálogo común</h2>
    <mat-dialog-content>
      <p class="hint">Se crean como productos <strong>activos</strong> en tu inventario, con presentación base lista: completá precio y costo cuando puedas. Descartar solo los oculta de esta lista, no crea nada.</p>

      <div class="toolbar">
        <input class="search" type="text" placeholder="Buscar por nombre, marca, código o proveedor..."
               [ngModel]="busqueda()" (ngModelChange)="onBuscar($event)">
        <button mat-button type="button" (click)="verDescartados.set(!verDescartados())">
          <mat-icon>{{ verDescartados() ? 'visibility' : 'visibility_off' }}</mat-icon>
          {{ verDescartados() ? 'Ver disponibles' : 'Ver descartados (' + descartados().length + ')' }}
        </button>
      </div>

      <div class="toolbar" *ngIf="!verDescartados()">
        <select class="select-filtro" [ngModel]="filtroProveedor()" (ngModelChange)="onFiltroProveedor($event)">
          <option value="">Todos los proveedores</option>
          <option *ngFor="let p of proveedoresGlobales()" [value]="p.id">{{ p.nombre }}</option>
        </select>
        <select class="select-filtro" [ngModel]="filtroCategoria()" (ngModelChange)="onFiltroCategoria($event)">
          <option value="">Todas las categorías</option>
          <option *ngFor="let c of categoriasGlobales()" [value]="c.id">{{ categoriaLabel(c) }}</option>
        </select>
        <label class="seleccionar-todo">
          <input type="checkbox" [checked]="todoFiltradoSeleccionado()" (change)="toggleSeleccionarTodo()">
          Seleccionar página ({{ disponibles().length }})
        </label>
      </div>

      <div class="empty" *ngIf="cargando()">Cargando...</div>

      <ng-container *ngIf="!verDescartados()">
        <div class="lista" *ngIf="!cargando() && disponibles().length; else vacioDisponibles">
          <label class="fila" *ngFor="let item of disponibles()">
            <input type="checkbox" [checked]="seleccionados().has(item.id)" (change)="toggleSeleccion(item.id)">
            <span class="nombre">{{ item.nombre }}</span>
            <span class="detalle">{{ item.marca || 'Sin marca' }}<ng-container *ngIf="item.proveedor_global_nombre"> · {{ item.proveedor_global_nombre }}</ng-container><ng-container *ngIf="item.categoria_global_nombre"> · {{ item.categoria_global_nombre }}</ng-container></span>
            <button mat-icon-button type="button" matTooltip="No me interesa" (click)="descartarUno(item)">
              <mat-icon>close</mat-icon>
            </button>
          </label>
        </div>
        <ng-template #vacioDisponibles>
          <p class="empty" *ngIf="!cargando()">No hay productos del catálogo común pendientes de traer.</p>
        </ng-template>
        <div class="pager" *ngIf="totalDisponibles() > 0 && !cargando()">
          <span>Mostrando {{ desde() }}–{{ hasta() }} de {{ totalDisponibles() }}</span>
          <div class="pager-controls">
            <button mat-button type="button" [disabled]="pagina() <= 1" (click)="cambiarPagina(-1)">
              <mat-icon>chevron_left</mat-icon> Anterior
            </button>
            <span>Página {{ pagina() }} de {{ totalPaginas() }}</span>
            <button mat-button type="button" [disabled]="pagina() >= totalPaginas()" (click)="cambiarPagina(1)">
              Siguiente <mat-icon>chevron_right</mat-icon>
            </button>
          </div>
        </div>
      </ng-container>

      <ng-container *ngIf="verDescartados()">
        <div class="lista" *ngIf="descartados().length; else vacioDescartados">
          <div class="fila" *ngFor="let item of descartados()">
            <span class="nombre">{{ item.nombre }}</span>
            <span class="detalle">{{ item.marca || 'Sin marca' }}</span>
            <button mat-button type="button" (click)="deshacerDescarte(item)">Deshacer</button>
          </div>
        </div>
        <ng-template #vacioDescartados>
          <p class="empty">No descartaste ningún producto todavía.</p>
        </ng-template>
      </ng-container>
    </mat-dialog-content>
    <mat-dialog-actions align="end">
      <button mat-button mat-dialog-close [disabled]="procesando()">Cerrar</button>
      <button mat-raised-button color="primary" [disabled]="!seleccionados().size || procesando()" (click)="traerSeleccionados()">
        <mat-icon>download_done</mat-icon> Traer seleccionados ({{ seleccionados().size }})
      </button>
    </mat-dialog-actions>
  `,
  styles: [`
    .hint { margin: 0 0 14px; color: var(--fu-text-muted); font-size: 13px; }
    .toolbar { display: flex; gap: 10px; align-items: center; margin-bottom: 12px; flex-wrap: wrap; }
    .search { flex: 1; min-width: 0; padding: 8px 12px; border: 1px solid var(--fu-border); border-radius: 8px; background: var(--fu-surface-1); color: var(--fu-text-primary); }
    .select-filtro { flex: 1 1 180px; min-width: 160px; padding: 8px 10px; border: 1px solid var(--fu-border); border-radius: 8px; background: var(--fu-surface-1); color: var(--fu-text-primary); }
    .seleccionar-todo { display: flex; align-items: center; gap: 6px; font-size: 13px; color: var(--fu-text-secondary); white-space: nowrap; }
    .lista { display: flex; flex-direction: column; gap: 4px; max-height: 50vh; overflow: auto; }
    .fila { display: flex; align-items: center; gap: 10px; padding: 8px 10px; border-radius: 8px; }
    .fila:hover { background: var(--fu-surface-2); }
    .nombre { font-weight: 600; }
    .detalle { color: var(--fu-text-muted); font-size: 12px; flex: 1; }
    .empty { color: var(--fu-text-muted); text-align: center; padding: 24px 0; }
    .pager { display: flex; justify-content: space-between; align-items: center; gap: 12px; flex-wrap: wrap; padding: 10px 0 2px; color: var(--fu-text-muted); font-size: 12px; }
    .pager-controls { display: flex; align-items: center; gap: 6px; }
  `],
})
export class TraerCatalogoDialog implements OnInit {
  private readonly PAGE_SIZE = 100;
  disponibles = signal<CatalogoProductoResumen[]>([]);
  descartados = signal<{ catalogo_producto_id: string; nombre: string; marca?: string | null }[]>([]);
  seleccionados = signal<Set<string>>(new Set());
  categoriasGlobales = signal<CategoriaGlobal[]>([]);
  proveedoresGlobales = signal<{ id: string; nombre: string; esta_activo: boolean }[]>([]);
  busqueda = signal('');
  filtroProveedor = signal('');
  filtroCategoria = signal('');
  pagina = signal(1);
  totalDisponibles = signal(0);
  verDescartados = signal(false);
  cargando = signal(false);
  procesando = signal(false);
  private buscarTimeout: ReturnType<typeof setTimeout> | null = null;
  private cargaId = 0;
  totalPaginas = computed(() => Math.max(1, Math.ceil(this.totalDisponibles() / this.PAGE_SIZE)));
  desde = computed(() => this.totalDisponibles() === 0 ? 0 : (this.pagina() - 1) * this.PAGE_SIZE + 1);
  hasta = computed(() => Math.min(this.pagina() * this.PAGE_SIZE, this.totalDisponibles()));

  todoFiltradoSeleccionado = computed(() => {
    const rows = this.disponibles();
    return rows.length > 0 && rows.every(item => this.seleccionados().has(item.id));
  });

  constructor(
    private dialogRef: MatDialogRef<TraerCatalogoDialog>,
    private inventarioService: InventarioService,
    private snack: MatSnackBar,
  ) {}

  ngOnInit() {
    this.cargar();
    this.cargarDescartados();
    this.inventarioService.getCategoriasGlobales().subscribe({
      next: rows => this.categoriasGlobales.set(rows || []),
      error: () => this.categoriasGlobales.set([]),
    });
    this.inventarioService.getProveedoresGlobales().subscribe({
      next: rows => this.proveedoresGlobales.set(rows || []),
      error: () => this.proveedoresGlobales.set([]),
    });
  }

  onBuscar(valor: string) {
    this.busqueda.set(valor);
    this.pagina.set(1);
    if (this.buscarTimeout) clearTimeout(this.buscarTimeout);
    this.buscarTimeout = setTimeout(() => this.cargar(), 300);
  }

  onFiltroProveedor(id: string) {
    this.filtroProveedor.set(id);
    this.pagina.set(1);
    this.cargar();
  }

  onFiltroCategoria(id: string) {
    this.filtroCategoria.set(id);
    this.pagina.set(1);
    this.cargar();
  }

  categoriaLabel(categoria: CategoriaGlobal): string {
    const padre = categoria.padre_id ? this.categoriasGlobales().find(item => item.id === categoria.padre_id) : null;
    return padre ? `${padre.nombre} / ${categoria.nombre}` : categoria.nombre;
  }

  cambiarPagina(delta: number) {
    const nueva = this.pagina() + delta;
    if (nueva < 1 || nueva > this.totalPaginas()) return;
    this.pagina.set(nueva);
    this.cargar();
  }

  cargar() {
    const cargaId = ++this.cargaId;
    this.cargando.set(true);
    const paginaSolicitada = this.pagina();
    this.inventarioService.getCatalogoDisponiblesParaTraer({
      q: this.busqueda(),
      skip: (paginaSolicitada - 1) * this.PAGE_SIZE,
      limit: this.PAGE_SIZE,
      proveedorGlobalId: this.filtroProveedor(),
      categoriaGlobalId: this.filtroCategoria(),
    }).pipe(finalize(() => {
      if (cargaId === this.cargaId) this.cargando.set(false);
    })).subscribe({
      next: response => {
        if (cargaId !== this.cargaId) return;
        this.disponibles.set(response.items || []);
        this.totalDisponibles.set(response.total || 0);
        if (this.pagina() > this.totalPaginas()) {
          this.pagina.set(this.totalPaginas());
          this.cargar();
        }
      },
      error: err => {
        if (cargaId === this.cargaId) this.toast(getErrorMessage(err, 'No se pudo cargar el catálogo común'));
      },
    });
  }

  cargarDescartados() {
    this.inventarioService.getCatalogoDescartados().subscribe({
      next: rows => this.descartados.set(rows || []),
      error: () => undefined,
    });
  }

  toggleSeleccion(id: string) {
    const actuales = new Set(this.seleccionados());
    if (actuales.has(id)) actuales.delete(id);
    else if (actuales.size >= 500) {
      this.toast('Puedes traer hasta 500 productos por operación. Trae los seleccionados y continúa con la siguiente página.');
      return;
    } else actuales.add(id);
    this.seleccionados.set(actuales);
  }

  toggleSeleccionarTodo() {
    const filtrados = this.disponibles();
    const actuales = new Set(this.seleccionados());
    if (this.todoFiltradoSeleccionado()) {
      filtrados.forEach(item => actuales.delete(item.id));
    } else {
      const nuevos = filtrados.filter(item => !actuales.has(item.id));
      if (actuales.size + nuevos.length > 500) {
        this.toast('Puedes traer hasta 500 productos por operación. Trae los seleccionados y continúa con la siguiente página.');
        return;
      }
      filtrados.forEach(item => actuales.add(item.id));
    }
    this.seleccionados.set(actuales);
  }

  traerSeleccionados() {
    const ids = Array.from(this.seleccionados());
    if (!ids.length) return;
    this.procesando.set(true);
    this.inventarioService.traerCatalogoProductos(ids).pipe(finalize(() => this.procesando.set(false))).subscribe({
      next: r => {
        this.toast(`${r.creados} producto(s) traído(s) y activado(s)${r.omitidos ? `, ${r.omitidos} ya existían` : ''}`);
        this.seleccionados.set(new Set());
        this.pagina.set(1);
        this.cargar();
      },
      error: err => this.toast(getErrorMessage(err, 'No se pudo traer del catálogo común')),
    });
  }

  descartarUno(item: CatalogoProductoResumen) {
    this.inventarioService.descartarCatalogoProductos([item.id]).subscribe({
      next: () => { this.cargarDescartados(); this.cargar(); },
      error: err => this.toast(getErrorMessage(err, 'No se pudo descartar')),
    });
  }

  deshacerDescarte(item: { catalogo_producto_id: string }) {
    this.inventarioService.deshacerDescarteCatalogoProducto(item.catalogo_producto_id).subscribe({
      next: () => { this.cargarDescartados(); this.cargar(); },
      error: err => this.toast(getErrorMessage(err, 'No se pudo deshacer el descarte')),
    });
  }

  private toast(message: string) { this.snack.open(message, 'Cerrar', { duration: 4000 }); }
}
