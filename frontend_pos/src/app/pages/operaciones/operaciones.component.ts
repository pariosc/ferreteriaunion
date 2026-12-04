import { Component, OnDestroy, signal, computed, inject, effect } from '@angular/core';
import { CommonModule } from '@angular/common';
import { FormsModule } from '@angular/forms';
import { MatIconModule } from '@angular/material/icon';
import { MatButtonModule } from '@angular/material/button';
import { MatSnackBar, MatSnackBarModule } from '@angular/material/snack-bar';
import { MatSelectModule } from '@angular/material/select';
import { MatDialog, MatDialogModule } from '@angular/material/dialog';
import { InventarioService, Producto, Almacen, Proveedor, OperacionAgrupada, OperacionBorrador, OperacionBorradorPayload } from '../../services/inventario.service';
import { ReportingService, DocHeader } from '../../services/reporting.service';
import { AuthService } from '../../services/auth.service';
import { FilterPersistenceService } from '../../services/filter-persistence.service';
import { getErrorMessage } from '../../utils/http-error';
import { BarcodeScannerDialog } from '../../components/shared/barcode-scanner-dialog/barcode-scanner-dialog';
import { WebSocketService } from '../../services/websocket.service';
import { ScannerWedgeService } from '../../services/scanner-wedge.service';
import { Subscription } from 'rxjs';
import { AutoSelectDirective } from '../../directives/auto-select.directive';
import { ConfirmDialog } from '../../components/shared/confirm-dialog/confirm-dialog';
import { InputDialog } from '../../components/shared/input-dialog/input-dialog';
import { parsePurchaseEntryRows, PurchaseEntryImportIssue } from '../../utils/purchase-entry-import';
import { coincideTodosLosTerminos, normalizarTexto, puntajeRelevanciaBusqueda } from '../../utils/normalizar-texto';
// entradas agrupadas usan /movimientos/entradas-bulk

interface ItemOperacion {
  id: string;
  producto_id: string;
  presentacion_id?: string | null;
  presentacion_nombre?: string;
  factor_unidad_base?: number;
  codigo: string;
  nombre: string;
  cantidad: number;
  precio_compra: number;
  precio_venta: number;
  precio_venta_minimo?: number | null;
  stock_actual?: number;
  controlar_stock?: boolean;
  equivalencia_litros?: number;
}

interface EntradaImportacionResultado {
  archivo: string;
  filas: number;
  agregados: number;
  errores: PurchaseEntryImportIssue[];
}


@Component({
  selector: 'app-operaciones',
  standalone: true,
  imports: [
    CommonModule, FormsModule, MatIconModule, MatButtonModule, MatSnackBarModule, MatSelectModule, MatDialogModule,
    AutoSelectDirective,
  ],
  templateUrl: './operaciones.component.html',
  styleUrls: ['./operaciones.component.scss']
})
export class Operaciones implements OnDestroy {

  trackByItemId(_index: number, item: ItemOperacion) {
    return item.id;
  }

  private generarItemId(): string {
    if (globalThis.crypto?.randomUUID) {
      return globalThis.crypto.randomUUID();
    }

    return `item-${Date.now()}-${Math.random().toString(36).slice(2)}`;
  }

  private productoMatchesSearch(producto: Producto, q: string): boolean {
    return coincideTodosLosTerminos(q, this.camposBusquedaProducto(producto));
  }

  private camposBusquedaProducto(producto: Producto): (string | null | undefined)[] {
    return [producto.codigo, producto.codigo_barras, producto.nombre,
      ...(producto.presentaciones || []).flatMap(p => [p.nombre, p.codigo_barras || ''])];
  }

  private puntajeProducto(producto: Producto, q: string): number {
    return puntajeRelevanciaBusqueda(q, [
      [producto.codigo, producto.codigo_barras, ...(producto.presentaciones || []).map(p => p.codigo_barras || '')],
      [producto.nombre, ...(producto.presentaciones || []).map(p => p.nombre)],
    ]);
  }

  private productoMatchesExactCode(producto: Producto, q: string): boolean {
    return (producto.codigo || '').toLowerCase() === q ||
      (producto.codigo_barras || '').toLowerCase() === q ||
      (producto.presentaciones || []).some(p => (p.codigo_barras || '').toLowerCase() === q);
  }

  private inventarioService = inject(InventarioService);
  private dialog = inject(MatDialog);
  private snackBar = inject(MatSnackBar);
  private reportingService = inject(ReportingService);
  public authService = inject(AuthService);
  private filterPersistence = inject(FilterPersistenceService);
  private ws = inject(WebSocketService);
  private scannerWedge = inject(ScannerWedgeService);
  private scannerSub?: Subscription;
  private wsSubs: Subscription[] = [];
  private refreshTimer: ReturnType<typeof setTimeout> | null = null;

  canOperarStock(): boolean {
    return this.authService.canModuleAction('operaciones', 'stock_ajustar');
  }
  canVerEntradas(): boolean { return this.authService.canAccess(['operaciones']); }
  canVerSalidas(): boolean { return this.canOperarStock(); }
  canVerTransferencias(): boolean { return this.canOperarStock(); }
  canVerConversiones(): boolean { return this.canOperarStock(); }
  canVerHistorial(): boolean { return this.authService.canAccess(['operaciones']); }
  canRevisarSolicitudes(): boolean { return this.authService.canModuleAction('operaciones', 'stock_ajustar'); }

  cargarSolicitudLabel(borrador: OperacionBorrador): string {
    return this.canRevisarSolicitudes() && borrador.estado === 'enviado' ? 'Cargar a tabla' : 'Cargar';
  }

  puedeDescartarOperacionBorrador(borrador: OperacionBorrador): boolean {
    return this.canRevisarSolicitudes() || borrador.estado === 'borrador' || borrador.estado === 'rechazado';
  }

  constructor() {
    this.restoreFilters();

    effect(() => {
      this.filterPersistence.save('operaciones', {
        activeTabVersion: 2,
        activeTab: this.activeTab(),
        entradaAlmacen: this.entradaAlmacen(),
        entradaProveedor: this.entradaProveedor(),
        salidaAlmacen: this.salidaAlmacen(),
        filtroHistTipo: this.filtroHistTipo(),
        filtroHistEstado: this.filtroHistEstado(),
        historialBusqueda: this.historialBusqueda(),
        historialOrdenar: this.historialOrdenar(),
        historialOrdenDir: this.historialOrdenDir(),
        historialFechaInicio: this.historialFechaInicio()?.toISOString() ?? null,
        historialFechaFin: this.historialFechaFin()?.toISOString() ?? null,
      });
    });
    this.wsSubs = [
      this.ws.on('stock_actualizado').subscribe(() => this.refreshLive()),
      this.ws.on('productos_estado_actualizado').subscribe(() => this.refreshLive()),
      this.ws.on('solicitud_creada').subscribe(() => this.refreshLive()),
      this.ws.on('solicitud_actualizada').subscribe(() => this.refreshLive()),
    ];

    // Pistola lectora (HID): escanear en entrada/salida/transferencia agrega el
    // producto directo, aunque el cursor no esté en el campo de búsqueda.
    this.scannerSub = this.scannerWedge.register({
      enabled: () => this.activeTab() <= 2,
      onScan: (code) => {
        const tab = this.activeTab();
        if (tab > 2) return;
        this.buscarCodigo.set(code);
        this.onBuscarInput(tab);
        this.buscarYAgregar(tab);
      },
    });
  }

  ngOnDestroy() {
    this.wsSubs.forEach(s => s.unsubscribe());
    this.scannerSub?.unsubscribe();
    if (this.refreshTimer) clearTimeout(this.refreshTimer);
  }

  private refreshLive() {
    if (this.refreshTimer) clearTimeout(this.refreshTimer);
    this.refreshTimer = setTimeout(() => this.loadData(), 500);
  }

  private restoreFilters() {
    const saved = this.filterPersistence.restore('operaciones');
    if (!saved) return;
    const savedTab = Number(saved['activeTab'] ?? 0);
    this.activeTab.set(saved['activeTabVersion'] ? savedTab : (savedTab === 3 ? 4 : savedTab));
    if (saved['entradaAlmacen']) this.entradaAlmacen.set(saved['entradaAlmacen']);
    if (saved['entradaProveedor']) this.entradaProveedor.set(saved['entradaProveedor']);
    if (saved['salidaAlmacen']) this.salidaAlmacen.set(saved['salidaAlmacen']);
    if (saved['filtroHistTipo']) this.filtroHistTipo.set(saved['filtroHistTipo']);
    if (saved['filtroHistEstado']) this.filtroHistEstado.set(saved['filtroHistEstado']);
    if (saved['historialBusqueda']) this.historialBusqueda.set(saved['historialBusqueda']);
    if (saved['historialOrdenar']) this.historialOrdenar.set(saved['historialOrdenar']);
    if (saved['historialOrdenDir']) this.historialOrdenDir.set(saved['historialOrdenDir']);
  }

  productos = signal<Producto[]>([]);
  almacenes = signal<Almacen[]>([]);
  proveedores = signal<Proveedor[]>([]);
  stockPorAlmacen = signal<any[]>([]);

  private ultimaSeleccionSugerencia = { key: '', time: 0 };
  private ultimaBusquedaEntrada = '';

  activeTab = signal(0);

  // Formularios
  buscarCodigo = signal('');
  sugerencias = signal<Producto[]>([]);
  mostrarSugerencias = signal(false);
  seleccionProductosEntrada = signal<string[]>([]);
  mensajeAgregarProducto = signal('');

  // Entrada
  entradaAlmacen = signal<string>('');
  entradaProveedor = signal<string>('');
  entradaFactura = signal<string>('');
  entradaItems = signal<ItemOperacion[]>([]);
  entradaActualizarPrecios = signal(false);
  entradaObservacion = signal('');
  importandoEntrada = signal(false);
  entradaImportacionResultado = signal<EntradaImportacionResultado | null>(null);

