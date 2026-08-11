import { Component, OnDestroy, inject, signal, computed } from '@angular/core';
import { CommonModule } from '@angular/common';
import { FormsModule, ReactiveFormsModule, FormControl } from '@angular/forms';
import { Router } from '@angular/router';
import { MatIconModule } from '@angular/material/icon';
import { MatButtonModule } from '@angular/material/button';
import { MatTooltipModule } from '@angular/material/tooltip';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatInputModule } from '@angular/material/input';
import { MatAutocompleteModule, MatAutocompleteSelectedEvent } from '@angular/material/autocomplete';
import { MatDialog, MatDialogModule } from '@angular/material/dialog';
import { PreparadosService, OrdenPreparado, OrdenPreparadoCreate, OrdenesPreparadoResumen, EstadoPreparado, UrgenciaPreparado } from '../../services/preparados.service';
import { SucursalesService, Sucursal } from '../../services/sucursales.service';
import { VentasService, ClienteBusqueda } from '../../services/ventas.service';
import { InventarioService, Categoria, Producto } from '../../services/inventario.service';
import { getErrorMessage } from '../../utils/http-error';
import { SucursalContextService } from '../../services/sucursal-context.service';
import { Usuario, UsuariosService } from '../../services/usuarios.service';
import { WebSocketService } from '../../services/websocket.service';
import { Subscription, of, Subject } from 'rxjs';
import { debounceTime, switchMap } from 'rxjs/operators';
import { AutoSelectDirective } from '../../directives/auto-select.directive';
import { InputDialog } from '../../components/shared/input-dialog/input-dialog';

function toLocalYMD(d: Date): string {
  const y = d.getFullYear();
  const m = String(d.getMonth() + 1).padStart(2, '0');
  const dy = String(d.getDate()).padStart(2, '0');
  return `${y}-${m}-${dy}`;
}

function toLocalDateTimeInput(d: Date): string {
  const y = d.getFullYear();
  const m = String(d.getMonth() + 1).padStart(2, '0');
  const dy = String(d.getDate()).padStart(2, '0');
  const h = String(d.getHours()).padStart(2, '0');
  const min = String(d.getMinutes()).padStart(2, '0');
  return `${y}-${m}-${dy}T${h}:${min}`;
}

@Component({
  selector: 'app-preparados',
  standalone: true,
  imports: [CommonModule, FormsModule, ReactiveFormsModule, MatIconModule, MatButtonModule, MatTooltipModule, MatFormFieldModule, MatInputModule, MatAutocompleteModule, MatDialogModule, AutoSelectDirective],
  templateUrl: './preparados.html',
  styleUrl: './preparados.scss'
})
export class PreparadosPage implements OnDestroy {
  private preparadosService = inject(PreparadosService);
  private sucursalesService = inject(SucursalesService);
  private ventasService = inject(VentasService);
  private inventarioService = inject(InventarioService);
  private sucursalContext = inject(SucursalContextService);
  private usuariosService = inject(UsuariosService);
  private ws = inject(WebSocketService);
  private router = inject(Router);
  private dialog = inject(MatDialog);

  ordenes = signal<OrdenPreparado[]>([]);
  sucursales = signal<Sucursal[]>([]);
  clientes = signal<ClienteBusqueda[]>([]);
  categorias = signal<Categoria[]>([]);
  productos = signal<Producto[]>([]);
  usuarios = signal<Usuario[]>([]);
  resumen = signal<OrdenesPreparadoResumen>({ total: 0, pendientes: 0, urgentes: 0, en_preparacion: 0, listos: 0, recogidos_hoy: 0, saldos_pendientes: 0 });
  loading = signal(false);
  toastVisible = false;
  toastMsg = '';
  toastIcon = 'check_circle';

