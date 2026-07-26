import { Component, computed, inject, signal } from '@angular/core';
import { CommonModule } from '@angular/common';
import { FormsModule } from '@angular/forms';
import { MatIconModule } from '@angular/material/icon';
import { MatButtonModule } from '@angular/material/button';
import { MatTooltipModule } from '@angular/material/tooltip';
import { InventarioService, Almacen, Categoria } from '../../services/inventario.service';

interface StockVista {
  producto_id: string;
  producto: string;
  codigo: string;
  codigo_barras?: string;
  almacen_id: string;
  almacen: string;
  sucursal: string;
  cantidad: number;
  stock_minimo: number;
  unidad: string;
  precio_venta: number;
  imagen_url?: string;
  categoria_id?: string;
}

@Component({
  selector: 'app-vendedor-stock',
  standalone: true,
  imports: [CommonModule, FormsModule, MatIconModule, MatButtonModule, MatTooltipModule],
  template: `
    <section class="stock-page">
      <header class="hero">
        <div>
          <span class="eyebrow">Consulta vendedor</span>
          <h1>Stock disponible</h1>
          <p>Consulta existencias por almacén antes de vender o solicitar reposición.</p>
        </div>
        <button class="refresh" type="button" matTooltip="Actualizar" (click)="cargar()">
          <mat-icon>refresh</mat-icon>
          Actualizar
        </button>
      </header>

      <div class="kpi-grid">
        <article class="kpi">
          <mat-icon>inventory_2</mat-icon>
          <span>Total productos</span>
          <strong>{{ stockFiltrado().length }}</strong>
        </article>
        <article class="kpi warn">
          <mat-icon>warning</mat-icon>
          <span>Stock bajo</span>
          <strong>{{ criticos() }}</strong>
        </article>
        <article class="kpi danger">
          <mat-icon>remove_shopping_cart</mat-icon>
          <span>Agotados</span>
          <strong>{{ agotados() }}</strong>
        </article>
      </div>

      <div class="filters-card">
        <label>
          Buscar producto
          <div class="input-icon">
            <mat-icon>search</mat-icon>
            <input [ngModel]="busqueda()" (ngModelChange)="busqueda.set($event)" placeholder="Código, barras, nombre o almacén">
          </div>
        </label>
        <label>
          Almacén
          <select [ngModel]="almacenFiltro()" (ngModelChange)="almacenFiltro.set($event)">
            <option value="todos">Todos</option>
            <option *ngFor="let a of almacenes()" [value]="a.id">{{ a.nombre }}</option>
          </select>
        </label>
        <label>
          Categoría
          <select [ngModel]="categoriaFiltro()" (ngModelChange)="categoriaFiltro.set($event)">
            <option value="todas">Todas</option>
            <option *ngFor="let c of categorias()" [value]="c.id">{{ c.nombre }}</option>
          </select>
        </label>
        <button class="clear" type="button" (click)="limpiarFiltros()">
          <mat-icon>filter_alt_off</mat-icon>
          Limpiar
        </button>
      </div>

      <div class="notice">
        <mat-icon>visibility</mat-icon>
        Esta vista es solo de consulta. Para ajustes, entradas o transferencias usa Órdenes Inventario.
      </div>

      <div class="table-card">
        <div class="table-head">
          <h2>Existencias</h2>
          <span>{{ stockFiltrado().length }} resultados</span>
        </div>

        <div class="table-wrap">
          <table>
            <thead>
              <tr>
                <th>Producto</th>
                <th>Almacén</th>
                <th>Stock</th>
                <th>Mínimo</th>
                <th>Precio venta</th>
                <th>Estado</th>
              </tr>
            </thead>
            <tbody>
              <tr *ngFor="let s of stockFiltrado()">
                <td data-label="Producto">
                  <div class="product-cell">
                    <div class="thumb" *ngIf="s.imagen_url; else noImg">
                      <img [src]="s.imagen_url" [alt]="s.producto">
                    </div>
                    <ng-template #noImg><div class="thumb fallback"><mat-icon>palette</mat-icon></div></ng-template>
                    <div>
                      <strong>{{ s.producto }}</strong>
                      <small>{{ s.codigo }}</small>
                    </div>
                  </div>
                </td>
                <td data-label="Almacén">
                  <strong>{{ s.almacen }}</strong>
                  <small>{{ s.sucursal }}</small>
                </td>
                <td data-label="Stock" class="num">{{ s.cantidad | number:'1.0-3' }} {{ s.unidad }}</td>
                <td data-label="Mínimo" class="num muted">{{ s.stock_minimo | number:'1.0-3' }}</td>
                <td data-label="Precio" class="num">Bs {{ s.precio_venta | number:'1.2-2' }}</td>
                <td data-label="Estado">
                  <span class="status" [class.ok]="estado(s)==='ok'" [class.warn]="estado(s)==='bajo'" [class.danger]="estado(s)==='agotado'">
                    {{ estadoLabel(s) }}
                  </span>
                </td>
              </tr>
            </tbody>
          </table>
        </div>

        <div class="empty" *ngIf="!loading() && stockFiltrado().length === 0">
          <mat-icon>inventory</mat-icon>
          <strong>No hay stock para los filtros seleccionados</strong>
        </div>
        <div class="empty" *ngIf="loading()">
          <mat-icon>hourglass_top</mat-icon>
          <strong>Cargando stock...</strong>
        </div>
      </div>
    </section>
  `,
  styles: [`
    .stock-page { max-width: 1500px; margin: 0 auto; color: #111827; }
    .hero { display: flex; justify-content: space-between; gap: 16px; align-items: center; margin-bottom: 18px; padding: 22px; border-radius: 22px; color: #fff; background: linear-gradient(135deg, #374151, #6B7280); box-shadow: 0 18px 38px rgba(31, 41, 55, .18); }
    .eyebrow { text-transform: uppercase; font-size: .72rem; letter-spacing: .12em; opacity: .8; }
    h1 { margin: 4px 0; font-size: clamp(1.8rem, 4vw, 3rem); }
    p { margin: 0; opacity: .88; }
    .refresh, .clear { border: 0; border-radius: 14px; padding: 11px 14px; display: inline-flex; align-items: center; gap: 8px; cursor: pointer; font-weight: 700; }
    .refresh { background: #fff; color: #374151; }
    .kpi-grid { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 14px; margin-bottom: 16px; }
    .kpi { background: #fff; border: 1px solid #E5E7EB; border-radius: 18px; padding: 18px; display: grid; gap: 6px; box-shadow: 0 8px 24px rgba(15, 23, 42, .06); }
    .kpi mat-icon { color: #4B5563; } .kpi span { color: #6B7280; font-size: .85rem; } .kpi strong { font-size: 1.9rem; }
    .kpi.warn mat-icon { color: #D97706; } .kpi.danger mat-icon { color: #DC2626; }
    .filters-card { display: grid; grid-template-columns: 2fr 1fr 1fr auto; gap: 12px; align-items: end; background: #fff; border: 1px solid #E5E7EB; border-radius: 18px; padding: 16px; margin-bottom: 12px; }
    label { display: grid; gap: 6px; color: #4B5563; font-weight: 700; font-size: .82rem; }
    input, select { width: 100%; border: 1px solid #D1D5DB; border-radius: 12px; padding: 11px 12px; background: #F9FAFB; color: #111827; }
    .input-icon { position: relative; } .input-icon mat-icon { position: absolute; left: 10px; top: 10px; color: #6B7280; } .input-icon input { padding-left: 40px; }
    .clear { background: #F3F4F6; color: #374151; }
    .notice { display: flex; align-items: center; gap: 8px; background: #F3F4F6; border: 1px dashed #9CA3AF; border-radius: 14px; padding: 12px 14px; color: #374151; margin-bottom: 14px; }
    .table-card { background: #fff; border: 1px solid #E5E7EB; border-radius: 20px; overflow: hidden; box-shadow: 0 12px 30px rgba(15, 23, 42, .06); }
    .table-head { display: flex; justify-content: space-between; align-items: center; padding: 16px 18px; border-bottom: 1px solid #E5E7EB; }
    .table-head h2 { margin: 0; font-size: 1.1rem; } .table-head span { color: #6B7280; }
    .table-wrap { overflow-x: auto; } table { width: 100%; border-collapse: collapse; } th, td { text-align: left; padding: 13px 16px; border-bottom: 1px solid #F3F4F6; }
    th { background: #F9FAFB; color: #6B7280; text-transform: uppercase; font-size: .72rem; letter-spacing: .06em; }
    small { display: block; color: #6B7280; margin-top: 3px; } .num { font-variant-numeric: tabular-nums; font-weight: 700; } .muted { color: #6B7280; }
    .product-cell { display: flex; align-items: center; gap: 10px; } .thumb { width: 42px; height: 42px; border-radius: 12px; overflow: hidden; background: #F3F4F6; display: grid; place-items: center; flex: none; } .thumb img { width: 100%; height: 100%; object-fit: cover; }
    .status { display: inline-flex; padding: 6px 10px; border-radius: 999px; font-weight: 800; font-size: .78rem; } .status.ok { color: #065F46; background: #D1FAE5; } .status.warn { color: #92400E; background: #FEF3C7; } .status.danger { color: #991B1B; background: #FEE2E2; }
    .empty { display: grid; place-items: center; gap: 8px; padding: 36px; color: #6B7280; }
    @media (max-width: 900px) { .hero { align-items: flex-start; flex-direction: column; } .kpi-grid, .filters-card { grid-template-columns: 1fr; } table, thead, tbody, tr, td { display: block; } thead { display: none; } tr { padding: 12px; border-bottom: 1px solid #E5E7EB; } td { border: 0; padding: 8px 0; display: flex; justify-content: space-between; gap: 14px; } td::before { content: attr(data-label); color: #6B7280; font-weight: 700; } td[data-label="Producto"] { display: block; } td[data-label="Producto"]::before { display: none; } }
  `]
})
export class VendedorStock {
  private inventarioService = inject(InventarioService);

