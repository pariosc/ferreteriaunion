import { Component, OnInit, signal, computed, ViewChild, ElementRef, inject } from '@angular/core';
import { CommonModule } from '@angular/common';
import { FormsModule } from '@angular/forms';
import { MatIconModule } from '@angular/material/icon';
import { MatButtonModule } from '@angular/material/button';
import { MatTooltipModule } from '@angular/material/tooltip';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatInputModule } from '@angular/material/input';
import { MatSelectModule } from '@angular/material/select';
import { MatDialog } from '@angular/material/dialog';
import { MatSnackBar, MatSnackBarModule } from '@angular/material/snack-bar';
import { MatCheckboxModule } from '@angular/material/checkbox';
import { InventarioService, Producto, MovimientoStock, Transferencia } from '../../services/inventario.service';
import { ReportingService, DocHeader } from '../../services/reporting.service';
import { getErrorMessage } from '../../utils/http-error';
import { AuthService } from '../../services/auth.service';
import { ConfirmDialog } from '../../components/shared/confirm-dialog/confirm-dialog';
import { ActivatedRoute } from '@angular/router';

export interface StockItem {
  id: string;
  producto_id: string; producto: string; codigo: string;
  almacen_id: string; almacen: string; sucursal: string;
  cantidad: number; stock_minimo: number; unidad: string; precio_venta: number;
  imagen_url?: string;
}

export interface Categoria { id: string; nombre: string; padre_id?: string; controlar_stock_default?: boolean; color_pastel?: string; }
export interface Proveedor  { id: string; nombre: string; }
export interface Almacen    { id: string; nombre: string; sucursal_id: string; sucursal?: string; }

export type TabId = 'productos' | 'stock' | 'alertas' | 'movimientos' | 'categorias';

export interface FormEntrada {
  producto_id: string;
  almacen_id:  string;
  cantidad:    number;
  precio_compra?: number;
  precio_venta?: number;
  nota:        string;
  actualizar_precios: boolean;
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
    MatFormFieldModule, MatInputModule, MatSelectModule, MatSnackBarModule,
    MatCheckboxModule,
  ],
  templateUrl: './inventario.component.html',
  styleUrl:    './inventario.component.scss',
})
export class InventarioComponent implements OnInit {

  @ViewChild('fileInput') fileInput!: ElementRef<HTMLInputElement>;
  private reportingService = inject(ReportingService);
  private dialog = inject(MatDialog);
  private route = inject(ActivatedRoute);

  tabActivo       = signal<TabId>('productos');
  busqueda        = signal('');
  filtroCategoria = signal('todas');
  filtroAlmacen   = signal('todos');
  pageSize        = signal(10);
  paginaProductos = signal(1);
  paginaStock     = signal(1);
  paginaMovimientos = signal(1);
  searchFocused   = false;
  searchFocusedMov = false;
  busquedaMov = signal('');
  subiendoImagen = signal(false);

  showModal         = signal(false);
  modoEdicion       = signal(false);
  showConfirmDel    = signal(false);
  showModalCat      = signal(false);
  showModalProv     = signal(false);
  showModalEntrada  = signal(false);
  showModalSalida   = signal(false);
  showModalTransferencia = signal(false);
  showModalAnularMov = signal(false);
  showModalAnularGrupo = signal(false);
  movimientoAnular: MovimientoStock | null = null;
  operacionAnularId = '';
  anularMotivo = '';
  loadingAnular = signal(false);

  filtroMovTipo    = signal('');
  filtroMovAlmacen = signal('todos');
  filtroMovTipoValue = '';
  filtroMovAlmacenValue = 'todos';
  filtroFechaDesde = '';
  filtroFechaHasta = '';
  ordenarPor = signal('fecha');
  ordenDir = signal('desc');

  tipoImport = signal<'productos'>('productos');

  productos     = signal<(Producto & { color?: string; categoria?: string; proveedor?: string })[]>([]);
  stock         = signal<StockItem[]>([]);
  categorias    = signal<Categoria[]>([]);
  proveedores   = signal<Proveedor[]>([]);
  almacenes     = signal<Almacen[]>([]);
  movimientos   = signal<MovimientoStock[]>([]);