  estadoFiltro = 'activos';
  urgenciaFiltro = 'todas';
  sucursalFiltro = this.sucursalContext.id;
  fechaDesdeFiltro = '';
  fechaHastaFiltro = '';
  busqueda = '';
  conSaldo = false;
  showForm = false;
  showClienteModal = false;
  editando: OrdenPreparado | null = null;
  clienteSeleccionadoId = '';
  clienteSearch = new FormControl('');
  clientesFiltrados = signal<ClienteBusqueda[]>([]);
  nuevoCliente = { nombre_completo: '', nit: '', telefono: '' };

  form: OrdenPreparadoCreate = this.emptyForm();
  private wsSubs: Subscription[] = [];
  private refreshTimer: ReturnType<typeof setTimeout> | null = null;
  private clienteSearchSub: Subscription | null = null;

  fraccionesPreparado = [
    { label: 'Sin fracción', litros: 0, unidad: '' },
    { label: '240 ml', litros: 0.240, unidad: '240 ml' },
    { label: '1/16', litros: 0.225, unidad: '1/16' },
    { label: '1/8', litros: 0.45, unidad: '1/8' },
    { label: '3/16', litros: 0.675, unidad: '3/16' },
    { label: '1/4', litros: 0.9, unidad: '1/4' },
    { label: '2/4', litros: 1.8, unidad: '2/4' },
    { label: '3/4', litros: 2.7, unidad: '3/4' },
  ];
  galonesPreparado = 0;
  fraccionPreparado = '1/4';
  litrosLibresPreparado = 0;

  estadosRapidos = [
    { value: 'activos', label: 'Activos' },
    { value: 'pendiente', label: 'Pendientes' },
    { value: 'en_preparacion', label: 'En preparación' },
    { value: 'listo', label: 'Listos' },
    { value: 'recogido', label: 'Recogidos' },
    { value: 'anulado', label: 'Anulados' },
    { value: 'todos', label: 'Todos' },
  ];

  ordenesVisibles = computed(() => {
    const data = this.ordenes();
    if (this.estadoFiltro === 'activos') return data.filter(o => o.estado !== 'recogido' && o.estado !== 'anulado');
    return data;
  });

  categoriasTipoPreparado = computed(() => {
    return this.categorias()
      .filter(c => c.tipo_uso === 'preparado')
      .sort((a, b) => (a.nombre || '').localeCompare(b.nombre || ''));
  });

  productosPreparado(): Producto[] {
    const categoriasPreparado = new Set(this.categoriasTipoPreparado().map(c => c.id));
    return this.productos()
      .filter(p =>
        p.esta_activo !== false &&
        !!p.categoria_id &&
        categoriasPreparado.has(p.categoria_id) &&
        (!this.form.categoria_id || p.categoria_id === this.form.categoria_id)
      )
      .sort((a, b) => (a.nombre || '').localeCompare(b.nombre || ''));
  }

  encargadosSucursal(): Usuario[] {
    return this.usuarios()
      .filter(u => u.esta_activo !== false && u.sucursal_id === this.form.sucursal_id)
      .sort((a, b) => this.usuarioNombre(a).localeCompare(this.usuarioNombre(b)));
  }

