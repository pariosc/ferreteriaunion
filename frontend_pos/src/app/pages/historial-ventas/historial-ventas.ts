import { Component, inject, signal, computed, OnInit, OnDestroy, Output, EventEmitter, effect } from '@angular/core';
import { CommonModule } from '@angular/common';
import { FormsModule } from '@angular/forms';
import { MatSnackBar, MatSnackBarModule } from '@angular/material/snack-bar';
import { VentasService, Venta, VentaDetalle } from '../../services/ventas.service';
import { ReportingService, DocHeader } from '../../services/reporting.service';
import { MatCardModule } from '@angular/material/card';
import { MatButtonModule } from '@angular/material/button';
import { MatIconModule } from '@angular/material/icon';
import { MatProgressSpinnerModule } from '@angular/material/progress-spinner';
import { MatTooltipModule } from '@angular/material/tooltip';
import { MatMenuModule } from '@angular/material/menu';
import { MatSelectModule } from '@angular/material/select';
import { MatInputModule } from '@angular/material/input';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatButtonToggleModule } from '@angular/material/button-toggle';
import { MatDialog, MatDialogModule } from '@angular/material/dialog';
import { getErrorMessage } from '../../utils/http-error';
import { AuthService } from '../../services/auth.service';
import { ActivatedRoute, Router } from '@angular/router';
import { FilterPersistenceService } from '../../services/filter-persistence.service';
import { SucursalContextService } from '../../services/sucursal-context.service';
import { Solicitud, SolicitudEstado, SolicitudesService } from '../../services/solicitudes.service';
import { ConfirmDialog } from '../../components/shared/confirm-dialog/confirm-dialog';
import { InputDialog } from '../../components/shared/input-dialog/input-dialog';
import { WebSocketService } from '../../services/websocket.service';
import { Subscription, debounceTime, filter, skip } from 'rxjs';
import { AutoSelectDirective } from '../../directives/auto-select.directive';


@Component({
  selector: 'app-historial-ventas',
  standalone: true,
  imports: [
    CommonModule,
    FormsModule,
    MatCardModule,
    MatButtonModule,
    MatIconModule,
    MatProgressSpinnerModule,
    MatTooltipModule,
    MatSnackBarModule,
    MatMenuModule,
    MatSelectModule,
    MatInputModule,
    MatFormFieldModule,
    MatButtonToggleModule,
    MatDialogModule,
    AutoSelectDirective
  ],
  templateUrl: './historial-ventas.html',
  styleUrls: ['./historial-ventas.scss']
})
export class HistorialVentas implements OnInit, OnDestroy {
  private ventasService = inject(VentasService);
  private snackBar = inject(MatSnackBar);
  private reportingService = inject(ReportingService);
  public authService = inject(AuthService);
  private route = inject(ActivatedRoute);
  private router = inject(Router);
  private filterPersistence = inject(FilterPersistenceService);
  private sucursalContext = inject(SucursalContextService);
  private solicitudesService = inject(SolicitudesService);
  private dialog = inject(MatDialog);
  private ws = inject(WebSocketService);
  private wsSubs: Subscription[] = [];
  private refreshTimer: ReturnType<typeof setTimeout> | null = null;
  private pollTimer: ReturnType<typeof setInterval> | null = null;

  constructor() {
    effect(() => {
      this.filterPersistence.save('historial_ventas', {
        selectedSucursal: this.selectedSucursal(),
        sortCol: this.sortCol(),
        sortDir: this.sortDir(),
        fechaInicio: this.fechaInicio()?.toISOString() ?? null,
        fechaFin: this.fechaFin()?.toISOString() ?? null,
        busqueda: this.busqueda,
        pageSize: this.pageSize(),
        pageIndex: this.pageIndex(),
      });
    });
    this.sucursalContext.sucursal$.subscribe(sucursal => {
      const nextId = sucursal?.id || '';
      if (nextId && nextId !== this.selectedSucursal()) {
        this.selectedSucursal.set(nextId);
        this.pageIndex.set(0);
        this.loadVentas();
      }
    });
  }

  ventasRaw = signal<any[]>([])
  sortCol = signal<'nota' | 'fecha' | 'cliente' | 'total' | 'metodo' | 'usuario'>('fecha')
  sortDir = signal<'asc' | 'desc'>('desc')
  ventas = computed(() => {
    const col = this.sortCol();
    const dir = this.sortDir();
    const factor = dir === 'asc' ? 1 : -1;
    const data = [...this.ventasRaw()];
    const get = (v: any): any => {
      switch (col) {
        case 'nota':
          return Number(v.numero_nota) || 0;
        case 'fecha':
          return new Date(v.creado_en).getTime() || 0;
        case 'cliente':
          return (v.cliente_nombre || '').toString().toLowerCase();
        case 'total':
          return Number(v.total) || 0;
        case 'metodo':
          return (v.metodo_pago || '').toString().toLowerCase();
        case 'usuario':
          return (v.usuario_nombre || '').toString().toLowerCase();
      }
    };
    data.sort((a, b) => {
      const va = get(a);
      const vb = get(b);
      if (va < vb) return -1 * factor;
      if (va > vb) return 1 * factor;
      return 0;
    });
    return data;
  })
  sucursales = signal<any[]>([])
  selectedSucursal = signal<string>('')
  
  fechaInicio = signal<Date>(new Date(Date.now() - 30 * 24 * 60 * 60 * 1000))
  fechaFin = signal<Date>(new Date())
  fechaLabel = signal('Últimos 30 días')
  fechaInicioModel = ''
  fechaFinModel = ''
  
  totalItems = signal<number>(0)
  loading = signal<boolean>(false)
  showDetalle = signal(false)
  ventaDetalle: any = null
  showAnular = signal(false)
  ventaAnular: any = null
  motivoAnulacion = '';
  loadingAnular = signal(false)

  showDevolucion = signal(false)
  ventaDevolucion: any = null
  devolucionItems: { detalle_venta_id: string; producto_id: string; producto_nombre: string; cantidad_original: number; cantidad_devuelta: number; precio_unitario: number; costo_unitario: number; cantidad_a_devolver: number; subtotal: number }[] = []
  devolucionTipoReembolso = 'efectivo'
  devolucionMotivo = ''
  loadingDevolucion = signal(false)
  devolucionTotal = 0

  showDevoluciones = signal(false)
  devolucionesRaw = signal<any[]>([])
  loadingDevoluciones = signal(false)

  showSolicitud = signal(false)
  solicitudTipo: 'correccion_venta' | 'anulacion_venta' | 'devolucion_venta' = 'correccion_venta'
  solicitudMotivo = ''
  loadingSolicitud = signal(false)
  solicitudEjecucionId: string | null = null
  solicitudesVentas = signal<Solicitud[]>([])
  solicitudesVentasAbiertas = signal(false)
  solicitudesVentasPendientes = computed(() => this.solicitudesVentas().length)
  solicitudRevision = signal<Solicitud | null>(null)
  private readonly estadosSolicitudAbierta = ['pendiente', 'en_revision', 'aprobada']