  stock = signal<StockVista[]>([]);
  almacenes = signal<Almacen[]>([]);
  categorias = signal<Categoria[]>([]);
  loading = signal(false);
  busqueda = signal('');
  almacenFiltro = signal('todos');
  categoriaFiltro = signal('todas');

  stockFiltrado = computed(() => {
    const q = this.busqueda().toLowerCase().trim();
    return this.stock().filter(s => {
      const okSearch = !q ||
        s.producto.toLowerCase().includes(q) ||
        s.codigo.toLowerCase().includes(q) ||
        (s.codigo_barras || '').toLowerCase().includes(q) ||
        s.almacen.toLowerCase().includes(q);
      const okAlmacen = this.almacenFiltro() === 'todos' || s.almacen_id === this.almacenFiltro();
      const okCategoria = this.categoriaFiltro() === 'todas' || s.categoria_id === this.categoriaFiltro();
      return okSearch && okAlmacen && okCategoria;
    });
  });

  criticos = computed(() => this.stockFiltrado().filter(s => s.cantidad > 0 && s.cantidad <= s.stock_minimo).length);
  agotados = computed(() => this.stockFiltrado().filter(s => s.cantidad <= 0).length);

  constructor() {
    this.cargar();
    this.inventarioService.getAlmacenes().subscribe(d => this.almacenes.set(d || []));
    this.inventarioService.getCategorias().subscribe(d => this.categorias.set(d || []));
  }