  constructor() {
    this.sucursalesService.getSucursales().subscribe({
      next: d => {
        this.sucursales.set(d || []);
        if (!this.sucursalFiltro) {
          const activa = this.sucursalContext.ensureSucursal(d || []);
          this.sucursalFiltro = activa?.id || '';
          this.cargar();
        }
      },
      error: () => {}
    });
    this.sucursalContext.sucursal$.subscribe(sucursal => {
      const nextId = sucursal?.id || '';
      if (nextId && nextId !== this.sucursalFiltro) {
        this.sucursalFiltro = nextId;
        if (this.showForm && !this.editando) {
          this.form.sucursal_id = nextId;
          this.form.encargado_id = undefined;
        }
        this.cargar();
      }
    });
    this.ventasService.getClientes().subscribe({ next: d => this.clientes.set(d || []), error: () => {} });
    this.inventarioService.getCategorias().subscribe({ next: d => this.categorias.set(d || []), error: () => {} });
    this.inventarioService.getProductos().subscribe({ next: d => this.productos.set(d || []), error: () => {} });
    this.usuariosService.getUsuarios().subscribe({ next: d => this.usuarios.set(d || []), error: () => this.usuarios.set([]) });
    this.cargar();
    this.clienteSearchSub = this.clienteSearch.valueChanges.pipe(
      debounceTime(300),
      switchMap((texto: string | null) => {
        const q = (texto || '').trim();
        if (!q) return of(this.clientes());
        return this.ventasService.buscarClientes(q);
      })
    ).subscribe(clientes => this.clientesFiltrados.set(clientes || []));
    this.wsSubs = [
      this.ws.on('preparado_creado').subscribe(() => this.refreshLive()),
      this.ws.on('preparado_actualizado').subscribe(() => this.refreshLive()),
      this.ws.on('preparado_estado_actualizado').subscribe(() => this.refreshLive()),
      this.ws.on('preparado_pago_actualizado').subscribe(() => this.refreshLive()),
      this.ws.on('preparado_anulado').subscribe(() => this.refreshLive()),
      this.ws.on('venta_creada').subscribe(() => this.refreshLive()),
    ];
  }

  ngOnDestroy() {
    this.wsSubs.forEach(s => s.unsubscribe());
    this.clienteSearchSub?.unsubscribe();
    if (this.refreshTimer) clearTimeout(this.refreshTimer);
  }

  private refreshLive() {
    if (this.refreshTimer) clearTimeout(this.refreshTimer);
    this.refreshTimer = setTimeout(() => this.cargar(), 350);
  }

  private emptyForm(): OrdenPreparadoCreate {
    return {
      sucursal_id: this.sucursalFiltro || this.sucursalContext.id || '',
      cliente_id: undefined,
      producto_id: undefined,
      categoria_id: undefined,
      encargado_id: undefined,
      cliente_nombre: '',
      cliente_telefono: '',
      descripcion_preparado: '',
      codigo_color: '',
      cantidad: 0.9,
      unidad: '1/4',
      urgencia: 'normal',
      total: 0,
      monto_a_cuenta: 0,
      metodo_pago_adelanto: 'efectivo',
      hora_recogida_estimada: '',
      nota: '',
    };
  }

  cargar() {
    this.loading.set(true);
    this.preparadosService.listar({
      estado: this.estadoFiltro === 'activos' ? 'todos' : this.estadoFiltro,
      urgencia: this.urgenciaFiltro,
      sucursal_id: this.sucursalFiltro,
      fecha_desde: this.fechaDesdeFiltro,
      fecha_hasta: this.fechaHastaFiltro,
      q: this.busqueda,
      con_saldo: this.conSaldo,
    }).subscribe({
      next: res => {
        this.ordenes.set(res.ordenes || []);
        this.resumen.set(res.resumen);
        this.loading.set(false);
      },
      error: err => {
        this.loading.set(false);
        this.toast(getErrorMessage(err, 'Error al cargar preparados'), 'error');
      }
    });
  }

  nuevaOrden() {
    this.editando = null;
    this.form = this.emptyForm();
    this.clienteSeleccionadoId = '';
    this.clienteSearch.setValue('', { emitEvent: false });
    this.galonesPreparado = 0;
    this.fraccionPreparado = '1/4';
    this.litrosLibresPreparado = 0;
    this.showForm = true;
  }