  // Salida
  salidaAlmacen = signal<string>('');
  salidaMotivo = signal<string>('');
  salidaObservaciones = signal<string>('');
  salidaItems = signal<ItemOperacion[]>([]);

  // Transferencia
  tfOrigen = signal<string>('');
  tfDestino = signal<string>('');
  tfResponsable = signal<string>('');
  tfNota = signal<string>('');
  tfItems = signal<ItemOperacion[]>([]);

  conversionAlmacen = signal('');
  conversionOrigenId = signal('');
  conversionResultadoId = signal('');
  conversionCantidadOrigen = signal<number | null>(null);
  conversionCantidadResultado = signal<number | null>(null);
  conversionNota = signal('');
  conversionActualizarPrecios = signal(false);
  conversionPrecioVenta = signal<number | null>(null);
  conversionPrecioMinimo = signal<number | null>(null);
  conversionOrigenBusqueda = signal('');
  conversionResultadoBusqueda = signal('');
  mostrarConversionOrigen = signal(false);
  mostrarConversionResultado = signal(false);

  loading = signal(false);
  historialAbierto = signal<number | null>(null);
  showModalDetalleHist = signal(false);
  operacionDetalleHist = signal<OperacionAgrupada | null>(null);
  operacionesHist = signal<OperacionAgrupada[]>([]);
  operacionBorradores = signal<OperacionBorrador[]>([]);
  operacionBorradorCargadoId = signal<string | null>(null);
  solicitudesAbiertas = signal(false);
  operacionesHistFiltradas = computed(() => {
    const q = normalizarTexto(this.historialBusqueda().trim());
    const tipo = this.filtroHistTipo();
    const estado = this.filtroHistEstado();
    const ordenarPor = this.historialOrdenar();
    const dir = this.historialOrdenDir();
    let data = this.operacionesHist().filter(op =>
      (!tipo || op.tipo_operacion === tipo) &&
      (estado === 'todos' || (estado === 'anulados' ? op.anulado : !op.anulado))
    );
    if (q) {
      data = data.filter(op => {
        const nombres = op.detalles.map((d: any) => {
          const p = this.productos().find(pr => pr.id === d.producto_id);
          return p ? `${p.nombre} ${p.codigo || ''} ${p.codigo_barras || ''}` : '';
        }).join(' ');
        return coincideTodosLosTerminos(q, [
          op.numero_operacion, op.nota, op.proveedor_nombre, op.usuario_nombre,
          op.editado_por_nombre, op.anulado_por_nombre, op.anulado_motivo, nombres,
        ]);
      });
    }
    data.sort((a, b) => {
      let valA: any, valB: any;
      if (ordenarPor === 'fecha') {
        valA = new Date(a.fecha).getTime();
        valB = new Date(b.fecha).getTime();
      } else if (ordenarPor === 'numero') {
        valA = a.numero_operacion || '';
        valB = b.numero_operacion || '';
      } else {
        valA = (a.nota || '').toLowerCase();
        valB = (b.nota || '').toLowerCase();
      }
      if (valA < valB) return dir === 'asc' ? -1 : 1;
      if (valA > valB) return dir === 'asc' ? 1 : -1;
      return 0;
    });
    return data;
  });
  historialBusqueda = signal('');
  historialOrdenar = signal<'fecha' | 'numero' | 'nota'>('fecha');
  historialOrdenDir = signal<'asc' | 'desc'>('desc');
  filtroHistTipo = signal('');
  filtroHistEstado = signal<'todos' | 'vigentes' | 'anulados'>('todos');
  filtroHistTipoValue = '';
  historialFechaInicio = signal<Date>(new Date());
  historialFechaFin = signal<Date>(new Date());
  historialFechaInicioModel = '';
  historialFechaFinModel = '';
  showModalAnularHist = signal(false);
  showModalEditarHist = signal(false);
  operacionEditar: OperacionAgrupada | null = null;
  editarNota = '';
  editarProveedorId = '';
  editarNumeroFactura = '';
  editarItems: any[] = [];
  editarBusqueda = '';
  loadingEditar = signal(false);
  operacionAnular: OperacionAgrupada | null = null;
  anularMotivoHist = '';
  loadingAnular = signal(false);

  // Computed
  entradaTotalItems = computed(() => this.entradaItems().reduce((sum, item) => sum + item.cantidad, 0));
  entradaTotalCosto = computed(() => this.entradaItems().reduce((sum, item) => sum + (item.cantidad * item.precio_compra), 0));

  salidaTotalItems = computed(() => this.salidaItems().reduce((sum, item) => sum + item.cantidad, 0));
  salidaTotalLitros = computed(() => this.salidaItems().reduce((sum, item) => sum + this.litrosItem(item), 0));

  tfTotalItems = computed(() => this.tfItems().reduce((sum, item) => sum + item.cantidad, 0));

  ngOnInit() {
    this.historialFechaInicioModel = this.formatDate(this.historialFechaInicio());
    this.historialFechaFinModel = this.formatDate(this.historialFechaFin());
    if (this.canVerEntradas()) this.activeTab.set(0);
    else if (this.canVerSalidas()) this.activeTab.set(1);
    else if (this.canVerTransferencias()) this.activeTab.set(2);
    else if (this.canVerConversiones()) this.activeTab.set(3);
    else if (this.canVerHistorial()) this.activeTab.set(4);
    this.loadData();
  }

  loadData() {
    this.inventarioService.getProductosConInactivos().subscribe(d => this.productos.set(d));
    this.inventarioService.getAlmacenes().subscribe(d => this.almacenes.set(d));
    this.inventarioService.getProveedores().subscribe(d => this.proveedores.set(d));
    this.inventarioService.getStock().subscribe(d => this.stockPorAlmacen.set(d));
    this.loadOperacionBorradores();
  }

  loadOperacionBorradores() {
    this.inventarioService.getOperacionBorradores().subscribe({
      next: data => this.operacionBorradores.set(data),
      error: () => this.operacionBorradores.set([]),
    });
  }

  onEntradaProveedorChange(proveedorId: string) {
    this.entradaProveedor.set(proveedorId);
  }

  onEntradaFacturaChange(factura: string) {
    this.entradaFactura.set(factura);
  }

  async descargarPlantillaEntradas() {
    try {
      const { default: XLSX } = await import('xlsx/dist/xlsx.mini.min.js');
      const hojaEntradas = XLSX.utils.aoa_to_sheet([
        ['codigo', 'cantidad', 'precio_compra', 'presentacion'],
        ['', '', '', ''],
      ]);
      hojaEntradas['!cols'] = [
        { wch: 22 },
        { wch: 14 },
        { wch: 20 },
        { wch: 24 },
      ];

      const hojaInstrucciones = XLSX.utils.aoa_to_sheet([
        ['PLANTILLA PARA ENTRADAS / COMPRAS'],
        ['La importación solamente carga productos al carrito. El inventario cambia al pulsar "Procesar Entrada".'],
        [],
        ['Campo', 'Obligatorio', 'Descripción', 'Ejemplo'],
        ['codigo', 'Sí', 'Código o código de barras de un producto existente. También acepta el código de barras de una presentación.', 'PROD-001'],
        ['cantidad', 'Sí', 'Cantidad comprada en la presentación seleccionada. Debe ser mayor a cero.', '10'],
        ['precio_compra', 'Sí', 'Costo por cada presentación comprada. Debe ser mayor a cero.', '25.50'],
        ['presentacion', 'No', 'Nombre, abreviatura o código de barras de una presentación habilitada para compra. Si se omite, se usa la presentación base.', 'Caja x12'],
        [],
        ['Reglas'],
        ['• No cambie los nombres de las tres columnas obligatorias.'],
        ['• Use una fila por producto. Los productos inexistentes no se crean automáticamente.'],
        ['• Revise y edite el carrito antes de procesar la entrada.'],
        ['• Para códigos con ceros al inicio, configure la celda como texto.'],
      ]);
      hojaInstrucciones['!cols'] = [{ wch: 22 }, { wch: 14 }, { wch: 92 }, { wch: 22 }];

      const libro = XLSX.utils.book_new();
      XLSX.utils.book_append_sheet(libro, hojaEntradas, 'Entradas');
      XLSX.utils.book_append_sheet(libro, hojaInstrucciones, 'Instrucciones');
      XLSX.writeFile(libro, 'plantilla_entradas_compras.xlsx');
    } catch (error) {
      console.error('Error generando plantilla de entradas:', error);
      this.toast('No se pudo generar la plantilla Excel', 'error');
    }
  }