  cargar() {
    this.loading.set(true);
    this.inventarioService.getStock().subscribe({
      next: data => {
        this.stock.set((data || []).map((s: any) => ({
          producto_id: s.producto_id,
          producto: s.producto || s.producto_nombre || 'Producto',
          codigo: s.codigo || s.producto_codigo || '',
          codigo_barras: s.codigo_barras || s.producto_codigo_barras || '',
          almacen_id: s.almacen_id,
          almacen: s.almacen || s.almacen_nombre || 'Almacén',
          sucursal: s.sucursal || s.sucursal_nombre || 'Sucursal',
          cantidad: Number(s.cantidad || 0),
          stock_minimo: Number(s.stock_minimo || 0),
          unidad: s.unidad || 'u',
          precio_venta: Number(s.precio_venta || 0),
          imagen_url: s.imagen_url,
          categoria_id: s.categoria_id,
        })));
        this.loading.set(false);
      },
      error: () => {
        this.stock.set([]);
        this.loading.set(false);
      }
    });
  }

  limpiarFiltros() {
    this.busqueda.set('');
    this.almacenFiltro.set('todos');
    this.categoriaFiltro.set('todas');
  }

  estado(s: StockVista): 'ok' | 'bajo' | 'agotado' {
    if (s.cantidad <= 0) return 'agotado';
    if (s.cantidad <= s.stock_minimo) return 'bajo';
    return 'ok';
  }

  estadoLabel(s: StockVista): string {
    const e = this.estado(s);
    if (e === 'agotado') return 'Agotado';
    if (e === 'bajo') return 'Stock bajo';
    return 'Disponible';
  }
}