  editarOrden(o: OrdenPreparado) {
    this.editando = o;
    this.form = {
      sucursal_id: o.sucursal_id,
      cliente_id: o.cliente_id,
      producto_id: o.producto_id,
      categoria_id: o.categoria_id,
      encargado_id: o.encargado_id,
      cliente_nombre: o.cliente_nombre,
      cliente_telefono: o.cliente_telefono || '',
      descripcion_preparado: o.descripcion_preparado,
      codigo_color: o.codigo_color || '',
      cantidad: Number(o.cantidad) || 1,
      unidad: o.unidad || 'L',
      urgencia: o.urgencia,
      total: Number(o.total) || 0,
      monto_a_cuenta: Number(o.monto_a_cuenta) || 0,
      metodo_pago_adelanto: o.metodo_pago_adelanto || 'efectivo',
      hora_recogida_estimada: o.hora_recogida_estimada ? o.hora_recogida_estimada.slice(0, 16) : '',
      nota: o.nota || '',
    };
    this.clienteSeleccionadoId = o.cliente_id || '';
    if (o.cliente_id) {
      const found = this.clientes().find(c => c.id === o.cliente_id);
      this.clienteSearch.setValue(found ? found.nombre_completo : (o.cliente_nombre || ''), { emitEvent: false });
    } else {
      this.clienteSearch.setValue('', { emitEvent: false });
    }
    this.inferirMedidaDesdeOrden(o);
    this.showForm = true;
  }

  onClienteSeleccionado(id: string) {
    this.clienteSeleccionadoId = id;
    const cliente = this.clientes().find(c => c.id === id);
    if (!cliente) {
      this.form.cliente_id = undefined;
      return;
    }
    this.form.cliente_id = cliente.id;
    this.form.cliente_nombre = cliente.nombre_completo;
    this.form.cliente_telefono = cliente.telefono || this.form.cliente_telefono || '';
  }

  onClienteAutocompleteOpened() {
    const texto = (this.clienteSearch.value || '').trim();
    if (!texto) this.clientesFiltrados.set(this.clientes());
  }

  onClienteAutocompleteSelected(event: MatAutocompleteSelectedEvent) {
    const cliente: ClienteBusqueda = event.option.value;
    this.clienteSearch.setValue(cliente.nombre_completo, { emitEvent: false });
    this.onClienteSeleccionado(cliente.id);
  }

  clearClienteSelection() {
    this.clienteSeleccionadoId = '';
    this.clienteSearch.setValue('', { emitEvent: false });
    this.form.cliente_id = undefined;
  }

  onProductoPreparadoSeleccionado(productoId: string) {
    this.form.producto_id = productoId || undefined;
    const producto = this.productosPreparado().find(p => p.id === productoId);
    if (producto?.categoria_id) this.form.categoria_id = producto.categoria_id;
  }

  onCategoriaTipoSeleccionada(categoriaId: string) {
    this.form.categoria_id = categoriaId || undefined;
    if (this.form.producto_id) {
      const producto = this.productos().find(p => p.id === this.form.producto_id);
      if (producto?.categoria_id !== this.form.categoria_id) this.form.producto_id = undefined;
    }
  }

  usuarioNombre(u: Usuario): string {
    return u.nombre_completo || u.nombre_usuario;
  }

  recalcularLitrosPreparado() {
    const galones = Math.max(0, Number(this.galonesPreparado) || 0);
    const fraccion = this.fraccionesPreparado.find(f => f.unidad === this.fraccionPreparado);
    const litrosFraccion = fraccion?.litros || 0;
    const litrosLibres = Math.max(0, Number(this.litrosLibresPreparado) || 0);
    const litros = Number((galones * 3.6 + litrosFraccion + litrosLibres).toFixed(3));
    this.form.cantidad = litros > 0 ? litros : 0.001;
    this.form.unidad = this.getUnidadComercialPreparado();
  }

  ajustarGalones(delta: number) {
    this.galonesPreparado = Math.max(0, Math.floor((Number(this.galonesPreparado) || 0) + delta));
    this.recalcularLitrosPreparado();
  }

  setFraccionPreparado(unidad: string) {
    this.fraccionPreparado = unidad;
    this.recalcularLitrosPreparado();
  }

