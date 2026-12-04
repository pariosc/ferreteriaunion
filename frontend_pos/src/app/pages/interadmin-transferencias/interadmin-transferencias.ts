import { Component, OnDestroy, OnInit } from '@angular/core';
import { CommonModule } from '@angular/common';
import { FormsModule } from '@angular/forms';
import { HttpClient } from '@angular/common/http';
import { MatIconModule } from '@angular/material/icon';
import { MatButtonModule } from '@angular/material/button';
import { MatTableModule } from '@angular/material/table';
import { MatSelectModule } from '@angular/material/select';
import { MatInputModule } from '@angular/material/input';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatSnackBar } from '@angular/material/snack-bar';
import { MatDialog } from '@angular/material/dialog';
import { MatProgressSpinnerModule } from '@angular/material/progress-spinner';
import { InteradminService, StockAjenoItem } from '../../services/interadmin.service';
import { InventarioService } from '../../services/inventario.service';
import { ConfirmDialog } from '../../components/shared/confirm-dialog/confirm-dialog';
import { InputDialog } from '../../components/shared/input-dialog/input-dialog';
import { getErrorMessage } from '../../utils/http-error';
import { WebSocketService } from '../../services/websocket.service';
import { Subscription } from 'rxjs';
import { coincideTodosLosTerminos, normalizarTexto, puntajeRelevanciaBusqueda } from '../../utils/normalizar-texto';

@Component({
  selector: 'app-interadmin-transferencias',
  standalone: true,
  imports: [
    CommonModule, FormsModule, MatIconModule, MatButtonModule,
    MatTableModule, MatSelectModule, MatInputModule, MatFormFieldModule,
    MatProgressSpinnerModule,
  ],
  templateUrl: './interadmin-transferencias.html',
  styleUrls: ['./interadmin-transferencias.scss']
})
export class InteradminTransferencias implements OnInit, OnDestroy {
  loading = false;
  transferencias: any[] = [];
  cuentas: any[] = [];
  almacenes: any[] = [];
  productos: any[] = [];
  view: 'lista' | 'nueva' | 'detalle' | 'stock-ajeno' = 'lista';
  selectedTransferencia: any = null;
  direccionFiltro: 'todas' | 'enviadas' | 'recibidas' = 'todas';

  // Ver stock de otra cuenta
  stockAjenoCuentaId = '';
  stockAjeno: StockAjenoItem[] = [];
  stockAjenoFiltrado: StockAjenoItem[] = [];
  stockBusqueda = '';
  stockCategoriaFiltro = '';
  stockSucursalFiltro = '';
  stockAlmacenFiltro = '';
  stockDisponibilidadFiltro: 'todas' | 'disponible' | 'reservado' | 'sin-disponible' = 'todas';
  stockOrden: 'producto' | 'mayor-disponible' | 'menor-disponible' = 'producto';
  stockPagina = 0;
  readonly stockTamanoPagina = 25;
  loadingStockAjeno = false;
  private stockAjenoSub?: Subscription;

  // Mapeo de producto al recibir (destino)
  itemMapeando: any = null;
  productoDestinoBusqueda = '';
  productosDestino: any[] = [];
  productoDestinoSeleccionado: any = null;
  crearProductoNuevo = false;

  // Almacén destino elegido antes de aceptar
  almacenDestinoSeleccionado = '';

  nueva = {
    cuenta_destino_id: '',
    almacen_origen_id: '',
    observacion: '',
    items: [] as any[],
    producto_busqueda: '',
  };

  productoSeleccionado: any = null;
  cantidadNueva = 1;
  costoNuevo = 0;
  private productStateSub?: Subscription;

  constructor(
    private interadmin: InteradminService,
    private inventario: InventarioService,
    private http: HttpClient,
    private snack: MatSnackBar,
    private dialog: MatDialog,
    private ws: WebSocketService,
  ) {}