  async importarEntradasExcel(event: Event) {
    const input = event.target as HTMLInputElement;
    const archivo = input.files?.[0];
    input.value = '';
    if (!archivo) return;

    if (!/\.xlsx$/i.test(archivo.name)) {
      this.toast('Seleccione un archivo Excel (.xlsx)', 'error');
      return;
    }
    if (this.productos().length === 0) {
      this.toast('Los productos todavía no terminaron de cargar', 'error');
      return;
    }

    this.importandoEntrada.set(true);
    this.entradaImportacionResultado.set(null);
    try {
      const { default: XLSX } = await import('xlsx/dist/xlsx.mini.min.js');
      const contenido = await archivo.arrayBuffer();
      const libro = XLSX.read(contenido, { type: 'array' });
      const nombreHoja = libro.SheetNames.find(nombre => nombre.trim().toLowerCase() === 'entradas') || libro.SheetNames[0];
      const hoja = nombreHoja ? libro.Sheets[nombreHoja] : null;
      if (!hoja) throw new Error('El archivo no contiene hojas');

      const filas = XLSX.utils.sheet_to_json<Record<string, unknown>>(hoja, { defval: '' });
      if (filas.length === 0) {
        this.toast('La hoja Entradas no contiene productos', 'error');
        return;
      }
      const resultado = parsePurchaseEntryRows(filas, this.productos());
      if (resultado.missingHeaders.length > 0) {
        this.toast(`Faltan columnas obligatorias: ${resultado.missingHeaders.join(', ')}`, 'error');
        this.entradaImportacionResultado.set({
          archivo: archivo.name,
          filas: filas.length,
          agregados: 0,
          errores: [{
            rowNumber: 1,
            code: '',
            message: `Faltan columnas obligatorias: ${resultado.missingHeaders.join(', ')}`,
          }],
        });
        return;
      }
      if (resultado.totalRows === 0) {
        this.toast('La hoja Entradas no contiene productos', 'error');
        return;
      }

      const capacidad = Math.max(0, 500 - this.entradaItems().length);
      const aceptadas = resultado.validRows.slice(0, capacidad);
      const excedidas = resultado.validRows.slice(capacidad).map(fila => ({
        rowNumber: fila.rowNumber,
        code: fila.producto.codigo,
        message: 'Se superó el máximo de 500 productos por entrada',
      }));
      const errores = [...resultado.issues, ...excedidas];
      const items = aceptadas.map(fila => ({
        id: this.generarItemId(),
        producto_id: fila.producto.id,
        presentacion_id: fila.presentacion?.id || null,
        presentacion_nombre: fila.presentacion?.nombre,
        factor_unidad_base: Number(fila.presentacion?.factor_unidad_base || 1),
        codigo: fila.producto.codigo,
        nombre: fila.producto.nombre,
        cantidad: fila.cantidad,
        precio_compra: fila.precioCompra,
        precio_venta: Number(fila.producto.precio_venta) || 0,
        precio_venta_minimo: fila.producto.precio_venta_minimo == null ? null : Number(fila.producto.precio_venta_minimo),
        stock_actual: 0,
        controlar_stock: fila.producto.controlar_stock,
      } satisfies ItemOperacion));

      if (items.length > 0) {
        this.entradaItems.update(actuales => [...actuales, ...items]);
        const proveedores = new Set(
          aceptadas.map(fila => fila.producto.proveedor_id).filter((id): id is string => !!id),
        );
        if (!this.entradaProveedor() && proveedores.size === 1) {
          this.entradaProveedor.set([...proveedores][0]);
        }
      }

      this.entradaImportacionResultado.set({
        archivo: archivo.name,
        filas: resultado.totalRows,
        agregados: items.length,
        errores,
      });
      if (items.length > 0) {
        this.toast(`${items.length} producto(s) cargados al carrito${errores.length ? `; ${errores.length} fila(s) requieren revisión` : ''}`);
      } else {
        this.toast('Ninguna fila válida fue cargada al carrito', 'error');
      }
    } catch (error) {
      console.error('Error importando entrada desde Excel:', error);
      this.toast('No se pudo leer el archivo Excel. Verifique que use la plantilla de entradas.', 'error');
    } finally {
      this.importandoEntrada.set(false);
    }
  }

  limpiarListaProductos(tab: number) {
    const items = tab === 1 ? this.salidaItems() : tab === 2 ? this.tfItems() : this.entradaItems();
    if (items.length === 0) return;
    this.dialog.open(ConfirmDialog, {
      width: '520px',
      data: {
        title: 'Limpiar lista',
        message: '¿Limpiar la lista de productos? La cabecera se mantiene.',
        confirmText: 'Limpiar',
        icon: 'backspace',
      }
    }).afterClosed().subscribe(ok => {
      if (!ok) return;
      if (tab === 1) this.salidaItems.set([]);
      else if (tab === 2) this.tfItems.set([]);
      else {
        this.entradaItems.set([]);
        this.seleccionProductosEntrada.set([]);
        this.entradaImportacionResultado.set(null);
      }
      this.operacionBorradorCargadoId.set(null);
    });
  }

  private tipoOperacionActual(): 'entrada' | 'salida' | 'transferencia' {
    return this.activeTab() === 1 ? 'salida' : this.activeTab() === 2 ? 'transferencia' : 'entrada';
  }

  private itemsActuales(): ItemOperacion[] {
    if (this.activeTab() === 1) return this.salidaItems();
    if (this.activeTab() === 2) return this.tfItems();
    return this.entradaItems();
  }

  private buildOperacionBorradorPayload(): OperacionBorradorPayload | null {
    const tipo = this.tipoOperacionActual();
    if (tipo === 'entrada') {
      if ((this.canOperarStock() && !this.entradaAlmacen()) || this.entradaItems().length === 0) return null;
      return {
        almacen_id: this.canOperarStock() ? this.entradaAlmacen() : undefined,
        proveedor_id: this.entradaProveedor() || undefined,
        numero_factura: this.entradaFactura() || undefined,
        observaciones: this.entradaObservacion() || undefined,
        actualizar_precios: this.entradaActualizarPrecios(),
        crear_lote: true,
        items: this.entradaItems().map(item => ({ ...item })),
      };
    }
    if (tipo === 'salida') {
      if (!this.salidaAlmacen() || !this.salidaMotivo() || this.salidaItems().length === 0) return null;
      return {
        almacen_id: this.salidaAlmacen(),
        motivo: this.salidaMotivo(),
        observaciones: this.salidaObservaciones() || undefined,
        items: this.salidaItems().map(item => ({ ...item })),
      };
    }
    if (!this.tfOrigen() || !this.tfDestino() || this.tfItems().length === 0) return null;
    return {
      almacen_origen_id: this.tfOrigen(),
      almacen_destino_id: this.tfDestino(),
      responsable: this.tfResponsable() || undefined,
      nota: this.tfNota() || undefined,
      items: this.tfItems().map(item => ({ ...item })),
    };
  }

  guardarOperacionBorrador(enviar = false) {
    const payload = this.buildOperacionBorradorPayload();
    if (!payload) {
      this.toast('Complete cabecera y productos antes de guardar', 'error');
      return;
    }
    const tipo = this.tipoOperacionActual();
    const titulo = `${tipo.toUpperCase()} - ${this.itemsActuales().length} item(s)`;
    this.loading.set(true);
    this.inventarioService.createOperacionBorrador({
      tipo_operacion: tipo,
      titulo,
      payload,
      estado: enviar ? 'enviado' : 'borrador',
    }).subscribe({
      next: () => {
        this.loading.set(false);
        this.toast(enviar ? 'Solicitud enviada al admin' : 'Borrador guardado', 'success');
        this.loadOperacionBorradores();
      },
      error: err => {
        this.loading.set(false);
        this.toast(getErrorMessage(err, 'Error al guardar operación'), 'error');
      }
    });
  }

  cargarOperacionBorrador(borrador: OperacionBorrador) {
    this.operacionBorradorCargadoId.set(borrador.id);
    const payload = borrador.payload;
    const items = (payload.items || []).map((item: any) => ({
      id: item.id || this.generarItemId(),
      producto_id: item.producto_id,
      codigo: item.codigo || '',
      nombre: item.nombre || '',
      cantidad: Number(item.cantidad) || 1,
      precio_compra: Number(item.precio_compra) || 0,
      precio_venta: Number(item.precio_venta) || 0,
      precio_venta_minimo: item.precio_venta_minimo == null ? null : Number(item.precio_venta_minimo),
      presentacion_id: item.presentacion_id || null,
      presentacion_nombre: item.presentacion_nombre || '',
      factor_unidad_base: Number(item.factor_unidad_base) || 1,
      stock_actual: Number(item.stock_actual) || 0,
      controlar_stock: item.controlar_stock,
      equivalencia_litros: Number(item.equivalencia_litros) || 0,
    }));
    if (borrador.tipo_operacion === 'entrada') {
      this.activeTab.set(0);
      this.entradaAlmacen.set(payload.almacen_id || '');
      this.entradaProveedor.set(payload.proveedor_id || '');
      this.entradaFactura.set(payload.numero_factura || '');
      this.entradaObservacion.set(payload.observaciones || '');
      this.entradaActualizarPrecios.set(!!payload.actualizar_precios);
      this.entradaItems.set(items);
    } else if (borrador.tipo_operacion === 'salida') {
      this.activeTab.set(1);
      this.salidaAlmacen.set(payload.almacen_id || '');
      this.salidaMotivo.set(payload.motivo || '');
      this.salidaObservaciones.set(payload.observaciones || '');
      this.salidaItems.set(items);
      this.onAlmacenSalidaChange();
    } else {
      this.activeTab.set(2);
      this.tfOrigen.set(payload.almacen_origen_id || '');
      this.tfDestino.set(payload.almacen_destino_id || '');
      this.tfResponsable.set(payload.responsable || '');
      this.tfNota.set(payload.nota || '');
      this.tfItems.set(items);
      this.onAlmacenOrigenChange();
    }
    this.toast('Operación cargada al formulario', 'success');
  }

  aprobarOperacionBorrador(borrador: OperacionBorrador) {
    const almacenDestinoId = borrador.tipo_operacion === 'entrada'
      ? (borrador.payload.almacen_id || borrador.almacen_destino_id || (this.operacionBorradorCargadoId() === borrador.id ? this.entradaAlmacen() : ''))
      : undefined;
    if (borrador.tipo_operacion === 'entrada' && !almacenDestinoId) {
      this.toast('Cargue la solicitud y seleccione el almacén destino antes de aprobar', 'error');
      return;
    }
    const payloadConfirmado = borrador.tipo_operacion === 'entrada' && this.operacionBorradorCargadoId() === borrador.id
      ? this.buildOperacionBorradorPayload() || undefined
      : undefined;
    this.inventarioService.aprobarOperacionBorrador(borrador.id, 'Aprobado para procesamiento', almacenDestinoId, payloadConfirmado).subscribe({
      next: () => {
        this.toast(borrador.tipo_operacion === 'entrada' ? 'Entrada confirmada' : 'Solicitud aprobada', 'success');
        this.loadOperacionBorradores();
        this.loadData();
      },
      error: err => this.toast(getErrorMessage(err, 'Error al aprobar solicitud'), 'error'),
    });
  }

