import { Component, OnInit, OnDestroy, signal, computed, ViewChild, ElementRef, inject, effect, ChangeDetectorRef } from '@angular/core';
import { CommonModule } from '@angular/common';
import { FormsModule } from '@angular/forms';
import JsBarcode from 'jsbarcode';
import { MatIconModule } from '@angular/material/icon';
import { MatButtonModule } from '@angular/material/button';
import { MatTooltipModule } from '@angular/material/tooltip';
import { MatDialog } from '@angular/material/dialog';
import { MatSnackBar, MatSnackBarModule } from '@angular/material/snack-bar';
import { InventarioService, Producto, MovimientoStock, Transferencia, Lote, LoteItem, LoteHistorial, ConteoFisico, ConteoDetalleItem, ProductoComercialConfig, ProductoPresentacion, AjusteInventario, CatalogoProductoResumen, Ubicacion, StockUbicacionOut, CategoriaGlobal } from '../../services/inventario.service';
import { UbicacionesManagerDialog } from './ubicaciones-manager-dialog';
import { TraerCatalogoDialog } from './traer-catalogo-dialog';
import { ReportingService, DocHeader } from '../../services/reporting.service';
import { getErrorMessage } from '../../utils/http-error';
import { AuthService } from '../../services/auth.service';
import { FilterPersistenceService } from '../../services/filter-persistence.service';
import { ConfirmDialog } from '../../components/shared/confirm-dialog/confirm-dialog';
import { ActivatedRoute, Router } from '@angular/router';
import { BarcodeScannerDialog } from '../../components/shared/barcode-scanner-dialog/barcode-scanner-dialog';
import { WebSocketService } from '../../services/websocket.service';
import { ActualizarPrecios } from '../actualizar-precios/actualizar-precios';
import { SugerenciaPedido } from '../sugerencia-pedido/sugerencia-pedido';
import { finalize, of, Subscription, switchMap } from 'rxjs';
import { AutoSelectDirective } from '../../directives/auto-select.directive';
import { ImageLibraryDialog } from '../../components/shared/image-library-dialog/image-library-dialog';
import { coincideTodosLosTerminos, normalizarTexto, puntajeRelevanciaBusqueda } from '../../utils/normalizar-texto';
import { obtenerCantidadFirmada } from './movimiento-variacion';
import { coincideFiltroProveedor as productoCoincideFiltroProveedor, proveedorIdsDeProducto as idsProveedorProducto } from './proveedor-filter';

export interface StockItem {
  id: string;
  producto_id: string; producto: string; codigo: string;
  codigo_barras?: string;
  categoria?: string;
  categoria_id?: string;
  almacen_id: string; almacen: string; sucursal: string;
  cantidad: number; stock_minimo: number; unidad: string; precio_venta: number;
  reservado?: number;
  disponible?: number;
  precio_compra?: number;
  ubicacion?: string | null;
  imagen_url?: string;
  producto_esta_activo?: boolean;
  alerta_ignorada?: boolean;
  alerta_ignorada_en?: string | null;
  alerta_oculta_efectiva?: boolean;
  sin_stock_sintetico?: boolean;
}

interface AjusteFormularioItem {
  producto_id: string;
  nombre: string;
  codigo: string;
  codigo_barras?: string;
  categoria_id?: string;
  categoria?: string;
  proveedor_id?: string;
  proveedor?: string;
  marca?: string | null;
  unidad: string;
  esta_activo: boolean;
  stock_actual: number;
  stock_reservado: number;
  stock_disponible: number;
  costo_referencia: number;
  cantidad_ajuste: number;
  costo_unitario: number | null;
}

export interface Categoria { id: string; nombre: string; padre_id?: string | null; categoria_global_id?: string | null; es_raiz?: boolean; nivel?: number; controlar_stock_default?: boolean; tipo_uso?: 'catalizador' | null; color_pastel?: string; }
export interface Proveedor  { id: string; nombre: string; }
export interface Almacen    { id: string; nombre: string; sucursal_id: string; sucursal?: { id: string; nombre: string } | null; }

export type TabId = 'productos' | 'stock' | 'alertas' | 'movimientos' | 'categorias' | 'lotes' | 'conteo' | 'ajustes' | 'actualizar-precios' | 'sugerencia-pedido';

export interface FormEntrada {
  producto_id: string;
  almacen_id:  string;
  cantidad:    number;
  precio_compra?: number;
  precio_venta?: number;
  nota:        string;
  observacion: string;
  actualizar_precios: boolean;
  crear_lote: boolean;
  ubicacion_id?: string;
}

export interface FormSalida {
  producto_id: string;
  almacen_id:  string;
  cantidad:    number;
  nota:        string;
}

export interface FormTransferencia {
  almacen_origen_id:  string;
  almacen_destino_id: string;
  nota:               string;
  observacion:        string;
  detalles: { producto_id: string; cantidad: number; nombre: string }[];
  itemProducto_id: string;
  itemCantidad:    number;
}

@Component({
  selector: 'app-inventario',
  standalone: true,
  imports: [
    CommonModule, FormsModule,
    MatIconModule, MatButtonModule, MatTooltipModule,
    MatSnackBarModule,
    ActualizarPrecios,
    SugerenciaPedido,
    AutoSelectDirective,
  ],
  templateUrl: './inventario.component.html',
  styleUrl:    './inventario.component.scss',
})
export class InventarioComponent implements OnInit, OnDestroy {

  @ViewChild('fileInput') fileInput!: ElementRef<HTMLInputElement>;
  @ViewChild('catalogConfigFile') catalogConfigFile!: ElementRef<HTMLInputElement>;
  @ViewChild('imageCameraInput') imageCameraInput?: ElementRef<HTMLInputElement>;
  private reportingService = inject(ReportingService);
  private dialog = inject(MatDialog);
  private route = inject(ActivatedRoute);
  private router = inject(Router);
  private ws = inject(WebSocketService);
  private wsSubs: Subscription[] = [];
  private refreshTimer: ReturnType<typeof setTimeout> | null = null;

  tabActivo       = signal<TabId>('productos');
  busqueda        = signal('');
  filtroCategoria = signal('todas');
  filtroProveedorProducto = signal('todos');
  filtroProveedorAlerta = signal('todos'); // 'todos' | <proveedor_id> | 'sin'
  busquedaAlertas = signal('');
  filtroAlmacen   = signal('todos');
  filtroCategoriaStock = signal('todas');
  filtroProveedorStock = signal('todos');
  filtroEstadoStock = signal<'todos' | 'agotado' | 'bajo' | 'ok'>('todos');
  incluirSinStock = signal(false);
  pageSize        = signal(10);
  paginaProductos = signal(1);
  paginaStock     = signal(1);
  paginaMovimientos = signal(1);
  inlineEditing   = signal(false);
  searchFocused   = false;
  searchFocusedMov = false;
  busquedaMov = signal('');
  subiendoImagen = signal(false);

  showModal         = signal(false);
  modoEdicion       = signal(false);
  showModalCat      = signal(false);
  showModalProv     = signal(false);
  showModalEntrada  = signal(false);
  showModalSalida   = signal(false);
  showModalTransferencia = signal(false);
  showModalAnularMov = signal(false);
  movimientoAnular: MovimientoStock | null = null;
  movimientoDetalle = signal<MovimientoStock | null>(null);
  anularMotivo = '';
  loadingAnular = signal(false);

  showModalAjustes = signal(false);
  ajusteAlmacenId = '';
  ajusteMotivo = '';
  ajusteObservacion = '';
  ajusteBusqueda = signal('');
  ajusteFiltroCat = signal('todas');
  ajusteFiltroProveedor = signal('todos');
  ajusteFiltroMarca = signal('todas');
  ajusteItems = signal<AjusteFormularioItem[]>([]);
  ajusteMarcasDisponibles = computed(() => Array.from(new Set(
    this.ajusteItems().map(item => item.marca?.trim()).filter((marca): marca is string => !!marca)
  )).sort((a, b) => a.localeCompare(b, 'es', { sensitivity: 'base' })));
  cargandoCatalogoAjuste = signal(false);
  loadingAjustes = signal(false);
  ajustesHistorial = signal<AjusteInventario[]>([]);
  cargandoAjustesHistorial = signal(false);
  errorAjustesHistorial = signal('');
  ajusteHistorialBusqueda = signal('');
  ajusteHistorialAlmacen = signal('todos');
  ajusteDetalleHistorial = signal<AjusteInventario | null>(null);
  showModalAjusteDetalle = signal(false);
  cargandoDetalleAjuste = signal(false);
  readonly MOTIVOS_AJUSTE = ['merma', 'rotura', 'pérdida', 'error de registro', 'sobrante físico', 'corrección administrativa', 'otro'];

  // Lotes
  lotes = signal<Lote[]>([]);
  loteSoloConStock = signal(false);
  showModalCrearLote = signal(false);
  loteEditandoId = signal<string | null>(null);
  loteEditPrecio: number | null = null;
  loteForm: { almacen_id: string; numero_lote: string; items: { producto_id: string; costo_unitario: number; precio_venta?: number; cantidad: number }[] } = { almacen_id: '', numero_lote: '', items: [] };
  loteExpandidoId = signal<string | null>(null);
  historiales = signal<Record<string, LoteHistorial>>({});
  cargandoHistorial = signal<Record<string, boolean>>({});
  // Lote filters
  loteFiltroProducto = signal('');
  loteFiltroAlmacen = signal('');
  loteFiltroSearch = signal('');
  loteFiltroFechaDesde = signal('');
  loteFiltroFechaHasta = signal('');
  loadingLotes = signal(false);

  // Conteo físico
  conteos = signal<ConteoFisico[]>([]);
  loadingConteos = signal(false);
  conteoActivo = signal<ConteoFisico | null>(null);
  showConteoNuevo = signal(false);
  conteoNuevoAlmacen = '';
  conteoIncluirSinStock = false;
  conteoGuardando = false;
  conteoBusqueda = signal('');
  conteoFiltroCategoria = signal('todas');
  conteoFiltroProveedor = signal('todos');
  conteoFiltroMarca = signal('todas');
  conteoFiltroUbicacion = signal('todas');
  conteoProductoResaltado = signal<string | null>(null);
  conteoLotesAbiertos = signal<Set<string>>(new Set<string>());
  conteoLotesPorProducto = signal<Record<string, Lote[]>>({});
  conteoLotesCargando = signal<Set<string>>(new Set<string>());
  conteoLotesError = signal<Record<string, string>>({});
  conteoMarcasDisponibles = computed(() => Array.from(new Set(
    (this.conteoActivo()?.detalles || []).map(item => item.producto_marca?.trim()).filter((marca): marca is string => !!marca)
  )).sort((a, b) => a.localeCompare(b, 'es', { sensitivity: 'base' })));
  conteoDetallesFiltrados = computed(() => {
    const q = normalizarTexto(this.conteoBusqueda().trim());
    const categoria = this.conteoFiltroCategoria();
    const proveedor = this.conteoFiltroProveedor();
    const marca = this.conteoFiltroMarca();
    const ubicacion = this.conteoFiltroUbicacion();
    const conteo = this.conteoActivo();
    if (!conteo) return [];
    const ubicacionSeleccionada = ubicacion !== 'todas' && ubicacion !== '__sin__'
      ? this.ubicacionesDe(conteo.almacen_id).find(item => item.id === ubicacion)
      : undefined;
    return conteo.detalles.filter(d => {
      const coincideTexto = !q || coincideTodosLosTerminos(q, [
        d.producto_nombre, d.producto_codigo, d.producto_marca,
        d.categoria_nombre, d.proveedor_nombre, d.ubicacion,
      ]);
      const coincideCategoria = categoria === 'todas'
        || (categoria === '__sin__' ? !d.categoria_id : d.categoria_id === categoria);
      const coincideProveedor = proveedor === 'todos'
        || (proveedor === '__sin__' ? !d.proveedor_id : d.proveedor_id === proveedor);
      const coincideMarca = marca === 'todas'
        || (marca === '__sin__' ? !d.producto_marca : d.producto_marca === marca);
      const ubicacionIds = d.ubicacion_ids || [];
      const coincideUbicacion = ubicacion === 'todas'
        || (ubicacion === '__sin__'
          ? ubicacionIds.length === 0 && !d.ubicacion
          : ubicacionIds.includes(ubicacion) || (!!ubicacionSeleccionada && d.ubicacion === ubicacionSeleccionada.nombre));
      return coincideTexto && coincideCategoria && coincideProveedor && coincideMarca && coincideUbicacion;
    });
  });

  filtroMovTipo    = signal('');
  filtroMovAlmacen = signal('todos');
  filtroMovEstado = signal<'todos' | 'vigentes' | 'anulados'>('todos');
  filtroMovUsuario = signal('todos');
  filtroMovProveedor = signal('todos');
  filtroFechaDesde = '';
  filtroFechaHasta = '';
  ordenarPor = signal('fecha');
  ordenDir = signal('desc');


  // Gestión de estado activo/inactivo de productos
  filtroEstadoProducto = signal<'activos' | 'inactivos' | 'todos'>('activos');
  seleccionProductos = signal<Set<string>>(new Set<string>());
  procesandoEstado = signal(false);
  cargandoInactivos = signal(false);

  productos     = signal<(Producto & { color?: string; categoria?: string; proveedor?: string })[]>([]);
  productosTodos = signal<(Producto & { color?: string; categoria?: string; proveedor?: string })[]>([]);
  stock         = signal<StockItem[]>([]);
  categorias    = signal<Categoria[]>([]);
  categoriasGlobales = signal<CategoriaGlobal[]>([]);
  proveedores   = signal<Proveedor[]>([]);
  catalogoProductos = signal<CatalogoProductoResumen[]>([]);
  almacenes     = signal<Almacen[]>([]);
  movimientos   = signal<MovimientoStock[]>([]);

  productoForm: Partial<Producto> = {};
  categoriaProductoBusqueda = '';
  mostrarSugerenciasCategoriaProducto = false;
  etiquetasCantidad = 1;
  etiquetaFormato: 'a4' | 'termica' = 'a4';
  comercialConfig = signal<ProductoComercialConfig | null>(null);
  preciosPresentacionPendientes = signal<Set<string>>(new Set<string>());
  guardandoPreciosPresentacion = signal(false);
  nuevaPresentacion: Partial<ProductoPresentacion> = { nombre: '', factor_unidad_base: 1, permite_compra: true, permite_venta: true, es_base: false, esta_activo: true };
  presentacionSeleccionadaComercialId = signal<string | null>(null);
  mostrarNuevaPresentacion = signal(false);
  showPresentacionesPanel = signal(false);
  presentacionesDesdeListado = false;
  productoEditando: (Producto & { color?: string }) | null = null;
  imagenFile: File | null = null;
  imagenBibliotecaPendiente: string | null = null;

  entrada: FormEntrada = { producto_id: '', almacen_id: '', cantidad: 0, nota: '', observacion: '', actualizar_precios: false, crear_lote: false, ubicacion_id: '' };
  salida: FormSalida = { producto_id: '', almacen_id: '', cantidad: 0, nota: '' };
  transferencia: FormTransferencia = {
    almacen_origen_id: '', almacen_destino_id: '', nota: '', observacion: '',
    detalles: [], itemProducto_id: '', itemCantidad: 0,
  };

  newCatNombre   = '';
  newCatPadreId = '';
  categoriaPadreBusqueda = '';
  mostrarSugerenciasPadreCategoria = false;
  newCatControlarStock = true;
  newCatTipoUso: 'catalizador' | '' = '';
  newCatColorPastel = '';
  editandoCategoria = signal<Categoria | null>(null);
  newProvNombre  = '';
  newProvNit     = '';
  newProvTelefono = '';

  pastelColors = [
    { nombre: 'Azul Pastel',   hex: '#DBEAFE', text: '#1D4ED8' },
    { nombre: 'Verde Pastel',  hex: '#D1FAE5', text: '#065F46' },
    { nombre: 'Amarillo',      hex: '#FEF9C3', text: '#92400E' },
    { nombre: 'Rosa',         hex: '#FCE7F3', text: '#9D174D' },
    { nombre: 'Morado',        hex: '#F3E8FF', text: '#6B21A8' },
    { nombre: 'Coral',         hex: '#FEE2E2', text: '#991B1B' },
    { nombre: 'Celeste',       hex: '#E0F2FE', text: '#075985' },
    { nombre: 'Gris',         hex: '#E5E7EB', text: '#374151' },
    { nombre: 'Naranja',       hex: '#FED7AA', text: '#9A3412' },
    { nombre: 'Té',           hex: '#D1FAE5', text: '#065F46' },
  ];

  kpiTotal      = computed(() => this.productos().length);
  alertasSituacion = computed(() => this.stock().filter(s => {
    if ((s.stock_minimo ?? 0) <= 0) return false;
    if (s.alerta_oculta_efectiva) return false;
    return this.disponibleItem(s) <= s.stock_minimo;
  }));
  kpiCritico    = computed(() => this.alertasSituacion().filter(s => this.disponibleItem(s) > 0).length);
  kpiAgotado    = computed(() => this.alertasSituacion().filter(s => this.disponibleItem(s) <= 0).length);
  kpiAlertas    = computed(() => this.kpiCritico() + this.kpiAgotado());
  kpiValorCosto = computed(() =>
    this.stock().reduce((sum, s) => {
      const p = this.productos().find(x => x.id === s.producto_id);
      return sum + s.cantidad * (p?.precio_compra ? Number(p.precio_compra) : 0);
    }, 0)
  );

  // Origen del listado según el filtro de estado (activos usa la caché normal)
  productosVista = computed(() => {
    const modo = this.filtroEstadoProducto();
    if (modo === 'activos') return this.productos();
    const todos = this.productosTodos();
    if (modo === 'inactivos') return todos.filter(p => p.esta_activo === false);
    return todos;
  });

  productosFiltrados = computed(() => {
    const q   = normalizarTexto(this.busqueda().trim());
    const cat = this.filtroCategoria();
    const proveedor = this.filtroProveedorProducto();
    const resultados = this.productosVista().filter(p => {
      const ok = !q || coincideTodosLosTerminos(q, [
        p.nombre, p.codigo, p.codigo_barras, p.marca || p.catalogo_producto?.marca, p.proveedor,
        ...(p.proveedores || []).map(item => item.proveedor_nombre || this.getProveedorNombre(item.proveedor_id)),
      ]);
      return ok && this.categoriaCoincide(p.categoria_id, cat) && this.coincideFiltroProveedor(p, proveedor);
    });
    if (q) resultados.sort((a, b) => puntajeRelevanciaBusqueda(q, [
      [a.codigo, a.codigo_barras], [a.nombre], [a.marca || a.catalogo_producto?.marca, a.proveedor],
    ]) - puntajeRelevanciaBusqueda(q, [
      [b.codigo, b.codigo_barras], [b.nombre], [b.marca || b.catalogo_producto?.marca, b.proveedor],
    ]));
    return resultados;
  });

  seleccionCount = computed(() => this.seleccionProductos().size);
  seleccionPuedeActivar = computed(() => {
    const sel = this.seleccionProductos();
    return this.productosVista().some(p => sel.has(p.id) && p.esta_activo === false);
  });
  seleccionPuedeDesactivar = computed(() => {
    const sel = this.seleccionProductos();
    return this.productosVista().some(p => sel.has(p.id) && p.esta_activo !== false);
  });
  paginaProductosIds = computed(() => this.productosPaginados().map(p => p.id));
  todosPaginaSeleccionados = computed(() => {
    const ids = this.paginaProductosIds();
    const sel = this.seleccionProductos();
    return ids.length > 0 && ids.every(id => sel.has(id));
  });