  ngOnInit(): void {
    this.loadCuentas();
    this.loadAlmacenes();
    this.loadTransferencias();
    this.productStateSub = this.ws.on('productos_estado_actualizado').subscribe(message => {
      if (message.data?.esta_activo !== false) return;
      const ids = new Set<string>(message.data?.producto_ids || []);
      this.productos = this.productos.filter(p => !ids.has(p.id));
      this.productosDestino = this.productosDestino.filter(p => !ids.has(p.id));
      if (this.productoSeleccionado && ids.has(this.productoSeleccionado.id)) this.productoSeleccionado = null;
      if (this.productoDestinoSeleccionado && ids.has(this.productoDestinoSeleccionado.id)) this.productoDestinoSeleccionado = null;
    });
  }

  ngOnDestroy(): void {
    this.productStateSub?.unsubscribe();
    this.stockAjenoSub?.unsubscribe();
  }

  loadCuentas(): void {
    this.interadmin.getCuentasDisponibles().subscribe({
      next: (c) => this.cuentas = c,
      error: (e) => this.toast(getErrorMessage(e, 'Error cargando cuentas'), 'error'),
    });
  }

  loadAlmacenes(): void {
    this.inventario.getAlmacenes().subscribe({
      next: (a) => this.almacenes = a,
      error: (e) => this.toast(getErrorMessage(e, 'Error cargando almacenes'), 'error'),
    });
  }

  loadTransferencias(): void {
    this.loading = true;
    const direccion = this.direccionFiltro === 'todas' ? undefined : (this.direccionFiltro === 'enviadas' ? 'origen' : 'destino');
    this.interadmin.getTransferencias(direccion).subscribe({
      next: (r) => { this.transferencias = r; this.loading = false; },
      error: (e) => { this.loading = false; this.toast(getErrorMessage(e, 'Error'), 'error'); },
    });
  }

  crear(): void {
    if (!this.nueva.cuenta_destino_id || !this.nueva.almacen_origen_id || this.nueva.items.length === 0) {
      this.toast('Completa todos los campos', 'error');
      return;
    }
    this.loading = true;
    this.interadmin.crearTransferencia({
      cuenta_destino_id: this.nueva.cuenta_destino_id,
      almacen_origen_id: this.nueva.almacen_origen_id,
      observacion: this.nueva.observacion || undefined,
      items: this.nueva.items.map(i => ({
        producto_origen_id: i.producto_id,
        presentacion_origen_id: i.presentacion_id || undefined,
        cantidad_presentacion: i.cantidad_presentacion,
        costo_transferencia_presentacion: i.costo,
      })),
    }).subscribe({
      next: (t) => {
        this.loading = false;
        this.toast('Transferencia creada');
        this.enviarTransferencia(t.id);
      },
      error: (e) => { this.loading = false; this.toast(getErrorMessage(e, 'Error al crear'), 'error'); },
    });
  }

  enviarTransferencia(id: string): void {
    this.interadmin.enviarTransferencia(id).subscribe({
      next: () => { this.toast('Transferencia enviada'); this.loadTransferencias(); },
      error: (e) => this.toast(getErrorMessage(e, 'Error al enviar'), 'error'),
    });
  }

  cancelarTransferencia(t: any): void {
    this.dialog.open(ConfirmDialog, {
      width: '400px',
      data: { title: 'Cancelar transferencia', message: '¿Cancelar esta transferencia?', confirmText: 'Sí, cancelar', cancelText: 'No' },
    }).afterClosed().subscribe((ok: boolean) => {
      if (!ok) return;
      this.interadmin.cancelarTransferencia(t.id).subscribe({
        next: () => { this.toast('Transferencia cancelada'); this.loadTransferencias(); },
        error: (e) => this.toast(getErrorMessage(e, 'Error'), 'error'),
      });
    });
  }