  enviarOperacionBorrador(borrador: OperacionBorrador) {
    this.inventarioService.enviarOperacionBorrador(borrador.id).subscribe({
      next: () => {
        this.toast('Solicitud enviada al admin', 'success');
        this.loadOperacionBorradores();
      },
      error: err => this.toast(getErrorMessage(err, 'Error al enviar solicitud'), 'error'),
    });
  }

  rechazarOperacionBorrador(borrador: OperacionBorrador) {
    this.dialog.open(InputDialog, {
      width: '560px',
      data: {
        title: 'Rechazar solicitud',
        label: 'Motivo del rechazo',
        placeholder: 'Describe el motivo...',
        confirmText: 'Rechazar',
        tone: 'danger',
        icon: 'block',
        rows: 3,
      }
    }).afterClosed().subscribe(respuesta => {
      if (respuesta === null || respuesta === undefined) return;
      this.inventarioService.rechazarOperacionBorrador(borrador.id, respuesta || undefined).subscribe({
        next: () => {
          this.toast('Solicitud rechazada', 'success');
          this.loadOperacionBorradores();
        },
        error: err => this.toast(getErrorMessage(err, 'Error al rechazar solicitud'), 'error'),
      });
    });
  }

  eliminarOperacionBorrador(borrador: OperacionBorrador) {
    this.inventarioService.deleteOperacionBorrador(borrador.id).subscribe({
      next: () => {
        if (this.operacionBorradorCargadoId() === borrador.id) {
          this.operacionBorradorCargadoId.set(null);
        }
        this.toast('Solicitud descartada', 'success');
        this.loadOperacionBorradores();
      },
      error: err => this.toast(getErrorMessage(err, 'Error al eliminar borrador'), 'error'),
    });
  }

  getStock(productoId: string, almacenId: string): number {
    const stock = this.stockPorAlmacen().find(s => s.producto_id === productoId && s.almacen_id === almacenId);
    return stock ? Number(stock.cantidad) : 0;
  }

  private productosParaOperacion(tab: number): Producto[] {
    // La salida administrativa (tab 1) puede agotar remanentes inactivos.
    // Entradas y transferencias nuevas solo trabajan con productos activos.
    return tab === 1 ? this.productos() : this.productos().filter(p => p.esta_activo !== false);
  }

  onBuscarInput(tab: number) {
    const texto = this.buscarCodigo().trim().toLowerCase();
    if (tab === 0 && texto !== this.ultimaBusquedaEntrada) {
      this.ultimaBusquedaEntrada = texto;
      this.seleccionProductosEntrada.set([]);
    }
    if (texto.length < 2) {
      this.sugerencias.set([]);
      this.mostrarSugerencias.set(false);
      return;
    }

    const coincidencias = this.productosParaOperacion(tab)
      .filter(p => this.productoMatchesSearch(p, texto))
      .sort((a, b) => this.puntajeProducto(a, texto) - this.puntajeProducto(b, texto));
    const prods = tab === 0 ? coincidencias : coincidencias.slice(0, 8);

    this.sugerencias.set(prods);
    this.mostrarSugerencias.set(prods.length > 0);
  }

  abrirScannerProducto(tab: number) {
    this.dialog.open(BarcodeScannerDialog, {
      panelClass: 'scanner-dialog-panel',
      autoFocus: false,
      restoreFocus: false,
    }).afterClosed().subscribe((code?: string) => {
      if (!code) return;
      this.buscarCodigo.set(code.trim());
      this.onBuscarInput(tab);
      this.buscarYAgregar(tab);
    });
  }

  seleccionarProducto(producto: Producto, tab: number) {
    this.agregarProducto(producto, tab);
  }

  seleccionarProductoTouch(event: Event, producto: Producto, tab: number) {
    event.preventDefault();
    event.stopPropagation();

    const now = Date.now();
    const key = `${tab}:${producto.id}`;
    if (this.ultimaSeleccionSugerencia.key === key && now - this.ultimaSeleccionSugerencia.time < 500) {
      return;
    }
    this.ultimaSeleccionSugerencia = { key, time: now };

    this.seleccionarProducto(producto, tab);
  }

  seleccionarSugerenciaDesdeEvento(event: Event, tab: number) {
    event.preventDefault();
    event.stopPropagation();

    const target = event.target as HTMLElement | null;
    const item = target?.closest<HTMLElement>('[data-product-id]');
    const productoId = item?.dataset['productId'];
    if (!productoId) return;

    const producto = this.productos().find(p => p.id === productoId);
    if (!producto) return;

    const now = Date.now();
    const key = `${tab}:${producto.id}`;
    if (this.ultimaSeleccionSugerencia.key === key && now - this.ultimaSeleccionSugerencia.time < 500) {
      return;
    }
    this.ultimaSeleccionSugerencia = { key, time: now };

    this.seleccionarProducto(producto, tab);
  }

  agregarProducto(producto: Producto, tab: number, presentacionEscaneadaId?: string) {
    // Validar si es servicio/color preparado
    if (producto.controlar_stock === false) {
      this.toast('Este es un producto de libre stock/servicio y no puede procesarse en movimientos físicos', 'error');
      return;
    }

    if (this.agregarProductoALista(producto, tab, presentacionEscaneadaId)) {
      this.mensajeAgregarProducto.set('');
      this.buscarCodigo.set('');
      this.mostrarSugerencias.set(false);
      this.sugerencias.set([]);
    }
  }

  agregarProductoALista(producto: Producto, tab: number, presentacionEscaneadaId?: string): boolean {
    let targetItems: ItemOperacion[];

    switch (tab) {
      case 0: // Entrada
        if (this.canOperarStock() && !this.entradaAlmacen()) {
          this.mensajeAgregarProducto.set('Seleccione un almacén destino primero.');
          this.toast('Seleccione un almacén primero', 'error');
          return false;
        }
        targetItems = [...this.entradaItems()];
        break;
      case 1: // Salida
        if (!this.salidaAlmacen()) {
          this.mensajeAgregarProducto.set('Seleccione un almacén origen primero.');
          this.toast('Seleccione un almacén primero', 'error');
          return false;
        }
        targetItems = [...this.salidaItems()];
        break;
      case 2: // Transferencia
        if (!this.tfOrigen()) {
          this.mensajeAgregarProducto.set('Seleccione almacén de origen primero.');
          this.toast('Seleccione almacén de origen primero', 'error');
          return false;
        }
        targetItems = [...this.tfItems()];
        break;
      default:
        return false;
    }

    // Verificar si ya existe - sumar cantidad
    const presentacionEscaneada = (producto.presentaciones || []).find(p => p.id === presentacionEscaneadaId);
    const presentacionCompra = tab === 0 ? (presentacionEscaneada || this.presentacionCompraDefault(producto)) : null;
    const presentacionTraslado = tab === 2 ? (presentacionEscaneada || this.presentacionTrasladoDefault(producto)) : null;
    const presentacionSeleccionada = presentacionCompra || presentacionTraslado;
    const existente = targetItems.find(item => item.producto_id === producto.id && ((tab !== 0 && tab !== 2) || item.presentacion_id === presentacionSeleccionada?.id));
    if (existente) {
      existente.cantidad += 1;
    } else {
      const stockActual = tab === 2 ? this.getStock(producto.id, this.tfOrigen()) :
                        tab === 1 ? this.getStock(producto.id, this.salidaAlmacen()) : 0;

      const nuevoItem: ItemOperacion = {
        id: this.generarItemId(),
        producto_id: producto.id,
        presentacion_id: presentacionSeleccionada?.id || null,
        presentacion_nombre: presentacionSeleccionada?.nombre,
        factor_unidad_base: Number(presentacionSeleccionada?.factor_unidad_base || 1),
        codigo: producto.codigo,
        nombre: producto.nombre,
        cantidad: 1,
        precio_compra: Number(producto.precio_compra) || 0,
        precio_venta: Number(producto.precio_venta) || 0,
        precio_venta_minimo: producto.precio_venta_minimo == null ? null : Number(producto.precio_venta_minimo),
        stock_actual: stockActual,
        controlar_stock: producto.controlar_stock,
        equivalencia_litros: Number(producto.equivalencia_litros) || 0,
      };
      targetItems.push(nuevoItem);
    }

    if (tab === 0 && producto.proveedor_id) {
      if (!this.entradaProveedor()) {
        this.entradaProveedor.set(producto.proveedor_id);
      } else if (this.entradaProveedor() !== producto.proveedor_id) {
        this.toast(`El producto "${producto.nombre}" tiene un proveedor distinto al seleccionado`);
      }
    }

    switch (tab) {
      case 0:
        this.entradaItems.set(targetItems);
        break;
      case 1:
        this.salidaItems.set(targetItems);
        break;
      case 2:
        this.tfItems.set(targetItems);
        break;
    }

    return true;
  }

  presentacionesCompra(productoId: string) {
    const p = this.productos().find(x => x.id === productoId) as any;
    return (p?.presentaciones || []).filter((pres: any) => pres.esta_activo !== false && pres.permite_compra !== false);
  }

  presentacionCompraDefault(producto: Producto): any {
    const presentaciones = ((producto as any).presentaciones || []).filter((pres: any) => pres.esta_activo !== false && pres.permite_compra !== false);
    return presentaciones.find((pres: any) => pres.es_base) || presentaciones[0] || null;
  }