  busqueda = '';
  
  pageSize = signal(20)
  pageIndex = signal(0)

  esAdmin(): boolean {
    return this.authService.isAdmin();
  }

  esPaginaVendedor(): boolean {
    return window.location.pathname.startsWith('/vendedor');
  }

  canAnularVentas(): boolean {
    return this.authService.canModuleAction('ventas', 'ventas_anular');
  }

  canDevolucion(): boolean {
    return this.authService.canModuleAction('ventas', 'ventas_devolucion');
  }

  canCorregir(): boolean {
    return this.canAnularVentas();
  }

ngOnInit() {
    this.restoreFilters();
    this.loadSucursales();
    this.wsSubs = [
      this.ws.on('venta_creada').subscribe(() => this.refreshLive()),
      this.ws.on('venta_anulada').subscribe(() => this.refreshLive()),
      this.ws.on('devolucion_creada').subscribe(() => this.refreshLive()),
      this.ws.on('devolucion_anulada').subscribe(() => this.refreshLive()),
      this.ws.on('solicitud_creada').subscribe(() => this.refreshSolicitudesLive()),
      this.ws.on('solicitud_actualizada').subscribe(() => this.refreshSolicitudesLive()),
      this.ws.connectionStatus$.pipe(skip(1), filter(connected => connected), debounceTime(500)).subscribe(() => this.refreshLive()),
    ];
    this.pollTimer = setInterval(() => this.refreshSolicitudesLive(), 20000);
  }

  ngOnDestroy() {
    this.wsSubs.forEach(s => s.unsubscribe());
    if (this.refreshTimer) clearTimeout(this.refreshTimer);
    if (this.pollTimer) clearInterval(this.pollTimer);
  }

  private refreshLive() {
    if (this.refreshTimer) clearTimeout(this.refreshTimer);
    this.refreshTimer = setTimeout(() => {
      this.loadVentas();
      this.loadSolicitudesVentas(true);
    }, 450);
  }

  private refreshSolicitudesLive() {
    if (this.refreshTimer) clearTimeout(this.refreshTimer);
    this.refreshTimer = setTimeout(() => this.loadSolicitudesVentas(true), 450);
  }

  private restoreFilters() {
    const saved = this.filterPersistence.restore('historial_ventas');
    if (!saved) return;
    this.sortCol.set(saved['sortCol'] ?? 'fecha');
    this.sortDir.set(saved['sortDir'] ?? 'desc');
    if (saved['fechaInicio']) this.fechaInicio.set(new Date(saved['fechaInicio']));
    if (saved['fechaFin']) this.fechaFin.set(new Date(saved['fechaFin']));
    this.busqueda = saved['busqueda'] ?? '';
    this.pageSize.set(saved['pageSize'] ?? 20);
    this.pageIndex.set(saved['pageIndex'] ?? 0);
    if (saved['selectedSucursal']) this.selectedSucursal.set(saved['selectedSucursal']);
  }

  loadSucursales() {
    this.ventasService.getSucursales().subscribe({
      next: (data) => {
        this.sucursales.set(data)
        const sucursalId = this.sucursalContext.id
        if (sucursalId) {
          const found = data.find((s: any) => s.id === sucursalId)
          this.selectedSucursal.set(found ? found.id : data[0]?.id || '')
        } else if (data.length > 0) {
          const activa = this.sucursalContext.ensureSucursal(data)
          this.selectedSucursal.set(activa?.id || data[0].id)
        }
        this.fechaInicioModel = this.formatDate(this.fechaInicio())
        this.fechaFinModel = this.formatDate(this.fechaFin())
        this.route.queryParams.subscribe(params => {
          if (params['period'] === 'today') this.setHoy();
          if (params['period'] === 'week') this.setSemana();
          if (params['period'] === 'month') this.setMes();
          if (params['search']) this.busqueda = params['search'];
          if (params['accion'] === 'devolucion' && params['venta_id'] && params['solicitud_id']) {
            this.solicitudEjecucionId = params['solicitud_id'];
            this.abrirDevolucionAutorizada(params['venta_id']);
          }
        })
        this.loadVentas()
        this.loadSolicitudesVentas(true)
      }
    })
  }

  loadSolicitudesVentas(silent = false) {
    this.solicitudesService.listar({ modulo: 'ventas', limit: 100 }).subscribe({
      next: res => this.solicitudesVentas.set((res.solicitudes || []).filter(s => this.estadosSolicitudAbierta.includes(s.estado))),
      error: err => { if (!silent) this.toast(getErrorMessage(err, 'Error cargando solicitudes de ventas'), 'error'); }
    });
  }

  private ocultarSolicitudEjecutada(id: string | null) {
    if (!id) return;
    this.solicitudesVentas.update(solicitudes => solicitudes.filter(s => s.id !== id));
  }

  loadVentas() {
    this.loading.set(true)
    const params: any = {
      skip: this.pageIndex() * this.pageSize(),
      limit: this.pageSize()
    }
    
    if (this.selectedSucursal()) {
      params.sucursal_id = this.selectedSucursal()
    }
    
    if (this.fechaInicio()) {
      params.fecha_inicio = this.formatDate(this.fechaInicio())
    }
    if (this.fechaFin()) {
      params.fecha_fin = this.formatDate(this.fechaFin())
    }
    
    if (this.busqueda.trim()) {
      params.search = this.busqueda.trim()
    }

    this.ventasService.getVentas(params).subscribe({
      next: (data) => {
        this.ventasRaw.set(data.ventas || [])
        this.totalItems.set(data.total || 0)
        this.loading.set(false)
      },
      error: (err) => {
        this.loading.set(false)
        console.error('Error loading ventas:', err)
      }
    })
  }

  filtrar() {
    this.pageIndex.set(0)
    this.loadVentas()
  }

  onBusqueda() {
    this.pageIndex.set(0)
    this.loadVentas()
  }

  onFechaInicioChange(event: any) {
    const val = event.target.value
    if (val) {
      this.fechaInicioModel = val
      this.fechaInicio.set(new Date(val + 'T00:00:00'))
      this.fechaLabel.set('Personalizado')
      this.filtrar()
    }
  }

  onFechaFinChange(event: any) {
    const val = event.target.value
    if (val) {
      this.fechaFinModel = val
      this.fechaFin.set(new Date(val + 'T00:00:00'))
      this.fechaLabel.set('Personalizado')
      this.filtrar()
    }
  }

  setDateRange(inicio: Date, fin: Date, label: string) {
    this.fechaInicio.set(inicio)
    this.fechaFin.set(fin)
    this.fechaLabel.set(label)
    this.fechaInicioModel = this.formatDate(inicio)
    this.fechaFinModel = this.formatDate(fin)
    this.pageIndex.set(0)
    this.loadVentas()
  }