  rechazarTransferencia(t: any): void {
    this.dialog.open(InputDialog, {
      width: '500px',
      data: { title: 'Rechazar transferencia', message: 'Indica el motivo del rechazo', label: 'Motivo', rows: 3, confirmText: 'Rechazar', cancelText: 'Cancelar' },
    }).afterClosed().subscribe((motivo: string) => {
      if (!motivo) return;
      this.interadmin.rechazarTransferencia(t.id, motivo).subscribe({
        next: () => { this.toast('Transferencia rechazada'); this.loadTransferencias(); },
        error: (e) => this.toast(getErrorMessage(e, 'Error'), 'error'),
      });
    });
  }

  aceptarTransferencia(t: any): void {
    if (!this.almacenDestinoSeleccionado) {
      this.toast('Elige el almacén destino antes de aceptar', 'error');
      return;
    }
    this.dialog.open(ConfirmDialog, {
      width: '400px',
      data: { title: 'Aceptar transferencia', message: '¿Aceptar esta transferencia? Se crearán los lotes en el almacén destino.', confirmText: 'Aceptar', cancelText: 'Cancelar' },
    }).afterClosed().subscribe((ok: boolean) => {
      if (!ok) return;
      this.interadmin.aceptarTransferencia(t.id, this.almacenDestinoSeleccionado).subscribe({
        next: () => { this.toast('Transferencia aceptada'); this.almacenDestinoSeleccionado = ''; this.loadTransferencias(); this.view = 'lista'; },
        error: (e) => this.toast(getErrorMessage(e, 'Error al aceptar'), 'error'),
      });
    });
  }

  verDetalle(t: any): void {
    this.selectedTransferencia = t;
    this.almacenDestinoSeleccionado = '';
    this.itemMapeando = null;
    this.view = 'detalle';
  }

  private refrescarDetalle(): void {
    if (!this.selectedTransferencia?.id) return;
    this.interadmin.getTransferencia(this.selectedTransferencia.id).subscribe({
      next: (t) => { this.selectedTransferencia = t; },
      error: (e) => this.toast(getErrorMessage(e, 'Error al refrescar'), 'error'),
    });
  }

  // ── Mapeo de producto (destino) ──
  abrirMapeo(item: any): void {
    this.itemMapeando = item;
    this.productoDestinoBusqueda = '';
    this.productosDestino = [];
    this.productoDestinoSeleccionado = null;
    this.crearProductoNuevo = false;
  }

  cerrarMapeo(): void {
    this.itemMapeando = null;
  }

  buscarProductoDestino(query: string): void {
    if (!query || query.length < 2) { this.productosDestino = []; return; }
    this.inventario.getProductos().subscribe({
      next: (p: any[]) => {
        const termino = normalizarTexto(query);
        this.productosDestino = p.filter(x => coincideTodosLosTerminos(termino, [x.codigo, x.nombre]))
          .sort((a, b) => puntajeRelevanciaBusqueda(termino, [[a.codigo], [a.nombre]]) - puntajeRelevanciaBusqueda(termino, [[b.codigo], [b.nombre]]));
      },
    });
  }

  seleccionarProductoDestino(p: any): void {
    this.productoDestinoSeleccionado = p;
    this.productosDestino = [];
  }

  confirmarMapeo(): void {
    if (!this.itemMapeando) return;
    if (!this.crearProductoNuevo && !this.productoDestinoSeleccionado) {
      this.toast('Selecciona un producto o marca "crear producto nuevo"', 'error');
      return;
    }
    this.interadmin.mapearItem(this.selectedTransferencia.id, this.itemMapeando.id, {
      producto_destino_id: this.crearProductoNuevo ? undefined : this.productoDestinoSeleccionado.id,
      crear_producto: this.crearProductoNuevo,
    }).subscribe({
      next: () => { this.toast('Producto mapeado'); this.itemMapeando = null; this.refrescarDetalle(); },
      error: (e) => this.toast(getErrorMessage(e, 'Error al mapear'), 'error'),
    });
  }

  // ── Ver stock de otra cuenta ──
  verStockAjeno(): void {
    this.stockAjenoSub?.unsubscribe();
    this.view = 'stock-ajeno';
    this.stockAjeno = [];
    this.stockAjenoFiltrado = [];
    this.stockAjenoCuentaId = '';
    this.loadingStockAjeno = false;
    this.limpiarFiltrosStockAjeno();
  }