  productosConversionFiltrados(tipo: 'origen' | 'resultado'): Producto[] {
    const q = normalizarTexto(tipo === 'origen' ? this.conversionOrigenBusqueda() : this.conversionResultadoBusqueda()).trim();
    if (q.length < 2) return [];
    return this.productos()
      .filter(p => p.esta_activo !== false && p.controlar_stock !== false && this.productoMatchesSearch(p, q))
      .sort((a, b) => this.puntajeProducto(a, q) - this.puntajeProducto(b, q))
      .slice(0, 8);
  }

  buscarProductoConversion(tipo: 'origen' | 'resultado', texto: string) {
    if (tipo === 'origen') {
      this.conversionOrigenBusqueda.set(texto);
      this.conversionOrigenId.set('');
      this.mostrarConversionOrigen.set(true);
    } else {
      this.conversionResultadoBusqueda.set(texto);
      this.conversionResultadoId.set('');
      this.mostrarConversionResultado.set(true);
    }
  }

  seleccionarProductoConversion(tipo: 'origen' | 'resultado', producto: Producto) {
    if (tipo === 'origen') {
      this.conversionOrigenId.set(producto.id);
      this.conversionOrigenBusqueda.set(`${producto.codigo} · ${producto.nombre}`);
      this.mostrarConversionOrigen.set(false);
    } else {
      this.conversionResultadoId.set(producto.id);
      this.conversionResultadoBusqueda.set(`${producto.codigo} · ${producto.nombre}`);
      this.mostrarConversionResultado.set(false);
      this.conversionPrecioVenta.set(null);
      this.conversionPrecioMinimo.set(null);
    }
  }

  cerrarBuscadorConversion(tipo: 'origen' | 'resultado') {
    setTimeout(() => {
      if (tipo === 'origen') this.mostrarConversionOrigen.set(false);
      else this.mostrarConversionResultado.set(false);
    }, 120);
  }

  async procesarConversion() {
    const almacenId = this.conversionAlmacen();
    const origenId = this.conversionOrigenId();
    const resultadoId = this.conversionResultadoId();
    const cantidadOrigen = Number(this.conversionCantidadOrigen());
    const cantidadResultado = Number(this.conversionCantidadResultado());
    if (!almacenId || !origenId || !resultadoId || !Number.isFinite(cantidadOrigen) || cantidadOrigen <= 0 || !Number.isFinite(cantidadResultado) || cantidadResultado <= 0) {
      this.toast('Complete almacén, productos y cantidades de la conversión', 'error');
      return;
    }
    if (origenId === resultadoId) {
      this.toast('Seleccione dos productos distintos', 'error');
      return;
    }
    if (cantidadOrigen > this.getStock(origenId, almacenId)) {
      this.toast('La cantidad de origen supera el stock disponible mostrado', 'error');
      return;
    }
    if (this.conversionActualizarPrecios() && (this.conversionPrecioVenta() == null || Number(this.conversionPrecioVenta()) <= 0)) {
      this.toast('Ingrese un precio de venta válido o desactive actualizar precios', 'error');
      return;
    }
    this.loading.set(true);
    this.inventarioService.registrarConversion({
      almacen_id: almacenId,
      producto_origen_id: origenId,
      cantidad_origen: cantidadOrigen,
      producto_resultado_id: resultadoId,
      cantidad_resultado: cantidadResultado,
      nota: this.conversionNota().trim() || undefined,
      actualizar_precios: this.conversionActualizarPrecios(),
      ...(this.conversionActualizarPrecios() ? {
        precio_venta: Number(this.conversionPrecioVenta()),
        precio_minimo: this.conversionPrecioMinimo(),
      } : {}),
    }).subscribe({
      next: result => {
        this.loading.set(false);
        this.toast(`Conversión ${result.numero_operacion} registrada. Costo resultante aprox. Bs ${Number(result.costo_unitario_resultado).toFixed(2)} por unidad.`, 'success');
        this.limpiarConversion();
        this.loadHistorial();
        this.loadData();
      },
      error: err => {
        this.loading.set(false);
        this.toast(getErrorMessage(err, 'Error al procesar conversión'), 'error');
      },
    });
  }

  limpiarConversion() {
    this.conversionOrigenId.set('');
    this.conversionResultadoId.set('');
    this.conversionOrigenBusqueda.set('');
    this.conversionResultadoBusqueda.set('');
    this.conversionCantidadOrigen.set(null);
    this.conversionCantidadResultado.set(null);
    this.conversionNota.set('');
    this.conversionActualizarPrecios.set(false);
    this.conversionPrecioVenta.set(null);
    this.conversionPrecioMinimo.set(null);
  }

  productoEntradaSeleccionado(productoId: string): boolean {
    return this.seleccionProductosEntrada().includes(productoId);
  }

  entradaTieneProducto(producto: Producto): boolean {
    const presentacionId = this.presentacionCompraDefault(producto)?.id || null;
    return this.entradaItems().some(item =>
      item.producto_id === producto.id && (item.presentacion_id || null) === presentacionId
    );
  }

  productosEntradaSeleccionables(): Producto[] {
    return this.sugerencias().filter(producto =>
      producto.controlar_stock !== false && !this.entradaTieneProducto(producto)
    );
  }

  productosEntradaSeleccionados(): Producto[] {
    const ids = new Set(this.seleccionProductosEntrada());
    return this.productos().filter(producto => ids.has(producto.id)
      && producto.esta_activo !== false
      && producto.controlar_stock !== false
      && !this.entradaTieneProducto(producto));
  }

  todosResultadosEntradaSeleccionados(): boolean {
    const disponibles = this.productosEntradaSeleccionables();
    return disponibles.length > 0 && disponibles.every(producto => this.productoEntradaSeleccionado(producto.id));
  }

  toggleProductoEntrada(productoId: string, seleccionado: boolean) {
    const producto = this.productos().find(item => item.id === productoId);
    if (!producto || producto.controlar_stock === false || this.entradaTieneProducto(producto)) return;
    this.seleccionProductosEntrada.update(actuales => {
      const ids = new Set(actuales);
      if (seleccionado) ids.add(productoId);
      else ids.delete(productoId);
      return [...ids];
    });
  }

  toggleSeleccionTodosResultadosEntrada(event: Event) {
    event.preventDefault();
    event.stopPropagation();
    const disponibles = this.productosEntradaSeleccionables();
    const todosSeleccionados = disponibles.length > 0
      && disponibles.every(producto => this.productoEntradaSeleccionado(producto.id));
    this.seleccionProductosEntrada.update(actuales => {
      const ids = new Set(actuales);
      for (const producto of disponibles) {
        if (todosSeleccionados) ids.delete(producto.id);
        else ids.add(producto.id);
      }
      return [...ids];
    });
  }

  cargarProductosSeleccionadosEntrada() {
    const productos = this.productosEntradaSeleccionados();
    if (productos.length === 0) return;
    if (this.canOperarStock() && !this.entradaAlmacen()) {
      this.mensajeAgregarProducto.set('Seleccione un almacén destino primero.');
      this.toast('Seleccione un almacén primero', 'error');
      return;
    }

    const proveedoresAsignados = new Set(productos.map(producto => producto.proveedor_id).filter(Boolean));
    if (!this.entradaProveedor() && proveedoresAsignados.size > 1) {
      this.mensajeAgregarProducto.set('Seleccione el proveedor de esta compra antes de cargar productos de proveedores distintos.');
      this.toast('Seleccione el proveedor de esta compra antes de cargar los productos', 'error');
      return;
    }

    let agregados = 0;
    for (const producto of productos) {
      if (this.agregarProductoALista(producto, 0)) agregados++;
    }
    if (agregados > 0) {
      this.seleccionProductosEntrada.set([]);
      this.buscarCodigo.set('');
      this.ultimaBusquedaEntrada = '';
      this.sugerencias.set([]);
      this.mostrarSugerencias.set(false);
      this.mensajeAgregarProducto.set('');
      this.toast(`${agregados} producto(s) cargados a la compra`);
    }
  }

  presentacionesTraslado(productoId: string) {
    const p = this.productos().find(x => x.id === productoId) as any;
    return (p?.presentaciones || []).filter((pres: any) => pres.esta_activo !== false);
  }

  presentacionTrasladoDefault(producto: Producto): any {
    const presentaciones = ((producto as any).presentaciones || []).filter((pres: any) => pres.esta_activo !== false);
    return presentaciones.find((pres: any) => pres.es_base) || presentaciones[0] || null;
  }

  onEntradaPresentacionChange(itemId: string, presentacionId: string) {
    this.entradaItems.update(items => items.map(item => {
      if (item.id !== itemId) return item;
      const pres = this.presentacionesCompra(item.producto_id).find((p: any) => p.id === presentacionId);
      return { ...item, presentacion_id: presentacionId, presentacion_nombre: pres?.nombre, factor_unidad_base: Number(pres?.factor_unidad_base || 1) };
    }));
  }

  onTransferenciaPresentacionChange(itemId: string, presentacionId: string) {
    this.tfItems.update(items => items.map(item => {
      if (item.id !== itemId) return item;
      const pres = this.presentacionesTraslado(item.producto_id).find((p: any) => p.id === presentacionId);
      return { ...item, presentacion_id: presentacionId, presentacion_nombre: pres?.nombre, factor_unidad_base: Number(pres?.factor_unidad_base || 1) };
    }));
  }

  cantidadBaseEntrada(item: ItemOperacion): number {
    return Number((Number(item.cantidad || 0) * Number(item.factor_unidad_base || 1)).toFixed(6));
  }

