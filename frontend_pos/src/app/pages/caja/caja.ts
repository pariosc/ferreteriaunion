import { Component, signal, inject, OnInit, OnDestroy } from '@angular/core';
import { CommonModule } from '@angular/common';
import { FormsModule } from '@angular/forms';
import { MatIconModule } from '@angular/material/icon';
import { MatButtonModule } from '@angular/material/button';
import { MatTabsModule } from '@angular/material/tabs';
import { MatSnackBar, MatSnackBarModule } from '@angular/material/snack-bar';
import { MatDialog, MatDialogModule } from '@angular/material/dialog';
import { MatTooltipModule } from '@angular/material/tooltip';
import { CajaPreparadoAnticipoItem, CajaPreparadosResumen, CajaService, SesionCaja, SesionCajaConResumen, ResumenCaja, MovimientoCajaSchema, ReporteZ } from '../../services/caja.service';
import { ReportingService, DocHeader } from '../../services/reporting.service';
import { getErrorMessage } from '../../utils/http-error';
import { SesionDetalleDialog } from './sesion-detalle-dialog';
import { Subscription } from 'rxjs';
import { finalize, timeout } from 'rxjs/operators';
import { AuthService } from '../../services/auth.service';
import { WebSocketService } from '../../services/websocket.service';
import { ActivatedRoute } from '@angular/router';
import { SucursalContextService } from '../../services/sucursal-context.service';
import { AutoSelectDirective } from '../../directives/auto-select.directive';

interface ResumenData {
  monto_apertura: number;
  ingresos_efectivo: number;
  ingresos_transferencia: number;
  ingresos_qr: number;
  ingresos_tarjeta: number;
  egresos: number;
  efectivo_esperado: number;
  total_ventas: number;
}

@Component({
  selector: 'app-caja',
  standalone: true,
  imports: [
    CommonModule, FormsModule, MatIconModule, MatButtonModule,
    MatTabsModule, MatSnackBarModule, MatDialogModule, MatTooltipModule,
    AutoSelectDirective
  ],
  templateUrl: './caja.html',
  styleUrls: ['./caja.scss']
})
export class Caja implements OnInit, OnDestroy {
  private cajaService = inject(CajaService);
  private snackBar = inject(MatSnackBar);
  private reportingService = inject(ReportingService);
  private dialog = inject(MatDialog);
  public authService = inject(AuthService);
  private sucursalContext = inject(SucursalContextService);

  canAbrirCaja(): boolean {
    return this.authService.canModuleAction('caja', 'caja_abrir');
  }

  canCerrarCaja(): boolean {
    return this.authService.canModuleAction('caja', 'caja_cerrar');
  }

  canRegistrarMovimientos(): boolean {
    // Movimientos manuales dentro de un turno
    return this.authService.canModuleAction('caja', 'caja_abrir');
  }
  canVerOperaciones(): boolean { return this.authService.canAccess(['caja']); }
  canVerHistorial(): boolean { return this.authService.canAccess(['caja']); }
  esAdmin(): boolean {
    return this.authService.isAdmin();
  }

  sesionActual = signal<SesionCaja | null>(null);
  sesionesActivas = signal<SesionCajaConResumen[]>([]);
  sesionActivaSeleccionada = signal<SesionCaja | null>(null);
  resumen = signal<ResumenData | null>(null);
  historial = signal<SesionCaja[]>([]);
  historialSortCol = signal<'apertura' | 'estado' | 'aperturaMonto' | 'cierreMonto' | 'diferencia'>('apertura');
  historialSortDir = signal<'asc' | 'desc'>('desc');
  cajaPreparados = signal<CajaPreparadoAnticipoItem[]>([]);
  cajaPreparadosResumen = signal<CajaPreparadosResumen | null>(null);
  loading = signal(false);
  activeTab = signal(0);
  showMovimientoModal = signal(false);
  showArqueoModal = signal(false);

  reporteZ = signal<ReporteZ | null>(null);

  tipoMovimiento = signal<'ingreso' | 'egreso'>('egreso');
  montoMovimiento = 0;
  conceptoMovimiento = '';
  comprobanteMovimiento = '';
  montoReal = 0;
  notaCierre = '';
  diferencia = 0;

  selectedSucursal = '';
  montoApertura = 0;
  sucursales: any[] = [];