  cargarStockAjenoCuenta(reiniciarFiltros = false): void {
    this.stockAjenoSub?.unsubscribe();
    this.stockAjeno = [];
    this.stockAjenoFiltrado = [];
    this.loadingStockAjeno = false;
    if (reiniciarFiltros) this.limpiarFiltrosStockAjeno();
    if (!this.stockAjenoCuentaId) return;
    this.loadingStockAjeno = true;
    this.stockAjenoSub = this.interadmin.getStockCuenta(this.stockAjenoCuentaId).subscribe({
      next: (rows) => {
        this.stockAjeno = rows;
        this.loadingStockAjeno = false;
        this.aplicarFiltrosStockAjeno();
      },
      error: (e) => {
        this.loadingStockAjeno = false;
        this.toast(getErrorMessage(e, 'Error al cargar stock'), 'error');
      },
    });
  }

  get stockCategorias(): string[] {
    return [...new Set(this.stockAjeno.map(s => s.categoria_nombre).filter((v): v is string => !!v))]
      .sort((a, b) => a.localeCompare(b, 'es', { sensitivity: 'base' }));
  }

  get stockSucursales(): string[] {
    return [...new Set(this.stockAjeno.map(s => s.sucursal_nombre))]
      .sort((a, b) => a.localeCompare(b, 'es', { sensitivity: 'base' }));
  }

  get stockAlmacenes(): { id: string; nombre: string; sucursal: string }[] {
    const opciones = new Map<string, { id: string; nombre: string; sucursal: string }>();
    for (const row of this.stockAjeno) {
      if (this.stockSucursalFiltro && row.sucursal_nombre !== this.stockSucursalFiltro) continue;
      opciones.set(row.almacen_id, {
        id: row.almacen_id, nombre: row.almacen_nombre, sucursal: row.sucursal_nombre,
      });
    }
    return [...opciones.values()].sort((a, b) => a.nombre.localeCompare(b.nombre, 'es', { sensitivity: 'base' }));
  }

  get stockAjenoPagina(): StockAjenoItem[] {
    const inicio = this.stockPagina * this.stockTamanoPagina;
    return this.stockAjenoFiltrado.slice(inicio, inicio + this.stockTamanoPagina);
  }

  get stockTotalPaginas(): number {
    return Math.max(1, Math.ceil(this.stockAjenoFiltrado.length / this.stockTamanoPagina));
  }

  get stockProductosVisibles(): number {
    return new Set(this.stockAjenoFiltrado.map(s => s.producto_id)).size;
  }

  limpiarFiltrosStockAjeno(): void {
    this.stockBusqueda = '';
    this.stockCategoriaFiltro = '';
    this.stockSucursalFiltro = '';
    this.stockAlmacenFiltro = '';
    this.stockDisponibilidadFiltro = 'todas';
    this.stockOrden = 'producto';
    this.aplicarFiltrosStockAjeno();
  }

  cambiarSucursalStockAjeno(): void {
    this.stockAlmacenFiltro = '';
    this.aplicarFiltrosStockAjeno();
  }