  stockFiltrado = computed(() => {
    const q   = normalizarTexto(this.busqueda().trim());
    const alm = this.filtroAlmacen();
    const cat = this.filtroCategoriaStock();
    const proveedor = this.filtroProveedorStock();
    const estado = this.filtroEstadoStock();

    const base = this.stock().filter(s => {
      const p = this.productos().find(x => x.id === s.producto_id);
      const ok = !q || coincideTodosLosTerminos(q, [
        s.producto, s.codigo, s.codigo_barras || p?.codigo_barras, p?.proveedor,
        ...(p?.proveedores || []).map(item => item.proveedor_nombre || this.getProveedorNombre(item.proveedor_id)),
      ]);
      const okCat = this.categoriaCoincide(p?.categoria_id, cat);
      const okEstado = estado === 'todos' || this.estadoItem(s) === estado;
      return ok && okCat && okEstado && this.coincideFiltroProveedor(p, proveedor) && (alm === 'todos' || s.almacen_id === alm);
    });

    if (!this.incluirSinStock()) return base;

    const almacenSeleccionado = alm === 'todos' ? null : this.almacenes().find(a => a.id === alm);
    const conStockIds = new Set(
      this.stock()
        .filter(s => alm === 'todos' || s.almacen_id === alm)
        .map(s => s.producto_id)
    );
    const sinteticos = this.productos()
      .filter(p => {
        if (p.controlar_stock === false) return false;
        if (p.esta_activo === false) return false;
        if (conStockIds.has(p.id)) return false;
        const ok = !q || coincideTodosLosTerminos(q, [
          p.nombre, p.codigo, p.codigo_barras, p.proveedor,
          ...(p.proveedores || []).map(item => item.proveedor_nombre || this.getProveedorNombre(item.proveedor_id)),
        ]);
        const okCat = this.categoriaCoincide(p.categoria_id, cat);
        const okEstado = estado === 'todos' || estado === 'agotado';
        return ok && okCat && okEstado && this.coincideFiltroProveedor(p, proveedor);
      })
      .map(p => ({
        id: 'sin-stock-' + p.id,
        producto_id: p.id,
        producto: p.nombre,
        codigo: p.codigo || '',
        codigo_barras: p.codigo_barras,
        categoria: this.getCategoriaNombre(p.categoria_id),
        categoria_id: p.categoria_id || null,
        almacen_id: almacenSeleccionado?.id || '',
        almacen: almacenSeleccionado?.nombre || '—',
        sucursal: almacenSeleccionado?.sucursal?.nombre || '—',
        cantidad: 0,
        stock_minimo: Number(p.stock_minimo || 0),
        unidad: p.unidad || 'unidad',
        precio_venta: Number(p.precio_venta || 0),
        precio_compra: Number(p.precio_compra || 0),
        imagen_url: p.imagen_url,
        sin_stock_sintetico: true,
        alerta_ignorada: false,
        alerta_oculta_efectiva: false,
      } as StockItem));

    return [...base, ...sinteticos];
  });

  alertas = computed(() =>
    this.alertasSituacion()
      .slice()
      .sort((a, b) => this.disponibleItem(a) - this.disponibleItem(b))
  );

  alertasOcultas = computed(() =>
    this.stock().filter(s => s.alerta_oculta_efectiva)
  );

  verAlertasOcultas = signal(false);

  // ─── Filtro de proveedor en Alertas ───
  private proveedorIdsDeProducto(productoId: string): string[] {
    const producto = [...this.productos(), ...this.productosTodos()].find(p => p.id === productoId);
    return idsProveedorProducto(producto);
  }

  private coincideFiltroProveedor(producto: Producto | undefined, filtro: string): boolean {
    return productoCoincideFiltroProveedor(producto, filtro);
  }

  /** Proveedores que tienen al menos un producto en alerta (para el desplegable). */
  proveedoresConAlerta = computed(() => {
    const ids = new Set<string>();
    let haySin = false;
    for (const s of this.alertasSituacion()) {
      const productoProveedores = this.proveedorIdsDeProducto(s.producto_id);
      if (productoProveedores.length) productoProveedores.forEach(id => ids.add(id)); else haySin = true;
    }
    const lista = this.proveedores()
      .filter(p => ids.has(p.id))
      .map(p => ({ id: p.id, nombre: p.nombre }))
      .sort((a, b) => a.nombre.localeCompare(b.nombre));
    return { lista, haySin };
  });

  private pasaFiltroProveedor(s: StockItem): boolean {
    const f = this.filtroProveedorAlerta();
    if (f === 'todos') return true;
    const ids = this.proveedorIdsDeProducto(s.producto_id);
    return f === 'sin' ? ids.length === 0 : ids.includes(f);
  }

  alertasFiltradas = computed(() => {
    const q = normalizarTexto(this.busquedaAlertas().trim());
    return this.alertas().filter(s => this.pasaFiltroProveedor(s) && (!q || coincideTodosLosTerminos(q, [
      s.producto, s.codigo, s.codigo_barras, s.almacen,
    ])));
  });
  alertasOcultasFiltradas = computed(() => {
    const q = normalizarTexto(this.busquedaAlertas().trim());
    return this.alertasOcultas().filter(s => this.pasaFiltroProveedor(s) && (!q || coincideTodosLosTerminos(q, [
      s.producto, s.codigo, s.codigo_barras, s.almacen,
    ])));
  });

  ignorarAlerta(s: StockItem) {
    this.dialog.open(ConfirmDialog, {
      data: {
        title: 'Quitar alerta',
        message: `¿Ocultar la alerta de "${s.producto}" (${s.almacen})? Reaparecerá cuando el producto tenga movimiento de stock.`,
        confirmText: 'Quitar',
        cancelText: 'Cancelar',
        icon: 'visibility_off',
      },
    }).afterClosed().subscribe(ok => {
      if (!ok) return;
      this.inventarioService.ignorarAlerta(s.id).subscribe({
        next: () => {
          this.toast('Alerta ocultada', 'success');
          this.recargarStock();
        },
        error: err => this.toast(getErrorMessage(err, 'Error'), 'error'),
      });
    });
  }

  restaurarAlerta(s: StockItem) {
    this.inventarioService.restaurarAlerta(s.id).subscribe({
      next: () => {
        this.toast('Alerta restaurada', 'success');
        this.recargarStock();
      },
      error: err => this.toast(getErrorMessage(err, 'Error'), 'error'),
    });
  }

  restaurarAlertasOcultas() {
    this.inventarioService.restaurarAlertasTodas().subscribe({
      next: () => {
        this.toast('Alertas restauradas', 'success');
        this.verAlertasOcultas.set(false);
        this.recargarStock();
      },
      error: err => this.toast(getErrorMessage(err, 'Error'), 'error'),
    });
  }

  private recargarStock() {
    this.inventarioService.invalidarStock();
    this.inventarioService.getStock().subscribe(d => this.stock.set(d));
  }

  // Ubicación física (estante/pasillo) por producto+almacén
  ubicacionEditandoId = signal<string | null>(null);
  ubicacionDraft = '';

  puedeEditarUbicacion(s: any): boolean {
    return this.canProductosEditar() && !!s?.almacen_id;
  }

  iniciarEdicionUbicacion(s: any) {
    if (!this.puedeEditarUbicacion(s)) return;
    this.ubicacionEditandoId.set(s.id);
    this.ubicacionDraft = s.ubicacion || '';
  }

  cancelarEdicionUbicacion() {
    this.ubicacionEditandoId.set(null);
    this.ubicacionDraft = '';
  }

  guardarUbicacion(s: any) {
    const nueva = (this.ubicacionDraft || '').trim().slice(0, 50);
    this.ubicacionEditandoId.set(null);
    if (nueva === (s.ubicacion || '')) return;
    this.inventarioService.setUbicacionProducto(s.producto_id, s.almacen_id, nueva || null).subscribe({
      next: () => {
        s.ubicacion = nueva || null;
        this.toast('Ubicación actualizada', 'success');
        this.recargarStock();
      },
      error: err => this.toast(getErrorMessage(err, 'Error al actualizar la ubicación'), 'error'),
    });
  }

  // Ubicaciones con cantidad (picking físico por almacén)
  ubicacionesPorAlmacen = signal<Map<string, Ubicacion[]>>(new Map());
  desglosePorFila = signal<Map<string, StockUbicacionOut[]>>(new Map());
  desgloseAbiertoId = signal<string | null>(null);

  cargarUbicacionesAlmacenes(almacenes: Almacen[]) {
    for (const a of almacenes) {
      this.inventarioService.getUbicaciones(a.id).subscribe(lista => {
        this.ubicacionesPorAlmacen.update(m => new Map(m).set(a.id, lista));
      });
    }
  }

  ubicacionesDe(almacenId: string): Ubicacion[] {
    return this.ubicacionesPorAlmacen().get(almacenId) || [];
  }

  tieneUbicaciones(s: any): boolean {
    return this.ubicacionesDe(s?.almacen_id).length > 0;
  }

  toggleDesglose(s: any) {
    if (this.desgloseAbiertoId() === s.id) {
      this.desgloseAbiertoId.set(null);
      return;
    }
    this.desgloseAbiertoId.set(s.id);
    if (!this.desglosePorFila().has(s.id)) {
      this.inventarioService.getStockUbicacionesProducto(s.producto_id, s.almacen_id).subscribe(data => {
        this.desglosePorFila.update(m => new Map(m).set(s.id, data));
      });
    }
  }

  abrirGestionUbicaciones() {
    const almacenId = this.filtroAlmacen();
    if (almacenId === 'todos') return;
    const nombre = this.almacenes().find(a => a.id === almacenId)?.nombre || '';
    setTimeout(() => {
      const ref = this.dialog.open(UbicacionesManagerDialog, {
        width: '520px',
        data: { almacenId, almacenNombre: nombre },
      });
      ref.afterClosed().subscribe(() => {
        this.cargarUbicacionesAlmacenes(this.almacenes());
        this.desglosePorFila.set(new Map());
      });
    }, 0);
  }

  movimientosFiltrados = computed(() => {
    const q   = normalizarTexto(this.busquedaMov().trim());
    const tipo = this.filtroMovTipo();
    const alm  = this.filtroMovAlmacen();
    const estado = this.filtroMovEstado();
    const usuario = this.filtroMovUsuario();
    const proveedor = this.filtroMovProveedor();
    return this.movimientos().filter(m => {
      const matchesSearch = !q || coincideTodosLosTerminos(q, [
        this.getProductoNombre(m.producto_id), this.getProductoCodigo(m.producto_id),
        this.getProductoCodigoBarras(m.producto_id), m.usuario_nombre, m.proveedor_nombre,
        m.sucursal_nombre, m.numero_operacion,
      ]);
      const matchesTipo = !tipo || m.tipo === tipo;
      const matchesAlm = alm === 'todos' || m.almacen_id === alm;
      const matchesEstado = estado === 'todos' || (estado === 'anulados' ? m.anulado : !m.anulado);
      const matchesUsuario = usuario === 'todos' || m.usuario_id === usuario;
      const matchesProveedor = proveedor === 'todos' || (proveedor === 'sin' ? !m.proveedor_id : m.proveedor_id === proveedor);
      return matchesSearch && matchesTipo && matchesAlm && matchesEstado && matchesUsuario && matchesProveedor;
    });
  });

  movimientosUsuarios = computed(() => Array.from(new Map(
    this.movimientos().filter(m => m.usuario_id).map(m => [m.usuario_id!, m.usuario_nombre || m.usuario_id!])
  )).map(([id, nombre]) => ({ id, nombre })).sort((a, b) => a.nombre.localeCompare(b.nombre, 'es', { sensitivity: 'base' })));

  movimientosProveedores = computed(() => Array.from(new Map(
    this.movimientos().filter(m => m.proveedor_id).map(m => [m.proveedor_id!, m.proveedor_nombre || m.proveedor_id!])
  )).map(([id, nombre]) => ({ id, nombre })).sort((a, b) => a.nombre.localeCompare(b.nombre, 'es', { sensitivity: 'base' })));

  abrirDetalleMovimiento(m: MovimientoStock) { this.movimientoDetalle.set(m); }
  cerrarDetalleMovimiento() { this.movimientoDetalle.set(null); }
  irAVentaMovimiento(m: MovimientoStock) {
    this.router.navigate(['../historial-ventas'], { relativeTo: this.route, queryParams: { search: m.numero_operacion?.replace(/^VTA-/, '') || '' } });
  }
  irAOperacionMovimiento() { this.router.navigate(['../operaciones'], { relativeTo: this.route }); }

  productosPaginados  = computed(() => paginar(this.productosFiltrados(),  this.paginaProductos(),  this.pageSize()));
  stockPaginado       = computed(() => paginar(this.stockFiltrado(),        this.paginaStock(),      this.pageSize()));
  movimientosPaginados= computed(() => paginar(this.movimientosFiltrados(), this.paginaMovimientos(),this.pageSize()));

  totalPaginasP = computed(() => totalPaginas(this.productosFiltrados().length,  this.pageSize()));
  totalPaginasS = computed(() => totalPaginas(this.stockFiltrado().length,        this.pageSize()));
  totalPaginasM = computed(() => totalPaginas(this.movimientosFiltrados().length, this.pageSize()));

  isEntradaValida(): boolean {
    return !!this.entrada.producto_id &&
      !!this.entrada.almacen_id &&
      this.entrada.cantidad > 0;
  }

  preciosEntradaProducto = computed(() => {
    if (!this.entrada.producto_id) return { precio_compra: 0, precio_venta: 0 };
    const p = this.productos().find(x => x.id === this.entrada.producto_id);
    return {
      precio_compra: p?.precio_compra ? Number(p.precio_compra) : 0,
      precio_venta: p?.precio_venta ? Number(p.precio_venta) : 0
    };
  });

  // Cuando cambia el producto seleccionado, cargar sus precios en el formulario
  onEntradaProductoChange() {
    const precios = this.preciosEntradaProducto();
    this.entrada.precio_compra = precios.precio_compra;
    this.entrada.precio_venta = precios.precio_venta;
  }

  salidaValida = computed(() =>
    !!this.salida.producto_id &&
    !!this.salida.almacen_id &&
    this.salida.cantidad > 0
  );

  transferenciaValida = computed(() =>
    !!this.transferencia.almacen_origen_id &&
    !!this.transferencia.almacen_destino_id &&
    this.transferencia.almacen_origen_id !== this.transferencia.almacen_destino_id &&
    this.transferencia.detalles.length > 0
  );

  stockDisponibleSalida = computed(() => {
    if (!this.salida.producto_id || !this.salida.almacen_id) return null;
    const item = this.stock().find(s =>
      s.producto_id === this.salida.producto_id &&
      s.almacen_id  === this.salida.almacen_id
    );
    return item ? this.disponibleItem(item) : 0;
  });

  constructor(
    private inventarioService: InventarioService,
    private snackBar: MatSnackBar,
    public authService: AuthService,
    private filterPersistence: FilterPersistenceService,
    private cdr: ChangeDetectorRef,
  ) {
    this.restoreFilters();

    effect(() => {
      this.filterPersistence.save('inventario', {
        tabActivo: this.tabActivo(),
        busqueda: this.busqueda(),
        busquedaAlertas: this.busquedaAlertas(),
        filtroCategoria: this.filtroCategoria(),
        filtroProveedorProducto: this.filtroProveedorProducto(),
        filtroProveedorAlerta: this.filtroProveedorAlerta(),
        filtroEstadoProducto: this.filtroEstadoProducto(),
        filtroAlmacen: this.filtroAlmacen(),
        filtroCategoriaStock: this.filtroCategoriaStock(),
        filtroProveedorStock: this.filtroProveedorStock(),
        filtroEstadoStock: this.filtroEstadoStock(),
        incluirSinStock: this.incluirSinStock(),
        pageSize: this.pageSize(),
        busquedaMov: this.busquedaMov(),
        filtroMovTipo: this.filtroMovTipo(),
        filtroMovAlmacen: this.filtroMovAlmacen(),
        filtroMovEstado: this.filtroMovEstado(),
        filtroMovUsuario: this.filtroMovUsuario(),
        filtroMovProveedor: this.filtroMovProveedor(),
        filtroFechaDesde: this.filtroFechaDesde,
        filtroFechaHasta: this.filtroFechaHasta,
        ordenarPor: this.ordenarPor(),
        ordenDir: this.ordenDir(),
        loteFiltroProducto: this.loteFiltroProducto(),
        loteFiltroAlmacen: this.loteFiltroAlmacen(),
        loteFiltroSearch: this.loteFiltroSearch(),
        loteFiltroFechaDesde: this.loteFiltroFechaDesde(),
        loteFiltroFechaHasta: this.loteFiltroFechaHasta(),
      });
    });
  }

  private restoreFilters() {
    const saved = this.filterPersistence.restore('inventario');
    if (!saved) return;
    const tab = saved['tabActivo'] as TabId | undefined;
    if (tab && this.tabPermitido(tab)) this.tabActivo.set(tab);
    if (saved['busqueda']) this.busqueda.set(saved['busqueda']);
    if (saved['busquedaAlertas']) this.busquedaAlertas.set(saved['busquedaAlertas']);
    if (saved['filtroCategoria']) this.filtroCategoria.set(saved['filtroCategoria']);
    if (saved['filtroProveedorProducto']) this.filtroProveedorProducto.set(saved['filtroProveedorProducto']);
    if (saved['filtroProveedorAlerta']) this.filtroProveedorAlerta.set(saved['filtroProveedorAlerta']);
    if (saved['filtroEstadoProducto']) this.filtroEstadoProducto.set(saved['filtroEstadoProducto']);
    if (saved['filtroAlmacen']) this.filtroAlmacen.set(saved['filtroAlmacen']);
    if (saved['filtroCategoriaStock']) this.filtroCategoriaStock.set(saved['filtroCategoriaStock']);
    if (saved['filtroProveedorStock']) this.filtroProveedorStock.set(saved['filtroProveedorStock']);
    if (saved['filtroEstadoStock']) this.filtroEstadoStock.set(saved['filtroEstadoStock']);
    if (saved['incluirSinStock'] != null) this.incluirSinStock.set(saved['incluirSinStock']);
    if (saved['pageSize']) this.pageSize.set(saved['pageSize']);
    if (saved['busquedaMov']) this.busquedaMov.set(saved['busquedaMov']);
    if (saved['filtroMovTipo']) this.filtroMovTipo.set(saved['filtroMovTipo']);
    if (saved['filtroMovAlmacen']) this.filtroMovAlmacen.set(saved['filtroMovAlmacen']);
    if (saved['filtroMovEstado']) this.filtroMovEstado.set(saved['filtroMovEstado']);
    if (saved['filtroMovUsuario']) this.filtroMovUsuario.set(saved['filtroMovUsuario']);
    if (saved['filtroMovProveedor']) this.filtroMovProveedor.set(saved['filtroMovProveedor']);
    if (saved['filtroFechaDesde']) this.filtroFechaDesde = saved['filtroFechaDesde'];
    if (saved['filtroFechaHasta']) this.filtroFechaHasta = saved['filtroFechaHasta'];
    if (saved['ordenarPor']) this.ordenarPor.set(saved['ordenarPor']);
    if (saved['ordenDir']) this.ordenDir.set(saved['ordenDir']);
    if (saved['loteFiltroProducto']) this.loteFiltroProducto.set(saved['loteFiltroProducto']);
    if (saved['loteFiltroAlmacen']) this.loteFiltroAlmacen.set(saved['loteFiltroAlmacen']);
    if (saved['loteFiltroSearch']) this.loteFiltroSearch.set(saved['loteFiltroSearch']);
    if (saved['loteFiltroFechaDesde']) this.loteFiltroFechaDesde.set(saved['loteFiltroFechaDesde']);
    if (saved['loteFiltroFechaHasta']) this.loteFiltroFechaHasta.set(saved['loteFiltroFechaHasta']);
  }

  canProductosEditar(): boolean { return this.authService.canModuleAction('inventario', 'editar'); }
  canProductosEliminar(): boolean { return this.authService.canModuleAction('inventario', 'eliminar'); }
  canStockAjustar(): boolean { return this.authService.canModuleAction(['inventario', 'operaciones'], 'stock_ajustar'); }
  canVerProductos(): boolean { return this.authService.canAccess(['inventario']); }
  canVerStock(): boolean { return this.authService.canAccess(['inventario']); }
  canVerAlertas(): boolean { return this.authService.canAccess(['inventario']); }
  canVerMovimientos(): boolean { return this.authService.canAccess(['inventario']); }
  canVerCategorias(): boolean { return this.authService.canAccess(['inventario']); }
  canVerConteo(): boolean { return this.authService.canAccess(['inventario']); }
  canActualizarPrecios(): boolean { return this.authService.canModuleAction('inventario', 'editar'); }
  canVerSugerenciaPedido(): boolean { return this.authService.canAccess(['inventario']); }

