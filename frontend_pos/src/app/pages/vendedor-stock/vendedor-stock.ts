import { Component, OnDestroy, computed, inject, signal } from '@angular/core';
import { CommonModule } from '@angular/common';
import { FormsModule } from '@angular/forms';
import { MatIconModule } from '@angular/material/icon';
import { MatButtonModule } from '@angular/material/button';
import { MatTooltipModule } from '@angular/material/tooltip';
import { InventarioService, Almacen, Categoria } from '../../services/inventario.service';
import { WebSocketService } from '../../services/websocket.service';
import { Subscription } from 'rxjs';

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
  producto_esta_activo: boolean;
}

@Component({
  selector: 'app-vendedor-stock',
  standalone: true,
  imports: [CommonModule, FormsModule, MatIconModule, MatButtonModule, MatTooltipModule],
  template: `
    <section class="inv-page">
      <header class="page-header">
        <div class="header-left">
          <div class="header-icon"><mat-icon>inventory_2</mat-icon></div>
          <div>
            <h1 class="page-title">Stock disponible</h1>
            <p class="page-sub">Consulta existencias por almacén antes de vender o solicitar reposición.</p>
          </div>
        </div>
        <div class="header-actions">
          <button class="btn-primary" type="button" matTooltip="Actualizar" (click)="cargar()">
            <mat-icon>refresh</mat-icon>
            Actualizar
          </button>
        </div>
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

      <div class="main-card filters-card">
        <label class="search-field">
          <span>Buscar producto</span>
          <div class="search-box">
            <mat-icon>search</mat-icon>
            <input class="search-input" [ngModel]="busqueda()" (ngModelChange)="busqueda.set($event)" placeholder="Código, barras, nombre o almacén">
          </div>
        </label>
        <label>
          <span>Almacén</span>
          <select class="form-input" [ngModel]="almacenFiltro()" (ngModelChange)="almacenFiltro.set($event)">
            <option value="todos">Todos</option>
            <option *ngFor="let a of almacenes()" [value]="a.id">{{ a.nombre }}</option>
          </select>
        </label>
        <label>
          <span>Categoría</span>
          <select class="form-input" [ngModel]="categoriaFiltro()" (ngModelChange)="categoriaFiltro.set($event)">
            <option value="todas">Todas</option>
            <option *ngFor="let c of categorias()" [value]="c.id">{{ c.nombre }}</option>
          </select>
        </label>
        <button class="btn-secondary" type="button" (click)="limpiarFiltros()">
          <mat-icon>filter_alt_off</mat-icon>
          Limpiar
        </button>
      </div>

      <div class="notice">
        <mat-icon>visibility</mat-icon>
        Esta vista es solo de consulta. Para ajustes, entradas o transferencias usa Órdenes Inventario.
      </div>

      <div class="main-card">
        <div class="toolbar">
          <div class="toolbar-left">
            <strong>Existencias</strong>
          </div>
          <div class="toolbar-right">
            <span class="result-count">{{ stockFiltrado().length }} resultados</span>
          </div>
        </div>

        <div class="table-wrap">
          <table class="data-table mobile-cards">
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
                      <small *ngIf="!s.producto_esta_activo">Producto inactivo · stock para regularizar</small>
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
    :host{--red:var(--ds-red,#FD7B41);--red-dim:var(--ds-red-dim,rgba(253, 123, 65, 0.12));--border:var(--ds-border,#34383C);--bg:var(--ds-bg,#14171A);--white:var(--ds-white,#23262A);--text:var(--ds-text,#F7F7F6);--text2:var(--ds-text2,#B8B9BA);--muted:var(--ds-muted,#8D9093);--surface:var(--ds-surface,#1B1E21);--radius:var(--ds-radius,10px);display:block}.inv-page{width:100%;min-height:100%;padding:0 0 32px;background:var(--bg);color:var(--text);font-family:var(--font-sans)}.page-header{display:flex;align-items:center;justify-content:space-between;gap:12px;flex-wrap:wrap;padding:22px 24px 18px}.header-left{display:flex;align-items:center;gap:12px;min-width:0}.header-icon{width:40px;height:40px;border-radius:10px;background:var(--red-dim);display:flex;align-items:center;justify-content:center;flex-shrink:0}.header-icon mat-icon{color:var(--red);font-size:22px;width:22px;height:22px}.page-title{margin:0;color:var(--text);font-size:1.4rem;font-weight:700;letter-spacing:-.02em;line-height:1.15}.page-sub{margin:2px 0 0;color:var(--muted);font-size:.8rem}.header-actions{display:flex;gap:8px;align-items:center;flex-wrap:wrap}.btn-primary{height:40px;border:0;border-radius:8px;padding:0 18px;display:inline-flex;align-items:center;justify-content:center;gap:6px;background:var(--red);color:#fff;font-size:.875rem;font-weight:600;cursor:pointer;white-space:nowrap}.btn-secondary{height:40px;border:1.5px solid var(--border);border-radius:8px;padding:0 14px;display:inline-flex;align-items:center;justify-content:center;gap:6px;background:var(--white);color:var(--text2);font-size:.875rem;font-weight:600;cursor:pointer;white-space:nowrap}.main-card{background:var(--white);border:1px solid var(--border);border-radius:var(--radius);margin:0 24px 14px;overflow:hidden;box-shadow:none}.kpi-grid{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:12px;margin:0 24px 14px}.kpi{background:var(--white);border:1px solid var(--border);border-radius:var(--radius);padding:14px 16px;display:flex;align-items:center;gap:12px;box-shadow:none}.kpi mat-icon{color:var(--text2)}.kpi span{color:var(--muted);font-size:.8rem}.kpi strong{display:block;color:var(--text);font-size:1.3rem;line-height:1.1}.kpi.warn mat-icon{color:var(--fu-warning)}.kpi.danger mat-icon{color:var(--fu-danger)}.filters-card{display:grid;grid-template-columns:minmax(260px,2fr) minmax(160px,1fr) minmax(160px,1fr) auto;gap:12px;align-items:end;padding:12px 16px}label{display:grid;gap:6px;color:var(--text2);font-weight:700;font-size:.82rem}.search-box{display:flex;align-items:center;gap:6px;background:var(--surface);border:1.5px solid var(--border);border-radius:8px;padding:0 10px;height:40px}.search-input{border:0;background:transparent;outline:0;font-size:.875rem;color:var(--text2);min-width:0;flex:1}.form-input{width:100%;height:40px;border:1.5px solid var(--border);border-radius:8px;padding:0 10px;background:var(--surface);color:var(--text2)}.notice{display:flex;align-items:center;gap:8px;background:var(--surface);border:1px dashed var(--fu-border-hover);border-radius:var(--radius);padding:12px 14px;color:var(--text2);margin:0 24px 14px}.toolbar{display:flex;justify-content:space-between;align-items:center;gap:12px;padding:10px 16px;border-bottom:1px solid var(--border);background:var(--white);flex-wrap:wrap}.toolbar-left,.toolbar-right{display:flex;align-items:center;gap:8px}.toolbar strong{font-size:.95rem;color:var(--text)}.result-count{font-size:.8rem;font-weight:600;color:var(--muted);white-space:nowrap}.table-wrap{overflow-x:auto;-webkit-overflow-scrolling:touch}.data-table{width:100%;border-collapse:collapse}.data-table th{text-align:left;padding:10px 14px;font-size:.7rem;font-weight:700;color:var(--muted);text-transform:uppercase;letter-spacing:.08em;background:var(--surface);border-bottom:1px solid var(--border);white-space:nowrap}.data-table td{padding:10px 14px;font-size:.875rem;color:var(--text2);border-bottom:1px solid var(--border);vertical-align:middle}.data-table tr:hover td{background:var(--surface)}small{display:block;color:var(--muted);margin-top:3px}.num{font-variant-numeric:tabular-nums;font-weight:700}.muted{color:var(--muted)}.product-cell{display:flex;align-items:center;gap:10px}.thumb{width:42px;height:42px;border-radius:10px;overflow:hidden;background:var(--surface);display:grid;place-items:center;flex:none}.thumb img{width:100%;height:100%;object-fit:cover}.status{display:inline-flex;padding:3px 10px;border-radius:20px;font-weight:600;font-size:.72rem}.status.ok{color:var(--red);background:var(--red-dim)}.status.warn{color:var(--fu-warning);background:var(--fu-warning-soft)}.status.danger{color:var(--fu-danger);background:var(--fu-danger-soft)}.empty{display:grid;place-items:center;gap:8px;padding:36px;color:var(--muted);text-align:center}@media(max-width:900px){.page-header{padding:18px 12px 14px}.header-actions{width:100%}.header-actions>*{flex:1 1 100%}.kpi-grid{grid-template-columns:1fr;margin-left:12px;margin-right:12px}.main-card,.notice{margin-left:12px;margin-right:12px}.filters-card{grid-template-columns:1fr}.btn-secondary{width:100%}.table-wrap{overflow:visible}.mobile-cards thead{display:none}.mobile-cards tbody,.mobile-cards tr,.mobile-cards td{display:block;width:100%;box-sizing:border-box}.mobile-cards tbody{display:grid;gap:12px;padding:12px}.mobile-cards tr{background:var(--white);border:1px solid var(--border);border-left:5px solid var(--red);border-radius:12px;padding:12px}.mobile-cards td{display:grid;grid-template-columns:110px 1fr;gap:10px;align-items:start;padding:8px 0!important;border:0!important;text-align:left}.mobile-cards td::before{content:attr(data-label);font-size:.72rem;font-weight:700;text-transform:uppercase;letter-spacing:.05em;color:var(--muted)}.mobile-cards td[data-label="Producto"]{display:block}.mobile-cards td[data-label="Producto"]::before{display:none}}@media(max-width:640px){.page-header{align-items:flex-start;padding:14px 12px 12px}.header-left{align-items:flex-start}.header-icon{width:38px;height:38px}.page-title{font-size:1.28rem}.search-input,.form-input{font-size:16px}.notice{align-items:flex-start}.mobile-cards td{grid-template-columns:1fr;gap:4px}.main-card,.notice,.kpi-grid{margin-left:8px;margin-right:8px}.mobile-cards tbody{padding:8px}}
  `]
})
export class VendedorStock implements OnDestroy {
  private inventarioService = inject(InventarioService);
  private ws = inject(WebSocketService);