  formatDate(d: Date): string {
    const ye = d.getFullYear()
    const mo = String(d.getMonth() + 1).padStart(2, '0')
    const da = String(d.getDate()).padStart(2, '0')
    return `${ye}-${mo}-${da}`
  }

  setHoy() {
    const hoy = new Date()
    hoy.setHours(0, 0, 0, 0)
    const fin = new Date()
    fin.setHours(23, 59, 59, 999)
    this.setDateRange(hoy, fin, 'Hoy')
  }

  setSemana() {
    const hoy = new Date()
    const inicio = new Date(hoy)
    inicio.setDate(hoy.getDate() - 7)
    inicio.setHours(0, 0, 0, 0)
    const fin = new Date()
    fin.setHours(23, 59, 59, 999)
    this.setDateRange(inicio, fin, 'Esta semana')
  }

  setMes() {
    const hoy = new Date()
    const inicio = new Date(hoy.getFullYear(), hoy.getMonth(), 1)
    inicio.setHours(0, 0, 0, 0)
    const fin = new Date()
    fin.setHours(23, 59, 59, 999)
    this.setDateRange(inicio, fin, 'Este mes')
  }

  verDetalle(venta: any) {
    this.ventasService.getVentaCompleta(venta.id).subscribe({
      next: (detalle) => {
        this.ventaDetalle = detalle
        this.showDetalle.set(true)
      },
      error: (err) => console.error('Error loading detalle:', err)
    })
  }

  cantidadNeta(item: any): number {
    return Math.max(0, Number(item?.cantidad || 0) - Number(item?.cantidad_devuelta || 0));
  }

  /** Muestra cantidades con un máximo de dos decimales, sin ceros innecesarios. */
  formatCantidad(value: any): string {
    const numero = Number(value);
    if (!Number.isFinite(numero)) return '-';
    return numero.toFixed(2).replace(/\.?0+$/, '');
  }

  subtotalDevuelto(item: any): number {
    return Number(item?.cantidad_devuelta || 0) * Number(item?.precio_unitario || 0);
  }

  totalDevueltoDetalle(): number {
    return (this.ventaDetalle?.detalles || []).reduce((sum: number, item: any) => sum + this.subtotalDevuelto(item), 0);
  }

  totalNetoDetalle(): number {
    return Math.max(0, Number(this.ventaDetalle?.total || 0) - this.totalDevueltoDetalle());
  }

  cerrarDetalle() {
    this.showDetalle.set(false)
    this.ventaDetalle = null
    this.solicitudRevision.set(null)
    this.cerrarSolicitud()
  }

  abrirSolicitud(tipo: 'correccion_venta' | 'anulacion_venta' | 'devolucion_venta') {
    this.solicitudTipo = tipo;
    this.solicitudMotivo = '';
    this.showSolicitud.set(true);
  }

  cerrarSolicitud() {
    this.showSolicitud.set(false);
    this.solicitudMotivo = '';
    this.loadingSolicitud.set(false);
  }

  solicitudTipoLabel(): string {
    const labels = {
      correccion_venta: 'corrección',
      anulacion_venta: 'anulación',
      devolucion_venta: 'devolución',
    };
    return labels[this.solicitudTipo];
  }

  solicitudTipoIcon(): string {
    return ({
      correccion_venta: 'edit_note',
      anulacion_venta: 'block',
      devolucion_venta: 'assignment_return',
    } as const)[this.solicitudTipo];
  }

  solicitudAyuda(): string {
    return ({
      correccion_venta: 'La corrección requiere anular esta venta y emitir una nueva. La venta original queda como comprobante histórico.',
      anulacion_venta: 'La anulación solo aplica si la caja de la venta sigue abierta. Si el turno ya cerró, corresponde solicitar devolución.',
      devolucion_venta: 'Después de la aprobación podrás seleccionar productos y cantidades a devolver desde el flujo autorizado.',
    } as const)[this.solicitudTipo];
  }

  enviarSolicitudVenta() {
    if (!this.ventaDetalle) return;
    if (!this.solicitudMotivo.trim()) {
      this.toast('Completa el motivo de la solicitud para continuar', 'error');
      return;
    }
    this.loadingSolicitud.set(true);
    const nota = this.ventaDetalle.numero_nota || this.ventaDetalle.id;
    this.solicitudesService.crear({
      tipo: this.solicitudTipo,
      modulo: 'ventas',
      titulo: `Solicitud de ${this.solicitudTipoLabel()} para venta #${nota}`,
      descripcion: this.solicitudMotivo.trim(),
      prioridad: this.solicitudTipo === 'anulacion_venta' ? 'alta' : 'normal',
      referencia_id: this.ventaDetalle.id,
      referencia_label: `Venta #${nota}`,
    }).subscribe({
      next: () => {
        this.loadingSolicitud.set(false);
        this.cerrarSolicitud();
        this.loadSolicitudesVentas(true);
        this.toast('Solicitud enviada al Centro de solicitudes');
      },
      error: (err) => {
        this.loadingSolicitud.set(false);
        this.toast(getErrorMessage(err, 'No se pudo enviar la solicitud'), 'error');
      }
    });
  }

  estadoSolicitudLabel(estado: string): string {
    return ({ pendiente: 'Pendiente', en_revision: 'En revisión', aprobada: 'Aprobada', rechazada: 'Rechazada', ejecutada: 'Ejecutada', cancelada: 'Cancelada' } as any)[estado] || estado;
  }

  tipoSolicitudLabel(tipo: string): string {
    return ({ correccion_venta: 'Corrección', anulacion_venta: 'Anulación', devolucion_venta: 'Devolución' } as any)[tipo] || tipo;
  }

  puedeResolverSolicitudVenta(s: Solicitud): boolean {
    return this.esAdmin() && (s.estado === 'pendiente' || s.estado === 'en_revision');
  }

  puedeEjecutarSolicitudVenta(s: Solicitud): boolean {
    return s.estado === 'aprobada' && !!s.referencia_id && ['correccion_venta', 'anulacion_venta', 'devolucion_venta'].includes(s.tipo);
  }

  puedeDescartarSolicitudVenta(s: Solicitud): boolean {
    if (!this.estadosSolicitudAbierta.includes(s.estado)) return false;
    if (this.esAdmin()) return true;
    return s.estado === 'pendiente' || s.estado === 'en_revision';
  }

  descartarSolicitudVenta(s: Solicitud) {
    this.resolverSolicitudVenta(s, 'cancelada');
  }

  resolverSolicitudVenta(s: Solicitud, estado: SolicitudEstado) {
    if (!this.esAdmin()) {
      this.actualizarSolicitudVenta(s, estado);
      return;
    }
    this.dialog.open(InputDialog, {
      width: '560px',
      data: {
        title: estado === 'cancelada' ? 'Descartar solicitud' : `${this.estadoSolicitudLabel(estado)} solicitud`,
        message: `${s.referencia_label || s.titulo}: agrega una nota para dejar trazabilidad.`,
        label: 'Respuesta o nota',
        placeholder: 'Ej: Autorizado para proceder...',
        initialValue: s.respuesta || '',
        confirmText: estado === 'cancelada' ? 'Descartar' : this.estadoSolicitudLabel(estado),
        icon: estado === 'rechazada' ? 'block' : 'task_alt',
        tone: estado === 'rechazada' || estado === 'cancelada' ? 'danger' : 'default',
        rows: 4,
      }
    }).afterClosed().subscribe(respuesta => {
      if (respuesta === undefined) return;
      this.actualizarSolicitudVenta(s, estado, respuesta || undefined);
    });
  }