  tabPermitido(t: TabId): boolean {
    if (t === 'productos' || t === 'stock' || t === 'alertas' || t === 'movimientos' || t === 'categorias') return this.canVerProductos();
    if (t === 'lotes') return this.canVerStock();
    if (t === 'conteo') return this.canVerConteo();
    if (t === 'ajustes') return this.canStockAjustar();
    if (t === 'actualizar-precios') return this.canActualizarPrecios();
    if (t === 'sugerencia-pedido') return this.canVerSugerenciaPedido();
    return false;
  }

  ngOnInit() {
    if (!this.tabPermitido(this.tabActivo())) {
      if (this.canVerProductos()) this.tabActivo.set('productos');
      else if (this.canVerStock()) this.tabActivo.set('stock');
      else if (this.canVerAlertas()) this.tabActivo.set('alertas');
      else if (this.canVerMovimientos()) this.tabActivo.set('movimientos');
      else if (this.canVerCategorias()) this.tabActivo.set('categorias');
      else if (this.canVerConteo()) this.tabActivo.set('conteo');
      else if (this.canActualizarPrecios()) this.tabActivo.set('actualizar-precios');
    }
    this.loadData();
    if (this.tabActivo() === 'ajustes') this.cargarAjustesHistorial();
    this.wsSubs = [
      this.ws.on('stock_actualizado').subscribe(() => this.refreshLive()),
      this.ws.on('venta_creada').subscribe(() => this.refreshLive()),
      this.ws.on('venta_anulada').subscribe(() => this.refreshLive()),
      this.ws.on('devolucion_creada').subscribe(() => this.refreshLive()),
      this.ws.on('devolucion_anulada').subscribe(() => this.refreshLive()),
      this.ws.on('producto_creado').subscribe(() => this.refreshLive()),
      this.ws.on('producto_actualizado').subscribe(() => this.refreshLive()),
      this.ws.on('producto_eliminado').subscribe(() => this.refreshLive()),
      this.ws.on('productos_importados').subscribe(() => this.refreshLive()),
      this.ws.on('productos_estado_actualizado').subscribe(() => this.refreshLive()),
      this.ws.on('categoria_creada').subscribe(() => this.refreshLive()),
      this.ws.on('categoria_actualizada').subscribe(() => this.refreshLive()),
      this.ws.on('categoria_eliminada').subscribe(() => this.refreshLive()),
      this.ws.on('proveedor_creado').subscribe(() => this.refreshLive()),
      this.ws.on('proveedor_actualizado').subscribe(() => this.refreshLive()),
      this.ws.on('proveedor_eliminado').subscribe(() => this.refreshLive()),
      this.ws.on('almacen_creado').subscribe(() => this.refreshLive()),
      this.ws.on('almacen_actualizado').subscribe(() => this.refreshLive()),
      this.ws.on('almacen_eliminado').subscribe(() => this.refreshLive()),
      this.ws.on('precios_actualizados').subscribe(() => this.refreshPreciosLive()),
      this.ws.on('precio_actualizado').subscribe(() => this.refreshPreciosLive()),
      this.ws.on('catalogo_actualizado').subscribe(() => this.refreshPreciosLive()),
      this.ws.on('ubicacion_creada').subscribe(() => this.refreshLive()),
      this.ws.on('ubicacion_actualizada').subscribe(() => this.refreshLive()),
      this.ws.on('ubicacion_eliminada').subscribe(() => this.refreshLive()),
    ];

    this.route.queryParams.subscribe(params => {
      const raw = params['tab'] as string | undefined;
      if (!raw) return;
      const valid = ['productos', 'stock', 'alertas', 'movimientos', 'categorias', 'lotes', 'conteo', 'ajustes', 'actualizar-precios', 'sugerencia-pedido'] as string[];
      const tab = (raw === 'precios' ? 'actualizar-precios' : raw) as TabId | undefined;
      if (tab && valid.includes(tab as string)) {
        this.setTab(tab);
        this.router.navigate([], { replaceUrl: true, queryParams: {} });
      }
    });
  }

  ngOnDestroy() {
    this.wsSubs.forEach(s => s.unsubscribe());
    if (this.refreshTimer) clearTimeout(this.refreshTimer);
  }

  private refreshLive() {
    if (this.refreshTimer) clearTimeout(this.refreshTimer);
    this.refreshTimer = setTimeout(() => this.loadData(), 500);
  }

  private refreshPreciosLive() {
    this.refreshLive();
    if (this.showPresentacionesPanel() && this.productoForm.id && this.preciosPresentacionPendientes().size === 0) {
      this.cargarComercialProducto(this.productoForm.id);
    }
  }

  loadData() {
    this.inventarioService.getProductos().subscribe({
      next: d => this.productos.set(d),
      error: () => console.error('[inventario] Error al cargar productos'),
    });
    this.inventarioService.getCategorias().subscribe({
      next: d => { this.categorias.set(d); },
      error: () => console.error('[inventario] Error al cargar categorías'),
    });
    this.inventarioService.getCategoriasGlobales().subscribe({
      next: d => this.categoriasGlobales.set(d || []),
      error: () => this.categoriasGlobales.set([]),
    });
    this.inventarioService.getAlmacenes().subscribe({
      next: d => { this.almacenes.set(d); this.cargarUbicacionesAlmacenes(d); },
      error: () => console.error('[inventario] Error al cargar almacenes'),
    });
    this.inventarioService.getProveedores().subscribe({
      next: d => this.proveedores.set(d),
      error: () => console.error('[inventario] Error al cargar proveedores'),
    });
    this.inventarioService.getCatalogoProductos().subscribe({
      next: d => this.catalogoProductos.set(d),
      error: () => console.error('[inventario] Error al cargar catálogo común'),
    });
    this.inventarioService.getStock().subscribe({
      next: d => this.stock.set(d),
      error: () => console.error('[inventario] Error al cargar stock'),
    });
    if (this.filtroEstadoProducto() !== 'activos') this.cargarProductosTodos();
    if (this.tabActivo() === 'movimientos') this.loadMovimientos();
  }

  private cargarProductosTodos() {
    this.cargandoInactivos.set(true);
    this.inventarioService.getProductosConInactivos().subscribe({
      next: d => { this.productosTodos.set(d); this.cargandoInactivos.set(false); },
      error: () => { this.productosTodos.set([]); this.cargandoInactivos.set(false); },
    });
  }

  setFiltroEstadoProducto(v: 'activos' | 'inactivos' | 'todos') {
    this.filtroEstadoProducto.set(v);
    this.paginaProductos.set(1);
    this.limpiarSeleccion();
    if (v !== 'activos') this.cargarProductosTodos();
  }

  // ─── Selección múltiple de productos ───
  estaSeleccionado(id: string): boolean { return this.seleccionProductos().has(id); }

  toggleSeleccion(id: string) {
    this.seleccionProductos.update(set => {
      const next = new Set(set);
      next.has(id) ? next.delete(id) : next.add(id);
      return next;
    });
  }

  toggleSeleccionPagina() {
    const ids = this.paginaProductosIds();
    const todos = this.todosPaginaSeleccionados();
    this.seleccionProductos.update(set => {
      const next = new Set(set);
      for (const id of ids) todos ? next.delete(id) : next.add(id);
      return next;
    });
  }

  seleccionarTodosFiltrados() {
    this.seleccionProductos.set(new Set(this.productosFiltrados().map(p => p.id)));
  }

  limpiarSeleccion() {
    if (this.seleccionProductos().size) this.seleccionProductos.set(new Set<string>());
  }

  toggleActivoProducto(p: Producto) {
    const activar = p.esta_activo === false;
    if (activar) {
      this.ejecutarCambioEstado([p.id], true);
      return;
    }
    this.dialog.open(ConfirmDialog, {
      width: '420px',
      data: {
        title: 'Desactivar producto',
        message: `¿Desactivar "${p.nombre}"?\n\nDejará de aparecer en ventas y nuevas operaciones comerciales. El stock y el historial se conservarán para su regularización.`,
        confirmText: 'Desactivar',
        cancelText: 'Cancelar',
        tone: 'danger',
        icon: 'block',
      },
    }).afterClosed().subscribe(ok => { if (ok) this.ejecutarCambioEstado([p.id], false); });
  }

  cambiarEstadoSeleccionados(activar: boolean) {
    const sel = this.seleccionProductos();
    const ids = this.productosVista()
      .filter(p => sel.has(p.id) && (activar ? p.esta_activo === false : p.esta_activo !== false))
      .map(p => p.id);
    if (ids.length === 0) {
      this.toast(activar ? 'No hay productos inactivos en la selección' : 'No hay productos activos en la selección', 'warning');
      return;
    }
    const accion = activar ? 'Activar' : 'Desactivar';
    this.dialog.open(ConfirmDialog, {
      width: '440px',
      data: {
        title: `${accion} ${ids.length} producto(s)`,
        message: activar
          ? `Se activarán ${ids.length} producto(s) y volverán a estar disponibles para ventas y listados.`
          : `Se desactivarán ${ids.length} producto(s). El stock y el historial se conservarán para su regularización.`,
        confirmText: accion,
        cancelText: 'Cancelar',
        tone: activar ? 'default' : 'danger',
        icon: activar ? 'check_circle' : 'block',
      },
    }).afterClosed().subscribe(ok => { if (ok) this.ejecutarCambioEstado(ids, activar); });
  }

  private ejecutarCambioEstado(ids: string[], activar: boolean) {
    this.procesandoEstado.set(true);
    this.inventarioService.cambiarEstadoProductos(ids, activar).subscribe({
      next: res => {
        this.procesandoEstado.set(false);
        this.limpiarSeleccion();
        this.cargarProductosTodos();
        this.loadData();
        const base = `${res.actualizados} producto(s) ${activar ? 'activados' : 'desactivados'}`;
        if (res.omitidos?.length) {
          const detalle = res.omitidos
            .map(o => `• ${o.codigo || o.id}: ${o.motivo}`)
            .join('\n');
          this.dialog.open(ConfirmDialog, {
            width: '480px',
            data: {
              title: `${base} · ${res.omitidos.length} omitido(s)`,
              message: detalle,
              confirmText: 'Entendido',
              cancelText: 'Cerrar',
              icon: 'info',
            },
          });
        } else {
          this.toast(base, 'success');
        }
      },
      error: err => {
        this.procesandoEstado.set(false);
        this.toast(getErrorMessage(err, 'Error al cambiar el estado'), 'error');
      },
    });
  }

  private formatDate(d: Date): string {
    const ye = d.getFullYear();
    const mo = String(d.getMonth() + 1).padStart(2, '0');
    const da = String(d.getDate()).padStart(2, '0');
    return `${ye}-${mo}-${da}`;
  }

  loadMovimientos() {
    const tipo = this.filtroMovTipo() || undefined;
    const alm  = this.filtroMovAlmacen() !== 'todos' ? this.filtroMovAlmacen() : undefined;
    const fechaDesde = this.filtroFechaDesde || undefined;
    const fechaHasta = this.filtroFechaHasta || undefined;
    const ordenarPor = this.ordenarPor() || 'fecha';
    const orden = this.ordenDir() || 'desc';
    
    this.inventarioService.getMovimientos(tipo, undefined, alm, fechaDesde, fechaHasta, ordenarPor, orden).subscribe({
      next: d => this.movimientos.set(d), error: () => this.movimientos.set([])
    });
  }

  setTab(t: TabId) {
    if (!this.tabPermitido(t)) {
      return;
    }
    this.tabActivo.set(t);
    this.busqueda.set('');
    this.paginaProductos.set(1);
    this.paginaStock.set(1);
    this.paginaMovimientos.set(1);
    if (t === 'movimientos' && this.movimientos().length === 0) this.loadMovimientos();
    if (t === 'lotes') this.cargarLotes();
    if (t === 'conteo') this.cargarConteos();
    if (t === 'ajustes') this.cargarAjustesHistorial();
  }

  cargarLotes() {
    this.loadingLotes.set(true);
    this.historiales.set({});
    this.loteExpandidoId.set(null);
    this.inventarioService.getLotes({
      productoId: this.loteFiltroProducto() || undefined,
      almacenId: this.loteFiltroAlmacen() || undefined,
      soloConStock: this.loteSoloConStock(),
      search: this.loteFiltroSearch() || undefined,
      fechaDesde: this.loteFiltroFechaDesde() || undefined,
      fechaHasta: this.loteFiltroFechaHasta() || undefined,
    }).subscribe({
      next: d => { this.lotes.set(d); this.loadingLotes.set(false); },
      error: () => { this.lotes.set([]); this.loadingLotes.set(false); },
    });
  }

  aplicarFiltrosLotes() {
    this.cargarLotes();
  }

  origenLote(l: Lote): string {
    const n = (l.nota || '');
    if (n.startsWith('Ajuste autom')) return 'Auto-ajuste';
    if (n.startsWith('Devolución')) return 'Devolución';
    return 'Manual';
  }

  limpiarFiltrosLotes() {
    this.loteFiltroProducto.set('');
    this.loteFiltroAlmacen.set('');
    this.loteFiltroSearch.set('');
    this.loteFiltroFechaDesde.set('');
    this.loteFiltroFechaHasta.set('');
    this.cargarLotes();
  }

  editarPrecioItem(item: LoteItem, lote: Lote) {
    this.loteEditandoId.set(item.id);
    this.loteEditPrecio = item.precio_venta ?? null;
  }

  guardarPrecioItem(item: LoteItem, lote: Lote) {
    const precio = this.loteEditPrecio;
    this.loteEditandoId.set(null);
    if (precio === null || precio === item.precio_venta) return;
    this.inventarioService.updateItemLote(lote.id, item.id, { precio_venta: precio }).subscribe({
      next: () => this.cargarLotes(),
      error: () => this.cargarLotes(),
    });
  }

  abrirCrearLote() {
    if (!this.canStockAjustar()) return;
    const pid = this.loteFiltroProducto();
    this.loteForm = {
      almacen_id: '',
      numero_lote: '',
      items: pid ? [{ producto_id: pid, costo_unitario: 0, cantidad: 0 }] : [],
    };
    this.showModalCrearLote.set(true);
  }

  crearLote() {
    if (!this.canStockAjustar()) return;
    const f = this.loteForm;
    if (!f.almacen_id || f.items.length === 0) {
      this.snackBar.open('Seleccione un almacén y agregue al menos un producto.', 'Cerrar', { duration: 3500 });
      return;
    }
    if (f.items.some(i => !i.producto_id || !Number.isFinite(i.cantidad) || i.cantidad <= 0 || !Number.isFinite(i.costo_unitario) || i.costo_unitario <= 0)) {
      this.snackBar.open('Cada producto debe tener cantidad y costo mayores a cero.', 'Cerrar', { duration: 4000 });
      return;
    }
    if (new Set(f.items.map(i => i.producto_id)).size !== f.items.length) {
      this.snackBar.open('No repita productos dentro del mismo lote.', 'Cerrar', { duration: 4000 });
      return;
    }
    this.inventarioService.createLote({
      almacen_id: f.almacen_id,
      numero_lote: f.numero_lote || undefined,
      items: f.items.map(i => ({
        producto_id: i.producto_id,
        costo_unitario: i.costo_unitario,
        precio_venta: i.precio_venta || undefined,
        cantidad: i.cantidad,
      })),
    }).subscribe({
      next: () => {
        this.showModalCrearLote.set(false);
        this.snackBar.open('Lote registrado como entrada de inventario.', 'Cerrar', { duration: 3500 });
        this.recargarStock();
        this.cargarLotes();
      },
      error: error => this.snackBar.open(getErrorMessage(error, 'No se pudo registrar el lote.'), 'Cerrar', { duration: 5000 }),
    });
  }

  toggleHistorial(l: Lote) {
    if (this.loteExpandidoId() === l.id) {
      this.loteExpandidoId.set(null);
      return;
    }
    if (this.historiales()[l.id]) {
      this.loteExpandidoId.set(l.id);
      return;
    }
    this.cargandoHistorial.update(d => ({ ...d, [l.id]: true }));
    this.inventarioService.getLoteHistorial(l.id).subscribe({
      next: h => {
        this.historiales.update(d => ({ ...d, [l.id]: h }));
        this.loteExpandidoId.set(l.id);
        this.cargandoHistorial.update(d => ({ ...d, [l.id]: false }));
      },
      error: () => {
        this.toast('Error al cargar historial del lote', 'error');
        this.cargandoHistorial.update(d => ({ ...d, [l.id]: false }));
      },
    });
  }

  setBusqueda(v: string) {
    this.busqueda.set(v);
    this.paginaProductos.set(1);
    this.paginaStock.set(1);
  }

  setCategoriaProductos(v: string) {
    this.filtroCategoria.set(v);
    this.paginaProductos.set(1);
  }

  setProveedorProducto(v: string) {
    this.filtroProveedorProducto.set(v);
    this.paginaProductos.set(1);
  }

  limpiarFiltrosProductos() {
    this.busqueda.set('');
    this.filtroCategoria.set('todas');
    this.filtroProveedorProducto.set('todos');
    this.setFiltroEstadoProducto('activos');
    this.paginaProductos.set(1);
  }

  limpiarFiltrosStock() {
    this.busqueda.set('');
    this.filtroAlmacen.set('todos');
    this.filtroCategoriaStock.set('todas');
    this.filtroProveedorStock.set('todos');
    this.filtroEstadoStock.set('todos');
    this.incluirSinStock.set(false);
    this.paginaStock.set(1);
  }

  limpiarFiltrosAlertas() {
    this.busquedaAlertas.set('');
    this.filtroProveedorAlerta.set('todos');
  }

  limpiarFiltrosConteo() {
    this.conteoBusqueda.set('');
    this.conteoFiltroCategoria.set('todas');
    this.conteoFiltroProveedor.set('todos');
    this.conteoFiltroMarca.set('todas');
    this.conteoFiltroUbicacion.set('todas');
  }

  limpiarFiltrosAjustesHistorial() {
    this.ajusteHistorialBusqueda.set('');
    this.ajusteHistorialAlmacen.set('todos');
  }

  limpiarFiltrosProductosAjuste() {
    this.ajusteBusqueda.set('');
    this.ajusteFiltroCat.set('todas');
    this.ajusteFiltroProveedor.set('todos');
    this.ajusteFiltroMarca.set('todas');
  }

  setBusquedaMov(v: string) {
    this.busquedaMov.set(v);
    this.paginaMovimientos.set(1);
  }

  setEstadoStock(v: 'todos' | 'agotado' | 'bajo' | 'ok') {
    this.filtroEstadoStock.set(v);
    this.paginaStock.set(1);
  }

  setCategoriaStock(v: string) {
    this.filtroCategoriaStock.set(v);
    this.paginaStock.set(1);
  }

  setProveedorStock(v: string) {
    this.filtroProveedorStock.set(v);
    this.paginaStock.set(1);
  }

  setAlmacen(v: string) {
    this.filtroAlmacen.set(v);
    this.paginaProductos.set(1);
    this.paginaStock.set(1);
  }

  stockTotal(id: string): number {
    return this.stock().filter(s => s.producto_id === id).reduce((s, x) => s + x.cantidad, 0);
  }

  stockDisponibleTotal(id: string): number {
    return this.stock().filter(s => s.producto_id === id).reduce((total, item) => total + this.disponibleItem(item), 0);
  }

  disponibleItem(s: StockItem): number {
    const disponible = Number(s.disponible ?? (Number(s.cantidad || 0) - Number(s.reservado || 0)));
    return Math.max(0, Number.isFinite(disponible) ? disponible : 0);
  }

  estadoProducto(p: Producto): 'ok' | 'bajo' | 'agotado' {
    const filas = this.stock().filter(s => s.producto_id === p.id);
    const min = p.stock_minimo ? Number(p.stock_minimo) : 0;
    if (!filas.length || filas.some(s => this.disponibleItem(s) <= 0)) return 'agotado';
    if (filas.some(s => this.disponibleItem(s) <= min)) return 'bajo';
    return 'ok';
  }

  estadoItem(s: StockItem): 'ok' | 'bajo' | 'agotado' {
    const disponible = this.disponibleItem(s);
    if (disponible <= 0) return 'agotado';
    if (disponible <= s.stock_minimo) return 'bajo';
    return 'ok';
  }

  margen(p: Producto): number {
    const pc = p.precio_compra ? Number(p.precio_compra) : 0;
    const pv = p.precio_venta  ? Number(p.precio_venta)  : 0;
    return pc ? Math.round(((pv - pc) / pc) * 100) : 0;
  }

  pct(s: StockItem): number {
    return s.stock_minimo
      ? Math.min(100, Math.round((this.disponibleItem(s) / (s.stock_minimo * 2)) * 100))
      : 100;
  }