  histFechaInicio = signal<Date>(new Date(Date.now() - 30 * 24 * 60 * 60 * 1000));
  histFechaFin = signal<Date>(new Date());
  histFechaInicioModel = '';
  histFechaFinModel = '';
  preparadosFechaInicio = signal<Date>(new Date());
  preparadosFechaFin = signal<Date>(new Date());
  preparadosFechaInicioModel = '';
  preparadosFechaFinModel = '';
  preparadosBusqueda = '';
  preparadosEstadoAnticipo = '';
  preparadosEstadoPreparado = '';
  preparadosSoloMiCaja = false;

  printMenuOpen = false;

  private subscriptions: Subscription[] = [];
  private ws = inject(WebSocketService);
  private route = inject(ActivatedRoute);

  ngOnInit() {
    this.histFechaInicioModel = this.formatDate(this.histFechaInicio());
    this.histFechaFinModel = this.formatDate(this.histFechaFin());
    this.preparadosFechaInicioModel = this.formatDate(this.preparadosFechaInicio());
    this.preparadosFechaFinModel = this.formatDate(this.preparadosFechaFin());
    if (this.canVerOperaciones()) this.activeTab.set(0);
    else if (this.canVerHistorial()) this.activeTab.set(3);

    const sucursalId = this.sucursalContext.id;
    if (sucursalId) {
      this.selectedSucursal = sucursalId;
    }

    this.subscriptions.push(this.sucursalContext.sucursal$.subscribe(sucursal => {
      const nextId = sucursal?.id || '';
      if (nextId && nextId !== this.selectedSucursal) {
        this.selectedSucursal = nextId;
        this.cargarSesionActiva();
        this.cargarCajaPreparados();
        this.cargarHistorial();
      }
    }));

    this.cajaService.getSucursales().subscribe({
      next: (sucursales) => {
        this.sucursales = sucursales;
        if (!this.selectedSucursal && sucursales.length > 0) {
          const activa = this.sucursalContext.ensureSucursal(sucursales);
          this.selectedSucursal = activa?.id || '';
          this.cargarSesionActiva();
          this.cargarHistorial();
        }
      },
      error: () => {
        console.warn('[Caja] No se pudieron cargar sucursales');
      }
    });

    this.cargarSesionActiva();
    this.cargarHistorial();

    const querySub = this.route.queryParams.subscribe(params => {
      const tab = params['tab'];
      if (tab === 'historial' && this.canVerHistorial()) this.activeTab.set(3);
      if (tab === 'operaciones' && this.canVerOperaciones()) this.activeTab.set(0);
      if (tab === 'preparados' && this.canVerOperaciones()) {
        this.activeTab.set(1);
        this.cargarCajaPreparados();
      }
    });
    this.subscriptions.push(querySub);

    this.ws.connect();
    this.subscriptions.push(
      this.ws.on('caja_abierta').subscribe(() => {
        this.cargarSesionActiva();
        this.cargarCajaPreparados();
        if (this.esAdmin() && this.activeTab() === 2) this.cargarSesionesActivas();
      }),
      this.ws.on('caja_cerrada').subscribe(() => {
        this.cargarSesionActiva();
        this.cargarHistorial();
        this.cargarCajaPreparados();
        if (this.esAdmin() && this.activeTab() === 2) this.cargarSesionesActivas();
      }),
      this.ws.on('venta_creada').subscribe(() => { this.cargarSesionActiva(); this.cargarCajaPreparados(); }),
      this.ws.on('venta_anulada').subscribe(() => this.cargarSesionActiva()),
      this.ws.on('devolucion_creada').subscribe(() => this.cargarSesionActiva()),
      this.ws.on('devolucion_anulada').subscribe(() => this.cargarSesionActiva()),
      this.ws.on('caja_movimiento_creado').subscribe(() => { this.cargarSesionActiva(); this.cargarCajaPreparados(); }),
      this.ws.on('preparado_creado').subscribe(() => this.cargarCajaPreparados()),
      this.ws.on('preparado_pago_actualizado').subscribe(() => { this.cargarSesionActiva(); this.cargarCajaPreparados(); }),
      this.ws.on('stock_actualizado').subscribe(() => this.cargarSesionActiva()),
    );
  }