  aplicarFiltrosStockAjeno(): void {
    const buscar = normalizarTexto(this.stockBusqueda.trim());
    this.stockAjenoFiltrado = this.stockAjeno.filter(row => {
      if (buscar && !coincideTodosLosTerminos(buscar, [
        row.producto_nombre, row.producto_codigo, row.categoria_nombre,
        row.almacen_nombre, row.sucursal_nombre,
      ])) return false;
      if (this.stockCategoriaFiltro && row.categoria_nombre !== this.stockCategoriaFiltro) return false;
      if (this.stockSucursalFiltro && row.sucursal_nombre !== this.stockSucursalFiltro) return false;
      if (this.stockAlmacenFiltro && row.almacen_id !== this.stockAlmacenFiltro) return false;
      if (this.stockDisponibilidadFiltro === 'disponible' && row.disponible <= 0) return false;
      if (this.stockDisponibilidadFiltro === 'reservado' && row.reservado <= 0) return false;
      if (this.stockDisponibilidadFiltro === 'sin-disponible' && row.disponible > 0) return false;
      return true;
    }).sort((a, b) => {
      if (this.stockOrden === 'mayor-disponible') return b.disponible - a.disponible || a.producto_nombre.localeCompare(b.producto_nombre, 'es');
      if (this.stockOrden === 'menor-disponible') return a.disponible - b.disponible || a.producto_nombre.localeCompare(b.producto_nombre, 'es');
      return a.producto_nombre.localeCompare(b.producto_nombre, 'es', { sensitivity: 'base' }) ||
        a.almacen_nombre.localeCompare(b.almacen_nombre, 'es', { sensitivity: 'base' });
    });
    this.stockPagina = 0;
  }

  moverPaginaStockAjeno(delta: number): void {
    this.stockPagina = Math.max(0, Math.min(this.stockTotalPaginas - 1, this.stockPagina + delta));
  }

  transferirDesdeStockAjeno(): void {
    if (!this.stockAjenoCuentaId) return;
    this.nueva.cuenta_destino_id = this.stockAjenoCuentaId;
    this.view = 'nueva';
  }

  agregarItem(): void {
    if (!this.productoSeleccionado || !this.cantidadNueva) return;
    const presentaciones = this.productoSeleccionado.presentaciones || [];
    const presentacionBase = presentaciones.find((p: any) => p.es_base) || presentaciones[0];
    this.nueva.items.push({
      producto_id: this.productoSeleccionado.id,
      producto_nombre: this.productoSeleccionado.nombre,
      presentacion_id: presentacionBase?.id,
      cantidad_presentacion: this.cantidadNueva,
      costo: this.costoNuevo,
    });
    this.productoSeleccionado = null;
    this.cantidadNueva = 1;
    this.costoNuevo = 0;
  }

  eliminarItem(index: number): void {
    this.nueva.items.splice(index, 1);
  }

  buscarProducto(query: string): void {
    if (!query || query.length < 2) return;
    this.inventario.getProductos().subscribe({
      next: (p: any[]) => {
        const termino = normalizarTexto(query);
        this.productos = p.filter(x => coincideTodosLosTerminos(termino, [x.codigo, x.nombre]))
          .sort((a, b) => puntajeRelevanciaBusqueda(termino, [[a.codigo], [a.nombre]]) - puntajeRelevanciaBusqueda(termino, [[b.codigo], [b.nombre]]));
      },
    });
  }

  seleccionarProducto(p: any): void {
    this.productoSeleccionado = p;
    this.productos = [];
  }

  volver(): void {
    this.view = 'lista';
    this.loadTransferencias();
  }

  estadoLabel(estado: string): string {
    const map: Record<string, string> = {
      borrador: 'Borrador', enviada: 'Enviada', aceptada: 'Aceptada',
      rechazada: 'Rechazada', cancelada: 'Cancelada',
    };
    return map[estado] || estado;
  }

  estadoClass(estado: string): string {
    const map: Record<string, string> = {
      borrador: 'badge-default', enviada: 'badge-qr', aceptada: 'badge-efectivo',
      rechazada: 'badge-anulada', cancelada: 'badge-anulada',
    };
    return map[estado] || 'badge-default';
  }

  puedeEnviar(t: any): boolean {
    return t.estado === 'borrador' && t.direccion === 'origen';
  }

  puedeRechazar(t: any): boolean {
    return t.estado === 'enviada' && t.direccion === 'destino';
  }

  puedeAceptar(t: any): boolean {
    return t.estado === 'enviada' && t.direccion === 'destino' &&
      t.items?.every((i: any) => i.producto_destino_id);
  }

  toast(message: string, type = 'success'): void {
    this.snack.open(message, 'Cerrar', { panelClass: [`snack-${type}`], duration: 3000 });
  }
}