  min(a: number, b: number) { return Math.min(a, b); }

  getCategoriaNombre(catId?: string): string {
    if (!catId) return 'Sin categoría';
    return this.categorias().find(c => c.id === catId)?.nombre ?? 'Sin categoría';
  }

  getCategoriaGlobalNombre(catId?: string | null): string {
    if (!catId) return 'Sin clasificación global';
    const cat = this.categoriasGlobales().find(item => item.id === catId);
    if (!cat) return 'Clasificación pendiente';
    const padre = cat.padre_id ? this.categoriasGlobales().find(item => item.id === cat.padre_id) : null;
    return padre ? `${padre.nombre} / ${cat.nombre}` : cat.nombre;
  }

  getProductoCategoriaGlobalNombre(producto: Producto): string {
    const local = this.categorias().find(cat => cat.id === producto.categoria_id);
    return this.getCategoriaGlobalNombre(local?.categoria_global_id);
  }

  getProveedorNombre(provId?: string): string {
    if (!provId) return '—';
    return this.proveedores().find(p => p.id === provId)?.nombre ?? '—';
  }

  proveedorProductoSeleccionado(proveedorId: string): boolean {
    return (this.productoForm.proveedores || []).some(
      item => item.proveedor_id === proveedorId && item.esta_activo !== false,
    );
  }

  toggleProveedorProducto(proveedorId: string, checked: boolean) {
    const actuales = [...(this.productoForm.proveedores || [])];
    if (checked) {
      if (!actuales.some(item => item.proveedor_id === proveedorId)) {
        actuales.push({
          proveedor_id: proveedorId,
          proveedor_nombre: this.getProveedorNombre(proveedorId),
          es_principal: actuales.length === 0,
          esta_activo: true,
        });
      }
    } else {
      const removidoEraPrincipal = actuales.some(item => item.proveedor_id === proveedorId && item.es_principal);
      const restantes = actuales.filter(item => item.proveedor_id !== proveedorId);
      if (removidoEraPrincipal && restantes.length) restantes[0] = { ...restantes[0], es_principal: true };
      this.productoForm.proveedores = restantes;
      this.productoForm.proveedor_id = restantes.find(item => item.es_principal)?.proveedor_id || restantes[0]?.proveedor_id;
      return;
    }
    this.productoForm.proveedores = actuales;
    const principal = actuales.find(item => item.es_principal) || actuales[0];
    this.productoForm.proveedor_id = principal?.proveedor_id;
  }

  seleccionarProveedorPrincipal(proveedorId: string) {
    if (!this.proveedorProductoSeleccionado(proveedorId)) return;
    this.productoForm.proveedores = (this.productoForm.proveedores || []).map(item => ({
      ...item,
      es_principal: item.proveedor_id === proveedorId,
    }));
    this.productoForm.proveedor_id = proveedorId;
  }

  getProductoProveedoresLabel(producto: Producto): string {
    const activos = (producto.proveedores || []).filter(item => item.esta_activo !== false);
    if (!activos.length) return this.getProveedorNombre(producto.proveedor_id);
    return activos
      .map(item => `${item.proveedor_nombre || this.getProveedorNombre(item.proveedor_id)}${item.es_principal ? ' (principal)' : ''}`)
      .join(', ');
  }

  getAlmacenNombre(id: string): string {
    return this.almacenes().find(a => a.id === id)?.nombre ?? id;
  }

  getProductoNombre(id: string): string {
    return this.productos().find(p => p.id === id)?.nombre ?? id;
  }

  getProductoCodigo(id: string): string {
    return this.productos().find(p => p.id === id)?.codigo ?? '';
  }

  getProductoPrecioCompra(id: string): number | null {
    const p = this.productos().find(p => p.id === id);
    return p?.precio_compra ?? null;
  }

  getProductoCodigoBarras(id: string): string {
    return this.productos().find(p => p.id === id)?.codigo_barras ?? '';
  }

  getTipoLabel(tipo: string): string {
    const map: Record<string, string> = {
      entrada:            'Entrada',
      salida:             'Salida',
      transferencia_out:  'Transferencia (envío)',
      transferencia_in:   'Transferencia (recepción)',
      ajuste:             'Ajuste',
      ajuste_entrada:     'Ajuste (entrada)',
      ajuste_salida:      'Ajuste (salida)',
      conversion_out:     'Conversión (salida)',
      conversion_in:      'Conversión (entrada)',
    };
    return map[tipo] ?? tipo;
  }

  getCantidadVariacion(movimiento: MovimientoStock): number {
    return obtenerCantidadFirmada(movimiento.tipo, movimiento.cantidad);
  }

  getTipoClase(tipo: string, numeroOperacion?: string): string {
    // Movimientos de venta POS → badge azul/info
    if (numeroOperacion && numeroOperacion.startsWith('VTA-')) return 'badge-venta';
    if (tipo === 'entrada' || tipo === 'transferencia_in' || tipo === 'ajuste_entrada' || tipo === 'conversion_in') return 'badge-ok';
    if (tipo === 'salida'  || tipo === 'transferencia_out' || tipo === 'ajuste_salida' || tipo === 'conversion_out') return 'badge-danger';
    return 'badge-warn';
  }

  getTipoIcono(tipo: string, numeroOperacion?: string): string {
    if (numeroOperacion && numeroOperacion.startsWith('VTA-')) return 'shopping_cart';
    if (tipo === 'entrada' || tipo === 'transferencia_in' || tipo === 'ajuste_entrada' || tipo === 'conversion_in') return 'add_circle';
    if (tipo === 'salida'  || tipo === 'transferencia_out' || tipo === 'ajuste_salida' || tipo === 'conversion_out') return 'remove_circle';
    return 'tune';
  }

  guardarCampo(p: Producto, campo: 'precio_compra' | 'precio_venta', valor: string) {
    const num = Number(valor);
    if (isNaN(num) || num < 0) return;
    if (num === Number(p[campo])) return;
    this.inventarioService.updateProducto(p.id, { [campo]: num }).subscribe({
      next: () => {
        this.productos.update(lista =>
          lista.map(x => x.id === p.id ? { ...x, [campo]: num } : x)
        );
        this.toast(campo === 'precio_compra' ? 'P. Compra actualizado' : 'P. Venta actualizado');
      },
      error: (err) => this.toast(getErrorMessage(err, 'Error al actualizar'), 'error'),
    });
  }

  // ─── Conteo Físico ───
  cargarConteos() {
    this.loadingConteos.set(true);
    this.inventarioService.getConteos().subscribe({
      next: d => { this.conteos.set(d || []); this.loadingConteos.set(false); },
      error: () => { this.conteos.set([]); this.loadingConteos.set(false); }
    });
  }

  abrirNuevoConteo() {
    this.conteoNuevoAlmacen = '';
    this.conteoIncluirSinStock = false;
    this.showConteoNuevo.set(true);
  }

  crearConteo() {
    if (!this.conteoNuevoAlmacen) { this.toast('Selecciona un almacén', 'error'); return; }
    this.conteoGuardando = true;
    this.inventarioService.crearConteo({ almacen_id: this.conteoNuevoAlmacen, incluir_sin_stock: this.conteoIncluirSinStock }).subscribe({
      next: conteo => {
        this.conteoGuardando = false;
        this.inventarioService.iniciarConteo(conteo.id, { almacen_id: this.conteoNuevoAlmacen, incluir_sin_stock: this.conteoIncluirSinStock }).subscribe({
          next: iniciado => {
            this.showConteoNuevo.set(false);
            this.resetDetalleLotesConteo();
            this.conteoActivo.set(iniciado);
            this.cargarConteos();
          },
          error: err => { this.toast(getErrorMessage(err, 'Error al iniciar conteo'), 'error'); this.cargarConteos(); }
        });
      },
      error: err => { this.conteoGuardando = false; this.toast(getErrorMessage(err, 'Error al crear conteo'), 'error'); }
    });
  }

  continuarConteo(conteo: ConteoFisico) {
    this.loadingConteos.set(true);
    this.inventarioService.getConteo(conteo.id).subscribe({
      next: d => { this.resetDetalleLotesConteo(); this.conteoActivo.set(this.normalizarConteo(d)); this.loadingConteos.set(false); },
      error: err => { this.toast(getErrorMessage(err, 'Error al cargar conteo'), 'error'); this.loadingConteos.set(false); }
    });
  }

  private normalizarConteo(conteo: ConteoFisico): ConteoFisico {
    if (!conteo?.detalles) return conteo;
    return { ...conteo, detalles: conteo.detalles.map(d => ({
      ...d,
      cantidad_contada: d.cantidad_contada !== null ? Math.round(d.cantidad_contada * 1_000_000) / 1_000_000 : null,
      diferencia: d.diferencia !== null ? Math.round(d.diferencia * 1_000_000) / 1_000_000 : null
    })) };
  }

  verConteo(conteo: ConteoFisico) {
    this.loadingConteos.set(true);
    this.inventarioService.getConteo(conteo.id).subscribe({
      next: d => { this.resetDetalleLotesConteo(); this.conteoActivo.set(this.normalizarConteo(d)); this.loadingConteos.set(false); },
      error: err => { this.toast(getErrorMessage(err, 'Error al cargar conteo'), 'error'); this.loadingConteos.set(false); }
    });
  }

  cerrarConteoActivo() {
    this.conteoActivo.set(null);
    this.conteoBusqueda.set('');
    this.conteoFiltroCategoria.set('todas');
    this.conteoFiltroProveedor.set('todos');
    this.conteoFiltroMarca.set('todas');
    this.conteoFiltroUbicacion.set('todas');
    this.conteoProductoResaltado.set(null);
    this.resetDetalleLotesConteo();
  }

  private resetDetalleLotesConteo() {
    this.conteoLotesAbiertos.set(new Set<string>());
    this.conteoLotesPorProducto.set({});
    this.conteoLotesCargando.set(new Set<string>());
    this.conteoLotesError.set({});
  }

  escanearEnConteo() {
    const dialogRef = this.dialog.open(BarcodeScannerDialog, {
      panelClass: 'scanner-dialog-panel',
      autoFocus: false,
      restoreFocus: false,
    });
    dialogRef.afterClosed().subscribe((code?: string) => {
      const value = (code || '').trim();
      if (!value) return;
      const conteo = this.conteoActivo();
      if (!conteo) return;

      let found = conteo.detalles.find(d =>
        (d.producto_codigo && d.producto_codigo.toLowerCase() === value.toLowerCase()) ||
        (d.producto_codigo_barras && d.producto_codigo_barras.toLowerCase() === value.toLowerCase())
      );
      if (!found) {
        const product = this.productos().find(p =>
          (p.presentaciones || []).some(presentation =>
            (presentation.codigo_barras || '').trim().toLowerCase() === value.toLowerCase()
          )
        );
        if (product) found = conteo.detalles.find(d => d.producto_id === product.id);
      }
      if (found) {
        this.buscarYResaltarProducto(found.producto_id);
        return;
      }

      this.toast('Producto no encontrado en este conteo. Busca por nombre o código.', 'warning');
    });
  }

  buscarYResaltarProducto(productoId: string) {
    this.conteoProductoResaltado.set(productoId);
    this.conteoBusqueda.set('');
    this.conteoFiltroCategoria.set('todas');
    this.conteoFiltroProveedor.set('todos');
    this.conteoFiltroMarca.set('todas');
    this.conteoFiltroUbicacion.set('todas');
    setTimeout(() => {
      const row = document.getElementById(`conteo-fila-${productoId}`);
      if (row) {
        row.scrollIntoView({ behavior: 'smooth', block: 'center' });
      }
    }, 100);
    setTimeout(() => this.conteoProductoResaltado.set(null), 2500);
  }

  actualizarLineaConteo(detalle: ConteoDetalleItem, valor: any) {
    const raw = (valor === null || valor === undefined || valor === '' || isNaN(Number(valor))) ? null : Number(valor);
    const val = raw !== null && raw >= 0 ? Math.round(raw * 1_000_000) / 1_000_000 : null;
    detalle.cantidad_contada = val;
    detalle.diferencia = val !== null ? Math.round((val - detalle.stock_sistema) * 1_000_000) / 1_000_000 : null;
  }

  actualizarCostoLineaConteo(detalle: ConteoDetalleItem, valor: any) {
    const raw = (valor === null || valor === undefined || valor === '' || isNaN(Number(valor))) ? null : Number(valor);
    detalle.costo_unitario = raw !== null ? Math.round(raw * 100) / 100 : null;
  }

  usarCostoSugeridoConteo(detalle: ConteoDetalleItem) {
    const costo = Number(detalle.costo_sugerido || 0);
    if (!Number.isFinite(costo) || costo <= 0) {
      this.toast('No existe un costo sugerido válido para este producto', 'warning');
      return;
    }
    detalle.costo_unitario = Math.round(costo * 100) / 100;
  }

  conteoLotesEstaAbierto(productoId: string): boolean {
    return this.conteoLotesAbiertos().has(productoId);
  }

  conteoLotesEstaCargando(productoId: string): boolean {
    return this.conteoLotesCargando().has(productoId);
  }

  lotesDetalleConteo(productoId: string): Array<{ lote: Lote; item: LoteItem }> {
    return (this.conteoLotesPorProducto()[productoId] || []).flatMap(lote =>
      (lote.items || [])
        .filter(item => item.producto_id === productoId && Number(item.cantidad_restante) > 0)
        .map(item => ({ lote, item }))
    );
  }

  toggleLotesConteo(detalle: ConteoDetalleItem) {
    const abiertos = new Set(this.conteoLotesAbiertos());
    if (abiertos.has(detalle.producto_id)) {
      abiertos.delete(detalle.producto_id);
      this.conteoLotesAbiertos.set(abiertos);
      return;
    }
    abiertos.add(detalle.producto_id);
    this.conteoLotesAbiertos.set(abiertos);
    if (this.conteoLotesPorProducto()[detalle.producto_id]) return;

    const conteo = this.conteoActivo();
    if (!conteo) return;
    const cargando = new Set(this.conteoLotesCargando());
    cargando.add(detalle.producto_id);
    this.conteoLotesCargando.set(cargando);
    this.conteoLotesError.update(current => ({ ...current, [detalle.producto_id]: '' }));
    this.inventarioService.getLotes({
      productoId: detalle.producto_id,
      almacenId: conteo.almacen_id,
      soloConStock: true,
      limit: 200,
    }).pipe(finalize(() => {
      const pendientes = new Set(this.conteoLotesCargando());
      pendientes.delete(detalle.producto_id);
      this.conteoLotesCargando.set(pendientes);
    })).subscribe({
      next: lotes => this.conteoLotesPorProducto.update(current => ({
        ...current,
        [detalle.producto_id]: lotes || [],
      })),
      error: err => this.conteoLotesError.update(current => ({
        ...current,
        [detalle.producto_id]: getErrorMessage(err, 'No se pudieron cargar los lotes'),
      })),
    });
  }

  private lineasActualesConteo(conteo: ConteoFisico) {
    return conteo.detalles
      .filter(d => d.cantidad_contada !== null)
      .map(d => ({
        producto_id: d.producto_id,
        cantidad_contada: d.cantidad_contada,
        costo_unitario: d.costo_unitario,
        desglose_ubicaciones: d.desglose_ubicaciones || undefined,
      }));
  }

  conteoAlmacenTieneUbicaciones(): boolean {
    const conteo = this.conteoActivo();
    if (!conteo) return false;
    return this.ubicacionesDe(conteo.almacen_id).length > 0;
  }

  actualizarDesgloseLineaConteo(detalle: ConteoDetalleItem, ubicacionId: string, valor: any) {
    const raw = (valor === null || valor === undefined || valor === '' || isNaN(Number(valor))) ? 0 : Number(valor);
    const desglose = { ...(detalle.desglose_ubicaciones || {}) };
    desglose[ubicacionId] = Math.max(0, Math.round(raw * 1_000_000) / 1_000_000);
    detalle.desglose_ubicaciones = desglose;
    const total = Object.values(desglose).reduce((acc, v) => acc + (v || 0), 0);
    this.actualizarLineaConteo(detalle, Object.keys(desglose).length ? total : null);
  }

  guardarConteoProgreso() {
    const conteo = this.conteoActivo();
    if (!conteo) return;
    const lineas = this.lineasActualesConteo(conteo);
    if (lineas.length === 0) { this.toast('No hay productos contados para guardar', 'warning'); return; }
    this.conteoGuardando = true;
    this.inventarioService.guardarLineasConteo(conteo.id, lineas).subscribe({
      next: saved => {
        this.conteoGuardando = false;
        this.conteoActivo.set(this.normalizarConteo(saved));
        this.toast('Progreso guardado', 'check_circle');
        this.cargarConteos();
      },
      error: err => { this.conteoGuardando = false; this.toast(getErrorMessage(err, 'Error al guardar'), 'error'); }
    });
  }

  completarConteo() {
    const conteo = this.conteoActivo();
    if (!conteo) return;
    const total = conteo.detalles.length;
    const contados = conteo.detalles.filter(d => d.cantidad_contada !== null).length;
    const sinContar = total - contados;
    const conDiferencia = conteo.detalles.filter(d => d.diferencia !== null && d.diferencia !== 0).length;
    const sobrantes = conteo.detalles.filter(d => d.diferencia !== null && d.diferencia > 0);
    const sobrantesSinCosto = sobrantes.filter(d => !d.costo_unitario);

    if (sinContar > 0) {
      this.toast(`Faltan ${sinContar} producto(s) por contar antes de finalizar`, 'warning');
      return;
    }

    let mensaje = `Productos contados: ${contados} de ${total}`;
    if (conDiferencia > 0) mensaje += `\n\nSe aplicarán ${conDiferencia} ajustes de stock.`;
    else if (conDiferencia === 0 && contados > 0) mensaje += `\n\nNo hay diferencias. El stock no cambiará.`;
    if (conteo.total_inconsistencias_lotes > 0) {
      mensaje += `\n\nAdvertencia: ${conteo.total_inconsistencias_lotes} producto(s) tienen diferencia entre stock y lotes. Revisa su detalle.`;
    }

    if (sobrantesSinCosto.length > 0) {
      this.toast(`${sobrantesSinCosto.length} sobrante(s) sin costo unitario. Indica el costo en cada producto sobrante.`, 'warning');
      return;
    }

    this.dialog.open(ConfirmDialog, {
      width: '440px',
      data: {
        title: 'Finalizar conteo',
        message: mensaje,
        confirmText: 'Finalizar',
        cancelText: 'Cancelar',
        icon: 'checklist',
      }
    }).afterClosed().subscribe(confirmed => {
      if (!confirmed) return;

      this.conteoGuardando = true;
      const lineas = this.lineasActualesConteo(conteo);
      const guardar$ = lineas.length
        ? this.inventarioService.guardarLineasConteo(conteo.id, lineas)
        : of(conteo);
      guardar$.pipe(
        switchMap(() => this.inventarioService.completarConteo(conteo.id))
      ).subscribe({
        next: completado => {
          this.conteoGuardando = false;
          this.conteoActivo.set(null);
          this.toast('Conteo finalizado y stock ajustado', 'check_circle');
          this.cargarConteos();
          this.inventarioService.invalidateProductos();
          this.inventarioService.invalidateStock();
          this.loadData();
          if (this.tabActivo() === 'movimientos') this.loadMovimientos();
        },
        error: err => { this.conteoGuardando = false; this.toast(getErrorMessage(err, 'Error al completar'), 'error'); }
      });
    });
  }

  private conteoReporteData(conteo: ConteoFisico) {
    const header: DocHeader = {
      title: `Conteo físico ${conteo.numero || ''}`.trim(),
      subtitle: 'Ferretería Unión',
      filters: [
        { label: 'Almacén', value: conteo.almacen_nombre || '-' },
        { label: 'Estado', value: this.conteoEstadoLabel(conteo.estado) },
        { label: 'Responsable', value: conteo.usuario_nombre || '-' },
      ]
    };
    const rows = conteo.detalles.map(d => ({
      codigo: d.producto_codigo || '-',
      nombre: d.producto_nombre,
      marca: d.producto_marca || '-',
      stock_sistema: d.stock_sistema,
      cantidad_contada: d.cantidad_contada ?? '-',
      diferencia: d.diferencia ?? '-',
      costo_unitario: d.costo_unitario ?? '-',
    }));
    return { header, rows };
  }