  formatDate(d: Date | string | undefined): string {
    if (!d) return '-';
    const date = d instanceof Date ? d : new Date(d);
    const ye = date.getFullYear();
    const mo = String(date.getMonth() + 1).padStart(2, '0');
    const da = String(date.getDate()).padStart(2, '0');
    return `${ye}-${mo}-${da}`;
  }

  formatDateStr(dateStr: string | undefined): string {
    if (!dateStr) return '-';
    return new Date(dateStr).toLocaleString('es-BO', { timeZone: 'America/La_Paz' });
  }

  onHistFechaInicioChange(val: string) {
    if (val) {
      this.histFechaInicioModel = val;
      // Asignamos desde el primer segundo del día de inicio
      this.histFechaInicio.set(new Date(val + 'T00:00:00'));
      this.cargarHistorial();
    }
  }

  onHistFechaFinChange(val: string) {
    if (val) {
      this.histFechaFinModel = val;
      // IMPORTANTE: Asignamos hasta el ÚLTIMO segundo del día seleccionado
      this.histFechaFin.set(new Date(val + 'T23:59:59'));
      this.cargarHistorial();
    }
  }

  setHistHoy() {
    const hoy = new Date(); hoy.setHours(0, 0, 0, 0);
    const fin = new Date(); fin.setHours(23, 59, 59, 999);
    this.histFechaInicio.set(hoy);
    this.histFechaFin.set(fin);
    this.histFechaInicioModel = this.formatDate(hoy);
    this.histFechaFinModel = this.formatDate(fin);
    this.cargarHistorial();
  }

  setHistSemana() {
    const hoy = new Date();
    const ini = new Date(hoy); ini.setDate(hoy.getDate() - 7); ini.setHours(0, 0, 0, 0);
    const fin = new Date(); fin.setHours(23, 59, 59, 999);
    this.histFechaInicio.set(ini);
    this.histFechaFin.set(fin);
    this.histFechaInicioModel = this.formatDate(ini);
    this.histFechaFinModel = this.formatDate(fin);
    this.cargarHistorial();
  }

  setHistMes() {
    const hoy = new Date();
    const ini = new Date(hoy.getFullYear(), hoy.getMonth(), 1); ini.setHours(0, 0, 0, 0);
    const fin = new Date(); fin.setHours(23, 59, 59, 999);
    this.histFechaInicio.set(ini);
    this.histFechaFin.set(fin);
    this.histFechaInicioModel = this.formatDate(ini);
    this.histFechaFinModel = this.formatDate(fin);
    this.cargarHistorial();
  }

  cargarSesionActiva() {
    if (!this.selectedSucursal) {
      console.warn('[Caja] cargarSesionActiva: sin sucursal seleccionada, abortando');
      return;
    }
    this.loading.set(true);
    this.cajaService.getSesionActiva(this.selectedSucursal).subscribe({
      next: (sesion) => {
        this.sesionActual.set(sesion);
        if (sesion) {
          this.cargarResumen();
        } else {
          this.resumen.set({ monto_apertura: 0, ingresos_efectivo: 0, ingresos_transferencia: 0, ingresos_qr: 0, ingresos_tarjeta: 0, egresos: 0, efectivo_esperado: 0, total_ventas: 0 });
          if (this.esAdmin()) {
            this.cargarSesionesActivas();
          } else {
            this.loading.set(false);
          }
        }
      },
      error: (err) => {
        console.error('[Caja] cargarSesionActiva: error', err);
        this.sesionActual.set(null);
        this.resumen.set({ monto_apertura: 0, ingresos_efectivo: 0, ingresos_transferencia: 0, ingresos_qr: 0, ingresos_tarjeta: 0, egresos: 0, efectivo_esperado: 0, total_ventas: 0 });
        if (this.esAdmin()) {
          this.cargarSesionesActivas();
        } else {
          this.loading.set(false);
        }
      }
    });
  }

  cargarSesionesActivas() {
    if (!this.selectedSucursal) return;
    this.loading.set(true);
    this.cajaService.getSesionesActivasConResumen(this.selectedSucursal).subscribe({
      next: (sesiones) => {
        this.sesionesActivas.set(sesiones || []);
        this.loading.set(false);
      },
      error: () => {
        this.sesionesActivas.set([]);
        this.loading.set(false);
      }
    });
  }