  productoForm: Partial<Producto & { color: string }> = {};
  productoEditando: (Producto & { color?: string }) | null = null;
  productoDeleting: Producto | null = null;
  imagenFile: File | null = null;

  entrada: FormEntrada = { producto_id: '', almacen_id: '', cantidad: 0, nota: '', actualizar_precios: false };
  salida: FormSalida = { producto_id: '', almacen_id: '', cantidad: 0, nota: '' };
  transferencia: FormTransferencia = {
    almacen_origen_id: '', almacen_destino_id: '', nota: '',
    detalles: [], itemProducto_id: '', itemCantidad: 0,
  };

  newCatNombre   = '';
  newCatPadreId = '';
  newCatControlarStock = true;
  newCatColorPastel = '';
  editandoCategoria = signal<Categoria | null>(null);
  categoriasTree = signal<any[]>([]);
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
  kpiCritico    = computed(() => this.stock().filter(s => s.cantidad > 0 && s.cantidad <= s.stock_minimo).length);
  kpiAgotado    = computed(() => this.stock().filter(s => s.cantidad === 0).length);
  kpiAlertas    = computed(() => this.kpiCritico() + this.kpiAgotado());
  kpiValorCosto = computed(() =>
    this.stock().reduce((sum, s) => {
      const p = this.productos().find(x => x.id === s.producto_id);
      return sum + s.cantidad * (p?.precio_compra ? Number(p.precio_compra) : 0);
    }, 0)
  );

  productosFiltrados = computed(() => {
    const q   = this.busqueda().toLowerCase().trim();
    const cat = this.filtroCategoria();
    return this.productos().filter(p => {
      const ok = !q ||
        (p.nombre  || '').toLowerCase().includes(q) ||
        (p.codigo  || '').toLowerCase().includes(q) ||
        (p.proveedor || '').toLowerCase().includes(q);
      return ok && (cat === 'todas' || p.categoria_id === cat);
    });
  });

  stockFiltrado = computed(() => {
    const q   = this.busqueda().toLowerCase().trim();
    const alm = this.filtroAlmacen();
    return this.stock().filter(s => {
      const ok = !q ||
        s.producto.toLowerCase().includes(q) ||
        s.codigo.toLowerCase().includes(q);
      return ok && (alm === 'todos' || s.almacen_id === alm);
    });
  });

  alertas = computed(() =>
    this.stock()
      .filter(s => s.cantidad <= s.stock_minimo)
      .sort((a, b) => a.cantidad - b.cantidad)
  );