  setUrgencia(urgencia: UrgenciaPreparado) {
    this.form.urgencia = urgencia;
  }

  saldoForm(): number {
    const total = Math.max(0, Number(this.form.total) || 0);
    const aCuenta = Math.max(0, Number(this.form.monto_a_cuenta) || 0);
    return Math.max(0, total - aCuenta);
  }

  setHoraRapida(minutos: number) {
    const d = new Date();
    d.setMinutes(d.getMinutes() + minutos);
    this.form.hora_recogida_estimada = toLocalDateTimeInput(d);
  }

  setHoraHoyTarde() {
    const d = new Date();
    d.setHours(17, 0, 0, 0);
    this.form.hora_recogida_estimada = toLocalDateTimeInput(d);
  }

  setHoraManana() {
    const d = new Date();
    d.setDate(d.getDate() + 1);
    d.setHours(9, 0, 0, 0);
    this.form.hora_recogida_estimada = toLocalDateTimeInput(d);
  }

  getUnidadComercialPreparado(): string {
    const partes: string[] = [];
    const galones = Math.max(0, Number(this.galonesPreparado) || 0);
    const fraccion = this.fraccionesPreparado.find(f => f.unidad === this.fraccionPreparado);
    const litrosLibres = Math.max(0, Number(this.litrosLibresPreparado) || 0);
    if (galones > 0) partes.push(`${galones} ${galones === 1 ? 'galón' : 'galones'}`);
    if (fraccion?.unidad) partes.push(fraccion.unidad);
    if (litrosLibres > 0) partes.push(`${litrosLibres.toFixed(3).replace(/\.?0+$/, '')} L libres`);
    return partes.join(' + ') || 'L';
  }

  private inferirMedidaDesdeOrden(o: OrdenPreparado) {
    const cantidad = Number(o.cantidad) || 0;
    this.galonesPreparado = Math.floor(cantidad / 3.6);
    const resto = Number((cantidad - this.galonesPreparado * 3.6).toFixed(3));
    const fraccion = this.fraccionesPreparado.find(f => Math.abs(f.litros - resto) < 0.001);
    this.fraccionPreparado = fraccion?.unidad || '';
    this.litrosLibresPreparado = fraccion ? 0 : resto;
  }

  crearClienteRapido() {
    if (!this.nuevoCliente.nombre_completo.trim()) return;
    this.ventasService.crearCliente(this.nuevoCliente).subscribe({
      next: cliente => {
        this.clientes.update(list => [...list, cliente]);
        this.showClienteModal = false;
        this.nuevoCliente = { nombre_completo: '', nit: '', telefono: '' };
        this.onClienteSeleccionado(cliente.id);
        this.toast('Cliente registrado', 'person_add');
      },
      error: err => this.toast(getErrorMessage(err, 'No se pudo registrar el cliente'), 'error')
    });
  }

  guardar() {
    this.recalcularLitrosPreparado();
    if (!this.form.sucursal_id || !this.form.cliente_nombre.trim()) {
      this.toast('Completa sucursal y cliente', 'error');
      return;
    }
    if (!this.form.categoria_id) {
      this.toast('Selecciona el tipo de pintura', 'error');
      return;
    }
    if (!this.form.producto_id) {
      this.toast('Selecciona el color/producto general', 'error');
      return;
    }
    if (this.form.cantidad <= 0) {
      this.toast('La cantidad de litros debe ser mayor a cero', 'error');
      return;
    }
    const payload = { ...this.form, hora_recogida_estimada: this.form.hora_recogida_estimada || undefined };
    const req = this.editando
      ? this.preparadosService.actualizar(this.editando.id, payload)
      : this.preparadosService.crear(payload);
    req.subscribe({
      next: () => {
        this.showForm = false;
        this.toast(this.editando ? 'Orden actualizada' : 'Orden creada', 'check_circle');
        this.cargar();
      },
      error: err => this.toast(getErrorMessage(err, 'No se pudo guardar la orden'), 'error')
    });
  }