  cargarCajaPreparados() {
    if (!this.selectedSucursal) return;
    const params: any = {
      sucursal_id: this.selectedSucursal,
      fecha_desde: this.formatDate(this.preparadosFechaInicio()),
      fecha_hasta: this.formatDate(this.preparadosFechaFin()),
    };
    if (this.preparadosBusqueda.trim()) params.q = this.preparadosBusqueda.trim();
    if (this.preparadosEstadoAnticipo) params.estado_anticipo = this.preparadosEstadoAnticipo;
    if (this.preparadosEstadoPreparado) params.estado_preparado = this.preparadosEstadoPreparado;
    if (this.preparadosSoloMiCaja && this.sesionActual()?.id) params.sesion_caja_id = this.sesionActual()!.id;

    this.loading.set(true);
    this.cajaService.getPreparadosCaja(params).pipe(
      finalize(() => this.loading.set(false))
    ).subscribe({
      next: data => {
        this.cajaPreparadosResumen.set(data.resumen);
        this.cajaPreparados.set(data.items || []);
      },
      error: err => {
        this.cajaPreparadosResumen.set(null);
        this.cajaPreparados.set([]);
        this.toast(getErrorMessage(err, 'Error al cargar anticipos de preparados'), 'error');
      }
    });
  }

  onPreparadosFechaInicioChange(val: string) {
    if (!val) return;
    this.preparadosFechaInicioModel = val;
    this.preparadosFechaInicio.set(new Date(val + 'T00:00:00'));
    this.cargarCajaPreparados();
  }

  onPreparadosFechaFinChange(val: string) {
    if (!val) return;
    this.preparadosFechaFinModel = val;
    this.preparadosFechaFin.set(new Date(val + 'T23:59:59'));
    this.cargarCajaPreparados();
  }

  setPreparadosHoy() {
    const ini = new Date(); ini.setHours(0, 0, 0, 0);
    const fin = new Date(); fin.setHours(23, 59, 59, 999);
    this.preparadosFechaInicio.set(ini);
    this.preparadosFechaFin.set(fin);
    this.preparadosFechaInicioModel = this.formatDate(ini);
    this.preparadosFechaFinModel = this.formatDate(fin);
    this.cargarCajaPreparados();
  }

  setPreparadosSemana() {
    const ini = new Date(); ini.setDate(ini.getDate() - 7); ini.setHours(0, 0, 0, 0);
    const fin = new Date(); fin.setHours(23, 59, 59, 999);
    this.preparadosFechaInicio.set(ini);
    this.preparadosFechaFin.set(fin);
    this.preparadosFechaInicioModel = this.formatDate(ini);
    this.preparadosFechaFinModel = this.formatDate(fin);
    this.cargarCajaPreparados();
  }

  setPreparadosMes() {
    const now = new Date();
    const ini = new Date(now.getFullYear(), now.getMonth(), 1); ini.setHours(0, 0, 0, 0);
    const fin = new Date(); fin.setHours(23, 59, 59, 999);
    this.preparadosFechaInicio.set(ini);
    this.preparadosFechaFin.set(fin);
    this.preparadosFechaInicioModel = this.formatDate(ini);
    this.preparadosFechaFinModel = this.formatDate(fin);
    this.cargarCajaPreparados();
  }

  estadoAnticipoLabel(estado?: string): string {
    return ({ disponible: 'Disponible', parcial: 'Parcial', aplicado: 'Aplicado' } as Record<string, string>)[estado || ''] || estado || '-';
  }

  estadoPreparadoLabel(estado?: string): string {
    return ({ pendiente: 'Pendiente', en_preparacion: 'En preparación', listo: 'Listo', recogido: 'Recogido', anulado: 'Anulado' } as Record<string, string>)[estado || ''] || estado || '-';
  }

  seleccionarCajaAdmin(sesion: SesionCaja) {
    this.verDetalleSesion(sesion);
  }