  cantidadBaseTransferencia(item: ItemOperacion): number {
    return Number((Number(item.cantidad || 0) * Number(item.factor_unidad_base || 1)).toFixed(6));
  }

  costoBaseEntrada(item: ItemOperacion): number {
    const factor = Number(item.factor_unidad_base || 1);
    return factor > 0 ? Number((Number(item.precio_compra || 0) / factor).toFixed(6)) : 0;
  }

  cerrarSugerencias(tab?: number) {
    setTimeout(() => {
      const activo = document.activeElement;
      if (tab === 0 && activo instanceof HTMLElement && activo.closest('.sugerencias-dropdown')) return;
      this.mostrarSugerencias.set(false);
    }, 350);
  }

  buscarYAgregar(tab: number) {
    const codigo = this.buscarCodigo().trim().toLowerCase();
    if (!codigo) return;

    // Preferir SIEMPRE una coincidencia exacta de código/barras (caso pistola),
    // luego la primera sugerencia, luego cualquier coincidencia por nombre.
    const producto =
      this.productosParaOperacion(tab).find(p => this.productoMatchesExactCode(p, codigo)) ||
      this.sugerencias()[0] ||
      this.productosParaOperacion(tab).find(p => this.productoMatchesSearch(p, codigo));

    if (!producto) {
      this.toast('Producto no encontrado', 'error');
      return;
    }

    const presentacionEscaneada = (producto.presentaciones || []).find(
      presentation => (presentation.codigo_barras || '').trim().toLowerCase() === codigo,
    );
    this.agregarProducto(producto, tab, presentacionEscaneada?.id);
  }

  eliminarItem(tab: number, itemId: string) {
    switch (tab) {
      case 0:
        this.entradaItems.set(this.entradaItems().filter(i => i.id !== itemId));
        break;
      case 1:
        this.salidaItems.set(this.salidaItems().filter(i => i.id !== itemId));
        break;
      case 2:
        this.tfItems.set(this.tfItems().filter(i => i.id !== itemId));
        break;
    }
  }

  actualizarCantidad(tab: number, itemId: string, cantidad: number) {
    // Keep decimals; prevent negative/zero
    if (cantidad < 0.001) cantidad = 0.001;

    switch (tab) {
      case 0:
        this.entradaItems.update(items => items.map(i => i.id === itemId ? { ...i, cantidad } : i));
        break;
      case 1:
        this.salidaItems.update(items => items.map(i => i.id === itemId ? { ...i, cantidad } : i));
        break;
      case 2:
        this.tfItems.update(items => items.map(i => i.id === itemId ? { ...i, cantidad } : i));
        break;
    }
  }

  actualizarPrecio(tab: number, itemId: string, tipo: 'compra' | 'venta' | 'minimo', valor: number | null) {
    switch (tab) {
      case 0:
        if (tipo === 'compra') {
          this.entradaItems.update(items => items.map(i => i.id === itemId ? { ...i, precio_compra: Number(valor || 0) } : i));
        } else if (tipo === 'venta') {
          this.entradaItems.update(items => items.map(i => i.id === itemId ? { ...i, precio_venta: Number(valor || 0) } : i));
        } else {
          this.entradaItems.update(items => items.map(i => i.id === itemId ? { ...i, precio_venta_minimo: valor } : i));
        }
        break;
    }
  }

  validarStockSalida(item: ItemOperacion): boolean {
    const stock = this.getStock(item.producto_id, this.salidaAlmacen());
    return item.cantidad <= stock;
  }

  litrosItem(item: ItemOperacion): number {
    return Number((Number(item.cantidad || 0) * Number(item.equivalencia_litros || 0)).toFixed(3));
  }

  validarStockTransferencia(item: ItemOperacion): boolean {
    const stock = this.getStock(item.producto_id, this.tfOrigen());
    return this.cantidadBaseTransferencia(item) <= stock;
  }

  onAlmacenSalidaChange() {
    const almacenId = this.salidaAlmacen();
    this.salidaItems.update(items => items.map(i => ({
      ...i,
      stock_actual: this.getStock(i.producto_id, almacenId)
    })));
  }

  onAlmacenOrigenChange() {
    const origenId = this.tfOrigen();
    this.tfItems.update(items => items.map(i => ({
      ...i,
      stock_actual: this.getStock(i.producto_id, origenId)
    })));
  }

  async procesarEntrada() {
    if (!this.entradaAlmacen()) {
      this.toast('Seleccione un almacén', 'error');
      return;
    }

    if (this.entradaItems().length === 0) {
      this.toast('Agregue productos primero', 'error');
      return;
    }

    const itemInvalido = this.entradaItems().find(item =>
      !Number.isFinite(Number(item.cantidad))
      || Number(item.cantidad) <= 0
      || !Number.isFinite(Number(item.precio_compra))
      || Number(item.precio_compra) <= 0,
    );
    if (itemInvalido) {
      this.toast(`Revise cantidad y precio de compra de "${itemInvalido.nombre}"`, 'error');
      return;
    }

    if (this.entradaActualizarPrecios()) {
      const precioInvalido = this.entradaItems().find(item =>
        item.precio_venta_minimo != null && (
          !Number.isFinite(Number(item.precio_venta_minimo))
          || Number(item.precio_venta_minimo) < 0
          || Number(item.precio_venta_minimo) > Number(item.precio_venta)
        ),
      );
      if (precioInvalido) {
        this.toast(`El precio mínimo de "${precioInvalido.nombre}" debe ser igual o menor al precio de venta`, 'error');
        return;
      }
    }

    this.loading.set(true);

    const notaBulk = [this.entradaFactura(), this.entradaObservacion()].filter(Boolean).join(' | ') || undefined;
    const data = {
      almacen_id: this.entradaAlmacen(),
      proveedor_id: this.entradaProveedor() || undefined,
      numero_factura: this.entradaFactura() || undefined,
      items: this.entradaItems().map(item => ({
        producto_id: item.producto_id,
        presentacion_id: item.presentacion_id || undefined,
        cantidad: item.cantidad,
        cantidad_presentacion: item.cantidad,
        precio_compra: item.precio_compra,
        precio_venta: item.precio_venta,
        precio_venta_minimo: this.entradaActualizarPrecios() ? item.precio_venta_minimo ?? null : undefined,
        actualizar_precios: this.entradaActualizarPrecios(),
        crear_lote: true,
        nota: notaBulk
      }))
    };

    this.inventarioService.registrarEntradasBulk(data).subscribe({
      next: (res) => {
        this.loading.set(false);
        if (res.fallidos === 0) {
          this.toast(`Entrada procesada: ${res.exitosos} items`, 'success');
          this.limpiarEntrada(false);
          this.descartarOperacionBorradorProcesado();
        } else {
          this.toast(`Procesado con errores: ${res.exitosos} ok, ${res.fallidos} fail`, 'error');
          if (res.mensajes.length) {
            res.mensajes.forEach(m => this.toast(m, 'error'));
          }
        }
      },
      error: (err) => {
        this.loading.set(false);
        this.toast(getErrorMessage(err, 'Error al procesar entrada'), 'error');
      }
    });
  }

  async procesarSalida() {
    if (!this.salidaAlmacen() || !this.salidaMotivo()) {
      this.toast('Seleccione almacén y motivo', 'error');
      return;
    }

    if (this.salidaItems().length === 0) {
      this.toast('Agregue productos primero', 'error');
      return;
    }

    // Validar stock
    for (const item of this.salidaItems()) {
      if (!this.validarStockSalida(item)) {
        this.toast(`Stock insuficiente para ${item.nombre}`, 'error');
        return;
      }
    }

    this.loading.set(true);

    const data = {
      almacen_id: this.salidaAlmacen(),
      motivo: this.salidaMotivo(),
      observaciones: this.salidaObservaciones() || undefined,
      items: this.salidaItems().map(item => ({
        producto_id: item.producto_id,
        cantidad: item.cantidad,
        razon: 'Salida por ' + this.salidaMotivo()
      }))
    };

    this.inventarioService.registrarSalidasBulk(data).subscribe({
      next: (res) => {
        this.loading.set(false);
        if (res.fallidos === 0) {
          this.toast(`Salida procesada: ${res.exitosos} items`, 'success');
          this.limpiarSalida(false);
          this.descartarOperacionBorradorProcesado();
        } else {
          this.toast(`Procesado con errores: ${res.exitosos} ok, ${res.fallidos} fail`, 'error');
        }
      },
      error: (err) => {
        this.loading.set(false);
        this.toast(getErrorMessage(err, 'Error al procesar salida'), 'error');
      }
    });
  }

  async procesarTransferencia() {
    if (!this.tfOrigen() || !this.tfDestino()) {
      this.toast('Seleccione origen y destino', 'error');
      return;
    }

    if (this.tfOrigen() === this.tfDestino()) {
      this.toast('Origen y destino deben ser diferentes', 'error');
      return;
    }

    if (this.tfItems().length === 0) {
      this.toast('Agregue productos primero', 'error');
      return;
    }

    // Validar stock
    for (const item of this.tfItems()) {
      if (!this.validarStockTransferencia(item)) {
        this.toast(`Stock insuficiente para ${item.nombre}`, 'error');
        return;
      }
    }

    this.loading.set(true);

    const data = {
      almacen_origen_id: this.tfOrigen(),
      almacen_destino_id: this.tfDestino(),
      nota: this.tfNota() || undefined,
      detalles: this.tfItems().map(item => ({
        producto_id: item.producto_id,
        presentacion_id: item.presentacion_id || undefined,
        cantidad_presentacion: item.cantidad,
        cantidad: this.cantidadBaseTransferencia(item)
      }))
    };

    this.inventarioService.createTransferencia(data).subscribe({
      next: (res) => {
        this.inventarioService.confirmarTransferencia(res.id).subscribe({
          next: () => {
            this.loading.set(false);
            this.toast('Transferencia completada', 'success');
            this.limpiarTransferencia(false);
            this.descartarOperacionBorradorProcesado();
          },
          error: (err) => {
            this.loading.set(false);
            this.toast(getErrorMessage(err, 'Error al confirmar transferencia'), 'error');
          }
        });
      },
      error: (err) => {
        this.loading.set(false);
        this.toast(getErrorMessage(err, 'Error al crear transferencia'), 'error');
      }
    });
  }