  cambiarEstado(o: OrdenPreparado, estado: EstadoPreparado) {
    this.preparadosService.cambiarEstado(o.id, estado).subscribe({
      next: updated => this.replaceOrden(updated),
      error: err => this.toast(getErrorMessage(err, 'No se pudo cambiar el estado'), 'error')
    });
  }

  registrarPago(o: OrdenPreparado) {
    this.dialog.open(InputDialog, {
      width: '420px',
      data: {
        title: `Registrar pago #${o.numero_preparado}`,
        message: `Saldo actual Bs ${Number(o.saldo).toFixed(2)}`,
        label: 'Monto a registrar',
        initialValue: String(Number(o.saldo).toFixed(2)),
        confirmText: 'Registrar',
        inputType: 'number',
        required: true,
      }
    }).afterClosed().subscribe(raw => {
      if (raw === null || raw === undefined) return;
      const monto = Number(raw);
      if (!monto || monto <= 0) { this.toast('Monto inválido', 'error'); return; }
      this.preparadosService.registrarPago(o.id, monto, 'efectivo').subscribe({
        next: updated => this.replaceOrden(updated),
        error: err => this.toast(getErrorMessage(err, 'No se pudo registrar el pago'), 'error')
      });
    });
  }

  anular(o: OrdenPreparado) {
    this.dialog.open(InputDialog, {
      width: '560px',
      data: {
        title: `Anular preparado #${o.numero_preparado}`,
        label: 'Motivo de anulación',
        placeholder: 'Describe el motivo...',
        confirmText: 'Anular',
        tone: 'danger',
        icon: 'cancel',
        required: true,
        rows: 3,
      }
    }).afterClosed().subscribe(motivo => {
      if (!motivo?.trim()) return;
      this.preparadosService.anular(o.id, motivo.trim()).subscribe({
        next: updated => this.replaceOrden(updated),
        error: err => this.toast(getErrorMessage(err, 'No se pudo anular'), 'error')
      });
    });
  }

  reenviarWhatsApp(o: OrdenPreparado) {
    const url = this.whatsappManualUrl(o);
    if (!url) {
      this.toast('El cliente no tiene teléfono válido', 'error');
      return;
    }
    window.open(url, '_blank');
    this.preparadosService.registrarWhatsAppManualAbierto(o.id).subscribe({
      next: updated => {
        this.replaceOrden(updated);
        this.toast('WhatsApp abierto para envío manual', 'send');
      },
      error: err => this.toast(getErrorMessage(err, 'No se pudo enviar WhatsApp'), 'error')
    });
  }

  private whatsappManualUrl(o: OrdenPreparado): string | null {
    const phone = (o.cliente_telefono || '').replace(/\D+/g, '');
    if (!phone) return null;
    const normalized = phone.startsWith('591') ? phone : `591${phone}`;
    const saldo = Number(o.saldo || 0);
    const saldoTexto = saldo > 0 ? `Saldo pendiente: Bs ${saldo.toFixed(2)}` : 'Preparado pagado';
    const text = `Hola ${o.cliente_nombre}, tu preparado #${o.numero_preparado} está listo para recoger.\n\nDetalle: ${o.descripcion_preparado}\nCantidad: ${Number(o.cantidad || 0).toFixed(3)} L\n${saldoTexto}\n\nSaavedra Colors`;
    return `https://wa.me/${normalized}?text=${encodeURIComponent(text)}`;
  }

  cargarAlPos(o: OrdenPreparado) {
    if (o.estado === 'anulado') return;
    sessionStorage.setItem('prepared_orders_to_pos', JSON.stringify([o]));
    this.router.navigate([this.getBaseRoute() + '/ventas']);
  }