  revisarSolicitudVenta(s: Solicitud) {
    if (!this.esAdmin() || s.estado !== 'pendiente' || !s.referencia_id) return;
    this.solicitudesService.actualizarEstado(s.id, 'en_revision').subscribe({
      next: () => this.loadSolicitudesVentas(true),
      error: () => { /* se conserva el estado visual; no bloquea la revisión */ }
    });
    this.ventasService.getVentaCompleta(s.referencia_id).subscribe({
      next: (detalle) => {
        this.ventaDetalle = detalle;
        this.solicitudRevision.set(s);
        this.showDetalle.set(true);
      },
      error: (err) => this.toast(getErrorMessage(err, 'Error cargando la venta de la solicitud'), 'error')
    });
  }

  aprobarRevision() {
    const s = this.solicitudRevision();
    if (!s) return;
    this.solicitudRevision.set(null);
    this.showDetalle.set(false);
    this.ventaDetalle = null;
    this.resolverSolicitudVenta(s, 'aprobada');
  }

  rechazarRevision() {
    const s = this.solicitudRevision();
    if (!s) return;
    this.solicitudRevision.set(null);
    this.showDetalle.set(false);
    this.ventaDetalle = null;
    this.resolverSolicitudVenta(s, 'rechazada');
  }

  private actualizarSolicitudVenta(s: Solicitud, estado: SolicitudEstado, respuesta?: string) {
    this.solicitudesService.actualizarEstado(s.id, estado, respuesta).subscribe({
      next: () => {
        this.toast('Solicitud actualizada');
        this.loadSolicitudesVentas(true);
      },
      error: err => this.toast(getErrorMessage(err, 'No se pudo actualizar la solicitud'), 'error')
    });
  }

  ejecutarSolicitudVenta(s: Solicitud) {
    if (!s.referencia_id || !this.puedeEjecutarSolicitudVenta(s)) return;
    this.solicitudEjecucionId = s.id;
    if (s.tipo === 'devolucion_venta') {
      this.abrirDevolucionAutorizada(s.referencia_id);
      return;
    }
    if (s.tipo === 'anulacion_venta') {
      this.abrirAnular({ id: s.referencia_id });
      return;
    }
    this.corregirVenta({ id: s.referencia_id });
  }

  irSolicitudGlobal(s: Solicitud) {
    const base = this.esPaginaVendedor() ? '/vendedor/solicitudes' : '/admin/solicitudes';
    this.router.navigate([base], { queryParams: { solicitud_id: s.id } });
  }

  onExportPdf() {
    const ventas = this.ventas()
    if (ventas.length === 0) {
      this.toast('No hay ventas para exportar', 'error')
      return
    }
    const suc = this.sucursales().find((s: any) => s.id === this.selectedSucursal())
    const header: DocHeader = {
      title: 'Reporte de Ventas',
      subtitle: 'Ferretería Unión',
      filters: [
        { label: 'Sucursal', value: suc?.nombre || 'Todas' },
        { label: 'Período', value: `${this.fechaInicioModel} a ${this.fechaFinModel}` },
      ]
    }
    const columns = [
      { header: 'N° Nota', width: 24 },
      { header: 'Fecha', width: 38 },
      { header: 'Cliente', width: 44 },
      { header: 'Total', width: 22 },
      { header: 'Desc.', width: 18 },
      { header: 'Método', width: 22 },
      { header: 'Anulada', width: 18 },
    ]
    const data = ventas.map((v: any) => ({
      0: v.numero_nota,
      1: new Date(v.creado_en).toLocaleString('es-BO', { timeZone: 'America/La_Paz' }),
      2: v.cliente_nombre || 'Consumidor Final',
      3: `Bs ${Number(v.total).toFixed(2)}`,
      4: v.descuento ? `Bs ${Number(v.descuento).toFixed(2)}` : '-',
      5: v.metodo_pago,
      6: v.anulada ? 'SÍ' : 'NO',
    }))
    this.reportingService.generarPdf(header, columns, data, `ventas_${this.formatDate(new Date())}.pdf`)
  }

  onImprimirPdf() {
    const ventas = this.ventas()
    if (ventas.length === 0) {
      this.toast('No hay ventas para imprimir', 'error')
      return
    }
    const suc = this.sucursales().find((s: any) => s.id === this.selectedSucursal())
    const header: DocHeader = {
      title: 'Reporte de Ventas',
      subtitle: 'Ferretería Unión',
      filters: [
        { label: 'Sucursal', value: suc?.nombre || 'Todas' },
        { label: 'Período', value: `${this.fechaInicioModel} a ${this.fechaFinModel}` },
      ]
    }
    const columns = [
      { header: 'N° Nota', width: 24 },
      { header: 'Fecha', width: 38 },
      { header: 'Cliente', width: 44 },
      { header: 'Total', width: 22 },
      { header: 'Desc.', width: 18 },
      { header: 'Método', width: 22 },
      { header: 'Anulada', width: 18 },
    ]
    const data = ventas.map((v: any) => ({
      0: v.numero_nota,
      1: new Date(v.creado_en).toLocaleString('es-BO', { timeZone: 'America/La_Paz' }),
      2: v.cliente_nombre || 'Consumidor Final',
      3: `Bs ${Number(v.total).toFixed(2)}`,
      4: v.descuento ? `Bs ${Number(v.descuento).toFixed(2)}` : '-',
      5: v.metodo_pago,
      6: v.anulada ? 'SÍ' : 'NO',
    }))
    this.reportingService.imprimirPdf(header, columns, data, `ventas_${this.formatDate(new Date())}.pdf`)
  }