  cerrarCajaAdmin(sesion: SesionCaja) {
    this.sesionActivaSeleccionada.set(sesion);
    this.loading.set(true);
    this.cajaService.getResumen(sesion.id).pipe(
      finalize(() => this.loading.set(false))
    ).subscribe({
      next: (data) => {
        this.resumen.set({
          monto_apertura: Number(data.monto_apertura) || 0,
          ingresos_efectivo: Number(data.ingresos_efectivo) || 0,
          ingresos_transferencia: Number(data.ingresos_transferencia) || 0,
          ingresos_qr: Number(data.ingresos_qr) || 0,
          ingresos_tarjeta: Number(data.ingresos_tarjeta) || 0,
          egresos: Number(data.egresos) || 0,
          efectivo_esperado: Number(data.efectivo_esperado) || 0,
          total_ventas: Number(data.total_ventas) || 0
        });
        this.montoReal = data.efectivo_esperado;
        this.notaCierre = '';
        this.calcularDiferencia();
        this.showArqueoModal.set(true);
      },
      error: () => {
        this.toast('Error al cargar resumen de caja', 'error');
      }
    });
  }

  ejecutarCierreAdmin() {
    const sesion = this.sesionActivaSeleccionada();
    if (!sesion) { this.toast('No hay sesión seleccionada', 'error'); return; }
    if (this.diferencia !== 0 && !this.notaCierre?.trim()) {
      this.toast('Ingrese nota justificando la diferencia', 'error');
      return;
    }
    if (this.loading()) return;
    this.loading.set(true);
    const sub = this.cajaService.cerrarCaja(sesion.id, {
      monto_real: this.montoReal,
      nota: this.notaCierre || undefined
    }).pipe(timeout(10000), finalize(() => this.loading.set(false))).subscribe({
      next: () => {
        this.showArqueoModal.set(false);
        this.toast('Caja cerrada correctamente', 'success');
        this.sesionActivaSeleccionada.set(null);
        this.cargarSesionActiva();
        this.cargarSesionesActivas();
        this.cargarHistorial();

        this.loading.set(true);
        this.cajaService.getReporteZ(sesion.id).pipe(
          finalize(() => this.loading.set(false))
        ).subscribe({
          next: (reporte) => {
            this.dialog.open(SesionDetalleDialog, {
              width: '90vw',
              maxWidth: '1200px',
              maxHeight: '90vh',
              autoFocus: false,
              data: { reporteZ: reporte, sesion: sesion }
            });
          },
          error: () => {
            this.toast('Turno cerrado. No se pudo cargar el resumen.', 'error');
          }
        });
      },
      error: (err) => {
        let mensaje = 'Error al cerrar caja';
        if (err.status === 401) mensaje = 'Sesión expirada. Haga login nuevamente.';
        else if (err.status === 400) {
          if (err.error?.detail?.includes('cerrada') || err.error?.detail?.includes('ya está')) {
            mensaje = 'Esta sesión ya está cerrada. Actualizando...';
            this.sesionActivaSeleccionada.set(null);
            this.cargarSesionActiva();
            this.cargarSesionesActivas();
            this.cargarHistorial();
          } else {
            mensaje = getErrorMessage(err, 'Datos inválidos');
          }
        } else if (err.status === 404) mensaje = 'Sesión no encontrada';
        else mensaje = getErrorMessage(err, mensaje);
        this.toast(mensaje, 'error');
      }
    });
    this.subscriptions.push(sub);
  }

  cargarResumen() {
    const sesion = this.sesionActual();
    if (!sesion) return;
    this.loading.set(true);
    this.cajaService.getResumen(sesion.id).pipe(
      finalize(() => this.loading.set(false))
    ).subscribe({
      next: (data) => {
        this.resumen.set({
          monto_apertura: Number(data.monto_apertura) || 0,
          ingresos_efectivo: Number(data.ingresos_efectivo) || 0,
          ingresos_transferencia: Number(data.ingresos_transferencia) || 0,
          ingresos_qr: Number(data.ingresos_qr) || 0,
          ingresos_tarjeta: Number(data.ingresos_tarjeta) || 0,
          egresos: Number(data.egresos) || 0,
          efectivo_esperado: Number(data.efectivo_esperado) || 0,
          total_ventas: Number(data.total_ventas) || 0
        });
      },
      error: () => {
        this.resumen.set({ monto_apertura: 0, ingresos_efectivo: 0, ingresos_transferencia: 0, ingresos_qr: 0, ingresos_tarjeta: 0, egresos: 0, efectivo_esperado: 0, total_ventas: 0 });
      }
    });
  }

