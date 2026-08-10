import { Component, OnDestroy, OnInit, signal, inject, Input } from '@angular/core';
import { CommonModule } from '@angular/common';
import { FormsModule } from '@angular/forms';
import { HttpClient } from '@angular/common/http';
import { MatIconModule } from '@angular/material/icon';
import { MatSnackBar, MatSnackBarModule } from '@angular/material/snack-bar';
import { getErrorMessage } from '../../utils/http-error';
import { LiveRefreshService } from '../../services/live-refresh.service';
import { Subscription } from 'rxjs';
import { AutoSelectDirective } from '../../directives/auto-select.directive';

interface ProductoPrecio {
  id: string;
  codigo: string;
  nombre: string;
  categoria_id?: string;
  categoria_nombre?: string;
  precio_compra: number;
  precio_venta: number;
  precio_venta_minimo: number | null;
  margen_minimo_porcentaje: number;
  selected: boolean;
  modificado: boolean;
}

interface Categoria {
  id: string;
  nombre: string;
}

@Component({
  selector: 'app-actualizar-precios',
  standalone: true,
  imports: [CommonModule, FormsModule, MatIconModule, MatSnackBarModule, AutoSelectDirective],
  templateUrl: './actualizar-precios.html',
  styleUrl: './actualizar-precios.scss'
})
export class ActualizarPrecios implements OnInit, OnDestroy {
  @Input() embedded = false;
  private http = inject(HttpClient);
  private snackBar = inject(MatSnackBar);
  private liveRefresh = inject(LiveRefreshService);
  private liveSub?: Subscription;

  productos = signal<ProductoPrecio[]>([]);
  categorias = signal<Categoria[]>([]);
  categoriaFiltro = signal('');
  searchTerm = signal('');
  porcentajeAumento = signal<number | null>(null);
  loading = signal(false);
  saving = signal(false);
  selectAll = signal(false);

  get productosFiltrados(): ProductoPrecio[] {
    let list = this.productos();
    const cat = this.categoriaFiltro();
    const search = this.searchTerm().toLowerCase();
    if (cat) {
      list = list.filter(p => p.categoria_id === cat);
    }
    if (search) {
      list = list.filter(p =>
        p.nombre.toLowerCase().includes(search) ||
        p.codigo.toLowerCase().includes(search)
      );
    }
    return list;
  }

  get seleccionadosCount(): number {
    return this.productos().filter(p => p.selected).length;
  }

  get modificadosCount(): number {
    return this.productos().filter(p => p.modificado).length;
  }

  ngOnInit() {
    this.cargarCategorias();
    this.cargarProductos();
    this.liveSub = this.liveRefresh.register({
      events: ['producto_creado', 'producto_actualizado', 'producto_eliminado', 'productos_importados', 'categoria_creada', 'categoria_actualizada', 'categoria_eliminada', 'precios_actualizados'],
      scopes: ['productos', 'categorias', 'precios'],
      refresh: () => {
        this.cargarCategorias();
        this.cargarProductos();
      },
    });
  }

  ngOnDestroy() {
    this.liveSub?.unsubscribe();
  }

  cargarCategorias() {
    this.http.get<Categoria[]>('/inventory/categorias').subscribe({
      next: cats => this.categorias.set(cats),
      error: () => {}
    });
  }

  cargarProductos() {
    this.loading.set(true);
    this.http.get<any[]>('/inventory/productos').subscribe({
      next: prods => {
        const mapped: ProductoPrecio[] = prods.map(p => ({
          id: p.id,
          codigo: p.codigo,
          nombre: p.nombre,
          categoria_id: p.categoria_id,
          categoria_nombre: p.categoria?.nombre || '',
          precio_compra: p.precio_compra || 0,
          precio_venta: p.precio_venta || 0,
          precio_venta_minimo: p.precio_venta_minimo ?? null,
          margen_minimo_porcentaje: p.margen_minimo_porcentaje || 0,
          selected: false,
          modificado: false,
        }));
        this.productos.set(mapped);
        this.loading.set(false);
      },
      error: err => {
        this.loading.set(false);
        this.toast(getErrorMessage(err, 'Error cargando productos'), 'error');
      }
    });
  }

  toggleSelectAll() {
    const sel = !this.selectAll();
    this.selectAll.set(sel);
    const filtrados = this.productosFiltrados;
    this.productos.update(list => list.map(p => {
      if (filtrados.find(f => f.id === p.id)) {
        return { ...p, selected: sel };
      }
      return p;
    }));
  }

  toggleProducto(p: ProductoPrecio) {
    p.selected = !p.selected;
  }

  onPrecioChange(p: ProductoPrecio) {
    p.modificado = true;
  }

  trackById(_index: number, item: ProductoPrecio): string {
    return item.id;
  }

  aplicarPorcentaje() {
    const pct = this.porcentajeAumento();
    if (pct === null || pct === 0) {
      this.toast('Ingresa un porcentaje válido', 'error');
      return;
    }
    const factor = 1 + (pct / 100);
    const selectedIds = new Set(this.productos().filter(p => p.selected).map(p => p.id));

    if (selectedIds.size === 0) {
      this.toast('Selecciona al menos un producto', 'error');
      return;
    }

    this.productos.update(list => list.map(p => {
      if (!selectedIds.has(p.id)) return p;
      return {
        ...p,
        precio_venta: +(p.precio_venta * factor).toFixed(2),
        precio_venta_minimo: p.precio_venta_minimo != null ? +(p.precio_venta_minimo * factor).toFixed(2) : null,
        margen_minimo_porcentaje: +(p.margen_minimo_porcentaje * factor).toFixed(2),
        modificado: true,
      };
    }));

    this.porcentajeAumento.set(null);
    this.toast(`Aumento del ${pct}% aplicado a ${selectedIds.size} productos (pendiente de guardar)`, 'success');
  }

  guardarCambios() {
    const modificados = this.productos().filter(p => p.modificado);
    if (modificados.length === 0) {
      this.toast('No hay cambios para guardar', 'error');
      return;
    }

    this.saving.set(true);
    this.http.post<any>('/inventory/productos/actualizar-precios', {
      items: modificados.map(p => ({
        producto_id: p.id,
        precio_venta: p.precio_venta,
        precio_venta_minimo: p.precio_venta_minimo,
        margen_minimo_porcentaje: p.margen_minimo_porcentaje,
      }))
    }).subscribe({
      next: res => {
        this.saving.set(false);
        this.productos.update(list => list.map(p => ({ ...p, modificado: false, selected: false })));
        this.selectAll.set(false);
        this.toast(`${res.actualizados} productos actualizados correctamente`, 'success');
      },
      error: err => {
        this.saving.set(false);
        this.toast(getErrorMessage(err, 'Error al guardar'), 'error');
      }
    });
  }

  private toast(msg: string, tipo: 'success' | 'error' = 'success') {
    this.snackBar.open(msg, 'Cerrar', {
      duration: 3500,
      panelClass: tipo === 'error' ? ['snack-error'] : ['snack-success'],
    });
  }
}