  stock = signal<StockVista[]>([]);
  almacenes = signal<Almacen[]>([]);
  categorias = signal<Categoria[]>([]);
  loading = signal(false);
  busqueda = signal('');
  almacenFiltro = signal('todos');
  categoriaFiltro = signal('todas');
  private wsSubs: Subscription[] = [];
  private refreshTimer: ReturnType<typeof setTimeout> | null = null;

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
    this.cargarFiltros();
    this.wsSubs = [
      this.ws.on('stock_actualizado').subscribe(() => this.refreshLive()),
      this.ws.on('venta_creada').subscribe(() => this.refreshLive()),
      this.ws.on('venta_anulada').subscribe(() => this.refreshLive()),
      this.ws.on('devolucion_creada').subscribe(() => this.refreshLive()),
      this.ws.on('devolucion_anulada').subscribe(() => this.refreshLive()),
      this.ws.on('producto_creado').subscribe(() => this.refreshCatalogoLive()),
      this.ws.on('producto_actualizado').subscribe(() => this.refreshCatalogoLive()),
      this.ws.on('producto_eliminado').subscribe(() => this.refreshCatalogoLive()),
      this.ws.on('productos_importados').subscribe(() => this.refreshCatalogoLive()),
      this.ws.on('productos_estado_actualizado').subscribe(() => this.refreshCatalogoLive()),
      this.ws.on('categoria_creada').subscribe(() => this.refreshCatalogoLive()),
      this.ws.on('categoria_actualizada').subscribe(() => this.refreshCatalogoLive()),
      this.ws.on('categoria_eliminada').subscribe(() => this.refreshCatalogoLive()),
      this.ws.on('almacen_creado').subscribe(() => this.refreshCatalogoLive()),
      this.ws.on('almacen_actualizado').subscribe(() => this.refreshCatalogoLive()),
      this.ws.on('almacen_eliminado').subscribe(() => this.refreshCatalogoLive()),
      this.ws.on('precios_actualizados').subscribe(() => this.refreshCatalogoLive()),
      this.ws.on('precio_actualizado').subscribe(() => this.refreshCatalogoLive()),
      this.ws.on('catalogo_actualizado').subscribe(() => this.refreshCatalogoLive()),
    ];
  }

  ngOnDestroy() {
    this.wsSubs.forEach(s => s.unsubscribe());
    if (this.refreshTimer) clearTimeout(this.refreshTimer);
  }

  private refreshLive() {
    if (this.refreshTimer) clearTimeout(this.refreshTimer);
    this.refreshTimer = setTimeout(() => this.cargar(), 500);
  }

  private refreshCatalogoLive() {
    if (this.refreshTimer) clearTimeout(this.refreshTimer);
    this.refreshTimer = setTimeout(() => {
      this.cargar();
      this.cargarFiltros();
    }, 500);
  }

  private cargarFiltros() {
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
          producto_esta_activo: s.producto_esta_activo !== false,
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