 cargarHistorial() {
    const params: any = {};
    if (this.selectedSucursal) params.sucursal_id = this.selectedSucursal;
    
    const desdeStr = this.formatDate(this.histFechaInicio());
    const hastaStr = this.formatDate(this.histFechaFin());
    
    if (desdeStr) params.fecha_desde = desdeStr;
    if (hastaStr) params.fecha_hasta = hastaStr;

    this.loading.set(true);
    
    this.cajaService.getHistorial(params).subscribe({
      next: (historial) => {
        this.historial.set(this.ordenarArrayHistorial(historial || []));
        this.loading.set(false);
      },
      error: (err) => {
        console.error('[Caja] cargarHistorial: error', err);
        this.historial.set([]);
        this.loading.set(false);
      }
    });
  }

  ordenarHistorial(col: 'apertura' | 'estado' | 'aperturaMonto' | 'cierreMonto' | 'diferencia') {
    if (this.historialSortCol() === col) {
      this.historialSortDir.set(this.historialSortDir() === 'asc' ? 'desc' : 'asc');
    } else {
      this.historialSortCol.set(col);
      this.historialSortDir.set(col === 'apertura' ? 'desc' : 'asc');
    }
    this.historial.set(this.ordenarArrayHistorial(this.historial()));
  }

  private ordenarArrayHistorial(arr: SesionCaja[]): SesionCaja[] {
    const col = this.historialSortCol();
    const dir = this.historialSortDir();
    const factor = dir === 'asc' ? 1 : -1;
    const get = (s: any): any => {
      switch (col) {
        case 'apertura':
          return new Date(s.apertura_en).getTime() || 0;
        case 'estado':
          return (s.estado || '').toString().toLowerCase();
        case 'aperturaMonto':
          return Number(s.monto_apertura) || 0;
        case 'cierreMonto':
          return Number(s.monto_real) || 0;
        case 'diferencia': {
          // calcDiferenciaSesion devuelve string con signo, lo normalizamos a numero
          const n = Number(String(this.calcDiferenciaSesion(s)).replace(/[^0-9.-]/g, ''));
          return Number.isFinite(n) ? n : 0;
        }
      }
    };

    const data = [...arr];
    data.sort((a, b) => {
      const va = get(a);
      const vb = get(b);
      if (va < vb) return -1 * factor;
      if (va > vb) return 1 * factor;
      return 0;
    });
    return data;
  }

  onTabChange(tab: number) {
    this.activeTab.set(tab);
    if (tab === 1) this.cargarCajaPreparados();
    if (tab === 2 && this.esAdmin()) this.cargarSesionesActivas();
    if (tab === 3) this.cargarHistorial();
  }

  onSucursalChange() {
    const sucursal = this.sucursales.find(s => s.id === this.selectedSucursal);
    if (sucursal) {
      this.sucursalContext.setSucursal(sucursal);
    }
    this.cargarSesionActiva();
    this.cargarCajaPreparados();
    this.cargarHistorial();
  }

  abrirCaja() {
    if (!this.selectedSucursal) { this.toast('Seleccione un almacen', 'error'); return; }
    this.loading.set(true);
    this.cajaService.abrirCaja(this.selectedSucursal, this.montoApertura).subscribe({
      next: (sesion) => {
        this.sesionActual.set(sesion);
        this.montoApertura = 0;
        this.cargarResumen();
        this.cargarCajaPreparados();
        this.loading.set(false);
        this.toast('Caja abierta correctamente', 'success');
      },
      error: (err) => {
        this.loading.set(false);
        this.toast(getErrorMessage(err, 'Error al abrir caja'), 'error');
      }
    });
  }

  openMovimientoModal(tipo: 'ingreso' | 'egreso') {
    this.tipoMovimiento.set(tipo);
    this.montoMovimiento = 0;
    this.conceptoMovimiento = '';
    this.comprobanteMovimiento = '';
    this.showMovimientoModal.set(true);
  }