  onExportExcel() {
    const ventas = this.ventas()
    if (ventas.length === 0) {
      this.toast('No hay ventas para exportar', 'error')
      return
    }
    const suc = this.sucursales().find((s: any) => s.id === this.selectedSucursal())
    const header: DocHeader = {
      title: 'Reporte de Ventas',
      subtitle: 'Ferretería Unión',
      filters: [
        { label: 'Sucursal', value: suc?.nombre || 'Todas' },
        { label: 'Desde', value: this.fechaInicioModel },
        { label: 'Hasta', value: this.fechaFinModel },
      ]
    }
    const columns = [
      { key: 'numero_nota', header: 'N° Nota' },
      { key: 'fecha', header: 'Fecha' },
      { key: 'cliente', header: 'Cliente' },
      { key: 'nit', header: 'NIT' },
      { key: 'total', header: 'Total (Bs)' },
      { key: 'descuento', header: 'Descuento' },
      { key: 'metodo', header: 'Método' },
      { key: 'usuario', header: 'Usuario' },
      { key: 'anulada', header: 'Anulada' },
    ]
    const data = ventas.map((v: any) => ({
      numero_nota: v.numero_nota,
      fecha: new Date(v.creado_en).toLocaleString('es-BO', { timeZone: 'America/La_Paz' }),
      cliente: v.cliente_nombre || 'Consumidor Final',
      nit: v.cliente_nit || '',
      total: v.total,
      descuento: v.descuento || 0,
      metodo: v.metodo_pago,
      usuario: v.usuario_nombre || '',
      anulada: v.anulada ? 'SÍ' : 'NO',
    }))
    this.reportingService.generarExcel(header, columns, data, `ventas_${this.formatDate(new Date())}.xlsx`)
  }

  onPrint() {
    this.onImprimirPdf()
  }

imprimirTicket(venta: any) {
    this.ventasService.getVentaCompleta(venta.id).subscribe({
      next: (detalle) => this.generarTicketHtml(detalle),
      error: (err) => this.toast('Error cargando venta para ticket', 'error')
    });
  }

  imprimirNota(venta: any) {
    this.ventasService.getVentaCompleta(venta.id).subscribe({
      next: (detalle) => this.generarNotaHtml(detalle),
      error: (err) => this.toast('Error cargando venta para nota', 'error')
    });
  }