  limpiarEntrada(clearBorrador = true) {
    this.entradaAlmacen.set('');
    this.entradaProveedor.set('');
    this.entradaFactura.set('');
    this.entradaItems.set([]);
    this.seleccionProductosEntrada.set([]);
    this.entradaActualizarPrecios.set(false);
    this.entradaObservacion.set('');
    this.entradaImportacionResultado.set(null);
    if (clearBorrador) this.operacionBorradorCargadoId.set(null);
  }

  limpiarSalida(clearBorrador = true) {
    this.salidaAlmacen.set('');
    this.salidaMotivo.set('');
    this.salidaObservaciones.set('');
    this.salidaItems.set([]);
    if (clearBorrador) this.operacionBorradorCargadoId.set(null);
  }

  limpiarTransferencia(clearBorrador = true) {
    this.tfOrigen.set('');
    this.tfDestino.set('');
    this.tfResponsable.set('');
    this.tfNota.set('');
    this.tfItems.set([]);
    if (clearBorrador) this.operacionBorradorCargadoId.set(null);
  }

  private descartarOperacionBorradorProcesado() {
    const borradorId = this.operacionBorradorCargadoId();
    if (!borradorId) {
      this.loadData();
      return;
    }

    this.operacionBorradorCargadoId.set(null);
    this.inventarioService.deleteOperacionBorrador(borradorId).subscribe({
      next: () => this.loadData(),
      error: err => {
        this.toast(getErrorMessage(err, 'La operación se procesó, pero no se pudo descartar la solicitud'), 'error');
        this.loadData();
      },
    });
  }

  toast(message: string, type: 'success' | 'error' = 'success') {
    this.snackBar.open(message, 'Cerrar', {
      duration: 3000,
      horizontalPosition: 'end',
      verticalPosition: 'top',
      panelClass: type === 'success' ? ['snack-success'] : ['snack-error']
    });
  }

  setTabHistorial(tab: number) {
    this.activeTab.set(tab);
    this.loadHistorial();
  }

  loadHistorial() {
    const tipo = this.filtroHistTipo() || undefined;
    const params: any = {};
    if (tipo) params.tipo_operacion = tipo;
    const desde = this.formatDate(this.historialFechaInicio());
    const hasta = this.formatDate(this.historialFechaFin());
    if (desde) params.fecha_desde = desde;
    if (hasta) params.fecha_hasta = hasta;
    this.loading.set(true);
    this.inventarioService.getOperacionesAgrupadas(params).subscribe({
      next: (data) => {
        this.operacionesHist.set(data);
        this.loading.set(false);
      },
      error: () => {
        this.operacionesHist.set([]);
        this.loading.set(false);
      }
    });
  }

  formatDate(d: Date): string {
    const ye = d.getFullYear();
    const mo = String(d.getMonth() + 1).padStart(2, '0');
    const da = String(d.getDate()).padStart(2, '0');
    return `${ye}-${mo}-${da}`;
  }

  onHistFechaInicioChange(event: any) {
    const val = event.target.value;
    if (val) {
      this.historialFechaInicioModel = val;
      this.historialFechaInicio.set(new Date(val + 'T00:00:00'));
      this.filtrarHistorial();
    }
  }

  onHistFechaFinChange(event: any) {
    const val = event.target.value;
    if (val) {
      this.historialFechaFinModel = val;
      this.historialFechaFin.set(new Date(val + 'T00:00:00'));
      this.filtrarHistorial();
    }
  }

  onFiltroTipoChange(val: string) {
    this.filtroHistTipo.set(val);
    this.loadHistorial();
  }

  setHistHoy() {
    const hoy = new Date(); hoy.setHours(0, 0, 0, 0);
    const fin = new Date(); fin.setHours(23, 59, 59, 999);
    this.historialFechaInicio.set(hoy);
    this.historialFechaFin.set(fin);
    this.historialFechaInicioModel = this.formatDate(hoy);
    this.historialFechaFinModel = this.formatDate(fin);
    this.loadHistorial();
  }

  setHistSemana() {
    const hoy = new Date();
    const ini = new Date(hoy); ini.setDate(hoy.getDate() - 7); ini.setHours(0, 0, 0, 0);
    const fin = new Date(); fin.setHours(23, 59, 59, 999);
    this.historialFechaInicio.set(ini);
    this.historialFechaFin.set(fin);
    this.historialFechaInicioModel = this.formatDate(ini);
    this.historialFechaFinModel = this.formatDate(fin);
    this.loadHistorial();
  }

  setHistMes() {
    const hoy = new Date();
    const ini = new Date(hoy.getFullYear(), hoy.getMonth(), 1); ini.setHours(0, 0, 0, 0);
    const fin = new Date(); fin.setHours(23, 59, 59, 999);
    this.historialFechaInicio.set(ini);
    this.historialFechaFin.set(fin);
    this.historialFechaInicioModel = this.formatDate(ini);
    this.historialFechaFinModel = this.formatDate(fin);
    this.loadHistorial();
  }

  filtrarHistorial() {
    this.loadHistorial();
  }

  toggleHistorialDetalle(index: number) {
    if (this.historialAbierto() === index) {
      this.historialAbierto.set(null);
    } else {
      this.historialAbierto.set(index);
    }
  }

  abrirDetalleHistorial(op: OperacionAgrupada) {
    this.operacionDetalleHist.set(op);
    this.showModalDetalleHist.set(true);
  }

  cerrarDetalleHistorial() {
    this.showModalDetalleHist.set(false);
    this.operacionDetalleHist.set(null);
  }

  tieneTrazabilidadFifo(op: OperacionAgrupada): boolean {
    const detalles = (op?.detalles || []) as any[];
    return detalles.some(d => Array.isArray(d?.lotes) && d.lotes.length > 0);
  }

  getProductoNombre(id: string): string {
    return this.productos().find(p => p.id === id)?.nombre ?? id;
  }

  getProductoCodigo(id: string): string {
    return this.productos().find(p => p.id === id)?.codigo ?? '';
  }

  ordenarHistorial(col: 'fecha' | 'numero' | 'nota') {
    if (this.historialOrdenar() === col) {
      this.historialOrdenDir.set(this.historialOrdenDir() === 'asc' ? 'desc' : 'asc');
    } else {
      this.historialOrdenar.set(col);
      this.historialOrdenDir.set('desc');
    }
  }

  isVentaOperacion(op: OperacionAgrupada): boolean {
    return !!(op.numero_operacion && op.numero_operacion.startsWith('VTA-'));
  }

  isDevolucionOperacion(op: OperacionAgrupada): boolean {
    return op.tipo_operacion === 'devolucion' || !!(op.numero_operacion && op.numero_operacion.startsWith('DEV-'));
  }

  puedeEditarOperacion(op: OperacionAgrupada): boolean {
    return !op.anulado && op.tipo !== 'conversion' && !this.isVentaOperacion(op) && !this.isDevolucionOperacion(op);
  }

  puedeAnularOperacion(op: OperacionAgrupada): boolean {
    return !op.anulado && !this.isVentaOperacion(op) && !this.isDevolucionOperacion(op);
  }

  abrirAnularHistorial(op: OperacionAgrupada) {
    this.operacionAnular = op;
    this.anularMotivoHist = '';
    this.showModalAnularHist.set(true);
  }

  abrirEditarHistorial(op: OperacionAgrupada) {
    this.operacionEditar = op;
    this.editarNota = op.nota || '';
    this.editarProveedorId = '';
    this.editarNumeroFactura = op.numero_factura || '';
    this.editarItems = op.detalles.map((d: any) => ({
      producto_id: d.producto_id,
      cantidad: d.cantidad,
      precio_compra: d.precio_compra || 0,
      precio_venta: d.precio_venta || 0,
      nota: d.nota || ''
    }));
    this.editarBusqueda = '';
    this.showModalEditarHist.set(true);
  }

  guardarEditarHistorial() {
    if (!this.operacionEditar) return;
    if (this.editarItems.length === 0) { this.toast('Debe haber al menos un producto', 'error'); return; }
    this.loadingEditar.set(true);
    const data: any = {};
    data.nota = this.editarNota;
    data.numero_factura = this.editarNumeroFactura;
    if (this.editarProveedorId) data.proveedor_id = this.editarProveedorId;
    data.items = this.editarItems.map((item: any) => ({
      producto_id: item.producto_id,
      cantidad: item.cantidad,
      precio_compra: item.precio_compra,
      precio_venta: item.precio_venta,
      nota: item.nota
    }));
    
    this.inventarioService.editarOperacion(this.operacionEditar.operacion_id!, data).subscribe({
      next: () => {
        this.loadingEditar.set(false);
        this.showModalEditarHist.set(false);
        this.toast('Operación editada correctamente');
        this.loadHistorial();
        this.loadData();
      },
      error: (err) => {
        this.loadingEditar.set(false);
        this.toast(getErrorMessage(err, 'Error al editar operación'), 'error');
      }
    });
  }

  eliminarItemEditar(index: number) {
    this.editarItems.splice(index, 1);
  }

  getProductoNombreEditar(producto_id: string): string {
    return this.productos().find(p => p.id === producto_id)?.nombre || producto_id;
  }

  getProductoCodigoEditar(producto_id: string): string {
    return this.productos().find(p => p.id === producto_id)?.codigo || '';
  }