  movimientosFiltrados = computed(() => {
    const q   = this.busquedaMov().toLowerCase().trim();
    const tipo = this.filtroMovTipo();
    const alm  = this.filtroMovAlmacen();
    return this.movimientos().filter(m => {
      const matchesSearch = !q || (
        this.getProductoNombre(m.producto_id).toLowerCase().includes(q) ||
        this.getProductoCodigo(m.producto_id).toLowerCase().includes(q)
      );
      const matchesTipo = !tipo || m.tipo === tipo;
      const matchesAlm = alm === 'todos' || m.almacen_id === alm;
      return matchesSearch && matchesTipo && matchesAlm;
    });
  });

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
    return item ? item.cantidad : 0;
  });

  constructor(
    private inventarioService: InventarioService,
    private snackBar: MatSnackBar,
    public authService: AuthService,
  ) {}

  canProductosEditar(): boolean { return this.authService.canModuleAction('inventario', 'editar'); }
  canProductosEliminar(): boolean { return this.authService.canModuleAction('inventario', 'eliminar'); }
  canStockAjustar(): boolean { return this.authService.canModuleAction(['inventario', 'operaciones'], 'stock_ajustar'); }
  canVerProductos(): boolean { return this.authService.canAccess(['inventario']); }
  canVerStock(): boolean { return this.authService.canAccess(['inventario']); }
  canVerAlertas(): boolean { return this.authService.canAccess(['inventario']); }
  canVerMovimientos(): boolean { return this.authService.canAccess(['inventario']); }
  canVerCategorias(): boolean { return this.authService.canAccess(['inventario']); }

  ngOnInit() {
    const hoy = this.formatDate(new Date());
    this.filtroFechaDesde = hoy;
    this.filtroFechaHasta = hoy;
    if (this.canVerProductos()) this.tabActivo.set('productos');
    else if (this.canVerStock()) this.tabActivo.set('stock');
    else if (this.canVerAlertas()) this.tabActivo.set('alertas');
    else if (this.canVerMovimientos()) this.tabActivo.set('movimientos');
    else if (this.canVerCategorias()) this.tabActivo.set('categorias');
    this.loadData();

    this.route.queryParams.subscribe(params => {
      const tab = params['tab'] as TabId | undefined;
      if (tab && ['productos', 'stock', 'alertas', 'movimientos', 'categorias'].includes(tab)) {
        this.setTab(tab);
      }
    });
  }

  loadData() {
    this.inventarioService.getProductos().subscribe({
      next: d => this.productos.set(d),
      error: () => console.error('[inventario] Error al cargar productos'),
    });
    this.inventarioService.getCategorias().subscribe({
      next: d => { this.categorias.set(d); this.buildTree(d); },
      error: () => console.error('[inventario] Error al cargar categorías'),
    });
    this.inventarioService.getAlmacenes().subscribe({
      next: d => this.almacenes.set(d),
      error: () => console.error('[inventario] Error al cargar almacenes'),
    });
    this.inventarioService.getProveedores().subscribe({
      next: d => this.proveedores.set(d),
      error: () => console.error('[inventario] Error al cargar proveedores'),
    });
    this.inventarioService.getStock().subscribe({
      next: d => this.stock.set(d),
      error: () => console.error('[inventario] Error al cargar stock'),
    });
    if (this.tabActivo() === 'movimientos') this.loadMovimientos();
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
    if ((t === 'productos' && !this.canVerProductos()) ||
        (t === 'stock' && !this.canVerStock()) ||
        (t === 'alertas' && !this.canVerAlertas()) ||
        (t === 'movimientos' && !this.canVerMovimientos()) ||
        (t === 'categorias' && !this.canVerCategorias())) {
      return;
    }
    this.tabActivo.set(t);
    this.busqueda.set('');
    this.paginaProductos.set(1);
    this.paginaStock.set(1);
    this.paginaMovimientos.set(1);
    if (t === 'movimientos' && this.movimientos().length === 0) this.loadMovimientos();
  }

  setBusqueda(v: string) {
    this.busqueda.set(v);
    this.paginaProductos.set(1);
    this.paginaStock.set(1);
  }

  setBusquedaMov(v: string) {
    this.busquedaMov.set(v);
    this.paginaMovimientos.set(1);
  }

  stockTotal(id: string): number {
    return this.stock().filter(s => s.producto_id === id).reduce((s, x) => s + x.cantidad, 0);
  }

  estadoProducto(p: Producto): 'ok' | 'bajo' | 'agotado' {
    const t   = this.stockTotal(p.id);
    const min = p.stock_minimo ? Number(p.stock_minimo) : 0;
    if (t === 0)   return 'agotado';
    if (t <= min)  return 'bajo';
    return 'ok';
  }

  estadoItem(s: StockItem): 'ok' | 'bajo' | 'agotado' {
    if (s.cantidad === 0)             return 'agotado';
    if (s.cantidad <= s.stock_minimo) return 'bajo';
    return 'ok';
  }

  margen(p: Producto): number {
    const pc = p.precio_compra ? Number(p.precio_compra) : 0;
    const pv = p.precio_venta  ? Number(p.precio_venta)  : 0;
    return pc ? Math.round(((pv - pc) / pc) * 100) : 0;
  }

  pct(s: StockItem): number {
    return s.stock_minimo
      ? Math.min(100, Math.round((s.cantidad / (s.stock_minimo * 2)) * 100))
      : 100;
  }

  min(a: number, b: number) { return Math.min(a, b); }

  getCategoriaNombre(catId?: string): string {
    if (!catId) return 'Sin categoría';
    return this.categorias().find(c => c.id === catId)?.nombre ?? 'Sin categoría';
  }

  getProveedorNombre(provId?: string): string {
    if (!provId) return '—';
    return this.proveedores().find(p => p.id === provId)?.nombre ?? '—';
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

  getNumeroOperacion(): string {
    const movs = this.movimientos().filter(m => m.operacion_id === this.operacionAnularId);
    return movs[0]?.numero_operacion || this.operacionAnularId.substring(0, 8);
  }

  getTipoLabel(tipo: string): string {
    const map: Record<string, string> = {
      entrada:            'Entrada',
      salida:             'Salida',
      transferencia_out:  'Transferencia (envío)',
      transferencia_in:   'Transferencia (recepción)',
      ajuste:             'Ajuste',
    };
    return map[tipo] ?? tipo;
  }

  getTipoClase(tipo: string, numeroOperacion?: string): string {
    // Movimientos de venta POS → badge azul/info
    if (numeroOperacion && numeroOperacion.startsWith('VTA-')) return 'badge-venta';
    if (tipo === 'entrada' || tipo === 'transferencia_in') return 'badge-ok';
    if (tipo === 'salida'  || tipo === 'transferencia_out') return 'badge-danger';
    return 'badge-warn';
  }

  getTipoIcono(tipo: string, numeroOperacion?: string): string {
    if (numeroOperacion && numeroOperacion.startsWith('VTA-')) return 'shopping_cart';
    if (tipo === 'entrada' || tipo === 'transferencia_in') return 'add_circle';
    if (tipo === 'salida'  || tipo === 'transferencia_out') return 'remove_circle';
    return 'tune';
  }

  abrirNuevo() {
    this.subiendoImagen.set(false);
    this.modoEdicion.set(false);
    this.productoEditando = null;
    this.imagenFile = null;
    this.productoForm = {
      codigo: '', nombre: '', color: '#E8000E',
      categoria_id: undefined, proveedor_id: undefined,
      precio_compra: undefined, precio_venta: undefined, stock_minimo: undefined,
      unidad: 'u', controlar_stock: true, equivalencia_litros: 1,
      esta_activo: true,
    };
    this.showModal.set(true);
  }

  abrirEditar(p: Producto & { color?: string }) {
    this.subiendoImagen.set(false);
    this.modoEdicion.set(true);
    this.productoEditando = p;
    this.imagenFile = null;
    this.productoForm = {
      id:           p.id,
      codigo:       p.codigo,
      nombre:       p.nombre,
      color:        p.color ?? '#E8000E',
      categoria_id: p.categoria_id,
      proveedor_id: p.proveedor_id,
      precio_compra: Number(p.precio_compra),
      precio_venta:  Number(p.precio_venta),
      stock_minimo:  Number(p.stock_minimo),
      unidad:        p.unidad ?? 'L',
      controlar_stock: p.controlar_stock ?? true,
      equivalencia_litros: Number(p.equivalencia_litros || 1),
      esta_activo:   p.esta_activo,
      imagen_url:    p.imagen_url || '',
    };
    this.showModal.set(true);
  }

  guardar() {
    if (this.subiendoImagen()) return;
    if (this.modoEdicion() && !this.canProductosEditar()) {
      this.toast('No tienes permiso para editar productos', 'error');
      return;
    }
    if (!this.productoForm.nombre?.trim() || !this.productoForm.codigo?.trim()) {
      this.toast('Nombre y código son requeridos', 'error');
      return;
    }
    const equivalenciaLitros = Number(this.productoForm.equivalencia_litros || 0);
    if (!Number.isFinite(equivalenciaLitros) || equivalenciaLitros <= 0) {
      this.toast('Litros por unidad/envase debe ser mayor a 0', 'error');
      return;
    }
    if (this.modoEdicion() && this.productoEditando) {
      const anterior = Number(this.productoEditando.equivalencia_litros || 1);
      if (Math.abs(anterior - equivalenciaLitros) > 0.0001) {
        const ok = window.confirm('Este producto puede tener ventas o movimientos anteriores. Cambiar litros por unidad/envase puede afectar reportes históricos. ¿Deseas continuar?');
        if (!ok) return;
      }
    }
    const data: any = {
      codigo:       this.productoForm.codigo,
      nombre:       this.productoForm.nombre,
      categoria_id: this.productoForm.categoria_id || null,
      proveedor_id: this.productoForm.proveedor_id || null,
      precio_compra: this.productoForm.precio_compra || 0,
      precio_venta:  this.productoForm.precio_venta  || 0,
      unidad:        this.productoForm.unidad || 'L',
      stock_minimo:  this.productoForm.stock_minimo || 0,
      equivalencia_litros: equivalenciaLitros,
      esta_activo:   this.productoForm.esta_activo ?? true,
    };

    const subirImagenSiExiste = (producto: any, mensajeOk: string, mensajeError: string, cerrarAlFinal = true) => {
      if (this.imagenFile) {
        this.subiendoImagen.set(true);
        this.inventarioService.uploadImagen(producto.id, this.imagenFile).subscribe({
          next: (res) => {
            this.imagenFile = null;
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
      } else {
        this.loadData();
        if (cerrarAlFinal) this.showModal.set(false);
        this.toast(mensajeOk.replace(' con imagen', ''));
      }
    };

    const hacerAfter = (producto: any) => {
      this.paginaProductos.set(1);
      subirImagenSiExiste(producto, producto.nombre + ' creado con imagen', producto.nombre + ' creado (error al subir imagen)');
    };

    if (this.modoEdicion()) {
      this.inventarioService.updateProducto(this.productoForm.id!, data).subscribe({
        next: (p) => {
          subirImagenSiExiste(p, 'Producto actualizado con imagen', 'Producto actualizado (error al subir imagen)');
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

  onProductoCategoriaChange(categoriaId: string) {
    this.productoForm.categoria_id = categoriaId || undefined;
    const categoria = this.categorias().find(c => c.id === categoriaId);
    if (categoria && categoria.controlar_stock_default !== undefined) {
      this.productoForm.controlar_stock = categoria.controlar_stock_default;
    }
  }

  productoSalidaSeleccionado(): Producto | undefined {
    return this.productos().find(p => p.id === this.salida.producto_id);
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

  setEquivalenciaRapida(value: number) {
    this.productoForm.equivalencia_litros = value;
  }

  onSeleccionarImagen(event: Event) {
    const input = event.target as HTMLInputElement;
    if (input.files && input.files[0]) {
      const file = input.files[0];
      if (file.size > 5 * 1024 * 1024) {
        this.toast('La imagen no debe superar 5 MB', 'error');
        input.value = '';
        return;
      }
      this.imagenFile = file;
      const reader = new FileReader();
      reader.onload = (e) => {
        this.productoForm = { ...this.productoForm, imagen_url: e.target?.result as string };
      };
      reader.readAsDataURL(file);
    }
  }

  quitarImagenSeleccionada() {
    if (this.subiendoImagen()) return;
    this.imagenFile = null;
    this.productoForm = { ...this.productoForm, imagen_url: '' };
  }

  confirmarEliminar(p: Producto) {
    this.productoDeleting = p;
    this.showConfirmDel.set(true);
  }

  eliminar() {
    const id = this.productoDeleting?.id;
    if (!id) { this.showConfirmDel.set(false); return; }
    this.inventarioService.deleteProducto(id).subscribe({
      next: () => {
        this.loadData();
        this.showConfirmDel.set(false);
        this.productoDeleting = null;
        this.toast('Producto eliminado', 'delete');
      },
      error: (err) => this.toast(getErrorMessage(err, 'Error al eliminar producto'), 'error'),
    });
  }

  abrirNuevaCategoria() {
    this.newCatNombre = '';
    this.newCatPadreId = '';
    this.editandoCategoria.set(null);
    this.showModalCat.set(true);
  }

  editarCategoria(cat: Categoria) {
    this.newCatNombre = cat.nombre;
    this.newCatPadreId = cat.padre_id || '';
    this.newCatColorPastel = cat.color_pastel || '';
    this.editandoCategoria.set(cat);
    this.showModalCat.set(true);
  }

  guardarCategoria() {
    if (!this.newCatNombre.trim()) return;
    
    const data: any = { 
      nombre: this.newCatNombre.trim(),
      controlar_stock_default: this.newCatControlarStock,
      color_pastel: this.newCatColorPastel || null,
    };
    if (this.newCatPadreId) {
      data.padre_id = this.newCatPadreId;
    }
    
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
          this.buildTree(this.categorias());
          this.productoForm.categoria_id = nueva.id;
          this.showModalCat.set(false);
          this.toast('Categoría creada');
        },
        error: (err) => this.toast(getErrorMessage(err, 'Error al crear categoría'), 'error'),
      });
    }
  }

  buildTree(cats: Categoria[]) {
    const padres = cats.filter(c => !c.padre_id);
    this.categoriasTree.set(padres.map(p => ({
      ...p,
      hijos: cats.filter(h => h.padre_id === p.id)
    })));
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
        this.productoForm.proveedor_id = nuevo.id;
        this.showModalProv.set(false);
        this.toast('Proveedor creado');
      },
      error: (err) => this.toast(getErrorMessage(err, 'Error al crear proveedor'), 'error'),
    });
  }

  abrirNuevaEntrada() {
    if (!this.canStockAjustar()) return;
    this.entrada = { producto_id: '', almacen_id: '', cantidad: 0, precio_compra: undefined, precio_venta: undefined, nota: '', actualizar_precios: false };
    this.showModalEntrada.set(true);
  }

  guardarEntrada() {
    if (!this.canStockAjustar()) return;
    if (!this.isEntradaValida()) {
      this.toast('Completa producto, almacén y cantidad', 'error');
      return;
    }
    this.inventarioService.registrarEntrada({
      producto_id: this.entrada.producto_id,
      almacen_id:  this.entrada.almacen_id,
      cantidad:    Number(this.entrada.cantidad),
      precio_compra: this.entrada.precio_compra || undefined,
      precio_venta: this.entrada.precio_venta || undefined,
      nota:        this.entrada.nota || undefined,
      actualizar_precios_producto: this.entrada.actualizar_precios,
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
      almacen_origen_id: '', almacen_destino_id: '', nota: '',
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
      if (!stockOrigen || cant > stockOrigen.cantidad) {
        this.toast(`Stock insuficiente en origen (${stockOrigen?.cantidad ?? 0} disponibles)`, 'error');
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
    this.inventarioService.createTransferencia({
      almacen_origen_id:  this.transferencia.almacen_origen_id,
      almacen_destino_id: this.transferencia.almacen_destino_id,
      nota:    this.transferencia.nota || undefined,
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

  onTipoImportChange(event: Event) {
    const v = (event.target as HTMLSelectElement).value as 'productos';
    this.tipoImport.set(v);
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
        this.toast(`Creados: ${res.creados || 0} · Actualizados: ${res.actualizados || 0}${res.errores?.length ? ' · Errores: ' + res.errores.length : ''}`);
        if (res.errores?.length) console.warn('Errores importación:', res.errores);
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

  exportarExcel() {
    const movs = this.movimientosFiltrados()
    if (movs.length === 0) { this.toast('No hay movimientos para exportar', 'error'); return; }
    const header: DocHeader = {
      title: 'Movimientos de Stock',
      subtitle: 'Saavedra Colors',
      filters: [
        { label: 'Tipo', value: this.filtroMovTipo() || 'Todos' },
        { label: 'Desde', value: this.filtroFechaDesde || '-' },
        { label: 'Hasta', value: this.filtroFechaHasta || '-' },
      ]
    }
    const columns = [
      { key: 'fecha', header: 'Fecha' },
      { key: 'tipo', header: 'Tipo' },
      { key: 'producto', header: 'Producto' },
      { key: 'almacen', header: 'Almacén' },
      { key: 'cantidad', header: 'Cantidad' },
      { key: 'nota', header: 'Nota' },
    ]
    const data = movs.map((m: any) => ({
      fecha: new Date(m.creado_en).toLocaleString('es-BO', { timeZone: 'America/La_Paz' }),
      tipo: this.getTipoLabel(m.tipo),
      producto: this.getProductoNombre(m.producto_id),
      almacen: this.getAlmacenNombre(m.almacen_id),
      cantidad: m.cantidad > 0 ? `+${m.cantidad}` : `${m.cantidad}`,
      nota: m.nota || '-',
    }))
    this.reportingService.generarExcel(header, columns, data, `movimientos_${this.formatDate(new Date())}.xlsx`)
  }

  exportarStockExcel() {
    const alm = this.filtroAlmacen();
    this.inventarioService.exportarStock(alm).subscribe({
      next: (blob) => {
        const url = URL.createObjectURL(blob);
        const a = document.createElement('a');
        a.href = url;
        a.download = `stock_${this.formatDate(new Date())}.xlsx`;
        a.click();
        URL.revokeObjectURL(url);
        this.toast('Stock exportado');
      },
      error: (err) => this.toast(getErrorMessage(err, 'Error al exportar stock'), 'error'),
    });
  }

  imprimirStockPdf() {
    const rows = [...this.stockFiltrado()].sort((a: any, b: any) => {
      const ca = (a.categoria || '').toString();
      const cb = (b.categoria || '').toString();
      if (ca !== cb) return ca.localeCompare(cb);
      const pa = (a.producto || '').toString();
      const pb = (b.producto || '').toString();
      if (pa !== pb) return pa.localeCompare(pb);
      return (a.almacen || '').toString().localeCompare((b.almacen || '').toString());
    });
    if (rows.length === 0) {
      this.toast('No hay stock para imprimir', 'error');
      return;
    }

    const alm = this.filtroAlmacen();
    const header: DocHeader = {
      title: 'Inventario (Stock)',
      subtitle: 'Saavedra Colors',
      filters: [
        { label: 'Almacén', value: alm === 'todos' ? 'Todos' : this.getAlmacenNombre(alm) },
        { label: 'Fecha', value: new Date().toLocaleDateString('es-BO') },
      ]
    }

    const columns = [
      { header: 'Producto', width: 58 },
      { header: 'Sucursal', width: 22 },
      { header: 'Almacén', width: 28 },
      { header: 'Cantidad', width: 20 },
      { header: 'Mínimo', width: 18 },
    ]

    const data = rows.map((s: any) => ({
      Producto: `${s.codigo ? s.codigo + ' - ' : ''}${s.producto}`,
      Sucursal: s.sucursal,
      'Almacén': s.almacen,
      Cantidad: `${s.cantidad} ${s.unidad}`,
      'Mínimo': `${s.stock_minimo} ${s.unidad}`,
    }))

    this.reportingService.imprimirPdf(
      header,
      columns,
      data,
      `stock_${this.formatDate(new Date())}.pdf`
    )
  }

  exportarStockPdf() {
    const rows = [...this.stockFiltrado()].sort((a: any, b: any) => {
      const ca = (a.categoria || '').toString();
      const cb = (b.categoria || '').toString();
      if (ca !== cb) return ca.localeCompare(cb);
      const pa = (a.producto || '').toString();
      const pb = (b.producto || '').toString();
      if (pa !== pb) return pa.localeCompare(pb);
      return (a.almacen || '').toString().localeCompare((b.almacen || '').toString());
    });
    if (rows.length === 0) {
      this.toast('No hay stock para exportar', 'error');
      return;
    }

    const alm = this.filtroAlmacen();
    const header: DocHeader = {
      title: 'Inventario (Stock)',
      subtitle: 'Saavedra Colors',
      filters: [
        { label: 'Almacén', value: alm === 'todos' ? 'Todos' : this.getAlmacenNombre(alm) },
        { label: 'Fecha', value: new Date().toLocaleDateString('es-BO') },
      ]
    }

    const columns = [
      { header: 'Producto', width: 58 },
      { header: 'Sucursal', width: 22 },
      { header: 'Almacén', width: 28 },
      { header: 'Cantidad', width: 20 },
      { header: 'Mínimo', width: 18 },
    ]

    const data = rows.map((s: any) => ({
      Producto: `${s.codigo ? s.codigo + ' - ' : ''}${s.producto}`,
      Sucursal: s.sucursal,
      'Almacén': s.almacen,
      Cantidad: `${s.cantidad} ${s.unidad}`,
      'Mínimo': `${s.stock_minimo} ${s.unidad}`,
    }))

    this.reportingService.generarPdf(
      header,
      columns,
      data,
      `stock_${this.formatDate(new Date())}.pdf`
    )
  }

  imprimirMovimientos() {
    const movs = this.movimientosFiltrados()
    if (movs.length === 0) { this.toast('No hay movimientos para imprimir', 'error'); return; }
    const header: DocHeader = {
      title: 'Movimientos de Stock',
      subtitle: 'Saavedra Colors — Inventario',
      filters: [
        { label: 'Tipo', value: this.filtroMovTipo() || 'Todos' },
        { label: 'Desde', value: this.filtroFechaDesde || '-' },
        { label: 'Hasta', value: this.filtroFechaHasta || '-' },
      ]
    }
    const columns = [
      { header: 'Fecha', width: 40 },
      { header: 'Tipo', width: 24 },
      { header: 'Producto', width: 50 },
      { header: 'Almacén', width: 30 },
      { header: 'Cantidad', width: 22 },
      { header: 'Nota', width: 40 },
    ]
    const data = movs.map((m: any) => [
      new Date(m.creado_en).toLocaleString('es-BO', { timeZone: 'America/La_Paz' }),
      this.getTipoLabel(m.tipo),
      this.getProductoNombre(m.producto_id).substring(0, 30),
      this.getAlmacenNombre(m.almacen_id),
      m.cantidad > 0 ? `+${m.cantidad}` : `${m.cantidad}`,
      (m.nota || '-').substring(0, 25),
    ])
    this.reportingService.generarPdf(header, columns, data, `movimientos_${this.formatDate(new Date())}.pdf`)
  }

  imprimirPdfMovimientos() {
    const movs = this.movimientosFiltrados()
    if (movs.length === 0) { this.toast('No hay movimientos para imprimir', 'error'); return; }
    const header: DocHeader = {
      title: 'Movimientos de Stock',
      subtitle: 'Saavedra Colors — Inventario',
      filters: [
        { label: 'Tipo', value: this.filtroMovTipo() || 'Todos' },
        { label: 'Desde', value: this.filtroFechaDesde || '-' },
        { label: 'Hasta', value: this.filtroFechaHasta || '-' },
      ]
    }
    const columns = [
      { header: 'Fecha', width: 40 },
      { header: 'Tipo', width: 24 },
      { header: 'Producto', width: 50 },
      { header: 'Almacén', width: 30 },
      { header: 'Cantidad', width: 22 },
      { header: 'Nota', width: 40 },
    ]
    const data = movs.map((m: any) => ({
      0: new Date(m.creado_en).toLocaleString('es-BO', { timeZone: 'America/La_Paz' }),
      1: this.getTipoLabel(m.tipo),
      2: this.getProductoNombre(m.producto_id).substring(0, 30),
      3: this.getAlmacenNombre(m.almacen_id),
      4: m.cantidad > 0 ? `+${m.cantidad}` : `${m.cantidad}`,
      5: (m.nota || '-').substring(0, 25),
    }))
    this.reportingService.imprimirPdf(header, columns, data, `movimientos_${this.formatDate(new Date())}.pdf`)
  }

  isVentaMovimiento(m: MovimientoStock): boolean {
    return !!(m.numero_operacion && m.numero_operacion.startsWith('VTA-'));
  }

  abrirAnularMovimiento(m: MovimientoStock) {
    if (!this.canStockAjustar()) return;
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

  abrirAnularGrupo(operacionId: string) {
    if (!this.canStockAjustar()) return;
    this.operacionAnularId = operacionId;
    this.anularMotivo = '';
    this.showModalAnularGrupo.set(true);
  }

  confirmarAnularGrupo() {
    if (!this.canStockAjustar()) return;
    if (!this.operacionAnularId || !this.anularMotivo.trim()) return;
    this.loadingAnular.set(true);
    this.inventarioService.anularGrupoMovimientos(this.operacionAnularId, this.anularMotivo).subscribe({
      next: (anulados) => {
        this.loadingAnular.set(false);
        this.showModalAnularGrupo.set(false);
        this.toast(`${anulados.length} movimientos anulados`);
        this.loadMovimientos();
        this.inventarioService.getStock().subscribe(d => this.stock.set(d));
      },
      error: (err) => {
        this.loadingAnular.set(false);
        this.toast(getErrorMessage(err, 'Error al anular grupo'), 'error');
      }
    });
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