  registrarMovimiento() {
    const sesion = this.sesionActual();
    if (!sesion) return;
    if (this.montoMovimiento <= 0 || !this.conceptoMovimiento.trim()) {
      this.toast('Complete todos los campos', 'error');
      return;
    }
    if (this.loading()) return;
    this.loading.set(true);
    const sub = this.cajaService.crearMovimiento({
      sesion_caja_id: sesion.id,
      tipo: this.tipoMovimiento(),
      monto: this.montoMovimiento,
      concepto: this.conceptoMovimiento,
      comprobante: this.comprobanteMovimiento || undefined
    }).pipe(timeout(10000), finalize(() => this.loading.set(false))).subscribe({
      next: () => {
        this.cargarResumen();
        this.showMovimientoModal.set(false);
        this.toast('Movimiento registrado', 'success');
        this.montoMovimiento = 0;
        this.conceptoMovimiento = '';
        this.comprobanteMovimiento = '';
      },
      error: (err) => {
        let mensaje = 'Error al registrar';
        if (err.status === 401) mensaje = 'Sesion expirada. Haga login nuevamente.';
        else mensaje = getErrorMessage(err, mensaje);
        this.toast(mensaje, 'error');
      }
    });
    this.subscriptions.push(sub);
  }

  openArqueoModal() {
    const r = this.resumen();
    if (!r) return;
    this.montoReal = r.efectivo_esperado;
    this.notaCierre = '';
    this.calcularDiferencia();
    this.showArqueoModal.set(true);
  }

  calcularDiferencia() {
    const r = this.resumen();
    if (r) this.diferencia = this.montoReal - r.efectivo_esperado;
  }

  verDetalleSesion(sesion: SesionCaja) {
    if (!sesion.id) return;
    this.loading.set(true);
    this.cajaService.getReporteZ(sesion.id).pipe(
      finalize(() => this.loading.set(false))
    ).subscribe({
      next: (reporte) => {
        // Set the reporteZ for the main component's printing if needed
        this.reporteZ.set(reporte);

        // Open the SesionDetalleDialog
        this.dialog.open(SesionDetalleDialog, {
          width: '90vw',
          maxWidth: '1200px',
          maxHeight: '90vh',
          autoFocus: false,
          data: {
            reporteZ: reporte,
            sesion: sesion // Pass the sesion object itself
          }
        });
      },
      error: (err) => {
        console.error('Error fetching Reporte Z:', err);
        this.toast(getErrorMessage(err, 'Error al cargar el reporte de sesión'), 'error');
      }
    });
  }

  imprimirSesion(sesion: SesionCaja) {
    if (!sesion.id) return;
    this.loading.set(true);
    this.cajaService.getReporteZ(sesion.id).pipe(
      finalize(() => this.loading.set(false))
    ).subscribe({
      next: (reporte) => {
        // Imprime ticket del resumen del turno (mismo comportamiento del dialog)
        this.reportingService.imprimirArqueoTicket(reporte, 'resumen');
      },
      error: (err) => {
        this.toast(getErrorMessage(err, 'Error al imprimir reporte'), 'error');
      }
    });
  }

   onImprimirHistorial() {
     const historial = this.historial();
     if (historial.length === 0) { this.toast('No hay turnos para imprimir', 'error'); return; }
     this.reportingService.imprimirHistorialCaja(historial);
   }

  onExportPdf() {
    const historial = this.historial();
    if (historial.length === 0) { this.toast('No hay turnos para exportar', 'error'); return; }
    this.reportingService.descargarHistorialPDF(historial);
  }

  onExportExcel() {
    const historial = this.historial();
    if (historial.length === 0) { this.toast('No hay turnos para exportar', 'error'); return; }
    const header: DocHeader = {
      title: 'Historial de Turnos',
      subtitle: 'Saavedra Colors',
      filters: [{ label: 'Fecha', value: new Date().toLocaleDateString('es-BO') }]
    };
    const columns = [
      { key: 'apertura', header: 'Fecha Apertura' },
      { key: 'cierre', header: 'Fecha Cierre' },
      { key: 'aperturaBs', header: 'Monto Apertura (Bs)' },
      { key: 'cierreBs', header: 'Monto Cierre (Bs)' },
      { key: 'diferencia', header: 'Diferencia' },
      { key: 'estado', header: 'Estado' },
    ];
    const data = historial.map((s: any) => ({
      apertura: this.formatDate(s.apertura_en),
      cierre: this.formatDate(s.cierre_en),
      aperturaBs: s.monto_apertura,
      cierreBs: s.monto_real,
      diferencia: this.calcDiferenciaSesion(s),
      estado: s.estado?.toUpperCase() || '-',
    }));
    this.reportingService.generarExcel(header, columns, data, `historial_turnos_${this.formatDate(new Date())}.xlsx`);
  }