  cargarClienteAlPos(o: OrdenPreparado) {
    if (!o.cliente_id) {
      this.cargarAlPos(o);
      return;
    }
    const ordenesCliente = this.ordenes()
      .filter(x => x.cliente_id === o.cliente_id && x.estado !== 'anulado' && !x.cobrado)
      .sort((a, b) => a.numero_preparado - b.numero_preparado);
    sessionStorage.setItem('prepared_orders_to_pos', JSON.stringify(ordenesCliente.length ? ordenesCliente : [o]));
    this.router.navigate([this.getBaseRoute() + '/ventas']);
  }

  private escapeHtml(value: unknown): string {
    return String(value ?? '')
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;')
      .replace(/'/g, '&#39;');
  }

  imprimirComprobantePreparado(o: OrdenPreparado) {
    const total = Number(o.total || 0);
    const anticipo = Number(o.monto_a_cuenta || 0);
    const saldo = Number(o.saldo || Math.max(0, total - anticipo));
    const fecha = o.creado_en ? new Date(o.creado_en) : new Date();
    const metodo = (o.metodo_pago_adelanto || '-').toUpperCase();
    const html = `<!DOCTYPE html><html><head>
<title>Comprobante Preparado #${this.escapeHtml(o.numero_preparado)}</title>
<style>
  @media print { @page { size: 80mm auto; margin: 3mm; } body { -webkit-print-color-adjust: exact; print-color-adjust: exact; } }
  * { box-sizing: border-box; }
  body { font-family: 'Courier New', monospace; font-size: 11px; width: 72mm; margin: 0 auto; padding: 6px; color: #000; }
  .center { text-align: center; }
  .brand { font-size: 15px; font-weight: 800; }
  .subtitle { font-size: 10px; margin-top: 2px; }
  .doc-title { font-size: 13px; font-weight: 800; margin-top: 8px; }
  .line { border-top: 1px dashed #000; margin: 7px 0; }
  .row { display: flex; justify-content: space-between; gap: 8px; margin: 3px 0; }
  .row span:first-child { flex: 1; }
  .right { text-align: right; white-space: nowrap; }
  .label { font-weight: 800; }
  .total { font-size: 13px; font-weight: 800; }
  .note { font-size: 10px; margin-top: 6px; }
  .footer { font-size: 10px; text-align: center; margin-top: 8px; }
</style>
</head><body>
  <div class="center">
    <div class="brand">SAAVEDRA COLORS</div>
    <div class="subtitle">Matizado de Pinturas Automotrices</div>
    <div class="doc-title">COMPROBANTE DE PREPARADO</div>
  </div>
  <div class="line"></div>
  <div class="row"><span>Nro:</span><span class="right">#${String(o.numero_preparado).padStart(3, '0')}</span></div>
  <div class="row"><span>Fecha:</span><span class="right">${fecha.toLocaleString('es-BO', { timeZone: 'America/La_Paz' })}</span></div>
  <div class="row"><span>Estado:</span><span class="right">${this.escapeHtml(this.estadoLabel(o.estado))}</span></div>
  <div class="line"></div>
  <div><span class="label">Cliente:</span> ${this.escapeHtml(o.cliente_nombre)}</div>
  ${o.cliente_telefono ? `<div><span class="label">Tel:</span> ${this.escapeHtml(o.cliente_telefono)}</div>` : ''}
  <div class="line"></div>
  <div><span class="label">Preparado:</span></div>
  <div>${this.escapeHtml(o.descripcion_preparado)}</div>
  ${o.categoria_nombre ? `<div>Tipo: ${this.escapeHtml(o.categoria_nombre)}</div>` : ''}
  ${o.producto_nombre ? `<div>Color general: ${this.escapeHtml(o.producto_nombre)}${o.producto_codigo ? ' - ' + this.escapeHtml(o.producto_codigo) : ''}</div>` : ''}
  ${o.codigo_color ? `<div>Codigo: ${this.escapeHtml(o.codigo_color)}</div>` : ''}
  <div class="row"><span>Cantidad:</span><span class="right">${Number(o.cantidad || 0).toFixed(3).replace(/\.?0+$/, '')} L</span></div>
  <div class="row"><span>Medida:</span><span class="right">${this.escapeHtml(o.unidad || '-')}</span></div>
  <div class="line"></div>
  <div class="row"><span>Total preparado:</span><span class="right">Bs ${total.toFixed(2)}</span></div>
  <div class="row"><span>Anticipo recibido:</span><span class="right">Bs ${anticipo.toFixed(2)}</span></div>
  ${anticipo > 0 ? `<div class="row"><span>Metodo anticipo:</span><span class="right">${this.escapeHtml(metodo)}</span></div>` : ''}
  <div class="row total"><span>Saldo pendiente:</span><span class="right">Bs ${saldo.toFixed(2)}</span></div>
  <div class="line"></div>
  ${o.hora_recogida_estimada ? `<div><span class="label">Recojo estimado:</span> ${new Date(o.hora_recogida_estimada).toLocaleString('es-BO', { timeZone: 'America/La_Paz' })}</div>` : ''}
  ${o.encargado_nombre ? `<div><span class="label">Encargado:</span> ${this.escapeHtml(o.encargado_nombre)}</div>` : ''}
  ${o.nota ? `<div class="note"><span class="label">Nota:</span> ${this.escapeHtml(o.nota)}</div>` : ''}
  <div class="footer">Conserve este comprobante para retirar su preparado.</div>
</body></html>`;
    const w = window.open('', '_blank');
    if (w) { w.document.write(html); w.document.close(); w.focus(); setTimeout(() => w.print(), 250); }
  }

  private getBaseRoute(): string {
    return window.location.pathname.startsWith('/vendedor') ? '/vendedor' : '/admin';
  }

  private replaceOrden(updated: OrdenPreparado) {
    this.ordenes.update(list => list.map(o => o.id === updated.id ? updated : o));
    this.cargar();
  }

  urgenciaLabel(u: UrgenciaPreparado): string {
    return u === 'muy_urgente' ? 'Muy urgente' : u === 'urgente' ? 'Urgente' : 'Normal';
  }

  estadoLabel(e: EstadoPreparado): string {
    const map: Record<EstadoPreparado, string> = {
      pendiente: 'Pendiente',
      en_preparacion: 'En preparación',
      listo: 'Listo',
      recogido: 'Recogido',
      anulado: 'Anulado',
    };
    return map[e];
  }

  categoriaColor(o: OrdenPreparado): string {
    return o.categoria_color || '#e5e7eb';
  }

  whatsappLabel(estado?: string): string {
    const map: Record<string, string> = {
      enviado: 'WhatsApp enviado',
      fallido: 'WhatsApp falló',
      deshabilitado: 'WhatsApp deshabilitado',
      manual_pendiente: 'WhatsApp manual pendiente',
      manual_abierto: 'WhatsApp abierto',
      pendiente: 'WhatsApp pendiente',
    };
    return estado ? (map[estado] || estado) : 'Sin WhatsApp';
  }

  whatsappIcon(estado?: string): string {
    if (estado === 'enviado') return 'mark_email_read';
    if (estado === 'fallido') return 'sms_failed';
    if (estado === 'deshabilitado') return 'notifications_off';
    if (estado === 'manual_abierto') return 'open_in_new';
    return 'send';
  }

  hora(value?: string): string {
    if (!value) return 'Sin hora';
    return new Date(value).toLocaleTimeString('es-BO', { timeZone: 'America/La_Paz', hour: '2-digit', minute: '2-digit' });
  }

  toast(msg: string, icon = 'check_circle') {
    this.toastMsg = msg;
    this.toastIcon = icon;
    this.toastVisible = true;
    setTimeout(() => this.toastVisible = false, 2600);
  }
}