  private escapeHtml(value: unknown): string {
    return String(value ?? '')
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;')
      .replace(/'/g, '&#39;');
  }

  /** Texto de método de pago para tickets: desglosa si la venta tuvo más de
   * una línea de pago (ej. "EFECTIVO Bs 60.00 + QR Bs 40.00"). */
  private formatMetodoPagoVenta(detalle: any): string {
    const pagos: { metodo_pago: string; monto: number }[] = detalle?.pagos || [];
    if (pagos.length === 0) return (detalle?.metodo_pago || 'efectivo').toUpperCase();
    if (pagos.length === 1) return pagos[0].metodo_pago.toUpperCase();
    return pagos.map(p => `${p.metodo_pago.toUpperCase()} Bs ${Number(p.monto).toFixed(2)}`).join(' + ');
  }

  private generarTicketHtml(detalle: any) {
    const items = detalle.detalles || [];
    const subtotal = Number(detalle.subtotal || (detalle.total + (detalle.descuento || 0)));
    const descuentoVal = detalle.descuento_tipo === '%'
      ? subtotal * Number(detalle.descuento) / 100
      : Number(detalle.descuento || 0);
    const html = `<!DOCTYPE html><html><head>
<title>Ticket ${this.escapeHtml(detalle.numero_nota)}</title>
<style>
  * { margin: 0; padding: 0; box-sizing: border-box; }
  @media print {
    @page { margin: 0; }
    body { -webkit-print-color-adjust: exact; print-color-adjust: exact; }
  }
  body { font-family: 'Courier New', Courier, monospace; width: 280px; margin: 0 auto; padding: 8px 6px; font-size: 12px; background: #fff; color: #000; }
  .header { text-align: center; border-bottom: 2px solid #000; padding-bottom: 6px; margin-bottom: 8px; }
  .header h2 { color: #000; font-size: 16px; margin-bottom: 2px; }
  .header p { font-size: 10px; color: #000; margin: 0; }
  .info-row { display: flex; justify-content: space-between; font-size: 11px; margin: 2px 0; color: #000; }
  .info-row strong { color: #000; }
  .divider { border-top: 1px dashed #000; margin: 5px 0; }
  .item-row { display: flex; justify-content: space-between; font-size: 11px; margin: 2px 0; color: #000; }
  .item-name { flex: 1; max-width: 160px; word-break: break-word; }
  .item-price { text-align: right; min-width: 70px; }
  .total-section { border-top: 2px solid #000; margin-top: 5px; padding-top: 5px; }
  .total-row { display: flex; justify-content: space-between; font-size: 12px; margin: 2px 0; color: #000; }
  .grand-total { font-size: 15px; font-weight: bold; color: #000; }
  .footer { text-align: center; font-size: 10px; color: #000; margin-top: 10px; padding-top: 5px; border-top: 1px dashed #000; }
  .footer p { margin: 2px 0; }
  .nota-label { font-size: 9px; color: #000; text-align: center; margin: 2px 0; }
  .fiscal-label { font-size: 10px; font-weight: bold; text-align: center; margin: 4px 0; text-transform: uppercase; }
</style>
</head><body>
<div class="header">
  <h2>FERRETERÍA UNIÓN</h2>
  <p>Materiales y suministros de ferretería</p>
</div>
<div class="fiscal-label">Recibo sin valor fiscal</div>
<div class="nota-label">— ${this.escapeHtml(detalle.numero_nota)} —</div>
<div class="info-row"><strong>Fecha:</strong><span>${new Date(detalle.creado_en).toLocaleString('es-BO', { timeZone: 'America/La_Paz' })}</span></div>
<div class="info-row"><strong>Atendido:</strong><span>${this.escapeHtml(detalle.usuario_nombre_completo || detalle.usuario_nombre || '-')}</span></div>
${detalle.cliente_nombre ? `<div class="info-row"><strong>Cliente:</strong><span>${this.escapeHtml(detalle.cliente_nombre)}</span></div>` : ''}
${detalle.cliente_nit ? `<div class="info-row"><strong>NIT:</strong><span>${this.escapeHtml(detalle.cliente_nit)}</span></div>` : ''}
<div class="divider"></div>
<div class="item-row"><strong>DESCRIPCION</strong><strong class="item-price">IMPORTE</strong></div>
${items.map((i: any) => `
<div class="item-row">
  <span class="item-name">${this.escapeHtml(i.cantidad)} x ${this.escapeHtml((i.producto_nombre || i.producto_id || '').substring(0, 22))}</span>
  <span class="item-price">Bs ${Number(i.subtotal || 0).toFixed(2)}</span>
</div>`).join('')}
<div class="divider"></div>
<div class="total-section">
  <div class="total-row"><span>Subtotal:</span><span>Bs ${subtotal.toFixed(2)}</span></div>
  ${descuentoVal > 0 ? `<div class="total-row"><span>Descuento:</span><span>-Bs ${descuentoVal.toFixed(2)}</span></div>` : ''}
  <div class="total-row grand-total"><span>TOTAL:</span><span>Bs ${Number(detalle.total || 0).toFixed(2)}</span></div>
</div>
<div class="divider"></div>
<div class="info-row"><strong>Metodo:</strong><span>${this.escapeHtml(this.formatMetodoPagoVenta(detalle))}</span></div>
<div class="footer">
  <p>Gracias por su compra!</p>
  <p><strong>Recibo sin valor fiscal</strong></p>
  <p>conserva su ticket como comprobante</p>
</div>
</body></html>`;
    const w = window.open('', '_blank');
    if (w) { w.document.write(html); w.document.close(); w.focus(); w.onload = () => { w.print(); w.onafterprint = () => w.close(); }; }
  }

  private generarNotaHtml(detalle: any) {
    const items = detalle.detalles || [];
    const subtotal = Number(detalle.subtotal || (detalle.total + (detalle.descuento || 0)));
    const descuentoVal = detalle.descuento_tipo === '%'
      ? subtotal * Number(detalle.descuento) / 100
      : Number(detalle.descuento || 0);
    const html = `<!DOCTYPE html><html><head>
<title>Nota de Venta ${this.escapeHtml(detalle.numero_nota)}</title>
<style>
  * { margin: 0; padding: 0; box-sizing: border-box; }
  @media print {
    @page { size: letter; margin: 15mm; }
    body { -webkit-print-color-adjust: exact; print-color-adjust: exact; }
  }
  body { font-family: Arial, sans-serif; max-width: 210mm; width: 100%; margin: 0 auto; padding: 20px 40px; box-sizing: border-box; font-size: 11px; color: #000; }
  .brand-bar { background: #fff; padding: 14px 16px; border-bottom: 2px solid #FD7B41; display: flex; align-items: center; justify-content: space-between; }
  .brand-bar .brand-left { font-size: 18px; font-weight: 800; color: #000; letter-spacing: 0.5px; }
  .brand-bar .brand-right { font-size: 10px; color: #444; text-align: right; }
  .doc-title { text-align: center; font-size: 18px; font-weight: 800; color: #000; margin: 18px 0 4px; letter-spacing: 1px; }
  .doc-subtitle { text-align: center; font-size: 10px; color: #555; margin-bottom: 14px; }
  .meta-grid { display: grid; grid-template-columns: 1fr 1fr 1fr; gap: 8px; margin-bottom: 12px; }
  .meta-box { background: #fff; border: 1px solid #ccc; border-radius: 2px; padding: 8px 10px; }
  .meta-box label { font-size: 9px; text-transform: uppercase; color: #888; letter-spacing: .05em; display: block; margin-bottom: 2px; }
  .meta-box span { font-size: 12px; font-weight: 600; color: #000; }
  table { width: 100%; max-width: 100%; border-collapse: collapse; margin-bottom: 16px; }
  thead th { background: #f0f0f0; color: #000; padding: 7px 10px; text-align: left; font-size: 10px; font-weight: 700; text-transform: uppercase; letter-spacing: .05em; border-bottom: 1px solid #ccc; }
  tbody td { padding: 6px 10px; border-bottom: 1px solid #e0e0e0; font-size: 11px; color: #000; }
  tbody tr:nth-child(even) td { background: #fafafa; }
  .text-right { text-align: right; }
  .totals-section { display: flex; justify-content: flex-end; margin-bottom: 20px; }
  .totals-box { min-width: 260px; border: 1px solid #ccc; border-radius: 2px; overflow: hidden; }
  .totals-box .row { display: flex; justify-content: space-between; padding: 6px 12px; font-size: 11px; color: #000; }
  .totals-box .row:nth-child(even) { background: #f8f8f8; }
  .totals-box .grand-total { background: #fff; color: #000; font-size: 14px; font-weight: 800; border-top: 2px solid #000; }
  .footer-section { margin-top: 30px; padding-top: 14px; border-top: 1px solid #ccc; }
  .signatures { display: grid; grid-template-columns: 1fr 1fr; gap: 40px; margin-top: 40px; }
  .signature-box { border-top: 1px solid #000; padding-top: 6px; text-align: center; font-size: 10px; color: #555; }
  .signature-box strong { display: block; font-size: 11px; color: #000; margin-bottom: 2px; }
  .doc-footer { text-align: center; font-size: 9px; color: #888; margin-top: 16px; padding-top: 8px; border-top: 1px dashed #ccc; }
</style>
</head><body>
<div class="brand-bar">
  <div class="brand-left">FERRETERÍA UNIÓN</div>
  <div class="brand-right">
    <div>Materiales y suministros de ferretería</div>
    <div>${new Date().toLocaleString('es-BO', { timeZone: 'America/La_Paz' })}</div>
  </div>
</div>
<div class="doc-title">NOTA DE VENTA</div>
<div class="doc-subtitle">N. ${this.escapeHtml(detalle.numero_nota)}${detalle.anulada ? ' — ANULADA' : ''}</div>
<div class="meta-grid">
  <div class="meta-box"><label>Fecha y Hora</label><span>${new Date(detalle.creado_en).toLocaleString('es-BO', { timeZone: 'America/La_Paz' })}</span></div>
  <div class="meta-box"><label>Atendido por</label><span>${this.escapeHtml(detalle.usuario_nombre_completo || detalle.usuario_nombre || 'Sistema')}</span></div>
  <div class="meta-box"><label>Metodo de Pago</label><span>${this.escapeHtml(this.formatMetodoPagoVenta(detalle))}</span></div>
</div>
${detalle.cliente_nombre ? `
<div class="meta-grid">
  <div class="meta-box"><label>Cliente</label><span>${this.escapeHtml(detalle.cliente_nombre)}</span></div>
  ${detalle.cliente_nit ? `<div class="meta-box"><label>NIT / C.I.</label><span>${this.escapeHtml(detalle.cliente_nit)}</span></div>` : '<div class="meta-box"></div>'}
  <div class="meta-box"><label>Cant. Items</label><span>${items.length}</span></div>
</div>` : ''}
<table>
  <thead><tr>
    <th>#</th><th>Producto</th><th>Cant.</th><th>P. Unit.</th><th class="text-right">Subtotal</th>
  </tr></thead>
  <tbody>
    ${items.map((i: any, idx: number) => `<tr>
      <td>${idx + 1}</td>
      <td>${this.escapeHtml(i.producto_nombre || i.producto_id || '')}${i.nota_adicional ? `<br><small style="color:#555">${this.escapeHtml(i.nota_adicional)}</small>` : ''}</td>
      <td>${this.escapeHtml(i.cantidad)}</td>
      <td>Bs ${Number(i.precio_unitario || 0).toFixed(2)}</td>
      <td class="text-right">Bs ${Number(i.subtotal || 0).toFixed(2)}</td>
    </tr>`).join('')}
  </tbody>
</table>
<div class="totals-section">
  <div class="totals-box">
    <div class="row"><span>Subtotal:</span><span>Bs ${subtotal.toFixed(2)}</span></div>
    ${descuentoVal > 0 ? `<div class="row"><span>Descuento:</span><span>-Bs ${descuentoVal.toFixed(2)}</span></div>` : ''}
    <div class="row grand-total"><span>TOTAL:</span><span>Bs ${Number(detalle.total || 0).toFixed(2)}</span></div>
  </div>
</div>
<div class="footer-section">
  <div class="signatures">
    <div class="signature-box"><strong>Vendedor</strong>Nombre y Firma</div>
    <div class="signature-box"><strong>Cliente</strong>Nombre y Firma</div>
  </div>
</div>
<div class="doc-footer">Ferretería Unión — Sistema POS</div>
</body></html>`;
    const w = window.open('', '_blank');
    if (w) { w.document.write(html); w.document.close(); w.focus(); w.onload = () => { w.print(); w.onafterprint = () => w.close(); }; }
  }

  abrirImprimir(venta: any) {
    this.ventasService.getVentaCompleta(venta.id).subscribe({
      next: (detalle) => {
        this.ventaDetalle = detalle;
        this.showDetalle.set(true);
      },
      error: (err) => console.error('Error cargando venta:', err)
    });
  }

  getMetodoBadgeClass(metodo: string): string {
    switch (metodo) {
      case 'efectivo': return 'badge-efectivo'
      case 'tarjeta': return 'badge-tarjeta'
      case 'qr': return 'badge-qr'
      default: return 'badge-default'
    }
  }

  estadoVenta(v: any): string {
    if (v?.reversion) {
      return v.reversion.tipo === 'correccion' ? 'revertida_correccion' : 'revertida_anulacion';
    }
    if (v?.anulada) return 'anulada';
    if (v?.es_venta_corregida) return 'corregida';
    return 'activa';
  }

  estadoVentaLabel(v: any): string {
    const labels: Record<string, string> = {
      revertida_correccion: 'Revertida (corrección)',
      revertida_anulacion: 'Revertida (anulación)',
      anulada: 'Anulada',
      corregida: 'Venta corregida',
      activa: 'Activa',
    };
    return labels[this.estadoVenta(v)] || 'Activa';
  }

  estadoVentaBadgeClass(v: any): string {
    const map: Record<string, string> = {
      revertida_correccion: 'badge-revertida-correccion',
      revertida_anulacion: 'badge-revertida-anulacion',
      anulada: 'badge-anulada',
      corregida: 'badge-corregida',
      activa: 'badge-activa',
    };
    return map[this.estadoVenta(v)] || 'badge-activa';
  }

  abrirAnular(venta: any) {
    if (!this.canAnularVentas() && !this.solicitudEjecucionId) return;
    this.ventasService.getVentaCompleta(venta.id).subscribe({
      next: (detalle) => {
        this.ventaAnular = detalle
        this.motivoAnulacion = ''
        this.showAnular.set(true)
      }
    })
  }

  cerrarAnular() {
    this.showAnular.set(false)
    this.ventaAnular = null
    this.motivoAnulacion = ''
  }

  confirmarAnular() {
    if (!this.motivoAnulacion.trim()) {
      return
    }
    this.loadingAnular.set(true)
    this.ventasService.anularVenta(this.ventaAnular.id, this.motivoAnulacion, this.solicitudEjecucionId || undefined).subscribe({
      next: () => {
        const solicitudId = this.solicitudEjecucionId
        this.loadingAnular.set(false)
        this.cerrarAnular()
        this.ocultarSolicitudEjecutada(solicitudId)
        this.solicitudEjecucionId = null
        this.loadVentas()
        this.loadSolicitudesVentas(true)
        this.toast('Venta anulada correctamente')
      },
      error: (err) => {
        this.loadingAnular.set(false)
        this.toast(getErrorMessage(err, 'Error al anular venta'), 'error')
      }
    })
  }

  corregirVenta(venta: any) {
    if (!this.canCorregir() && !this.solicitudEjecucionId) return;
    this.dialog.open(InputDialog, {
      width: '540px',
      data: {
        title: 'Corregir venta',
        message: 'La venta original se revertirá (histórico intacto) y se emitirá una nueva venta corregida con los mismos productos. Indica el motivo.',
        label: 'Motivo de la corrección',
        placeholder: 'Ej: Precio o cantidad incorrecta...',
        confirmText: 'Corregir',
        cancelText: 'Cancelar',
        icon: 'edit_note',
        rows: 3,
      }
    }).afterClosed().subscribe(motivo => {
      if (!motivo || !String(motivo).trim()) return;
      const motivoFinal = String(motivo).trim();
      this.loadingAnular.set(true);
      this.ventasService.getVentaCompleta(venta.id).subscribe({
        next: (completa) => {
          const payload = {
            sucursal_id: completa.sucursal_id,
            almacen_id: completa.almacen_id,
            cliente_id: completa.cliente_id || undefined,
            total_bruto: Number(completa.total_bruto ?? completa.total ?? 0),
            total: Number(completa.total ?? 0),
            descuento: Number(completa.descuento || 0),
            descuento_tipo: completa.descuento_tipo || 'bs',
            metodo_pago: completa.metodo_pago || 'efectivo',
            detalles: (completa.detalles || []).map((d: any) => ({
              producto_id: d.producto_id,
              presentacion_id: d.presentacion_id || undefined,
              cantidad: Number(d.cantidad),
              cantidad_presentacion: Number(d.cantidad_presentacion ?? d.cantidad),
              cantidad_base: Number(d.cantidad_base ?? d.cantidad),
              factor_unidad_base_snapshot: Number(d.factor_unidad_base_snapshot ?? 1),
              unidad_base_snapshot: d.unidad_base_snapshot || 'unidad',
              presentacion_nombre_snapshot: d.presentacion_nombre_snapshot || undefined,
              producto_nombre_snapshot: d.producto_nombre_snapshot || undefined,
              producto_codigo_snapshot: d.producto_codigo_snapshot || undefined,
              costo_unitario: Number(d.costo_unitario || 0),
              precio_unitario: Number(d.precio_unitario || 0),
              subtotal: Number(d.subtotal || 0),
              nota_adicional: d.nota_adicional || undefined,
              es_componente_auto: !!d.es_componente_auto,
              producto_principal_id: d.producto_principal_id || undefined,
            })),
          };
          this.ventasService.corregirVenta(venta.id, motivoFinal, payload, this.solicitudEjecucionId || undefined).subscribe({
            next: (res) => {
              const solicitudId = this.solicitudEjecucionId;
              this.loadingAnular.set(false);
              this.ocultarSolicitudEjecutada(solicitudId);
              this.solicitudEjecucionId = null;
              this.loadVentas();
              this.loadSolicitudesVentas(true);
              this.toast(`Venta #${res.venta_corregida_numero_nota} emitida (original #${completa.numero_nota} revertida)`);
            },
            error: (err) => {
              this.loadingAnular.set(false);
              this.toast(getErrorMessage(err, 'Error al corregir venta'), 'error');
            },
          });
        },
        error: (err) => {
          this.loadingAnular.set(false);
          this.toast(getErrorMessage(err, 'Error al cargar la venta'), 'error');
        },
      });
    });
  }

  abrirDevolucion(venta: any) {
    if (!this.canDevolucion() && !this.solicitudEjecucionId) return;
    this.ventasService.getVentaCompleta(venta.id).subscribe({
      next: (detalle) => {
        this.ventaDevolucion = detalle;
        this.devolucionItems = (detalle.detalles || []).map((d: any) => ({
          detalle_venta_id: d.id,
          producto_id: d.producto_id,
          producto_nombre: d.producto_nombre || d.producto_codigo || d.producto_id,
          cantidad_original: Number(d.cantidad),
          cantidad_devuelta: Number(d.cantidad_devuelta || 0),
          precio_unitario: Number(d.precio_unitario),
          costo_unitario: Number(d.costo_unitario || 0),
          cantidad_a_devolver: 0,
          subtotal: 0,
        }));
        this.devolucionTipoReembolso = 'efectivo';
        this.devolucionMotivo = '';
        this.devolucionTotal = 0;
        this.showDevolucion.set(true);
      },
      error: (err) => this.toast('Error cargando venta para devolución', 'error')
    });
  }

  abrirDevolucionAutorizada(ventaId: string) {
    this.ventasService.getVentaCompleta(ventaId).subscribe({
      next: (detalle) => this.abrirDevolucion(detalle),
      error: (err) => this.toast(getErrorMessage(err, 'No se pudo cargar la venta autorizada'), 'error')
    });
  }

  onDevolucionItemChange() {
    let total = 0;
    for (const item of this.devolucionItems) {
      const disponible = item.cantidad_original - item.cantidad_devuelta;
      if (item.cantidad_a_devolver > disponible) {
        item.cantidad_a_devolver = disponible;
      }
      if (item.cantidad_a_devolver < 0) {
        item.cantidad_a_devolver = 0;
      }
      item.subtotal = item.cantidad_a_devolver * item.precio_unitario;
      total += item.subtotal;
    }
    this.devolucionTotal = total;
  }

  cerrarDevolucion() {
    this.showDevolucion.set(false);
    this.ventaDevolucion = null;
    this.devolucionItems = [];
    this.devolucionMotivo = '';
    if (this.solicitudEjecucionId) {
      this.solicitudEjecucionId = null;
      this.router.navigate([], { queryParams: {} });
    }
  }

  confirmarDevolucion() {
    if (!this.devolucionMotivo.trim()) {
      this.toast('Completa el motivo de la devolución para continuar', 'error');
      return;
    }
    if (this.devolucionTotal <= 0) {
      this.toast('Selecciona al menos un producto y una cantidad a devolver', 'error');
      return;
    }
    const itemsADevolver = this.devolucionItems.filter(i => i.cantidad_a_devolver > 0);
    if (itemsADevolver.length === 0) {
      this.toast('Selecciona al menos un producto y una cantidad a devolver', 'error');
      return;
    }
    this.loadingDevolucion.set(true);
    const sucursalId = this.ventaDevolucion.sucursal_id || this.selectedSucursal();

    this.ventasService.createDevolucion({
      venta_id: this.ventaDevolucion.id,
      sucursal_id: sucursalId,
      total: this.devolucionTotal,
      motivo: this.devolucionMotivo,
      tipo_reembolso: this.devolucionTipoReembolso,
      solicitud_id: this.solicitudEjecucionId || undefined,
      detalles: itemsADevolver.map(i => ({
        detalle_venta_id: i.detalle_venta_id,
        producto_id: i.producto_id,
        cantidad: i.cantidad_a_devolver,
        costo_unitario: i.costo_unitario,
        precio_unitario: i.precio_unitario,
        subtotal: i.subtotal,
      })),
    }).subscribe({
      next: () => {
        const solicitudId = this.solicitudEjecucionId;
        this.loadingDevolucion.set(false);
        this.cerrarDevolucion();
        this.ocultarSolicitudEjecutada(solicitudId);
        this.loadVentas();
        this.loadSolicitudesVentas(true);
        this.toast('Devolución procesada correctamente');
      },
      error: (err) => {
        this.loadingDevolucion.set(false);
        this.toast(getErrorMessage(err, 'Error al procesar devolución'), 'error');
      }
    });
  }

  iniciarIntercambio() {
    if (!this.devolucionMotivo.trim()) {
      this.toast('Completa el motivo de la devolución para continuar', 'error');
      return;
    }
    const itemsADevolver = this.devolucionItems.filter(i => i.cantidad_a_devolver > 0);
    if (itemsADevolver.length === 0 || this.devolucionTotal <= 0) {
      this.toast('Selecciona al menos un producto y una cantidad a devolver', 'error');
      return;
    }
    sessionStorage.setItem('intercambio_venta', JSON.stringify({
      venta_id: this.ventaDevolucion.id,
      motivo: this.devolucionMotivo,
      solicitud_id: this.solicitudEjecucionId || null,
      sucursal_id: this.ventaDevolucion.sucursal_id || this.selectedSucursal(),
      credito_total: this.devolucionTotal,
      devolucion_detalles: itemsADevolver.map(i => ({
        detalle_venta_id: i.detalle_venta_id,
        producto_id: i.producto_id,
        cantidad: i.cantidad_a_devolver,
        costo_unitario: i.costo_unitario,
        precio_unitario: i.precio_unitario,
        subtotal: i.subtotal,
      })),
    }));
    this.toast(`Elige en el POS los productos nuevos. Crédito disponible: Bs ${this.devolucionTotal.toFixed(2)}`);
    this.cerrarDevolucion();
    const base = this.esPaginaVendedor() ? '/vendedor/ventas' : '/admin/ventas';
    this.router.navigate([base], { queryParams: { intercambio: '1' } });
  }

  loadDevoluciones() {
    this.loadingDevoluciones.set(true);
    const params: any = { skip: 0, limit: 1000 };
    if (this.selectedSucursal()) params.sucursal_id = this.selectedSucursal();
    if (this.fechaInicio()) params.fecha_inicio = this.formatDate(this.fechaInicio());
    if (this.fechaFin()) params.fecha_fin = this.formatDate(this.fechaFin());

    this.ventasService.getDevoluciones(params).subscribe({
      next: (data) => {
        this.devolucionesRaw.set(data.devoluciones || []);
        this.loadingDevoluciones.set(false);
      },
      error: (err) => {
        this.loadingDevoluciones.set(false);
        console.error('Error loading devoluciones:', err);
      }
    });
  }

  toggleTabDevoluciones() {
    const nuevo = !this.showDevoluciones();
    this.showDevoluciones.set(nuevo);
    if (nuevo) this.loadDevoluciones();
  }

  toast(msg: string, tipo: 'success' | 'error' = 'success') {
    this.snackBar.open(msg, 'Cerrar', {
      duration: 3500,
      panelClass: tipo === 'error' ? ['snack-error'] : ['snack-success'],
    })
  }

  ordenar(col: 'nota' | 'fecha' | 'cliente' | 'total' | 'metodo' | 'usuario') {
    if (this.sortCol() === col) {
      this.sortDir.set(this.sortDir() === 'asc' ? 'desc' : 'asc');
      return;
    }
    this.sortCol.set(col);
    // Sensible defaults
    this.sortDir.set(col === 'fecha' ? 'desc' : 'asc');
  }
}
