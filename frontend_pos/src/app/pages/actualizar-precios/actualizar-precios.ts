import { CommonModule } from '@angular/common';
import { Component, HostListener, Input, OnDestroy, OnInit, computed, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { MatIconModule } from '@angular/material/icon';
import { MatSnackBar, MatSnackBarModule } from '@angular/material/snack-bar';
import { Subscription, forkJoin } from 'rxjs';

import { AutoSelectDirective } from '../../directives/auto-select.directive';
import { CentroPrecioItem, CentroPrecioLotesResponse, CentroPreciosResponse, GrupoPrecioResumen, InventarioService, Proveedor } from '../../services/inventario.service';
import { LiveRefreshService } from '../../services/live-refresh.service';
import { SucursalContextService } from '../../services/sucursal-context.service';
import { Sucursal, SucursalesService } from '../../services/sucursales.service';
import { getErrorMessage } from '../../utils/http-error';

type EstadoFiltro = 'todos' | 'sin_precio' | 'bajo_costo' | 'margen_bajo' | 'no_disponibles';
type OrdenCampo = 'producto' | 'costo' | 'precio' | 'margen';
type Redondeo = 'centavos' | 'entero' | 'cincuenta' | 'noventa';
type BaseCalculo = 'costo' | 'actual';
type ModoAjuste = 'porcentaje' | 'fijo';

interface CategoriaPrecio { id: string; nombre: string; }

interface PrecioFila extends CentroPrecioItem {
  precio_venta: number;
  precio_minimo: number | null;
  precio_venta_original: number;
  precio_minimo_original: number | null;
  esta_activo_original: boolean;
}

interface PrecioBorrador {
  sucursal_id: string;
  presentacion_id: string;
  producto_nombre: string;
  presentacion_nombre: string;
  costo: number;
  precio_venta_original: number;
  precio_minimo_original: number | null;
  esta_activo_original: boolean;
  precio_venta: number;
  precio_minimo: number | null;
  esta_activo: boolean;
}

interface CambioPreview {
  row: PrecioFila;
  campo: string;
  destino: 'precio_venta' | 'precio_minimo';
  anterior: number | null;
  nuevo: number | null;
  error?: string | null;
  omitido?: boolean;
}

@Component({
  selector: 'app-actualizar-precios',
  standalone: true,
  imports: [CommonModule, FormsModule, MatIconModule, MatSnackBarModule, AutoSelectDirective],
  templateUrl: './actualizar-precios.html',
  styleUrl: './actualizar-precios.scss',
})
export class ActualizarPrecios implements OnInit, OnDestroy {
  @Input() embedded = false;

  private inventario = inject(InventarioService);
  private sucursalesService = inject(SucursalesService);
  private sucursalContext = inject(SucursalContextService);
  private snackBar = inject(MatSnackBar);
  private liveRefresh = inject(LiveRefreshService);
  private liveSub?: Subscription;
  private searchTimer?: ReturnType<typeof setTimeout>;
  private redondeoInicializado = false;

  sucursales = signal<Sucursal[]>([]);
  categorias = signal<CategoriaPrecio[]>([]);
  proveedores = signal<Proveedor[]>([]);
  marcas = signal<string[]>([]);
  sucursalId = signal('');
  categoriaId = signal('');
  proveedorId = signal('');
  marca = signal('');
  searchTerm = signal('');
  estado = signal<EstadoFiltro>('todos');
  ordenarPor = signal<OrdenCampo>('producto');
  orden = signal<'asc' | 'desc'>('asc');
  pagina = signal(1);
  porPagina = signal(50);
  total = signal(0);
  filas = signal<PrecioFila[]>([]);
  resumen = signal({ total: 0, sin_precio: 0, bajo_costo: 0, margen_bajo: 0, no_disponibles: 0 });
  loading = signal(false);
  saving = signal(false);
  selectedIds = signal<Set<string>>(new Set());
  borradores = signal<Record<string, PrecioBorrador>>({});
  remotePending = signal(false);
  grupos = signal<GrupoPrecioResumen[]>([]);
  grupoActivoId = signal<string | null>(null);
  grupoActivoNombre = signal<string | null>(null);

  modoAjuste = signal<ModoAjuste>('porcentaje');
  porcentajeVentaCosto = signal<number | null>(null);
  porcentajeMinimoCosto = signal<number | null>(null);
  precioVentaFijo = signal<number | null>(null);
  precioMinimoFijo = signal<number | null>(null);
  baseVenta = signal<BaseCalculo>('costo');
  baseMinimo = signal<BaseCalculo>('costo');
  redondeo = signal<Redondeo>('centavos');
  preview = signal<CambioPreview[]>([]);
  showPreview = signal(false);
  showLotes = signal(false);
  loadingLotes = signal(false);
  detalleLotes = signal<CentroPrecioLotesResponse | null>(null);
  filaLotes = signal<PrecioFila | null>(null);

  modificadosCount = computed(() => Object.keys(this.borradores()).length);
  seleccionadosCount = computed(() => this.selectedIds().size);
  totalPaginas = computed(() => Math.max(1, Math.ceil(this.total() / this.porPagina())));
  todosVisiblesSeleccionados = computed(() => this.filas().length > 0 && this.filas().every(row => this.selectedIds().has(row.presentacion_id)));
  erroresCount = computed(() => Object.values(this.borradores()).filter(item => this.errorBorrador(item)).length);
  previewErrores = computed(() => this.preview().filter(item => !!item.error).length);
  previewOmitidos = computed(() => this.preview().filter(item => item.omitido).length);
  previewAplicables = computed(() => this.preview().filter(item => !item.error && !item.omitido).length);

  ngOnInit(): void {
    this.cargarFiltros();
    this.liveSub = this.liveRefresh.register({
      events: ['producto_creado', 'producto_actualizado', 'producto_eliminado', 'productos_importados', 'productos_estado_actualizado', 'categoria_creada', 'categoria_actualizada', 'categoria_eliminada', 'precios_actualizados', 'precio_actualizado', 'catalogo_actualizado', 'stock_actualizado'],
      scopes: ['productos', 'categorias', 'precios'],
      refresh: () => {
        if (this.modificadosCount() > 0) {
          this.remotePending.set(true);
          return;
        }
        this.cargarPrecios();
        const filaLotes = this.filaLotes();
        if (this.showLotes() && filaLotes) this.cargarLotes(filaLotes, false);
      },
    });
  }

  ngOnDestroy(): void {
    this.liveSub?.unsubscribe();
    if (this.searchTimer) clearTimeout(this.searchTimer);
  }

  @HostListener('window:beforeunload', ['$event'])
  protegerCambios(event: BeforeUnloadEvent): void {
    if (this.modificadosCount() > 0) {
      event.preventDefault();
      event.returnValue = true;
    }
  }

  private cargarFiltros(): void {
    this.loading.set(true);
    forkJoin({
      sucursales: this.sucursalesService.getSucursales(false),
      categorias: this.inventario.getCategorias(),
      proveedores: this.inventario.getProveedores(),
      productos: this.inventario.getProductos(),
      grupos: this.inventario.getGruposPrecio(),
    }).subscribe({
      next: ({ sucursales, categorias, proveedores, productos, grupos }) => {
        this.sucursales.set(sucursales.filter(s => s.esta_activo !== false));
        this.categorias.set(categorias);
        this.proveedores.set(proveedores.filter(item => item.esta_activo !== false).sort((a, b) => a.nombre.localeCompare(b.nombre)));
        this.marcas.set(Array.from(new Set(
          productos.map(item => (item.catalogo_producto?.marca || item.marca || '').trim()).filter(Boolean)
        )).sort((a, b) => a.localeCompare(b, 'es', { sensitivity: 'base' })));
        this.grupos.set(grupos || []);
        const actual = this.sucursalContext.ensureSucursal(this.sucursales());
        this.sucursalId.set(actual?.id || this.sucursales()[0]?.id || '');
        if (this.sucursalId()) this.cargarPrecios();
        else this.loading.set(false);
      },
      error: err => {
        this.loading.set(false);
        this.toast(getErrorMessage(err, 'No se pudieron cargar los filtros de precios'), 'error');
      },
    });
  }

  private cargarGrupos(): void {
    this.inventario.getGruposPrecio().subscribe({
      next: grupos => this.grupos.set(grupos || []),
      error: () => undefined,
    });
  }

  cargarPrecios(): void {
    if (!this.sucursalId()) return;
    this.loading.set(true);
    this.inventario.getCentroPrecios({
      sucursalId: this.sucursalId(),
      q: this.searchTerm(),
      categoriaId: this.categoriaId(),
      proveedorId: this.proveedorId(),
      marca: this.marca(),
      estado: this.estado(),
      grupoId: this.grupoActivoId(),
      ordenarPor: this.ordenarPor(),
      orden: this.orden(),
      pagina: this.pagina(),
      porPagina: this.porPagina(),
    }).subscribe({
      next: response => this.recibirPrecios(response),
      error: err => {
        this.loading.set(false);
        this.toast(getErrorMessage(err, 'No se pudieron cargar los precios'), 'error');
      },
    });
  }

  private recibirPrecios(response: CentroPreciosResponse): void {
    if (!this.redondeoInicializado) {
      this.redondeo.set(response.politica_sugerencia.redondeo);
      this.redondeoInicializado = true;
    }
    const drafts = this.borradores();
    this.filas.set(response.items.map(item => {
      const draft = drafts[item.presentacion_id];
      return {
        ...item,
        precio_venta_original: draft?.precio_venta_original ?? Number(item.precio_venta || 0),
        precio_minimo_original: draft?.precio_minimo_original ?? (item.precio_minimo == null ? null : Number(item.precio_minimo)),
        esta_activo_original: draft?.esta_activo_original ?? item.esta_activo,
        precio_venta: draft?.precio_venta ?? Number(item.precio_venta || 0),
        precio_minimo: draft ? draft.precio_minimo : (item.precio_minimo == null ? null : Number(item.precio_minimo)),
        esta_activo: draft?.esta_activo ?? item.esta_activo,
      };
    }));
    this.resumen.set(response.resumen);
    this.total.set(response.total);
    this.grupoActivoNombre.set(response.grupo_activo?.nombre ?? null);
    if (response.grupo_activo) {
      this.selectedIds.set(new Set(this.filas().map(row => row.presentacion_id)));
    }
    if (response.pagina > Math.max(1, Math.ceil(response.total / response.por_pagina))) this.pagina.set(1);
    this.loading.set(false);
    this.remotePending.set(false);
  }

  cambiarSucursal(id: string): void {
    if (!this.confirmarDescartarSiNecesario()) return;
    this.sucursalId.set(id);
    const sucursal = this.sucursales().find(s => s.id === id);
    if (sucursal) this.sucursalContext.setSucursal(sucursal);
    this.resetNavegacion();
    this.cargarPrecios();
  }

  onSearch(value: string): void {
    this.searchTerm.set(value);
    if (this.searchTimer) clearTimeout(this.searchTimer);
    this.searchTimer = setTimeout(() => {
      this.pagina.set(1);
      this.limpiarSeleccion();
      this.cargarPrecios();
    }, 350);
  }

  aplicarFiltro(): void {
    this.pagina.set(1);
    this.limpiarSeleccion();
    this.cargarPrecios();
  }

  limpiarFiltros(): void {
    if (this.searchTimer) clearTimeout(this.searchTimer);
    this.searchTerm.set('');
    this.categoriaId.set('');
    this.proveedorId.set('');
    this.marca.set('');
    this.estado.set('todos');
    this.grupoActivoId.set(null);
    this.aplicarFiltro();
  }

  setEstado(value: EstadoFiltro): void {
    this.estado.set(value);
    this.aplicarFiltro();
  }

  ordenar(campo: OrdenCampo): void {
    if (this.ordenarPor() === campo) this.orden.update(value => value === 'asc' ? 'desc' : 'asc');
    else {
      this.ordenarPor.set(campo);
      this.orden.set('asc');
    }
    this.cargarPrecios();
  }

  irPagina(value: number): void {
    if (value < 1 || value > this.totalPaginas() || value === this.pagina()) return;
    this.pagina.set(value);
    this.limpiarSeleccion();
    this.cargarPrecios();
  }

  cambiarTamano(value: number | string): void {
    this.porPagina.set(Number(value));
    this.pagina.set(1);
    this.limpiarSeleccion();
    this.cargarPrecios();
  }

  toggleTodosVisibles(): void {
    const selected = new Set(this.selectedIds());
    const marcar = !this.todosVisiblesSeleccionados();
    for (const row of this.filas()) marcar ? selected.add(row.presentacion_id) : selected.delete(row.presentacion_id);
    this.selectedIds.set(selected);
  }

  toggleFila(row: PrecioFila): void {
    const selected = new Set(this.selectedIds());
    selected.has(row.presentacion_id) ? selected.delete(row.presentacion_id) : selected.add(row.presentacion_id);
    this.selectedIds.set(selected);
  }

  limpiarSeleccion(): void {
    this.selectedIds.set(new Set());
  }

  seleccionarGrupo(id: string): void {
    if (!this.confirmarDescartarSiNecesario()) return;
    this.grupoActivoId.set(id || null);
    this.pagina.set(1);
    this.limpiarSeleccion();
    this.cargarPrecios();
  }

  guardarSeleccionComoGrupo(): void {
    const ids = Array.from(this.selectedIds());
    if (!ids.length) {
      this.toast('Selecciona las presentaciones que va a tener el grupo', 'error');
      return;
    }
    const nombre = (window.prompt('Nombre del grupo (ej. "Sintéticos Monopol 0.9L")') || '').trim();
    if (!nombre) return;
    this.inventario.crearGrupoPrecio(nombre, ids).subscribe({
      next: grupo => {
        this.grupos.update(lista => [...lista, grupo].sort((a, b) => a.nombre.localeCompare(b.nombre)));
        this.toast(`Grupo "${grupo.nombre}" guardado con ${grupo.total_items} presentaciones`);
      },
      error: err => this.toast(getErrorMessage(err, 'No se pudo guardar el grupo'), 'error'),
    });
  }

  eliminarGrupoActivo(): void {
    const id = this.grupoActivoId();
    const nombre = this.grupoActivoNombre();
    if (!id) return;
    if (!window.confirm(`¿Eliminar el grupo "${nombre}"? Esto no borra los productos, solo la lista guardada.`)) return;
    this.inventario.eliminarGrupoPrecio(id).subscribe({
      next: () => {
        this.grupos.update(lista => lista.filter(g => g.id !== id));
        this.toast(`Grupo "${nombre}" eliminado`);
        this.seleccionarGrupo('');
      },
      error: err => this.toast(getErrorMessage(err, 'No se pudo eliminar el grupo'), 'error'),
    });
  }

  cambiarPrecio(row: PrecioFila, campo: 'precio_venta' | 'precio_minimo', value: number | null): void {
    const parsed = value == null || value === ('' as unknown as number) ? null : Number(value);
    if (campo === 'precio_venta') {
      const precioAnterior = Number(row.precio_venta || 0);
      row.precio_venta = parsed ?? 0;
      if (row.precio_venta <= 0) row.esta_activo = false;
      else if (precioAnterior <= 0 && row.producto_habilitado) row.esta_activo = true;
    }
    else row.precio_minimo = parsed;
    this.actualizarBorrador(row);
  }

  cambiarActivo(row: PrecioFila): void {
    row.esta_activo = !row.esta_activo;
    this.actualizarBorrador(row);
  }

  private actualizarBorrador(row: PrecioFila): void {
    const drafts = { ...this.borradores() };
    const minimo = row.precio_minimo == null ? null : Number(row.precio_minimo);
    const sinCambios = this.iguales(row.precio_venta, row.precio_venta_original)
      && this.iguales(minimo, row.precio_minimo_original)
      && row.esta_activo === row.esta_activo_original;
    if (sinCambios) delete drafts[row.presentacion_id];
    else {
      drafts[row.presentacion_id] = {
        sucursal_id: this.sucursalId(),
        presentacion_id: row.presentacion_id,
        producto_nombre: row.producto_nombre,
        presentacion_nombre: row.presentacion_nombre,
        costo: Number(row.costo),
        precio_venta_original: row.precio_venta_original,
        precio_minimo_original: row.precio_minimo_original,
        esta_activo_original: row.esta_activo_original,
        precio_venta: Number(row.precio_venta),
        precio_minimo: minimo,
        esta_activo: row.esta_activo,
      };
    }
    this.borradores.set(drafts);
    this.filas.set([...this.filas()]);
  }

  esModificada(row: PrecioFila): boolean {
    return !!this.borradores()[row.presentacion_id];
  }

  errorFila(row: PrecioFila): string | null {
    return this.errorValores(row.precio_venta, row.precio_minimo);
  }

  private errorBorrador(item: PrecioBorrador): string | null {
    return this.errorValores(item.precio_venta, item.precio_minimo);
  }

  private errorValores(venta: number, minimo: number | null): string | null {
    if (!Number.isFinite(Number(venta)) || Number(venta) < 0) return 'Precio de venta inválido';
    if (minimo != null && (!Number.isFinite(Number(minimo)) || Number(minimo) < 0)) return 'Precio mínimo inválido';
    if (minimo != null && Number(minimo) > Number(venta)) return 'El mínimo supera al precio de venta';
    return null;
  }

  margenFila(row: PrecioFila): number | null {
    const costo = Number(row.costo);
    return costo > 0 ? ((Number(row.precio_venta) - costo) / costo) * 100 : null;
  }

  prepararAjustes(): void {
    if (this.modoAjuste() === 'fijo') this.prepararValoresFijos();
    else this.prepararReglasCosto();
  }

  private prepararValoresFijos(): void {
    const rows = this.filas().filter(row => this.selectedIds().has(row.presentacion_id));
    if (!rows.length) {
      this.toast('Selecciona las presentaciones que recibirán el precio fijo', 'error');
      return;
    }
    const aplicarVenta = this.porcentajeIngresado(this.precioVentaFijo());
    const aplicarMinimo = this.porcentajeIngresado(this.precioMinimoFijo());
    if (!aplicarVenta && !aplicarMinimo) {
      this.toast('Escribe el precio de venta fijo, el mínimo fijo o ambos', 'error');
      return;
    }
    const ventaFija = aplicarVenta ? this.redondear(Number(this.precioVentaFijo())) : null;
    const minimoFijo = aplicarMinimo ? this.redondear(Number(this.precioMinimoFijo())) : null;
    if ([ventaFija, minimoFijo].some(value => value !== null && (!Number.isFinite(value) || value < 0))) {
      this.toast('Los precios fijos deben ser números válidos mayores o iguales a 0', 'error');
      return;
    }

    const cambios: CambioPreview[] = [];
    for (const row of rows) {
      const ventaFinal = ventaFija ?? row.precio_venta;
      const minimoFinal = minimoFijo ?? row.precio_minimo;
      if (ventaFija !== null) {
        cambios.push({
          row,
          campo: `Venta fija · Bs ${ventaFija}`,
          destino: 'precio_venta',
          anterior: row.precio_venta,
          nuevo: ventaFija,
          error: this.errorValores(ventaFinal, minimoFinal),
        });
      }
      if (minimoFijo !== null) {
        cambios.push({
          row,
          campo: `Mínimo fijo · Bs ${minimoFijo}`,
          destino: 'precio_minimo',
          anterior: row.precio_minimo,
          nuevo: minimoFijo,
          error: this.errorValores(ventaFinal, minimoFinal),
        });
      }
    }
    this.preview.set(cambios);
    this.showPreview.set(true);
  }

  prepararReglasCosto(): void {
    const rows = this.filas().filter(row => this.selectedIds().has(row.presentacion_id));
    if (!rows.length) {
      this.toast('Selecciona las presentaciones que recibirán las reglas sobre costo', 'error');
      return;
    }
    const aplicarVenta = this.porcentajeIngresado(this.porcentajeVentaCosto());
    const aplicarMinimo = this.porcentajeIngresado(this.porcentajeMinimoCosto());
    if (!aplicarVenta && !aplicarMinimo) {
      this.toast('Escribe el porcentaje de venta, el mínimo o ambos', 'error');
      return;
    }
    const porcentajeVenta = aplicarVenta ? Number(this.porcentajeVentaCosto()) : null;
    const porcentajeMinimo = aplicarMinimo ? Number(this.porcentajeMinimoCosto()) : null;
    const porcentajes = [porcentajeVenta, porcentajeMinimo].filter((value): value is number => value !== null);
    if (!porcentajes.every(value => Number.isFinite(value) && value >= 0 && value <= 1000)) {
      this.toast('Cada porcentaje ingresado debe estar entre 0 y 1000', 'error');
      return;
    }

    const cambios: CambioPreview[] = [];
    for (const row of rows) {
      const ventaSinBaseActual = porcentajeVenta != null
        && this.baseVenta() === 'actual'
        && Number(row.precio_venta) <= 0;
      const venta = porcentajeVenta == null || ventaSinBaseActual
        ? Number(row.precio_venta)
        : this.precioConIncremento(
          this.baseVenta() === 'actual' ? Number(row.precio_venta) : Number(row.costo),
          porcentajeVenta,
        );
      const minimoSinBaseActual = porcentajeMinimo != null
        && this.baseMinimo() === 'actual'
        && row.precio_minimo == null;
      const minimo = porcentajeMinimo == null || minimoSinBaseActual
        ? row.precio_minimo
        : this.precioConIncremento(
          this.baseMinimo() === 'actual' ? Number(row.precio_minimo) : Number(row.costo),
          porcentajeMinimo,
        );
      const error = this.errorValores(venta, minimo);
      if (porcentajeVenta != null) {
        cambios.push({
          row,
          campo: this.baseVenta() === 'actual'
            ? `Venta actual + ${porcentajeVenta}%`
            : `Venta · costo + ${porcentajeVenta}%`,
          destino: 'precio_venta',
          anterior: row.precio_venta,
          nuevo: venta,
          error: ventaSinBaseActual ? null : error,
          omitido: ventaSinBaseActual,
        });
      }
      if (porcentajeMinimo != null) {
        cambios.push({
          row,
          campo: this.baseMinimo() === 'actual'
            ? `Mínimo actual + ${porcentajeMinimo}%`
            : `Mínimo · costo + ${porcentajeMinimo}%`,
          destino: 'precio_minimo',
          anterior: row.precio_minimo,
          nuevo: minimo,
          error: minimoSinBaseActual ? null : error,
          omitido: minimoSinBaseActual,
        });
      }
    }
    this.preview.set(cambios);
    this.showPreview.set(true);
  }

  confirmarPreview(): void {
    for (const change of this.preview()) {
      if (change.error || change.omitido) continue;
      if (change.destino === 'precio_minimo') change.row.precio_minimo = change.nuevo;
      else change.row.precio_venta = Number(change.nuevo || 0);
      this.actualizarBorrador(change.row);
    }
    const cantidad = this.previewAplicables();
    this.cerrarPreview();
    this.limpiarSeleccion();
    this.porcentajeVentaCosto.set(null);
    this.porcentajeMinimoCosto.set(null);
    this.precioVentaFijo.set(null);
    this.precioMinimoFijo.set(null);
    this.toast(`${cantidad} precios preparados. Revisa y guarda los cambios.`);
  }

  private porcentajeIngresado(value: number | null): boolean {
    return value !== null && value !== undefined && String(value).trim() !== '';
  }

  private precioConIncremento(base: number, porcentaje: number): number {
    return this.redondear(Math.max(0, base * (1 + porcentaje / 100)));
  }

  cerrarPreview(): void {
    this.showPreview.set(false);
    this.preview.set([]);
  }

  aplicarPrecioSugerido(row: PrecioFila): void {
    const sugerido = Number(row.precio_sugerido_venta || 0);
    if (sugerido <= 0 || this.iguales(sugerido, row.precio_venta)) return;
    row.precio_venta = sugerido;
    if (!row.tiene_precio && row.producto_habilitado) row.esta_activo = true;
    this.actualizarBorrador(row);
  }

  sugeridoDifiere(row: PrecioFila): boolean {
    return Number(row.precio_sugerido_venta || 0) > 0
      && !this.iguales(row.precio_sugerido_venta, row.precio_venta);
  }

  abrirLotes(row: PrecioFila): void {
    this.filaLotes.set(row);
    this.detalleLotes.set(null);
    this.showLotes.set(true);
    this.cargarLotes(row, true);
  }

  private cargarLotes(row: PrecioFila, cerrarSiFalla: boolean): void {
    this.loadingLotes.set(true);
    this.inventario.getCentroPrecioLotes(this.sucursalId(), row.producto_id).subscribe({
      next: response => {
        this.detalleLotes.set(response);
        this.loadingLotes.set(false);
      },
      error: err => {
        this.loadingLotes.set(false);
        if (cerrarSiFalla) this.showLotes.set(false);
        this.toast(getErrorMessage(err, 'No se pudieron consultar los lotes'), 'error');
      },
    });
  }

  cerrarLotes(): void {
    this.showLotes.set(false);
    this.detalleLotes.set(null);
    this.filaLotes.set(null);
  }

  costoPresentacion(value: number | null | undefined): number | null {
    if (value == null) return null;
    return Number(value) * Number(this.filaLotes()?.presentacion_factor || 1);
  }

  private redondear(value: number): number {
    if (this.redondeo() === 'entero') return Math.ceil(value);
    if (this.redondeo() === 'cincuenta') return Math.ceil(value * 2) / 2;
    if (this.redondeo() === 'noventa') return Math.ceil(value - 0.9) + 0.9;
    return Number(value.toFixed(2));
  }

  descartarFila(row: PrecioFila): void {
    const draft = this.borradores()[row.presentacion_id];
    if (!draft) return;
    row.precio_venta = draft.precio_venta_original;
    row.precio_minimo = draft.precio_minimo_original;
    row.esta_activo = draft.esta_activo_original;
    const drafts = { ...this.borradores() };
    delete drafts[row.presentacion_id];
    this.borradores.set(drafts);
    this.filas.set([...this.filas()]);
  }

  descartarTodo(confirmar = true): void {
    if (confirmar && this.modificadosCount() > 0 && !window.confirm(`¿Descartar los ${this.modificadosCount()} cambios sin guardar?`)) return;
    this.borradores.set({});
    this.remotePending.set(false);
    this.cargarPrecios();
  }

  guardarCambios(): void {
    const drafts = Object.values(this.borradores());
    if (!drafts.length) return;
    const invalid = drafts.find(item => this.errorBorrador(item));
    if (invalid) {
      this.toast(`${invalid.producto_nombre}: ${this.errorBorrador(invalid)}`, 'error');
      return;
    }
    this.saving.set(true);
    this.inventario.actualizarCentroPrecios(drafts.map(item => ({
      sucursal_id: item.sucursal_id,
      presentacion_id: item.presentacion_id,
      precio_venta: Number(item.precio_venta),
      precio_minimo: item.precio_minimo == null ? null : Number(item.precio_minimo),
      esta_activo: item.esta_activo,
    }))).subscribe({
      next: response => {
        this.saving.set(false);
        this.borradores.set({});
        this.remotePending.set(false);
        this.toast(`${response.actualizados} precios actualizados correctamente`);
        this.cargarPrecios();
      },
      error: err => {
        this.saving.set(false);
        this.toast(getErrorMessage(err, 'No se pudieron guardar los precios'), 'error');
      },
    });
  }

  actualizarDatosRemotos(): void {
    if (this.modificadosCount() > 0 && !window.confirm('Hay cambios sin guardar. ¿Descartarlos y cargar los precios más recientes?')) return;
    this.borradores.set({});
    this.cargarPrecios();
  }

  private confirmarDescartarSiNecesario(): boolean {
    if (this.modificadosCount() === 0) return true;
    if (!window.confirm('Cambiar de sucursal descartará los cambios sin guardar. ¿Continuar?')) return false;
    this.borradores.set({});
    return true;
  }

  private resetNavegacion(): void {
    this.pagina.set(1);
    this.estado.set('todos');
    this.categoriaId.set('');
    this.proveedorId.set('');
    this.marca.set('');
    this.searchTerm.set('');
    this.limpiarSeleccion();
  }

  private iguales(a: number | null, b: number | null): boolean {
    if (a == null || b == null) return a == null && b == null;
    return Math.abs(Number(a) - Number(b)) < 0.001;
  }

  trackById(_index: number, item: PrecioFila): string {
    return item.presentacion_id;
  }

  private toast(message: string, type: 'success' | 'error' = 'success'): void {
    this.snackBar.open(message, 'Cerrar', {
      duration: type === 'error' ? 5000 : 3500,
      panelClass: type === 'error' ? ['snack-error'] : ['snack-success'],
    });
  }
}