  buscarProductoEditar() {
    const q = this.editarBusqueda.toLowerCase().trim();
    if (!q) return [];
    return this.productos().filter(p => p.esta_activo !== false && this.productoMatchesSearch(p, q))
      .sort((a, b) => this.puntajeProducto(a, q) - this.puntajeProducto(b, q)).slice(0, 5);
  }

  agregarProductoEditar(producto: any) {
    const exists = this.editarItems.find(i => i.producto_id === producto.id);
    if (exists) { this.toast('Producto ya existe', 'error'); return; }
    this.editarItems.push({
      producto_id: producto.id,
      cantidad: 1,
      precio_compra: producto.precio_compra || 0,
      precio_venta: producto.precio_venta || 0,
      nota: ''
    });
    this.editarBusqueda = '';
  }

  confirmarAnularHistorial() {
    if (!this.operacionAnular || !this.anularMotivoHist.trim()) return;
    this.loadingAnular.set(true);
    const op = this.operacionAnular;
    const anular = () => {
      this.loadingAnular.set(false);
      this.showModalAnularHist.set(false);
      this.toast('Operación anulada');
      this.loadHistorial();
      this.loadData();
    };
    const onError = (err: any) => {
      this.loadingAnular.set(false);
      this.toast(getErrorMessage(err, 'Error al anular operación'), 'error');
    };
    if (op.tipo === 'transferencia') {
      this.inventarioService.anularTransferencia(op.operacion_id!, this.anularMotivoHist)
        .subscribe({ next: anular, error: onError });
    } else {
      this.inventarioService.anularGrupoMovimientos(op.operacion_id!, this.anularMotivoHist)
        .subscribe({ next: anular, error: onError });
    }
  }

  exportarHistorialExcel() {
    const ops = this.operacionesHistFiltradas();
    if (ops.length === 0) { this.toast('No hay datos para exportar', 'error'); return; }
    const header: DocHeader = {
      title: 'Historial de Operaciones',
      subtitle: 'Ferretería Unión — Inventario',
      filters: [
        { label: 'Tipo', value: this.filtroHistTipo() || 'Todos' },
        { label: 'Estado', value: this.filtroHistEstado() },
      ]
    }
    const columns = [
      { key: 'numero', header: 'N° Operación' },
      { key: 'tipo', header: 'Tipo' },
      { key: 'fecha', header: 'Fecha' },
      { key: 'items', header: 'Cant. Items' },
      { key: 'total', header: 'Total' },
      { key: 'usuario', header: 'Usuario' },
      { key: 'estado', header: 'Estado' },
      { key: 'auditoria', header: 'Auditoría' },
      { key: 'nota', header: 'Nota' },
    ]
    const data = ops.map(op => ({
      numero: op.numero_operacion || '-',
      tipo: op.tipo_operacion,
      fecha: new Date(op.fecha).toLocaleString('es-BO', { timeZone: 'America/La_Paz' }),
      items: op.cantidad_total,
      total: op.total ? `Bs ${Number(op.total).toFixed(2)}` : '-',
      usuario: op.usuario_nombre || '-',
      estado: op.anulado ? 'Anulada' : 'Vigente',
      auditoria: op.anulado
        ? `Anuló: ${op.anulado_por_nombre || '-'} · ${op.anulado_motivo || '-'}`
        : (op.editado_por_nombre ? `Editó: ${op.editado_por_nombre}` : '-'),
      nota: op.nota || '-',
    }))
    this.reportingService.generarExcel(header, columns, data, `historial_operaciones_${this.formatDate(new Date())}.xlsx`)
  }

  onExportarPdf() {
    const ops = this.operacionesHistFiltradas();
    if (ops.length === 0) { this.toast('No hay datos para exportar', 'error'); return; }
    const header: DocHeader = {
      title: 'Historial de Operaciones',
      subtitle: 'Ferretería Unión — Inventario',
      filters: [
        { label: 'Tipo', value: this.filtroHistTipo() || 'Todos' },
        { label: 'Estado', value: this.filtroHistEstado() },
      ]
    };
    const columns = [
      { header: 'N° Operación', width: 32 },
      { header: 'Tipo', width: 24 },
      { header: 'Fecha', width: 38 },
      { header: 'Items', width: 20 },
      { header: 'Total', width: 24 },
      { header: 'Usuario', width: 32 },
      { header: 'Estado', width: 20 },
      { header: 'Nota', width: 48 },
    ];
    const data = ops.map(op => ({
      numero: op.numero_operacion || '-',
      tipo: op.tipo_operacion,
      fecha: new Date(op.fecha).toLocaleString('es-BO', { timeZone: 'America/La_Paz' }),
      items: String(op.cantidad_total),
      total: op.total ? `Bs ${Number(op.total).toFixed(2)}` : '-',
      usuario: op.usuario_nombre || '-',
      estado: op.anulado ? 'Anulada' : (op.editado_por_nombre ? 'Editada' : 'Vigente'),
      nota: (op.nota || '-').substring(0, 30),
    }));
    this.reportingService.generarPdf(header, columns, data, `historial_operaciones_${this.formatDate(new Date())}.pdf`);
  }

  imprimirHistorial() {
    const ops = this.operacionesHistFiltradas();
    if (ops.length === 0) { this.toast('No hay operaciones para imprimir', 'error'); return; }
    const header: DocHeader = {
      title: 'Historial de Operaciones',
      subtitle: 'Ferretería Unión — Inventario',
      filters: [
        { label: 'Tipo', value: this.filtroHistTipo() || 'Todos' },
        { label: 'Estado', value: this.filtroHistEstado() },
      ]
    };
    const columns = [
      { header: 'N° Operación', width: 32 },
      { header: 'Tipo', width: 24 },
      { header: 'Fecha', width: 38 },
      { header: 'Items', width: 20 },
      { header: 'Total', width: 24 },
      { header: 'Usuario', width: 32 },
      { header: 'Estado', width: 20 },
      { header: 'Nota', width: 48 },
    ];
    const data = ops.map(op => ({
      numero: op.numero_operacion || '-',
      tipo: op.tipo_operacion,
      fecha: new Date(op.fecha).toLocaleString('es-BO', { timeZone: 'America/La_Paz' }),
      items: String(op.cantidad_total),
      total: op.total ? `Bs ${Number(op.total).toFixed(2)}` : '-',
      usuario: op.usuario_nombre || '-',
      estado: op.anulado ? 'Anulada' : (op.editado_por_nombre ? 'Editada' : 'Vigente'),
      nota: (op.nota || '-').substring(0, 30),
    }));
    this.reportingService.imprimirPdf(header, columns, data, `historial_operaciones_${this.formatDate(new Date())}.pdf`);
  }

imprimirOperacion(op: OperacionAgrupada) {
    const subtotal = op.detalles.reduce((sum: number, d: any) => sum + (d.cantidad * (d.precio_compra || 0)), 0);
    const tipoLabel = op.tipo === 'conversion' ? 'Conversión' : op.tipo === 'entrada' ? 'Entrada' : op.tipo === 'salida' ? 'Salida' : 'Transferencia';
    const header: DocHeader = {
      title: `Nota de ${tipoLabel}`,
      subtitle: op.numero_operacion || '',
      filters: [
        { label: 'Fecha', value: new Date(op.fecha).toLocaleString('es-BO', { timeZone: 'America/La_Paz' }) },
        ...(op.almacen_nombre ? [{ label: 'Almacén', value: op.almacen_nombre }] : []),
        ...(op.nota ? [{ label: 'Nota', value: op.nota }] : []),
      ]
    };
    const colWidths = op.tipo === 'conversion'
      ? [{ header: 'Movimiento', width: 28 }, { header: 'Código', width: 30 }, { header: 'Producto', width: 80 }, { header: 'Cantidad', width: 25 }, { header: 'Costo Unit.', width: 30 }]
      : op.tipo === 'entrada'
      ? [{ header: 'Código', width: 30 }, { header: 'Producto', width: 80 }, { header: 'Cantidad', width: 25 }, { header: 'Costo Unit.', width: 35 }, { header: 'Subtotal', width: 35 }]
      : [{ header: 'Código', width: 30 }, { header: 'Producto', width: 100 }, { header: 'Cantidad', width: 30 }];
    const data = op.detalles.map((d: any) => {
      if (op.tipo === 'conversion') {
        return {
          0: d.tipo_linea || 'Movimiento',
          1: this.getProductoCodigo(d.producto_id),
          2: this.getProductoNombre(d.producto_id),
          3: d.cantidad,
          4: `Bs ${Number(d.precio_compra || 0).toFixed(2)}`,
        };
      } else if (op.tipo === 'entrada') {
        return {
          0: this.getProductoCodigo(d.producto_id),
          1: this.getProductoNombre(d.producto_id),
          2: d.cantidad,
          3: `Bs ${Number(d.precio_compra || 0).toFixed(2)}`,
          4: `Bs ${Number(d.cantidad * (d.precio_compra || 0)).toFixed(2)}`,
        };
      } else {
        return {
          0: this.getProductoCodigo(d.producto_id),
          1: this.getProductoNombre(d.producto_id),
          2: d.cantidad,
        };
      }
    });
    if (op.tipo === 'entrada') {
      data.push({ 0: '', 1: '', 2: '', 3: 'TOTAL:', 4: `Bs ${subtotal.toFixed(2)}` } as any);
    } else if (op.tipo === 'conversion') {
      data.push({ 0: '', 1: '', 2: 'Costo total FIFO:', 3: '', 4: `Bs ${Number(op.total || 0).toFixed(2)}` } as any);
    }
    this.reportingService.imprimirPdf(header, colWidths, data, `${op.numero_operacion || 'operacion'}.pdf`);
  }
}