  cerrarCaja() {
    const sesionSeleccionada = this.sesionActivaSeleccionada();
    const sesion = sesionSeleccionada || this.sesionActual();
    const esAdminCerrandoOtra = !!sesionSeleccionada;

    if (!sesion) { this.toast('No hay sesion activa', 'error'); return; }
    if (!sesion.id) { this.toast('ID de sesion no valido', 'error'); return; }
    if (this.diferencia !== 0 && !this.notaCierre?.trim()) {
      this.toast('Ingrese nota justificando la diferencia', 'error');
      return;
    }
    if (this.loading()) return;
    this.loading.set(true);
    const sub = this.cajaService.cerrarCaja(sesion.id, {
      monto_real: this.montoReal,
      nota: this.notaCierre || undefined
    }).pipe(timeout(10000), finalize(() => this.loading.set(false))).subscribe({
      next: () => {
        this.loading.set(false);
        this.showArqueoModal.set(false);
        this.toast('Caja cerrada correctamente', 'success');

        const sesionId = sesion.id;
        this.cargarHistorial();
        if (esAdminCerrandoOtra) {
          this.sesionActivaSeleccionada.set(null);
          this.cargarSesionesActivas();
        } else {
          this.sesionActual.set(null);
          this.resumen.set(null);
          this.cargarSesionActiva();
        }

        this.loading.set(true);
        this.cajaService.getReporteZ(sesionId).pipe(
          finalize(() => this.loading.set(false))
        ).subscribe({
          next: (reporte) => {
            this.dialog.open(SesionDetalleDialog, {
              width: '90vw',
              maxWidth: '1200px',
              maxHeight: '90vh',
              autoFocus: false,
              data: { reporteZ: reporte, sesion: sesion }
            });
          },
          error: () => {
            this.toast('Turno cerrado. No se pudo cargar el resumen.', 'error');
          }
        });
      },
      error: (err) => {
        let mensaje = 'Error al cerrar caja';
        if (err.status === 401) mensaje = 'Sesion expirada. Haga login nuevamente.';
        else if (err.status === 400) {
          if (err.error?.detail?.includes('cerrada') || err.error?.detail?.includes('ya está')) {
            mensaje = 'Esta sesion ya esta cerrada. Actualizando...';
            this.sesionActual.set(null);
            this.resumen.set(null);
            this.sesionActivaSeleccionada.set(null);
            this.cargarSesionActiva();
            this.cargarSesionesActivas();
            this.cargarHistorial();
          } else {
            mensaje = getErrorMessage(err, 'Datos inválidos');
          }
        } else if (err.status === 404) mensaje = 'Sesion no encontrada';
        else mensaje = getErrorMessage(err, mensaje);
        this.toast(mensaje, 'error');
      }
    });
    this.subscriptions.push(sub);
  }

  formatMoney(amount: number | string | undefined | null): string {
    if (amount === undefined || amount === null || amount === '') return '0.00';
    const num = Number(amount);
    if (isNaN(num)) return '0.00';
    return num.toFixed(2);
  }

  calcDiferenciaSesion(sesion: SesionCaja): string {
    if (!sesion || sesion.monto_real === null || sesion.monto_real === undefined) return '-';
    const apertura = Number(sesion.monto_apertura) || 0;
    const real = Number(sesion.monto_real) || 0;
    const diff = real - apertura;
    const sign = diff > 0 ? '+' : '';
    return sign + diff.toFixed(2);
  }

  getDifClassSesion(sesion: SesionCaja): string {
    if (!sesion || sesion.monto_real === null || sesion.monto_real === undefined) return '';
    const apertura = Number(sesion.monto_apertura) || 0;
    const real = Number(sesion.monto_real) || 0;
    const diff = real - apertura;
    if (diff > 0) return 'text-green';
    if (diff < 0) return 'text-red';
    return '';
  }

  ngOnDestroy() {
    this.subscriptions.forEach(sub => sub.unsubscribe());
  }

  toast(message: string, type: 'success' | 'error' = 'success') {
    this.snackBar.open(message, 'Cerrar', {
      duration: 3000,
      horizontalPosition: 'end',
      verticalPosition: 'top',
      panelClass: type === 'success' ? ['snack-success'] : ['snack-error']
    });
  }
}