  exportarConteoExcel() {
    const conteo = this.conteoActivo();
    if (!conteo) return;
    const { header, rows } = this.conteoReporteData(conteo);
    const columns = [
      { key: 'codigo', header: 'Código' },
      { key: 'nombre', header: 'Producto' },
      { key: 'marca', header: 'Marca' },
      { key: 'stock_sistema', header: 'Stock sistema' },
      { key: 'cantidad_contada', header: 'Cantidad contada' },
      { key: 'diferencia', header: 'Diferencia' },
      { key: 'costo_unitario', header: 'Costo unitario' },
    ];
    this.reportingService.generarExcel(header, columns, rows, `conteo_${conteo.numero || conteo.id}_${this.formatDate(new Date())}.xlsx`);
  }

  exportarConteoPdf() {
    const conteo = this.conteoActivo();
    if (!conteo) return;
    const { header, rows } = this.conteoReporteData(conteo);
    const columns = [
      { header: 'Código', width: 24 },
      { header: 'Producto', width: 60 },
      { header: 'Marca', width: 26 },
      { header: 'Stock sistema', width: 22 },
      { header: 'Cant. contada', width: 22 },
      { header: 'Diferencia', width: 20 },
      { header: 'Costo unitario', width: 22 },
    ];
    const data = rows.map(r => ({ 0: r.codigo, 1: r.nombre, 2: r.marca, 3: r.stock_sistema, 4: r.cantidad_contada, 5: r.diferencia, 6: r.costo_unitario }));
    this.reportingService.generarPdf(header, columns, data, `conteo_${conteo.numero || conteo.id}_${this.formatDate(new Date())}.pdf`);
  }

  anularConteo(conteo: ConteoFisico) {
    this.dialog.open(ConfirmDialog, {
      width: '420px',
      data: {
        title: 'Anular conteo',
        message: `¿Anular el conteo ${conteo.numero || ''}?\n\nLos productos contados no se ajustarán y el conteo quedará cancelado.`,
        confirmText: 'Anular conteo',
        cancelText: 'Cancelar',
        tone: 'danger',
        icon: 'block',
      }
    }).afterClosed().subscribe(confirmed => {
      if (!confirmed) return;

      this.inventarioService.anularConteo(conteo.id).subscribe({
        next: () => {
          this.toast('Conteo anulado', 'warning');
          this.cargarConteos();
        },
        error: err => this.toast(getErrorMessage(err, 'Error al anular'), 'error'),
      });
    });
  }

  conteoEstadoLabel(estado: string): string {
    const map: Record<string, string> = { borrador: 'Borrador', en_progreso: 'En progreso', completado: 'Completado', anulado: 'Anulado' };
    return map[estado] || estado;
  }

  conteoEstadoColor(estado: string): string {
    const map: Record<string, string> = { borrador: '#6b7280', en_progreso: '#2563eb', completado: '#059669', anulado: '#9ca3af' };
    return map[estado] || '#6b7280';
  }

  abrirNuevo() {
    this.subiendoImagen.set(false);
    this.modoEdicion.set(false);
    this.productoEditando = null;
    this.imagenFile = null;
    this.imagenBibliotecaPendiente = null;
    this.productoForm = {
      codigo: '', nombre: '', marca: '',
      catalogo_producto_id: null,
      categoria_id: undefined, proveedor_id: undefined, proveedores: [],
      precio_compra: undefined, precio_venta: undefined, stock_minimo: undefined,
      precio_venta_minimo: undefined, margen_minimo_porcentaje: 0,
      unidad: 'unidad', controlar_stock: true, equivalencia_litros: null,
      usa_conversion: false, unidad_venta: 'unidad', factor_conversion: 1,
      codigo_barras: '',
      componentes_venta: [],
      esta_activo: true,
    };
    this.categoriaProductoBusqueda = '';
    this.mostrarSugerenciasCategoriaProducto = false;
    this.comercialConfig.set(null);
    this.preciosPresentacionPendientes.set(new Set<string>());
    this.presentacionSeleccionadaComercialId.set(null);
    this.mostrarNuevaPresentacion.set(false);
    this.showPresentacionesPanel.set(false);
    this.showModal.set(true);
  }

  abrirEditar(p: Producto) {
    this.subiendoImagen.set(false);
    this.modoEdicion.set(true);
    this.productoEditando = p;
    this.imagenFile = null;
    this.imagenBibliotecaPendiente = null;
    this.presentacionSeleccionadaComercialId.set(null);
    this.preciosPresentacionPendientes.set(new Set<string>());
    this.mostrarNuevaPresentacion.set(false);
    this.showPresentacionesPanel.set(false);
    this.presentacionesDesdeListado = false;
    this.productoForm = {
      id:           p.id,
      catalogo_producto_id: p.catalogo_producto_id || null,
      codigo:       p.codigo,
      nombre:       p.nombre,
      marca:        p.marca || p.catalogo_producto?.marca || '',
      categoria_id: p.categoria_id,
      proveedor_id: p.proveedor_id,
      proveedores: (p.proveedores?.length
        ? p.proveedores
        : (p.proveedor_id
          ? [{ proveedor_id: p.proveedor_id, proveedor_nombre: this.getProveedorNombre(p.proveedor_id), es_principal: true, esta_activo: true }]
          : [])
      ).map(item => ({ ...item })),
      precio_compra: Number(p.precio_compra),
      precio_venta:  Number(p.precio_venta),
      stock_minimo:  Number(p.stock_minimo),
      precio_venta_minimo: p.precio_venta_minimo != null ? Number(p.precio_venta_minimo) : undefined,
      margen_minimo_porcentaje: Number(p.margen_minimo_porcentaje || 0),
      unidad:        this.normalizarUnidad(p.unidad ?? 'unidad'),
      controlar_stock: p.controlar_stock ?? true,
      equivalencia_litros: p.equivalencia_litros != null ? Number(p.equivalencia_litros) : null,
      usa_conversion: p.usa_conversion ?? false,
      unidad_venta:  this.normalizarUnidad(p.unidad_venta || 'unidad'),
      factor_conversion: Number(p.factor_conversion || 1),
      codigo_barras: p.codigo_barras || '',
      componentes_venta: (p.componentes_venta || []).map(c => ({ ...c, cantidad_por_unidad: Number(c.cantidad_por_unidad || 1) })),
      esta_activo:   p.esta_activo,
      imagen_url:    p.imagen_url || '',
    };
    this.categoriaProductoBusqueda = this.categorias().find(c => c.id === p.categoria_id)
      ? this.categoriaLabel(this.categorias().find(c => c.id === p.categoria_id)!) : '';
    this.mostrarSugerenciasCategoriaProducto = false;
    this.cargarComercialProducto(p.id);
    this.showModal.set(true);
  }

  abrirPresentaciones(p?: Producto, desdeListado = false) {
    if (p) this.abrirEditar(p);
    this.presentacionesDesdeListado = desdeListado;
    this.showPresentacionesPanel.set(true);
  }

  cerrarPresentaciones() {
    if (this.preciosPresentacionPendientes().size > 0) {
      this.toast('Guarda o descarta los cambios de precio antes de cerrar', 'warning');
      return;
    }
    this.showPresentacionesPanel.set(false);
    this.mostrarNuevaPresentacion.set(false);
    if (this.presentacionesDesdeListado) {
      this.presentacionesDesdeListado = false;
      this.showModal.set(false);
    }
  }

  cargarComercialProducto(productoId: string) {
    this.inventarioService.getProductoComercial(productoId).subscribe({
      next: cfg => {
        this.comercialConfig.set(cfg);
        const seleccionadaActual = this.presentacionSeleccionadaComercialId();
        if (!seleccionadaActual || !cfg.presentaciones.some(p => p.id === seleccionadaActual)) {
          this.presentacionSeleccionadaComercialId.set(cfg.presentaciones.find(p => p.es_base)?.id || cfg.presentaciones[0]?.id || null);
        }
      },
      error: err => this.toast(getErrorMessage(err, 'No se pudo cargar presentaciones/precios'), 'error'),
    });
  }

  seleccionarCatalogoProducto(catalogoId: string | null | undefined) {
    const id = catalogoId || null;
    const catalogo = this.catalogoProductos().find(item => item.id === id);
    this.productoForm = {
      ...this.productoForm,
      catalogo_producto_id: id,
      nombre: catalogo?.nombre || this.productoForm.nombre || '',
      marca: catalogo?.marca || this.productoForm.marca || '',
      imagen_url: catalogo?.imagen_url || this.productoForm.imagen_url || '',
    };
    if (catalogo?.proveedor_global_nombre && !(this.productoForm.proveedores || []).length) {
      const nombre = catalogo.proveedor_global_nombre.trim().toLowerCase();
      const proveedorLocal = this.proveedores().find(item => item.nombre.trim().toLowerCase() === nombre);
      if (proveedorLocal) {
        this.toggleProveedorProducto(proveedorLocal.id, true);
        this.seleccionarProveedorPrincipal(proveedorLocal.id);
      }
    }
  }

  catalogoProveedorReferencialSeleccionado(): string | null {
    const catalogoId = this.productoForm.catalogo_producto_id;
    if (!catalogoId) return null;
    return this.catalogoProductos().find(item => item.id === catalogoId)?.proveedor_global_nombre || null;
  }

  guardarNuevaPresentacion() {
    if (!this.productoForm.id) return;
    const factor = Number(this.nuevaPresentacion.factor_unidad_base || 0);
    if (!this.nuevaPresentacion.nombre?.trim() || !Number.isFinite(factor) || factor <= 0) {
      this.toast('Nombre y factor mayor a 0 son requeridos', 'error');
      return;
    }
    this.inventarioService.createPresentacion(this.productoForm.id, {
      ...this.nuevaPresentacion,
      factor_unidad_base: factor,
      permite_compra: this.nuevaPresentacion.permite_compra !== false,
      permite_venta: this.nuevaPresentacion.permite_venta !== false,
      esta_activo: this.nuevaPresentacion.esta_activo !== false,
    }).subscribe({
      next: creada => {
        this.presentacionSeleccionadaComercialId.set(creada.id);
        this.nuevaPresentacion = { nombre: '', factor_unidad_base: 1, permite_compra: true, permite_venta: true, es_base: false, esta_activo: true };
        this.mostrarNuevaPresentacion.set(false);
        this.cargarComercialProducto(this.productoForm.id!);
        this.toast('Presentación guardada');
      },
      error: err => this.toast(getErrorMessage(err, 'Error al guardar presentación'), 'error'),
    });
  }

  actualizarPresentacion(pres: ProductoPresentacion) {
    if (!this.productoForm.id) return;
    this.inventarioService.updatePresentacion(this.productoForm.id, pres.id, pres).subscribe({
      next: () => {
        this.cargarComercialProducto(this.productoForm.id!);
        this.toast('Presentación actualizada');
      },
      error: err => this.toast(getErrorMessage(err, 'Error al actualizar presentación'), 'error'),
    });
  }

  toggleSucursalProducto(sucursalId: string, enabled: boolean) {
    if (!this.productoForm.id) return;
    this.inventarioService.configurarSucursalProducto({ sucursal_id: sucursalId, producto_id: this.productoForm.id, esta_habilitado_venta: enabled }).subscribe({
      next: () => this.cargarComercialProducto(this.productoForm.id!),
      error: err => this.toast(getErrorMessage(err, 'Error al actualizar tienda'), 'error'),
    });
  }

  getSucursalProductoEnabled(sucursalId: string): boolean {
    const cfg = this.comercialConfig();
    const rel = cfg?.sucursal_productos.find(r => r.sucursal_id === sucursalId);
    return rel?.esta_habilitado_venta === true;
  }

  getPrecioConfig(sucursalId: string, presentacionId: string) {
    return this.comercialConfig()?.precios.find(p => p.sucursal_id === sucursalId && p.presentacion_id === presentacionId);
  }

  presentacionComercialSeleccionada(): ProductoPresentacion | null {
    const cfg = this.comercialConfig();
    return cfg?.presentaciones.find(p => p.id === this.presentacionSeleccionadaComercialId()) || null;
  }

  preciosConfiguradosPresentacion(presentacionId: string): number {
    const cfg = this.comercialConfig();
    if (!cfg) return 0;
    return cfg.sucursales.filter(s => {
      const precio = this.getPrecioConfig(s.id, presentacionId);
      return this.getSucursalProductoEnabled(s.id) && !!precio && precio.esta_activo === true && Number(precio.precio_venta) > 0;
    }).length;
  }

  presentacionListaParaPos(pres: ProductoPresentacion): boolean {
    return pres.esta_activo !== false && pres.permite_venta !== false && this.preciosConfiguradosPresentacion(pres.id) > 0;
  }

  productoListoParaPos(): boolean {
    const cfg = this.comercialConfig();
    return !!cfg?.presentaciones.some(p => this.presentacionListaParaPos(p));
  }

  seleccionarPresentacionComercial(presentacionId: string) {
    this.presentacionSeleccionadaComercialId.set(presentacionId);
  }

  usarPlantillaPresentacion(nombre: string, factor: number) {
    this.nuevaPresentacion.nombre = nombre;
    this.nuevaPresentacion.factor_unidad_base = factor;
  }

  private precioPresentacionKey(sucursalId: string, presentacionId: string): string {
    return `${sucursalId}|${presentacionId}`;
  }

  actualizarPrecioPresentacionLocal(sucursalId: string, presentacionId: string, field: 'precio_venta' | 'precio_minimo' | 'esta_activo', value: any) {
    const cfg = this.comercialConfig();
    if (!cfg) return;
    const precios = cfg.precios.map(item => ({ ...item }));
    let actual = precios.find(p => p.sucursal_id === sucursalId && p.presentacion_id === presentacionId);
    if (!actual) {
      actual = { sucursal_id: sucursalId, presentacion_id: presentacionId, precio_venta: 0, precio_minimo: null, esta_activo: false };
      precios.push(actual);
    }
    if (field === 'esta_activo') actual.esta_activo = !!value;
    else if (field === 'precio_minimo') actual.precio_minimo = value === '' || value == null ? null : Number(value);
    else {
      const precioAnterior = Number(actual.precio_venta || 0);
      actual.precio_venta = value === '' || value == null ? 0 : Number(value);
      if (Number(actual.precio_venta) <= 0) actual.esta_activo = false;
      else if (precioAnterior <= 0 && this.getSucursalProductoEnabled(sucursalId)) actual.esta_activo = true;
    }
    this.comercialConfig.set({ ...cfg, precios });
    this.preciosPresentacionPendientes.update(keys => {
      const next = new Set(keys);
      next.add(this.precioPresentacionKey(sucursalId, presentacionId));
      return next;
    });
  }

  hayPreciosPendientes(presentacionId: string): boolean {
    return [...this.preciosPresentacionPendientes()].some(key => key.endsWith(`|${presentacionId}`));
  }

  descartarPreciosPresentacion() {
    if (!this.productoForm.id) return;
    this.preciosPresentacionPendientes.set(new Set<string>());
    this.cargarComercialProducto(this.productoForm.id);
  }

  guardarPreciosPresentacion(presentacionId: string) {
    const cfg = this.comercialConfig();
    if (!cfg || this.guardandoPreciosPresentacion()) return;
    const pendientes = this.preciosPresentacionPendientes();
    const items = cfg.precios
      .filter(row => row.presentacion_id === presentacionId && pendientes.has(this.precioPresentacionKey(row.sucursal_id, row.presentacion_id)))
      .map(row => ({
        sucursal_id: row.sucursal_id,
        presentacion_id: row.presentacion_id,
        precio_venta: Number(row.precio_venta || 0),
        precio_minimo: row.precio_minimo == null ? null : Number(row.precio_minimo),
        esta_activo: row.esta_activo === true,
      }));
    if (!items.length) return;
    for (const item of items) {
      if (!Number.isFinite(item.precio_venta) || item.precio_venta < 0) {
        this.toast('Precio de venta inválido', 'error');
        return;
      }
      if (item.esta_activo && item.precio_venta <= 0) {
        this.toast('Un precio activo debe ser mayor a cero', 'error');
        return;
      }
      if (item.precio_minimo != null && (!Number.isFinite(item.precio_minimo) || item.precio_minimo < 0 || item.precio_minimo > item.precio_venta)) {
        this.toast('El precio mínimo debe estar entre cero y el precio de venta', 'error');
        return;
      }
    }
    this.guardandoPreciosPresentacion.set(true);
    this.inventarioService.actualizarCentroPrecios(items).subscribe({
      next: () => {
        this.preciosPresentacionPendientes.update(keys => {
          const next = new Set(keys);
          items.forEach(item => next.delete(this.precioPresentacionKey(item.sucursal_id, item.presentacion_id)));
          return next;
        });
        if (this.productoForm.id) this.cargarComercialProducto(this.productoForm.id);
        this.toast(`${items.length} precio(s) guardado(s)`);
      },
      error: err => this.toast(getErrorMessage(err, 'Error al guardar precios'), 'error'),
      complete: () => this.guardandoPreciosPresentacion.set(false),
    });
  }

  guardar(skipEquivalenciaConfirm = false) {
    if (this.subiendoImagen()) return;
    if (this.modoEdicion() && !this.canProductosEditar()) {
      this.toast('No tienes permiso para editar productos', 'error');
      return;
    }
    if (!this.productoForm.nombre?.trim() || !this.productoForm.codigo?.trim()) {
      this.toast('Nombre y código son requeridos', 'error');
      return;
    }
    this.aplicarPresetCategoria(this.categoriaProductoSeleccionada());
    this.productoForm.unidad = this.normalizarUnidad(this.productoForm.unidad || 'unidad');
    const equivalenciaLitros = this.litrosActivoForm() ? Number(this.productoForm.equivalencia_litros || 0) : null;
    if (equivalenciaLitros !== null && (!Number.isFinite(equivalenciaLitros) || equivalenciaLitros <= 0)) {
      this.toast('Litros por unidad/envase debe ser mayor a 0', 'error');
      return;
    }
    if (!skipEquivalenciaConfirm && this.modoEdicion() && this.productoEditando) {
      const anterior = this.productoEditando.equivalencia_litros != null ? Number(this.productoEditando.equivalencia_litros) : null;
      if (anterior !== equivalenciaLitros && Math.abs((anterior || 0) - (equivalenciaLitros || 0)) > 0.0001) {
        this.dialog.open(ConfirmDialog, {
          width: '560px',
          data: {
            title: 'Cambiar litros por unidad',
            message: 'Este producto puede tener ventas o movimientos anteriores. Cambiar litros por unidad/envase puede afectar reportes históricos. ¿Deseas continuar?',
            confirmText: 'Continuar',
            icon: 'warning',
            tone: 'danger',
          }
        }).afterClosed().subscribe(ok => {
          if (ok) this.guardar(true);
        });
        return;
      }
    }
    const precioMinRaw = this.productoForm.precio_venta_minimo;
    const precioVentaMinimo = (precioMinRaw === undefined || precioMinRaw === null || String(precioMinRaw) === '')
      ? null : Number(precioMinRaw);
    if (precioVentaMinimo !== null && (!Number.isFinite(precioVentaMinimo) || precioVentaMinimo < 0)) {
      this.toast('Precio mínimo de venta debe ser 0 o mayor', 'error');
      return;
    }
    const margenMinimo = Number(this.productoForm.margen_minimo_porcentaje || 0);
    if (!Number.isFinite(margenMinimo) || margenMinimo < 0) {
      this.toast('Margen mínimo debe ser 0 o mayor', 'error');
      return;
    }
    if (this.productoForm.usa_conversion) {
      const factor = Number(this.productoForm.factor_conversion || 0);
      if (!Number.isFinite(factor) || factor <= 0) {
        this.toast('El factor de conversión debe ser mayor a 0', 'error');
        return;
      }
    }
    const data: any = {
      catalogo_producto_id: this.productoForm.catalogo_producto_id || null,
      codigo:       this.productoForm.codigo,
      nombre:       this.productoForm.nombre,
      marca:        this.productoForm.marca || null,
      categoria_id: this.productoForm.categoria_id || null,
      proveedor_id: this.productoForm.proveedor_id || null,
      proveedores: (this.productoForm.proveedores || []).map(item => ({
        proveedor_id: item.proveedor_id,
        es_principal: item.proveedor_id === this.productoForm.proveedor_id,
        codigo_proveedor: item.codigo_proveedor || null,
        costo_referencial: item.costo_referencial ?? null,
        esta_activo: item.esta_activo !== false,
      })),
      unidad:        this.productoForm.unidad || 'unidad',
      stock_minimo:  this.productoForm.stock_minimo || 0,
      equivalencia_litros: equivalenciaLitros,
      usa_conversion: this.productoForm.usa_conversion ?? false,
      unidad_venta:  this.productoForm.usa_conversion ? this.normalizarUnidad(this.productoForm.unidad_venta || 'unidad') : 'unidad',
      factor_conversion: this.productoForm.usa_conversion ? (Number(this.productoForm.factor_conversion) || 1) : 1,
      codigo_barras: this.productoForm.codigo_barras || null,
      esta_activo:   this.productoForm.esta_activo ?? true,
      componentes_venta: (this.productoForm.componentes_venta || []).map(c => ({
        producto_componente_id: c.producto_componente_id,
        cantidad_por_unidad: Number(c.cantidad_por_unidad || 1),
        esta_activo: c.esta_activo ?? true,
      })),
    };
    if (!this.modoEdicion()) {
      data.precio_compra = this.productoForm.precio_compra || 0;
      data.precio_venta = this.productoForm.precio_venta || 0;
      data.precio_venta_minimo = precioVentaMinimo;
      data.margen_minimo_porcentaje = margenMinimo;
    }

    const subirImagenSiExiste = (producto: any, mensajeOk: string, mensajeError: string, cerrarAlFinal = true) => {
      if (this.imagenFile) {
        this.subiendoImagen.set(true);
        this.inventarioService.uploadImagen(producto.id, this.imagenFile).subscribe({
          next: (res) => {
            this.imagenFile = null;
            this.imagenBibliotecaPendiente = null;
            this.productoForm = { ...this.productoForm, imagen_url: res.imagen_url };
            this.loadData();
            if (cerrarAlFinal) this.showModal.set(false);
            this.toast(mensajeOk);
          },
          error: () => {
            this.loadData();
            if (cerrarAlFinal) this.showModal.set(false);
            this.toast(mensajeError, 'error');
            this.subiendoImagen.set(false);
          },
          complete: () => this.subiendoImagen.set(false),
        });
      } else if (this.imagenBibliotecaPendiente !== null) {
        this.subiendoImagen.set(true);
        const imageUrl = this.imagenBibliotecaPendiente || null;
        this.inventarioService.asignarImagenExistente(producto.id, imageUrl).subscribe({
          next: (res) => {
            this.imagenBibliotecaPendiente = null;
            this.productoForm = { ...this.productoForm, imagen_url: res.imagen_url || '' };
            this.loadData();
            if (cerrarAlFinal) this.showModal.set(false);
            this.toast(mensajeOk.replace(' con imagen', ''));
          },
          error: err => {
            this.loadData();
            this.toast(getErrorMessage(err, mensajeError), 'error');
          },
          complete: () => this.subiendoImagen.set(false),
        });
      } else {
        this.loadData();
        if (cerrarAlFinal) this.showModal.set(false);
        this.toast(mensajeOk.replace(' con imagen', ''));
      }
    };

    const vincularSiCorresponde = (producto: any, continuar: () => void) => {
      const catalogoId = this.productoForm.catalogo_producto_id || null;
      if (!catalogoId || catalogoId === producto.catalogo_producto_id) {
        continuar();
        return;
      }
      this.inventarioService.vincularCatalogoProducto(catalogoId, producto.id).subscribe({
        next: () => continuar(),
        error: err => this.toast(getErrorMessage(err, 'No se pudo vincular el catálogo común'), 'error'),
      });
    };

    const hacerAfter = (producto: any) => {
      this.paginaProductos.set(1);
      subirImagenSiExiste(producto, producto.nombre + ' creado con imagen', producto.nombre + ' creado (error al subir imagen)');
    };

    if (this.modoEdicion()) {
      this.inventarioService.updateProducto(this.productoForm.id!, data).subscribe({
        next: (p) => {
          vincularSiCorresponde(p, () => subirImagenSiExiste(p, 'Producto actualizado con imagen', 'Producto actualizado (error al subir imagen)'));
        },
        error: (err) => this.toast(getErrorMessage(err, 'Error al actualizar producto'), 'error'),
      });
    } else {
      this.inventarioService.createProducto(data).subscribe({
        next: (p) => hacerAfter(p),
        error: (err) => this.toast(getErrorMessage(err, 'Error al crear producto'), 'error'),
      });
    }
  }

  normalizarUnidad(unidad?: string): string {
    const value = (unidad || '').trim().toLowerCase();
    if (value === 'u' || value === 'unidades' || value === 'envase' || value === 'envases' || value === 'galon' || value === 'galón' || value === 'galones' || value === 'caja' || value === 'cajas' || value === 'rollo' || value === 'rollos') return 'unidad';
    if (value === 'l' || value === 'litros') return 'litro';
    if (value === 'kg' || value === 'kilogramos') return 'kilogramo';
    if (value === 'm' || value === 'mt' || value === 'mts' || value === 'mtr' || value === 'mtrs' || value === 'metros') return 'metro';
    return value || 'unidad';
  }

  esUnidadLitro(unidad?: string): boolean {
    return this.normalizarUnidad(unidad) === 'litro';
  }

  unidadLabel(unidad?: string): string {
    const value = this.normalizarUnidad(unidad || 'unidad');
    if (value === 'unidad') return 'unidad/envase';
    if (value === 'kilogramo') return 'kilogramo';
    return value;
  }

  esProductoCatalizadorForm(): boolean {
    return this.categoriaProductoSeleccionada()?.tipo_uso === 'catalizador';
  }

  puedeCambiarUnidadStock(): boolean {
    return true;
  }

  puedeUsarConversionVenta(): boolean {
    return true;
  }

  mostrarContenidoLitros(): boolean {
    if (this.productoForm.usa_conversion) return false;
    if (this.normalizarUnidad(this.productoForm.unidad || 'unidad') !== 'unidad') return false;
    return this.litrosActivoForm();
  }

  litrosActivoForm(): boolean {
    return this.productoForm.equivalencia_litros != null;
  }

  puedeActivarLitros(): boolean {
    if (this.productoForm.usa_conversion) return false;
    return this.normalizarUnidad(this.productoForm.unidad || 'unidad') === 'unidad';
  }

  toggleLitros(active: boolean) {
    if (!active) {
      this.productoForm.equivalencia_litros = null;
      return;
    }
    const v = Number(this.productoForm.equivalencia_litros || 0);
    this.productoForm.equivalencia_litros = v > 0 ? v : 1;
  }

  onToggleLitros(event: Event) {
    this.toggleLitros((event.target as HTMLInputElement).checked);
  }

  mostrarConversionVenta(): boolean {
    return this.puedeUsarConversionVenta() && this.normalizarUnidad(this.productoForm.unidad || 'unidad') === 'unidad';
  }

  resumenMedidaProducto(): string {
    const unidadStock = this.unidadLabel(this.productoForm.unidad);
    if (this.productoForm.usa_conversion) {
      const factor = Number(this.productoForm.factor_conversion || 1);
      const unidadVenta = this.unidadLabel(this.productoForm.unidad_venta || 'unidad');
      return `Stock en ${unidadStock}. Venta en ${unidadVenta}. 1 ${unidadStock} = ${factor || 1} ${unidadVenta}.`;
    }
    if (this.litrosActivoForm() && this.normalizarUnidad(this.productoForm.unidad) === 'unidad') {
      const equivalencia = Number(this.productoForm.equivalencia_litros || 1);
      return `Stock en ${unidadStock}. Cada envase contiene ${equivalencia} L.`;
    }
    return `Stock y venta en ${unidadStock}.`;
  }

  precioVentaUnitarioEstimado(): number {
    const precio = Number(this.productoForm.precio_venta || 0);
    const factor = Number(this.productoForm.factor_conversion || 1);
    return this.productoForm.usa_conversion && factor > 0 ? precio / factor : precio;
  }

  precioMinimoEfectivo(): number {
    const compra = Number(this.productoForm.precio_compra || 0);
    const margen = Number(this.productoForm.margen_minimo_porcentaje || 0);
    let minimo = 0;
    if (margen > 0 && compra > 0) minimo = compra * (1 + margen / 100);
    const explicito = Number(this.productoForm.precio_venta_minimo || 0);
    if (explicito > minimo) minimo = explicito;
    return minimo;
  }

  modoProductoTitulo(): string {
    if (this.esProductoCatalizadorForm()) return 'Catalizador';
    return 'Producto normal';
  }

  modoProductoHint(): string {
    if (this.esProductoCatalizadorForm()) return 'Controla stock y puede emparejarse con otros productos.';
    return 'Configura su unidad y forma de venta según corresponda.';
  }

  aplicarPresetCategoria(categoria?: Categoria) {
    if (!categoria) return;
    if (categoria.tipo_uso === 'catalizador') {
      this.productoForm.controlar_stock = true;
      return;
    }
    if (categoria.controlar_stock_default !== undefined) {
      this.productoForm.controlar_stock = categoria.controlar_stock_default;
    }
  }

  onProductoCategoriaChange(categoriaId: string) {
    this.productoForm.categoria_id = categoriaId || undefined;
    const categoria = this.categorias().find(c => c.id === categoriaId);
    this.aplicarPresetCategoria(categoria);
  }

  buscarCategoriaProducto(texto: string) {
    this.categoriaProductoBusqueda = texto;
    this.mostrarSugerenciasCategoriaProducto = true;
    // Escribir una búsqueda no debe dejar guardada la categoría anterior.
    if (this.productoForm.categoria_id) this.productoForm.categoria_id = undefined;
  }

  categoriasProductoFiltradas(): Categoria[] {
    const query = normalizarTexto(this.categoriaProductoBusqueda || '').trim();
    return this.categorias()
      .filter(cat => !query || coincideTodosLosTerminos(query, [this.categoriaLabel(cat)]))
      .sort((a, b) => this.categoriaLabel(a).localeCompare(this.categoriaLabel(b), 'es'));
  }

  seleccionarCategoriaProducto(categoria: Categoria | null) {
    this.onProductoCategoriaChange(categoria?.id || '');
    this.categoriaProductoBusqueda = categoria ? this.categoriaLabel(categoria) : '';
    this.mostrarSugerenciasCategoriaProducto = false;
  }

  cerrarSugerenciasCategoriaProducto() {
    // El pequeño retraso permite que el click de una sugerencia se procese antes del cierre.
    setTimeout(() => this.mostrarSugerenciasCategoriaProducto = false, 120);
  }

  productoSalidaSeleccionado(): Producto | undefined {
    return this.productos().find(p => p.id === this.salida.producto_id);
  }

  productosDisponiblesComoComponente(): Producto[] {
    const principalId = this.productoForm.id;
    const usados = new Set((this.productoForm.componentes_venta || []).map(c => c.producto_componente_id));
    const categoriasCatalizador = new Set(this.categorias().filter(c => c.tipo_uso === 'catalizador').map(c => c.id));
    return this.productos().filter(p =>
      p.id !== principalId &&
      !usados.has(p.id) &&
      p.esta_activo !== false &&
      !!p.categoria_id &&
      categoriasCatalizador.has(p.categoria_id)
    );
  }

  agregarComponenteVenta(productoId: string) {
    if (!productoId) return;
    const lista = this.productoForm.componentes_venta || [];
    if (lista.some(c => c.producto_componente_id === productoId)) return;
    const producto = this.productos().find(p => p.id === productoId);
    this.productoForm.componentes_venta = [
      ...lista,
      {
        producto_componente_id: productoId,
        producto_componente_nombre: producto?.nombre,
        producto_componente_codigo: producto?.codigo,
        cantidad_por_unidad: 1,
        esta_activo: true,
      },
    ];
  }

  quitarComponenteVenta(productoId: string) {
    this.productoForm.componentes_venta = (this.productoForm.componentes_venta || []).filter(c => c.producto_componente_id !== productoId);
  }

  nombreComponenteVenta(productoId: string): string {
    const producto = this.productos().find(p => p.id === productoId);
    return producto ? `${producto.codigo} - ${producto.nombre}` : productoId;
  }

  litrosSalidaActual(): number {
    const producto = this.productoSalidaSeleccionado();
    return Number((Number(this.salida.cantidad || 0) * Number(producto?.equivalencia_litros || 0)).toFixed(3));
  }

  categoriaProductoSeleccionada(): Categoria | undefined {
    return this.categorias().find(c => c.id === this.productoForm.categoria_id);
  }

  productoControlaStockPorCategoria(): boolean {
    return this.categoriaProductoSeleccionada()?.controlar_stock_default ?? true;
  }

  categoriaCoincide(categoriaId: string | null | undefined, filtro: string): boolean {
    if (filtro === 'todas') return true;
    if (filtro === '__sin__') return !categoriaId;
    if (!categoriaId) return false;
    if (categoriaId === filtro) return true;
    return this.categorias().some(cat => cat.id === categoriaId && cat.padre_id === filtro);
  }

  generarCodigoBarras() {
    const id = this.productoForm.id;
    const codigo = this.productoForm.codigo;
    if (!codigo?.trim()) {
      this.toast('Asigna un código interno primero', 'error');
      return;
    }

    if (!id) {
      this.productoForm.codigo_barras = codigo.trim();
      this.toast('Código de barras asignado. Guarda el producto para confirmar.', 'success');
      return;
    }

    this.inventarioService.generarCodigoBarras(id).subscribe({
      next: (res) => {
        this.productoForm.codigo_barras = res.codigo_barras;
        this.cdr.detectChanges();
        this.toast('Código de barras generado', 'success');
      },
      error: (err) => this.toast(getErrorMessage(err, 'Error'), 'error'),
    });
  }

  escanearCodigoBarrasProducto() {
    this.abrirEscanerCodigoBarras(value => this.productoForm.codigo_barras = value);
  }

  escanearCodigoBarrasPresentacion(presentacion: Partial<ProductoPresentacion>) {
    this.abrirEscanerCodigoBarras(value => presentacion.codigo_barras = value);
  }

  private abrirEscanerCodigoBarras(asignar: (value: string) => void) {
    this.dialog.open(BarcodeScannerDialog, {
      panelClass: 'scanner-dialog-panel',
      autoFocus: false,
      restoreFocus: false,
    }).afterClosed().subscribe((code?: string) => {
      const value = (code || '').trim();
      if (!value) return;
      asignar(value);
      this.cdr.detectChanges();
      this.toast('Código capturado', 'success');
    });
  }

  setEquivalenciaRapida(value: number) {
    this.productoForm.equivalencia_litros = value;
  }

  private escapeHtml(value: unknown): string {
    return String(value ?? '')
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;')
      .replace(/'/g, '&#39;');
  }

  imprimirEtiqueta(codigoEntrada?: string | null, nombreEntrada?: string | null, formato?: 'a4' | 'termica') {
    const codigo = codigoEntrada || this.productoForm.codigo_barras;
    if (!codigo) return;
    formato = formato || this.etiquetaFormato;

    const nombre = nombreEntrada || this.productoForm.nombre || this.productoForm.codigo || '';
    const nombreCorto = nombre.length > 30 ? nombre.substring(0, 28) + '…' : nombre;
    const nombreCortoSeguro = this.escapeHtml(nombreCorto);
    const codigoSeguro = this.escapeHtml(codigo);

    const tempSvg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
    try {
      JsBarcode(tempSvg, codigo, {
        format: 'CODE128',
        width: 2,
        height: 50,
        displayValue: false,
        margin: 2,
      });
    } catch (e) {
      this.toast('Error al generar código de barras', 'error');
      return;
    }
    const barcodeSvg = new XMLSerializer().serializeToString(tempSvg);

    const cantidad = Math.max(1, Math.min(200, Math.floor(Number(this.etiquetasCantidad) || 1)));
    const w = window.open('', '_blank', 'width=600,height=500');
    if (!w) {
      this.toast('Permite ventanas emergentes para imprimir', 'error');
      return;
    }

    w.document.write(`
      <html><head><title>Etiqueta - ${nombreCortoSeguro}</title>
      <style>
        * { margin: 0; padding: 0; box-sizing: border-box; }
        body {
          font-family: Arial, sans-serif;
          padding: ${formato === 'termica' ? '0' : '6mm'};
        }
        .page {
          display: ${formato === 'termica' ? 'block' : 'grid'};
          grid-template-columns: repeat(3, 1fr);
          gap: 4mm;
        }
        .etiqueta {
          width: ${formato === 'termica' ? '50mm' : 'auto'};
          min-height: ${formato === 'termica' ? '30mm' : 'auto'};
          border: 1px dashed #ccc;
          padding: 3mm 2mm 1mm 2mm;
          text-align: center;
          break-inside: avoid;
          ${formato === 'termica' ? 'page-break-after: always; margin: 0 auto;' : ''}
        }
        .nombre {
          font-size: ${formato === 'termica' ? '9px' : '8px'};
          font-weight: bold;
          margin-bottom: 1mm;
          line-height: 1.1;
        }
        .codigo {
          font-size: 7px;
          color: #999;
          margin-top: 1mm;
        }
        svg {
          display: block;
          width: 100%;
          height: auto;
        }
        @media print {
          body { padding: ${formato === 'termica' ? '0' : '3mm'}; }
          .etiqueta { border-color: transparent; }
          @page { margin: ${formato === 'termica' ? '0' : '2mm'}; size: ${formato === 'termica' ? '50mm 30mm' : 'A4'}; }
        }
      </style></head><body>
      <div class="page">
        ${Array(cantidad).fill(null).map(() => `
          <div class="etiqueta">
            <div class="nombre">${nombreCortoSeguro}</div>
            ${barcodeSvg}
            <div class="codigo">${codigoSeguro}</div>
          </div>
        `).join('')}
      </div>
      </body></html>
    `);
    w.document.close();
    w.focus();
    setTimeout(() => w.print(), 500);
  }

  abrirCamaraImagen() {
    this.imageCameraInput?.nativeElement.click();
  }

  async onSeleccionarImagen(event: Event) {
    const input = event.target as HTMLInputElement;
    if (input.files && input.files[0]) {
      const file = input.files[0];
      if (!['image/jpeg', 'image/png', 'image/webp'].includes(file.type)) {
        this.toast('Solo se permiten imágenes JPG, PNG o WebP', 'error');
        input.value = '';
        return;
      }
      if (file.size > 5 * 1024 * 1024) {
        this.toast('La imagen no debe superar 5 MB', 'error');
        input.value = '';
        return;
      }
      try {
        const optimized = await this.optimizarImagenEnNavegador(file);
        this.imagenFile = optimized;
        this.imagenBibliotecaPendiente = null;
        const reader = new FileReader();
        reader.onload = (e) => {
          this.productoForm = { ...this.productoForm, imagen_url: e.target?.result as string };
        };
        reader.readAsDataURL(optimized);
      } catch {
        this.toast('No se pudo procesar la imagen', 'error');
      } finally {
        input.value = '';
      }
    }
  }

  private optimizarImagenEnNavegador(file: File): Promise<File> {
    return new Promise((resolve, reject) => {
      const url = URL.createObjectURL(file);
      const image = new Image();
      image.onload = () => {
        URL.revokeObjectURL(url);
        const max = 1600;
        const scale = Math.min(1, max / Math.max(image.naturalWidth, image.naturalHeight));
        const canvas = document.createElement('canvas');
        canvas.width = Math.max(1, Math.round(image.naturalWidth * scale));
        canvas.height = Math.max(1, Math.round(image.naturalHeight * scale));
        canvas.getContext('2d')?.drawImage(image, 0, 0, canvas.width, canvas.height);
        canvas.toBlob(blob => blob
          ? resolve(new File([blob], `${file.name.replace(/\.[^.]+$/, '')}.webp`, { type: 'image/webp' }))
          : reject(new Error('canvas sin resultado')), 'image/webp', 0.86);
      };
      image.onerror = () => { URL.revokeObjectURL(url); reject(new Error('imagen inválida')); };
      image.src = url;
    });
  }

  quitarImagenSeleccionada() {
    if (this.subiendoImagen()) return;
    this.imagenFile = null;
    this.imagenBibliotecaPendiente = '';
    this.productoForm = { ...this.productoForm, imagen_url: '' };
  }

  abrirBibliotecaImagenes() {
    if (this.subiendoImagen()) return;
    this.dialog.open(ImageLibraryDialog, {
      width: '920px',
      maxWidth: '96vw',
      maxHeight: '92vh',
      autoFocus: false,
      data: { currentUrl: this.productoForm.imagen_url || null },
    }).afterClosed().subscribe((imageUrl?: string) => {
      if (!imageUrl) return;
      this.imagenFile = null;
      const originalUrl = this.productoEditando?.imagen_url || '';
      this.imagenBibliotecaPendiente = this.modoEdicion() && imageUrl === originalUrl ? null : imageUrl;
      this.productoForm = { ...this.productoForm, imagen_url: imageUrl };
    });
  }

  abrirNuevaCategoria() {
    this.newCatNombre = '';
    this.newCatControlarStock = true;
    this.newCatTipoUso = '';
    this.newCatColorPastel = '';
    this.newCatPadreId = '';
    this.categoriaPadreBusqueda = '';
    this.mostrarSugerenciasPadreCategoria = false;
    this.editandoCategoria.set(null);
    this.showModalCat.set(true);
  }

  editarCategoria(cat: Categoria) {
    this.newCatNombre = cat.nombre;
    this.newCatControlarStock = cat.controlar_stock_default ?? true;
    this.newCatTipoUso = cat.tipo_uso || '';
    this.newCatColorPastel = cat.color_pastel || '';
    this.newCatPadreId = cat.padre_id || '';
    const padre = this.categorias().find(item => item.id === cat.padre_id);
    this.categoriaPadreBusqueda = padre?.nombre || '';
    this.mostrarSugerenciasPadreCategoria = false;
    this.editandoCategoria.set(cat);
    this.showModalCat.set(true);
  }

  onCategoriaTipoUsoChange(tipo: 'catalizador' | '') {
    this.newCatTipoUso = tipo;
    this.newCatControlarStock = this.getCategoriaControlarStockDefault(tipo);
  }

  getCategoriaControlarStockDefault(tipo?: 'catalizador' | '' | null): boolean {
    return true;
  }

  categoriaTipoUsoLabel(tipo?: string | null): string {
    if (tipo === 'catalizador') return 'Catalizador';
    return 'Normal';
  }

  categoriaStockRuleLabel(cat: Pick<Categoria, 'tipo_uso' | 'controlar_stock_default'>): string {
    if (cat.tipo_uso === 'catalizador') return 'Controla stock';
    return (cat.controlar_stock_default ?? true) ? 'Controla stock por defecto' : 'Libre de stock';
  }

  categoriaStockRuleFormLabel(): string {
    return this.categoriaStockRuleLabel({ tipo_uso: this.newCatTipoUso || null, controlar_stock_default: this.newCatControlarStock });
  }

  categoriaStockRuleHint(): string {
    if (this.newCatTipoUso === 'catalizador') return 'Los productos pueden venderse sueltos o emparejarse.';
    return 'Los productos normales controlan stock salvo reglas específicas posteriores.';
  }

  guardarCategoria() {
    if (!this.newCatNombre.trim()) return;
    
    const data: any = { 
      nombre: this.newCatNombre.trim(),
      controlar_stock_default: this.getCategoriaControlarStockDefault(this.newCatTipoUso),
      tipo_uso: this.newCatTipoUso || null,
      color_pastel: this.newCatColorPastel || null,
      padre_id: this.newCatPadreId || null,
    };

    if (this.editandoCategoria()) {
      // Update
      this.inventarioService.actualizarCategoria(this.editandoCategoria()!.id, data).subscribe({
        next: () => {
          this.loadData();
          this.showModalCat.set(false);
          this.toast('Categoría actualizada');
        },
        error: (err) => this.toast(getErrorMessage(err, 'Error al actualizar categoría'), 'error'),
      });
    } else {
      // Create
      this.inventarioService.createCategoria(data).subscribe({
        next: (nueva) => {
          this.categorias.update(c => [...c, nueva]);
          this.productoForm.categoria_id = nueva.id;
          this.categoriaProductoBusqueda = this.categoriaLabel(nueva);
          this.showModalCat.set(false);
          this.toast('Categoría creada');
        },
        error: (err) => this.toast(getErrorMessage(err, 'Error al crear categoría'), 'error'),
      });
    }
  }

  categoriasRaiz(excluirId?: string): Categoria[] {
    return this.categorias().filter(cat => !cat.padre_id && cat.id !== excluirId);
  }

  buscarCategoriaPadre(texto: string) {
    this.categoriaPadreBusqueda = texto;
    this.newCatPadreId = '';
    this.mostrarSugerenciasPadreCategoria = true;
  }

  categoriasPadreFiltradas(): Categoria[] {
    const query = normalizarTexto(this.categoriaPadreBusqueda || '').trim();
    return this.categoriasRaiz(this.editandoCategoria()?.id)
      .filter(cat => !query || coincideTodosLosTerminos(query, [cat.nombre]))
      .sort((a, b) => a.nombre.localeCompare(b.nombre, 'es'));
  }

  seleccionarCategoriaPadre(categoria: Categoria | null) {
    this.newCatPadreId = categoria?.id || '';
    this.categoriaPadreBusqueda = categoria?.nombre || '';
    this.mostrarSugerenciasPadreCategoria = false;
  }

  cerrarSugerenciasPadreCategoria() {
    setTimeout(() => this.mostrarSugerenciasPadreCategoria = false, 120);
  }

  categoriaLabel(cat: Categoria): string {
    const padre = cat.padre_id ? this.categorias().find(item => item.id === cat.padre_id) : null;
    return padre ? `${padre.nombre} / ${cat.nombre}` : cat.nombre;
  }

  eliminarCategoria(cat: Categoria) {
    this.dialog.open(ConfirmDialog, {
      width: '420px',
      data: {
        title: 'Eliminar categoría',
        message: `¿Eliminar "${cat.nombre}"?`,
        confirmText: 'Eliminar',
        tone: 'danger',
        icon: 'delete'
      }
    }).afterClosed().subscribe(confirmed => {
      if (!confirmed) return;
      this.inventarioService.eliminarCategoria(cat.id).subscribe({
        next: () => {
          this.loadData();
          this.toast('Categoría eliminada', 'delete');
        },
        error: (err) => {
          this.toast(getErrorMessage(err, 'Error al eliminar categoría'), 'error');
        }
      });
    });
  }

  abrirNuevoProveedor() {
    this.newProvNombre = ''; this.newProvNit = ''; this.newProvTelefono = '';
    this.showModalProv.set(true);
  }

  guardarProveedor() {
    if (!this.newProvNombre.trim()) return;
    this.inventarioService.createProveedor({
      nombre:   this.newProvNombre.trim(),
      nit:      this.newProvNit.trim()      || undefined,
      telefono: this.newProvTelefono.trim() || undefined,
    }).subscribe({
      next: (nuevo) => {
        this.proveedores.update(p => [...p, nuevo]);
        this.toggleProveedorProducto(nuevo.id, true);
        this.seleccionarProveedorPrincipal(nuevo.id);
        this.showModalProv.set(false);
        this.toast('Proveedor creado');
      },
      error: (err) => this.toast(getErrorMessage(err, 'Error al crear proveedor'), 'error'),
    });
  }

  abrirNuevaEntrada() {
    if (!this.canStockAjustar()) return;
    this.entrada = { producto_id: '', almacen_id: '', cantidad: 0, precio_compra: undefined, precio_venta: undefined, nota: '', observacion: '', actualizar_precios: false, crear_lote: false, ubicacion_id: '' };
    this.showModalEntrada.set(true);
  }

  guardarEntrada() {
    if (!this.canStockAjustar()) return;
    if (!this.isEntradaValida()) {
      this.toast('Completa producto, almacén y cantidad', 'error');
      return;
    }
    const notaParts = [this.entrada.nota, this.entrada.observacion].filter(Boolean);
    this.inventarioService.registrarEntrada({
      producto_id: this.entrada.producto_id,
      almacen_id:  this.entrada.almacen_id,
      cantidad:    Number(this.entrada.cantidad),
      precio_compra: this.entrada.precio_compra || undefined,
      precio_venta: this.entrada.precio_venta || undefined,
      nota:        notaParts.join(' | ') || undefined,
      actualizar_precios_producto: this.entrada.actualizar_precios,
      crear_lote: this.entrada.crear_lote,
      ubicacion_id: this.entrada.ubicacion_id || undefined,
    }).subscribe({
      next: () => {
        this.showModalEntrada.set(false);
        this.loadData();
        this.toast('Entrada registrada ✓');
      },
      error: (err) => {
        console.error('Error registrando entrada:', err);
        this.toast(getErrorMessage(err, 'Error al registrar entrada'), 'error');
      },
    });
  }

  abrirNuevaSalida() {
    if (!this.canStockAjustar()) return;
    this.salida = { producto_id: '', almacen_id: '', cantidad: 0, nota: '' };
    this.showModalSalida.set(true);
  }

  guardarSalida() {
    if (!this.canStockAjustar()) return;
    if (!this.salidaValida()) {
      this.toast('Completa producto, almacén y cantidad', 'error');
      return;
    }
    const disponible = this.stockDisponibleSalida();
    if (disponible !== null && Number(this.salida.cantidad) > disponible) {
      this.toast(`Stock insuficiente. Disponible: ${disponible}`, 'error');
      return;
    }
    this.inventarioService.registrarSalida({
      producto_id: this.salida.producto_id,
      almacen_id:  this.salida.almacen_id,
      cantidad:    Number(this.salida.cantidad),
      nota:        this.salida.nota || undefined,
    }).subscribe({
      next: () => {
        this.showModalSalida.set(false);
        this.loadData();
        this.toast('Salida registrada ✓');
      },
      error: (err) => this.toast(getErrorMessage(err, 'Error al registrar salida'), 'error'),
    });
  }

  abrirNuevaTransferencia() {
    if (!this.canStockAjustar()) return;
    this.transferencia = {
      almacen_origen_id: '', almacen_destino_id: '', nota: '', observacion: '',
      detalles: [], itemProducto_id: '', itemCantidad: 0,
    };
    this.showModalTransferencia.set(true);
  }

  agregarItemTransferencia() {
    const pid = this.transferencia.itemProducto_id;
    const cant = Number(this.transferencia.itemCantidad);
    if (!pid || cant <= 0) {
      this.toast('Selecciona producto y cantidad válida', 'error');
      return;
    }
    const producto = this.productos().find(p => p.id === pid);
    if (!producto) return;

    if (this.transferencia.almacen_origen_id) {
      const stockOrigen = this.stock().find(s =>
        s.producto_id === pid &&
        s.almacen_id  === this.transferencia.almacen_origen_id
      );
      const yaAgregado = this.transferencia.detalles.find(d => d.producto_id === pid)?.cantidad || 0;
      const disponible = stockOrigen ? this.disponibleItem(stockOrigen) : 0;
      if (!stockOrigen || cant + yaAgregado > disponible) {
        this.toast(`Stock insuficiente en origen (${disponible} disponibles)`, 'error');
        return;
      }
    }

    const existente = this.transferencia.detalles.find(d => d.producto_id === pid);
    if (existente) {
      existente.cantidad += cant;
    } else {
      this.transferencia.detalles = [
        ...this.transferencia.detalles,
        { producto_id: pid, cantidad: cant, nombre: producto.nombre },
      ];
    }
    this.transferencia.itemProducto_id = '';
    this.transferencia.itemCantidad    = 0;
  }

  quitarItemTransferencia(producto_id: string) {
    this.transferencia.detalles = this.transferencia.detalles.filter(d => d.producto_id !== producto_id);
  }

  guardarTransferencia() {
    if (!this.canStockAjustar()) return;
    if (!this.transferenciaValida()) {
      this.toast('Completa origen, destino y al menos un producto', 'error');
      return;
    }
    const notaParts = [this.transferencia.nota, this.transferencia.observacion].filter(Boolean);
    this.inventarioService.createTransferencia({
      almacen_origen_id:  this.transferencia.almacen_origen_id,
      almacen_destino_id: this.transferencia.almacen_destino_id,
      nota:    notaParts.join(' | ') || undefined,
      detalles: this.transferencia.detalles.map(d => ({
        producto_id: d.producto_id,
        cantidad:    d.cantidad,
      })),
    }).subscribe({
      next: () => {
        this.showModalTransferencia.set(false);
        this.loadData();
        this.toast('Transferencia creada ✓');
      },
      error: (err) => this.toast(getErrorMessage(err, 'Error al crear transferencia'), 'error'),
    });
  }

  importarClicked() {
    this.fileInput.nativeElement.click();
  }

  onFileSelected(event: Event) {
    const input  = event.target as HTMLInputElement;
    const file   = input.files?.[0];
    if (!file) return;

    this.inventarioService.importarProductos(file).subscribe({
      next: (res) => {
        this.loadData();
        if (this.filtroEstadoProducto() !== 'activos') this.cargarProductosTodos();
        const totalErr = res.total_errores ?? res.errores?.length ?? 0;
        const totalAdv = res.total_advertencias ?? res.advertencias?.length ?? 0;
        const resumen = `Creados: ${res.creados || 0} · Actualizados: ${res.actualizados || 0}`;

        if (totalErr || totalAdv) {
          const partes: string[] = [resumen, ''];
          if (totalErr) {
            partes.push(`Errores (${totalErr}) — estas filas no se importaron:`);
            partes.push(...(res.errores || []).map(e => `• ${e}`));
            if ((res.errores?.length || 0) < totalErr) partes.push(`… y ${totalErr - (res.errores?.length || 0)} más`);
            partes.push('');
          }
          if (totalAdv) {
            partes.push(`Advertencias (${totalAdv}) — se importaron con ajustes:`);
            partes.push(...(res.advertencias || []).map(a => `• ${a}`));
            if ((res.advertencias?.length || 0) < totalAdv) partes.push(`… y ${totalAdv - (res.advertencias?.length || 0)} más`);
          }
          this.dialog.open(ConfirmDialog, {
            width: '520px',
            data: {
              title: 'Importación finalizada con observaciones',
              message: partes.join('\n').trim(),
              confirmText: 'Entendido',
              cancelText: 'Cerrar',
              icon: totalErr ? 'warning' : 'info',
              tone: totalErr ? 'danger' : 'default',
            },
          });
        } else {
          this.toast(`${resumen} · sin errores`, 'success');
        }
        input.value = '';
      },
      error: (err) => {
        this.toast('Error al importar: ' + getErrorMessage(err, 'Error'), 'error');
        input.value = '';
      },
    });
  }

  descargarPlantilla() {
    const nombre = 'plantilla_productos.xlsx';
    this.inventarioService.descargarPlantilla().subscribe({
      next: (blob) => {
        const url = URL.createObjectURL(blob);
        const a   = document.createElement('a');
        a.href = url; a.download = nombre; a.click();
        URL.revokeObjectURL(url);
        this.toast('Plantilla descargada');
      },
      error: (err) => this.toast(getErrorMessage(err, 'Error al descargar plantilla'), 'error'),
    });
  }

  exportarProductosExcel() {
    const nombre = 'productos.xlsx';
    this.inventarioService.exportarProductos().subscribe({
      next: (blob) => {
        const url = URL.createObjectURL(blob);
        const a = document.createElement('a');
        a.href = url;
        a.download = nombre;
        a.click();
        URL.revokeObjectURL(url);
        this.toast('Productos exportados');
      },
      error: (err) => this.toast(getErrorMessage(err, 'Error al exportar productos'), 'error'),
    });
  }

  abrirTraerCatalogo() {
    const ref = this.dialog.open(TraerCatalogoDialog, { width: '640px', maxWidth: '96vw', autoFocus: false });
    ref.afterClosed().subscribe(() => this.loadData());
  }

  descargarConfiguracionCatalogo() {
    this.inventarioService.descargarConfiguracionCatalogoCuenta().subscribe({
      next: blob => { const url = URL.createObjectURL(blob); const a = document.createElement('a'); a.href = url; a.download = 'configuracion_catalogo_mi_cuenta.xlsx'; a.click(); URL.revokeObjectURL(url); this.toast('Configuración del catálogo descargada'); },
      error: err => this.toast(getErrorMessage(err, 'Error al descargar catálogo'), 'error'),
    });
  }

  importarConfiguracionCatalogo(event: Event) {
    const input = event.target as HTMLInputElement; const file = input.files?.[0]; if (!file) return;
    this.inventarioService.importarConfiguracionCatalogoCuenta(file).subscribe({
      next: res => { this.toast(`${res.actualizados} productos actualizados${res.total_errores ? ` · ${res.total_errores} errores` : ''}`, res.total_errores ? 'warning' : 'success'); this.loadData(); input.value = ''; },
      error: err => { this.toast(getErrorMessage(err, 'Error al importar configuración'), 'error'); input.value = ''; },
    });
  }

  cambiarPaginaP(p: number) { if (p >= 1 && p <= this.totalPaginasP()) this.paginaProductos.set(p); }
  cambiarPaginaS(p: number) { if (p >= 1 && p <= this.totalPaginasS()) this.paginaStock.set(p); }
  cambiarPaginaM(p: number) { if (p >= 1 && p <= this.totalPaginasM()) this.paginaMovimientos.set(p); }

  aplicarFiltroMovimientos() {
    this.paginaMovimientos.set(1);
    this.loadMovimientos();
  }

  ordenarPorColumna(campo: string) {
    if (this.ordenarPor() === campo) {
      this.ordenDir.set(this.ordenDir() === 'desc' ? 'asc' : 'desc');
    } else {
      this.ordenarPor.set(campo);
      this.ordenDir.set('desc');
    }
    this.loadMovimientos();
  }

  aplicarFechas() {
    this.paginaMovimientos.set(1);
    this.loadMovimientos();
  }

  filtrosFechaRapidos(dias: number) {
    const hoy = new Date();
    const fechaInicio = new Date();
    fechaInicio.setDate(hoy.getDate() - dias);
    
    this.filtroFechaDesde = this.formatDate(fechaInicio);
    this.filtroFechaHasta = this.formatDate(hoy);
    this.aplicarFechas();
  }

  limpiarFechas() {
    this.filtroFechaDesde = '';
    this.filtroFechaHasta = '';
    this.aplicarFechas();
  }

  limpiarFiltrosMovimientos() {
    this.busquedaMov.set('');
    this.filtroMovTipo.set('');
    this.filtroMovAlmacen.set('todos');
    this.filtroMovEstado.set('todos');
    this.filtroMovUsuario.set('todos');
    this.filtroMovProveedor.set('todos');
    this.filtroFechaDesde = '';
    this.filtroFechaHasta = '';
    this.aplicarFiltroMovimientos();
  }

  exportarExcel() {
    const movs = this.movimientosFiltrados()
    if (movs.length === 0) { this.toast('No hay movimientos para exportar', 'error'); return; }
    const header: DocHeader = {
      title: 'Movimientos de Stock',
      subtitle: 'Ferretería Unión',
      filters: [
        { label: 'Tipo', value: this.filtroMovTipo() || 'Todos' },
        { label: 'Desde', value: this.filtroFechaDesde || '-' },
        { label: 'Hasta', value: this.filtroFechaHasta || '-' },
      ]
    }
    const columns = [
      { key: 'fecha', header: 'Fecha y hora' },
      { key: 'tipo', header: 'Movimiento' },
      { key: 'producto', header: 'Producto' },
      { key: 'almacen', header: 'Almacén afectado' },
      { key: 'cantidad', header: 'Variación' },
      { key: 'usuario', header: 'Registrado por' },
      { key: 'proveedor', header: 'Proveedor asociado' },
      { key: 'estado', header: 'Estado' },
      { key: 'nota', header: 'Motivo / nota' },
    ]
    const data = movs.map((m: any) => ({
      fecha: new Date(m.creado_en).toLocaleString('es-BO', { timeZone: 'America/La_Paz' }),
      tipo: this.getTipoLabel(m.tipo),
      producto: this.getProductoNombre(m.producto_id),
      almacen: this.getAlmacenNombre(m.almacen_id),
      cantidad: this.getCantidadVariacion(m) > 0 ? `+${this.getCantidadVariacion(m)}` : `${this.getCantidadVariacion(m)}`,
      usuario: m.usuario_nombre || '-',
      proveedor: m.proveedor_nombre || '-',
      estado: m.anulado ? `Anulado · ${m.anulado_por_nombre || '-'} · ${m.anulado_motivo || '-'}` : 'Vigente',
      nota: m.nota || '-',
    }))
    this.reportingService.generarExcel(header, columns, data, `movimientos_${this.formatDate(new Date())}.xlsx`)
  }

  private stockReporte() {
    const rows = [...this.stockFiltrado()].sort((a: any, b: any) => {
      const ca = (a.categoria || '').toString();
      const cb = (b.categoria || '').toString();
      if (ca !== cb) return ca.localeCompare(cb);
      const pa = (a.producto || '').toString();
      const pb = (b.producto || '').toString();
      if (pa !== pb) return pa.localeCompare(pb);
      return (a.almacen || '').toString().localeCompare((b.almacen || '').toString());
    });

    const alm = this.filtroAlmacen();
    const cat = this.filtroCategoriaStock();
    const estado = this.filtroEstadoStock();
    const totalValor = rows.reduce((sum, s) => sum + (s.cantidad || 0) * Number(s.precio_compra || 0), 0);

    const estadoLabel = estado === 'todos' ? 'Todos' : estado === 'agotado' ? 'Agotados' : estado === 'bajo' ? 'Bajo mín.' : 'Con stock';

    const header: DocHeader = {
      title: 'Inventario (Stock)',
      subtitle: 'Ferretería Unión',
      sectionKey: 'categoria',
      filters: [
        { label: 'Almacén', value: alm === 'todos' ? 'Todos' : this.getAlmacenNombre(alm) },
        { label: 'Categoría', value: cat === 'todas' ? 'Todas' : this.getCategoriaNombre(cat) },
        { label: 'Estado', value: estadoLabel },
        { label: 'Valor al costo', value: `Bs ${totalValor.toFixed(2)}` },
        { label: 'Fecha', value: new Date().toLocaleDateString('es-BO') },
      ],
    };

    const countByProd = new Map<string, number>();
    rows.forEach(s => countByProd.set(s.producto_id, (countByProd.get(s.producto_id) || 0) + 1));
    const multiAlmacen = new Set(rows.filter(s => (countByProd.get(s.producto_id) || 0) > 1).map(s => s.producto_id));

    const columns = [
      { header: 'Producto', width: 90 },
      { header: 'Cantidad', width: 20 },
      { header: 'Mínimo', width: 18 },
      { header: 'P. Venta', width: 22 },
      { header: 'Valor Costo', width: 26 },
    ];

    const excelColumns = columns.map(c => ({ key: c.header, header: c.header }));

    const data = rows.map((s: any) => ({
      Producto: `${s.codigo ? s.codigo + ' - ' : ''}${s.producto}${multiAlmacen.has(s.producto_id) ? ' (' + s.almacen + ')' : ''}`,
      categoria: s.categoria || '(Sin categoría)',
      Cantidad: `${s.cantidad} ${s.unidad}`,
      'Mínimo': `${s.stock_minimo} ${s.unidad}`,
      'P. Venta': `Bs ${Number(s.precio_venta || 0).toFixed(2)}`,
      'Valor Costo': `Bs ${((s.cantidad || 0) * Number(s.precio_compra || 0)).toFixed(2)}`,
    }));

    return { rows, header, columns, excelColumns, data };
  }

  exportarStockExcel() {
    const r = this.stockReporte();
    if (r.rows.length === 0) { this.toast('No hay stock para exportar', 'error'); return; }
    this.reportingService.generarExcel(r.header, r.excelColumns, r.data, `stock_${this.formatDate(new Date())}.xlsx`);
    this.toast('Stock exportado');
  }

  imprimirStockPdf() {
    const r = this.stockReporte();
    if (r.rows.length === 0) {
      this.toast('No hay stock para imprimir', 'error');
      return;
    }
    this.reportingService.imprimirPdf(r.header, r.columns, r.data, `stock_${this.formatDate(new Date())}.pdf`, 'portrait');
  }

  exportarStockPdf() {
    const r = this.stockReporte();
    if (r.rows.length === 0) {
      this.toast('No hay stock para exportar', 'error');
      return;
    }
    this.reportingService.generarPdf(r.header, r.columns, r.data, `stock_${this.formatDate(new Date())}.pdf`, 'portrait');
  }

  imprimirMovimientos() {
    const movs = this.movimientosFiltrados()
    if (movs.length === 0) { this.toast('No hay movimientos para imprimir', 'error'); return; }
    const header: DocHeader = {
      title: 'Movimientos de Stock',
      subtitle: 'Ferretería Unión — Inventario',
      filters: [
        { label: 'Tipo', value: this.filtroMovTipo() || 'Todos' },
        { label: 'Desde', value: this.filtroFechaDesde || '-' },
        { label: 'Hasta', value: this.filtroFechaHasta || '-' },
      ]
    }
    const columns = [
      { header: 'Fecha y hora', width: 40 },
      { header: 'Movimiento', width: 24 },
      { header: 'Producto', width: 50 },
      { header: 'Almacén afectado', width: 30 },
      { header: 'Variación', width: 22 },
      { header: 'Registrado por', width: 30 },
      { header: 'Estado', width: 24 },
      { header: 'Motivo / nota', width: 40 },
    ]
    const data = movs.map((m: any) => [
      new Date(m.creado_en).toLocaleString('es-BO', { timeZone: 'America/La_Paz' }),
      this.getTipoLabel(m.tipo),
      this.getProductoNombre(m.producto_id).substring(0, 30),
      this.getAlmacenNombre(m.almacen_id),
      this.getCantidadVariacion(m) > 0 ? `+${this.getCantidadVariacion(m)}` : `${this.getCantidadVariacion(m)}`,
      m.usuario_nombre || '-',
      m.anulado ? 'Anulado' : 'Vigente',
      (m.nota || '-').substring(0, 25),
    ])
    this.reportingService.generarPdf(header, columns, data, `movimientos_${this.formatDate(new Date())}.pdf`)
  }

  imprimirPdfMovimientos() {
    const movs = this.movimientosFiltrados()
    if (movs.length === 0) { this.toast('No hay movimientos para imprimir', 'error'); return; }
    const header: DocHeader = {
      title: 'Movimientos de Stock',
      subtitle: 'Ferretería Unión — Inventario',
      filters: [
        { label: 'Tipo', value: this.filtroMovTipo() || 'Todos' },
        { label: 'Desde', value: this.filtroFechaDesde || '-' },
        { label: 'Hasta', value: this.filtroFechaHasta || '-' },
      ]
    }
    const columns = [
      { header: 'Fecha y hora', width: 40 },
      { header: 'Movimiento', width: 24 },
      { header: 'Producto', width: 50 },
      { header: 'Almacén afectado', width: 30 },
      { header: 'Variación', width: 22 },
      { header: 'Registrado por', width: 30 },
      { header: 'Estado', width: 24 },
      { header: 'Motivo / nota', width: 40 },
    ]
    const data = movs.map((m: any) => ({
      0: new Date(m.creado_en).toLocaleString('es-BO', { timeZone: 'America/La_Paz' }),
      1: this.getTipoLabel(m.tipo),
      2: this.getProductoNombre(m.producto_id).substring(0, 30),
      3: this.getAlmacenNombre(m.almacen_id),
      4: this.getCantidadVariacion(m) > 0 ? `+${this.getCantidadVariacion(m)}` : `${this.getCantidadVariacion(m)}`,
      5: m.usuario_nombre || '-',
      6: m.anulado ? 'Anulado' : 'Vigente',
      7: (m.nota || '-').substring(0, 25),
    }))
    this.reportingService.imprimirPdf(header, columns, data, `movimientos_${this.formatDate(new Date())}.pdf`)
  }

  isVentaMovimiento(m: MovimientoStock): boolean {
    return !!(m.numero_operacion && m.numero_operacion.startsWith('VTA-'));
  }

  // El anular individual solo revierte stock en ESTE almacen (no toca lotes ni
  // el lado opuesto de una transferencia). Para transferencia_out/in hay que
  // usar "Anular transferencia" en Operaciones, que revierte ambos almacenes
  // y crea los movimientos de reverso correctos.
  esTransferenciaMovimiento(m: MovimientoStock): boolean {
    return m.tipo === 'transferencia_out' || m.tipo === 'transferencia_in';
  }

  esConversionMovimiento(m: MovimientoStock): boolean {
    return m.tipo === 'conversion_out' || m.tipo === 'conversion_in';
  }

  abrirAnularMovimiento(m: MovimientoStock) {
    if (!this.canStockAjustar()) return;
    if (this.esTransferenciaMovimiento(m) || this.esConversionMovimiento(m)) return;
    this.movimientoAnular = m;
    this.anularMotivo = '';
    this.showModalAnularMov.set(true);
  }

  confirmarAnularMovimiento() {
    if (!this.canStockAjustar()) return;
    if (!this.movimientoAnular || !this.anularMotivo.trim()) return;
    this.loadingAnular.set(true);
    this.inventarioService.anularMovimiento(this.movimientoAnular.id, this.anularMotivo).subscribe({
      next: () => {
        this.loadingAnular.set(false);
        this.showModalAnularMov.set(false);
        this.toast('Movimiento anulado');
        this.loadMovimientos();
        this.inventarioService.getStock().subscribe(d => this.stock.set(d));
      },
      error: (err) => {
        this.loadingAnular.set(false);
        this.toast(getErrorMessage(err, 'Error al anular movimiento'), 'error');
      }
    });
  }


  abrirModalAjustes() {
    if (!this.canStockAjustar()) return;
    this.ajusteAlmacenId = '';
    this.ajusteMotivo = '';
    this.ajusteObservacion = '';
    this.ajusteBusqueda.set('');
    this.ajusteFiltroCat.set('todas');
    this.ajusteFiltroProveedor.set('todos');
    this.ajusteFiltroMarca.set('todas');
    this.ajusteItems.set([]);
    this.showModalAjustes.set(true);
    this.cargandoCatalogoAjuste.set(true);
    this.inventarioService.getProductosConInactivos().subscribe({
      next: productos => {
        this.productosTodos.set(productos || []);
        this.cargandoCatalogoAjuste.set(false);
        this.cargarItemsAjuste();
      },
      error: () => {
        this.cargandoCatalogoAjuste.set(false);
        this.cargarItemsAjuste();
        this.toast('No se pudo cargar el catálogo completo; se muestran los productos disponibles', 'error');
      },
    });
  }

  cargarItemsAjuste() {
    const almId = this.ajusteAlmacenId;
    if (!almId) { this.ajusteItems.set([]); return; }
    const stockAlmacen = new Map(
      this.stock().filter(s => s.almacen_id === almId).map(s => [s.producto_id, s] as const)
    );
    const catalogo = this.productosTodos().length ? this.productosTodos() : this.productos();
    const productosFisicos = catalogo.filter(p => p.controlar_stock !== false);
    const idsCatalogo = new Set(productosFisicos.map(p => p.id));
    const items: AjusteFormularioItem[] = productosFisicos.map(p => {
      const s = stockAlmacen.get(p.id);
      const stockActual = Number(s?.cantidad || 0);
      const reservado = Number(s?.reservado || 0);
      return {
        producto_id: p.id,
        nombre: p.nombre,
        codigo: p.codigo || '',
        codigo_barras: p.codigo_barras || '',
        categoria_id: p.categoria_id,
        categoria: this.getCategoriaNombre(p.categoria_id),
        proveedor_id: p.proveedor_id,
        proveedor: p.proveedor || this.getProveedorNombre(p.proveedor_id),
        marca: p.catalogo_producto?.marca || p.marca || null,
        unidad: p.unidad || 'unidad',
        esta_activo: p.esta_activo !== false,
        stock_actual: stockActual,
        stock_reservado: reservado,
        stock_disponible: Number(s?.disponible ?? (stockActual - reservado)),
        costo_referencia: Number(p.precio_compra || s?.precio_compra || 0),
        cantidad_ajuste: 0,
        costo_unitario: null,
      };
    });

    // Conserva también stocks antiguos cuyo producto no vino en el catálogo activo.
    for (const s of stockAlmacen.values()) {
      if (idsCatalogo.has(s.producto_id)) continue;
      const stockActual = Number(s.cantidad || 0);
      const reservado = Number(s.reservado || 0);
      items.push({
        producto_id: s.producto_id,
        nombre: s.producto,
        codigo: s.codigo || '',
        codigo_barras: s.codigo_barras || '',
        categoria_id: s.categoria_id,
        categoria: s.categoria || '(Sin categoría)',
        proveedor_id: undefined,
        proveedor: undefined,
        marca: null,
        unidad: s.unidad || 'unidad',
        esta_activo: s.producto_esta_activo !== false,
        stock_actual: stockActual,
        stock_reservado: reservado,
        stock_disponible: Number(s.disponible ?? (stockActual - reservado)),
        costo_referencia: Number(s.precio_compra || 0),
        cantidad_ajuste: 0,
        costo_unitario: null,
      });
    }
    items.sort((a, b) => a.nombre.localeCompare(b.nombre, 'es', { sensitivity: 'base' }));
    this.ajusteItems.set(items);
  }

  ajusteItemsFiltrados = computed(() => {
    const q = normalizarTexto(this.ajusteBusqueda().trim());
    const cat = this.ajusteFiltroCat();
    const proveedor = this.ajusteFiltroProveedor();
    const marca = this.ajusteFiltroMarca();
    return this.ajusteItems().filter(item => {
      const ok = !q || coincideTodosLosTerminos(q, [
        item.nombre, item.codigo, item.codigo_barras, item.marca, item.proveedor,
      ]);
      const coincideCategoria = this.categoriaCoincide(item.categoria_id, cat);
      const coincideProveedor = proveedor === 'todos' || (proveedor === '__sin__' ? !item.proveedor_id : item.proveedor_id === proveedor);
      const coincideMarca = marca === 'todas' || (marca === '__sin__' ? !item.marca : item.marca === marca);
      return ok && coincideCategoria && coincideProveedor && coincideMarca;
    });
  });

  ajustesHistorialFiltrados = computed(() => {
    const q = normalizarTexto(this.ajusteHistorialBusqueda().trim());
    const almacen = this.ajusteHistorialAlmacen();
    return this.ajustesHistorial().filter(a => {
      const coincide = !q || coincideTodosLosTerminos(q, [a.numero_operacion, a.motivo, a.usuario_nombre, a.observacion]);
      return coincide && (almacen === 'todos' || a.almacen_id === almacen);
    });
  });

  ajusteResumen = computed(() => {
    const seleccionados = this.ajusteItems().filter(i => i.cantidad_ajuste !== 0);
    return {
      total: seleccionados.length,
      entradas: seleccionados.filter(i => i.cantidad_ajuste > 0).length,
      salidas: seleccionados.filter(i => i.cantidad_ajuste < 0).length,
      invalidos: seleccionados.filter(i => !!this.errorItemAjuste(i)).length,
    };
  });

  actualizarCantidadAjuste(productoId: string, valor: unknown) {
    const numero = valor === '' || valor === null || valor === undefined ? 0 : Number(valor);
    const cantidad = Number.isFinite(numero) ? Math.round(numero * 1_000_000) / 1_000_000 : 0;
    this.ajusteItems.update(items => items.map(item => item.producto_id === productoId
      ? { ...item, cantidad_ajuste: cantidad, costo_unitario: cantidad > 0 ? item.costo_unitario : null }
      : item));
  }

  actualizarCostoAjuste(productoId: string, valor: unknown) {
    const numero = valor === '' || valor === null || valor === undefined ? null : Number(valor);
    const costo = numero !== null && Number.isFinite(numero) ? Math.round(numero * 100) / 100 : null;
    this.ajusteItems.update(items => items.map(item => item.producto_id === productoId
      ? { ...item, costo_unitario: costo }
      : item));
  }

  stockFinalAjuste(item: AjusteFormularioItem): number {
    return item.stock_actual + item.cantidad_ajuste;
  }

  errorItemAjuste(item: AjusteFormularioItem): string | null {
    if (!Number.isFinite(item.cantidad_ajuste)) return 'Cantidad inválida';
    if (item.cantidad_ajuste < 0 && Math.abs(item.cantidad_ajuste) > item.stock_disponible) {
      return `Supera el disponible (${this.formatearNumero(item.stock_disponible)})`;
    }
    if (item.cantidad_ajuste > 0 && (item.costo_unitario === null || !Number.isFinite(item.costo_unitario) || item.costo_unitario <= 0)) {
      return 'Falta un costo mayor a cero';
    }
    return null;
  }

  puedeProcesarAjuste(): boolean {
    const resumen = this.ajusteResumen();
    return !!this.ajusteAlmacenId && !!this.ajusteMotivo.trim() &&
      (this.ajusteMotivo !== 'otro' || !!this.ajusteObservacion.trim()) &&
      resumen.total > 0 && resumen.invalidos === 0 && !this.loadingAjustes();
  }

  trackByAjusteProducto(_index: number, item: AjusteFormularioItem): string {
    return item.producto_id;
  }

  private formatearNumero(valor: number): string {
    return new Intl.NumberFormat('es-BO', { maximumFractionDigits: 2 }).format(valor);
  }

  procesarAjustes() {
    if (!this.canStockAjustar()) return;
    const almId = this.ajusteAlmacenId;
    const motivo = this.ajusteMotivo.trim();
    if (!almId || !motivo) { this.toast('Selecciona almacén y motivo', 'error'); return; }
    if (motivo === 'otro' && !this.ajusteObservacion.trim()) { this.toast('El motivo "otro" requiere una observación', 'error'); return; }
    const items = this.ajusteItems().filter(i => i.cantidad_ajuste !== 0);
    if (items.length === 0) { this.toast('No hay cambios para procesar', 'error'); return; }
    const itemInvalido = items.find(i => this.errorItemAjuste(i));
    if (itemInvalido) { this.toast(`${itemInvalido.nombre}: ${this.errorItemAjuste(itemInvalido)}`, 'error'); return; }

    this.loadingAjustes.set(true);
    this.inventarioService.ajustarStock({
      almacen_id: almId,
      motivo,
      observacion: this.ajusteObservacion.trim() || undefined,
      items: items.map(i => ({
        producto_id: i.producto_id,
        cantidad_base: i.cantidad_ajuste,
        costo_unitario: i.cantidad_ajuste > 0 ? i.costo_unitario! : undefined,
      })),
    }).subscribe({
      next: (res) => {
        this.loadingAjustes.set(false);
        this.showModalAjustes.set(false);
        this.loadData();
        this.cargarAjustesHistorial();
        const msg = `Ajuste ${res.numero_operacion}: ${res.exitosos} producto(s) actualizado(s)`;
        this.toast(msg);
      },
      error: (err) => {
        this.loadingAjustes.set(false);
        this.toast(getErrorMessage(err, 'Error en ajuste masivo'), 'error');
      },
    });
  }

  cargarAjustesHistorial() {
    this.cargandoAjustesHistorial.set(true);
    this.errorAjustesHistorial.set('');
    this.inventarioService.listarAjustes().subscribe({
      next: d => { this.ajustesHistorial.set(d || []); this.cargandoAjustesHistorial.set(false); },
      error: (err) => {
        this.errorAjustesHistorial.set(getErrorMessage(err, 'No se pudo cargar el historial de ajustes'));
        this.cargandoAjustesHistorial.set(false);
      },
    });
  }

  verDetalleAjuste(id: string) {
    this.ajusteDetalleHistorial.set(null);
    this.cargandoDetalleAjuste.set(true);
    this.showModalAjusteDetalle.set(true);
    this.inventarioService.obtenerAjuste(id).subscribe({
      next: d => { this.ajusteDetalleHistorial.set(d); this.cargandoDetalleAjuste.set(false); },
      error: (err) => {
        this.cargandoDetalleAjuste.set(false);
        this.showModalAjusteDetalle.set(false);
        this.toast(getErrorMessage(err, 'No se pudo cargar el detalle del ajuste'), 'error');
      },
    });
  }

  ajusteMotivoLabel(motivo: string): string {
    if (!motivo) return '—';
    return motivo.charAt(0).toLocaleUpperCase('es') + motivo.slice(1);
  }

  toast(msg: string, icon = 'check_circle') {
    this.snackBar.open(msg, 'Cerrar', {
      duration: 3500,
      panelClass: icon === 'error' ? 'snack-error' : 'snack-ok',
    });
  }
}

function paginar<T>(lista: T[], pagina: number, tam: number): T[] {
  const desde = (pagina - 1) * tam;
  return lista.slice(desde, desde + tam);
}

function totalPaginas(total: number, tam: number): number {
  return Math.max(1, Math.ceil(total / tam));
}
