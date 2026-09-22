import { CommonModule } from '@angular/common';
import { Component, OnDestroy, OnInit, computed, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { MatIconModule } from '@angular/material/icon';
import { MatSnackBar, MatSnackBarModule } from '@angular/material/snack-bar';
import { RouterLink } from '@angular/router';
import { Subscription } from 'rxjs';

import { AuthService } from '../../services/auth.service';
import { CajeroService, CobroHistorico, OrdenCobro, PagoCobro } from '../../services/cajero.service';
import { SucursalContextService } from '../../services/sucursal-context.service';
import { WebSocketService } from '../../services/websocket.service';
import { getErrorMessage } from '../../utils/http-error';
import { normalizarTexto } from '../../utils/normalizar-texto';

interface PagoLinea extends PagoCobro {
  id: number;
}

@Component({
  selector: 'app-cobros',
  standalone: true,
  imports: [CommonModule, FormsModule, MatIconModule, MatSnackBarModule, RouterLink],
  templateUrl: './cobros.html',
  styleUrl: './cobros.scss',
})
export class Cobros implements OnInit, OnDestroy {
  private cajero = inject(CajeroService);
  public sucursal = inject(SucursalContextService);
  private ws = inject(WebSocketService);
  private snack = inject(MatSnackBar);
  public auth = inject(AuthService);

  ordenes = signal<OrdenCobro[]>([]);
  seleccionada = signal<OrdenCobro | null>(null);
  historial = signal<any[]>([]);
  cargando = signal(false);
  procesando = signal(false);
  cajaRequerida = signal(false);
  busqueda = signal('');
  ahora = signal(Date.now());
  motivoRechazo = '';
  pagos: PagoLinea[] = [];
  private pagoId = 0;
  private subs: Subscription[] = [];
  private reloj?: ReturnType<typeof setInterval>;
  private refresco?: ReturnType<typeof setInterval>;
  private renovandoToma = false;
  vista = signal<'cola' | 'historial'>('cola');
  cobrosHistoricos = signal<CobroHistorico[]>([]);
  totalHistorico = signal(0);
  cargandoHistorico = signal(false);
  paginaHistorico = signal(0);
  readonly limiteHistorico = 20;
  fechaInicio = '';
  fechaFin = '';
  metodoHistorico = '';
  busquedaHistorico = '';
  private historialSub?: Subscription;

  filtradas = computed(() => {
    const q = normalizarTexto(this.busqueda().trim());
    if (!q) return this.ordenes();
    return this.ordenes().filter(o =>
      normalizarTexto(o.codigo_cobro).includes(q) ||
      normalizarTexto(o.vendedor_nombre).includes(q) ||
      normalizarTexto(o.cliente_nombre).includes(q)
    );
  });

  ngOnInit(): void {
    this.ponerPeriodo(30, false);
    this.ws.connect();
    this.cargar();
    this.subs.push(this.sucursal.sucursal$.subscribe(() => {
      this.seleccionada.set(null);
      if (this.vista() === 'cola') this.cargar();
      else this.consultarHistorial();
    }));
    for (const evento of [
      'orden_cobro_enviada', 'orden_cobro_tomada', 'orden_cobro_liberada',
      'orden_cobro_cobrada', 'orden_cobro_rechazada', 'orden_cobro_cancelada', 'orden_cobro_vencida',
    ]) {
      this.subs.push(this.ws.on(evento).subscribe(msg => {
        if (!msg.data?.sucursal_id || msg.data.sucursal_id === this.sucursal.id) {
          if (this.vista() === 'cola') this.cargar(false);
          else if (evento === 'orden_cobro_cobrada') this.consultarHistorial(false);
        }
      }));
    }
    this.subs.push(this.ws.on('venta_creada').subscribe(() => {
      if (this.vista() === 'historial') this.consultarHistorial(false);
    }));
    this.reloj = setInterval(() => this.ahora.set(Date.now()), 1000);
    this.refresco = setInterval(() => {
      if (this.vista() !== 'cola') return;
      if (typeof document !== 'undefined' && document.hidden) return;
      const activa = this.seleccionada();
      if (activa?.estado === 'en_cobro' && activa.tomado_hasta &&
          new Date(activa.tomado_hasta).getTime() - Date.now() < 60000 &&
          !this.procesando() && !this.renovandoToma) {
        this.renovandoToma = true;
        this.cajero.tomar(activa).subscribe({
          next: renovada => {
            if (this.seleccionada()?.id === renovada.id) this.seleccionada.set(renovada);
            this.renovandoToma = false;
            this.cargar(false);
          },
          error: () => {
            this.renovandoToma = false;
            this.cargar(false);
          },
        });
      } else if (!this.procesando()) {
        this.cargar(false);
      }
    }, 15000);
  }

  ngOnDestroy(): void {
    this.subs.forEach(sub => sub.unsubscribe());
    if (this.reloj) clearInterval(this.reloj);
    if (this.refresco) clearInterval(this.refresco);
    this.historialSub?.unsubscribe();
    const orden = this.seleccionada();
    if (orden?.estado === 'en_cobro') this.cajero.liberar(orden).subscribe({ error: () => {} });
  }

  get sucursalId(): string { return this.sucursal.id; }
  get rutaCaja(): string { return this.auth.isAdmin() ? '/admin/caja' : '/vendedor/caja'; }
  get rutaHistorial(): string { return this.auth.isAdmin() ? '/admin/historial-ventas' : '/vendedor/historial-ventas'; }

  cambiarVista(vista: 'cola' | 'historial'): void {
    if (this.vista() === vista || this.procesando()) return;
    if (vista === 'historial' && this.seleccionada()?.estado === 'en_cobro') this.liberar();
    this.vista.set(vista);
    if (vista === 'historial') this.consultarHistorial();
    else this.cargar();
  }

  actualizarVista(): void {
    if (this.vista() === 'historial') this.consultarHistorial(false);
    else this.cargar();
  }

  private fechaBolivia(fecha: Date): string {
    const partes = new Intl.DateTimeFormat('en-US', {
      timeZone: 'America/La_Paz', year: 'numeric', month: '2-digit', day: '2-digit',
    }).formatToParts(fecha);
    const valor = (tipo: string) => partes.find(parte => parte.type === tipo)?.value || '';
    return `${valor('year')}-${valor('month')}-${valor('day')}`;
  }

  ponerPeriodo(dias: number, consultar = true): void {
    const ahora = new Date();
    this.fechaFin = this.fechaBolivia(ahora);
    this.fechaInicio = this.fechaBolivia(new Date(ahora.getTime() - (dias - 1) * 86400000));
    if (consultar) this.consultarHistorial();
  }

  consultarHistorial(reiniciarPagina = true): void {
    if (!this.sucursalId) return;
    if (!this.fechaInicio || !this.fechaFin || this.fechaInicio > this.fechaFin) {
      this.toast('Seleccione un rango de fechas válido');
      return;
    }
    if (reiniciarPagina) this.paginaHistorico.set(0);
    this.historialSub?.unsubscribe();
    this.cargandoHistorico.set(true);
    this.cobrosHistoricos.set([]);
    if (reiniciarPagina) this.totalHistorico.set(0);
    this.historialSub = this.cajero.historial({
      sucursal_id: this.sucursalId,
      fecha_inicio: this.fechaInicio,
      fecha_fin: this.fechaFin,
      metodo_pago: this.metodoHistorico || undefined,
      search: this.busquedaHistorico,
      skip: this.paginaHistorico() * this.limiteHistorico,
      limit: this.limiteHistorico,
    }).subscribe({
      next: resultado => {
        this.cobrosHistoricos.set(resultado.items);
        this.totalHistorico.set(resultado.total);
        this.cargandoHistorico.set(false);
      },
      error: err => {
        this.cargandoHistorico.set(false);
        this.totalHistorico.set(0);
        this.toast(getErrorMessage(err, 'No se pudo cargar el historial'));
      },
    });
  }

  moverPaginaHistorico(delta: number): void {
    const siguiente = this.paginaHistorico() + delta;
    if (siguiente < 0 || siguiente * this.limiteHistorico >= this.totalHistorico()) return;
    this.paginaHistorico.set(siguiente);
    this.consultarHistorial(false);
  }

  rangoHistorico(): string {
    if (this.cargandoHistorico()) return 'Cargando…';
    if (!this.totalHistorico()) return '0 resultados';
    const inicio = this.paginaHistorico() * this.limiteHistorico + 1;
    const fin = Math.min(inicio + this.cobrosHistoricos().length - 1, this.totalHistorico());
    return `${inicio}–${fin} de ${this.totalHistorico()}`;
  }

  cargar(mostrarCarga = true): void {
    if (!this.sucursalId) return;
    if (mostrarCarga) this.cargando.set(true);
    this.cajero.pendientes(this.sucursalId).subscribe({
      next: ordenes => {
        this.ordenes.set(ordenes);
        this.cajaRequerida.set(false);
        this.cargando.set(false);
        const activa = this.seleccionada();
        if (activa) {
          const actualizada = ordenes.find(o => o.id === activa.id);
          if (actualizada && actualizada.version >= activa.version) this.seleccionada.set(actualizada);
          else this.seleccionada.set(null);
        }
      },
      error: err => {
        this.cargando.set(false);
        const codigo = err?.error?.detail?.code;
        this.cajaRequerida.set(codigo === 'CAJA_NO_ABIERTA');
        if (!this.cajaRequerida()) this.toast(getErrorMessage(err, 'No se pudo cargar la cola'));
      },
    });
    this.cajero.cobradas(this.sucursalId).subscribe({
      next: ventas => this.historial.set(ventas),
      error: () => {},
    });
  }

  seleccionar(orden: OrdenCobro): void {
    if (this.procesando()) return;
    const actual = this.seleccionada();
    if (actual?.id === orden.id) return;
    const tomar = () => {
      this.procesando.set(true);
      this.cajero.tomar(orden).subscribe({
        next: tomada => {
          this.seleccionada.set(tomada);
          this.inicializarPago(tomada.total);
          this.motivoRechazo = '';
          this.procesando.set(false);
          this.cargar(false);
        },
        error: err => {
          this.procesando.set(false);
          this.toast(getErrorMessage(err, 'No se pudo tomar la nota'));
          this.cargar(false);
        },
      });
    };
    if (actual?.estado === 'en_cobro') {
      this.cajero.liberar(actual).subscribe({ next: tomar, error: tomar });
    } else {
      tomar();
    }
  }

  seleccionarPrimera(): void {
    const primera = this.filtradas().find(orden => !this.esDeOtroCajero(orden));
    if (primera) this.seleccionar(primera);
  }

  esDeOtroCajero(orden: OrdenCobro): boolean {
    return orden.estado === 'en_cobro' && !!orden.tomado_por_id && orden.tomado_por_id !== this.auth.getUser()?.id;
  }

  liberar(): void {
    const orden = this.seleccionada();
    if (!orden || this.procesando()) return;
    this.procesando.set(true);
    this.cajero.liberar(orden).subscribe({
      next: () => {
        this.seleccionada.set(null);
        this.procesando.set(false);
        if (this.vista() === 'cola') this.cargar(false);
      },
      error: err => {
        this.procesando.set(false);
        this.toast(getErrorMessage(err, 'No se pudo liberar la nota'));
      },
    });
  }

  rechazar(): void {
    const orden = this.seleccionada();
    const motivo = this.motivoRechazo.trim();
    if (!orden || !motivo || this.procesando()) return;
    this.procesando.set(true);
    this.cajero.rechazar(orden, motivo).subscribe({
      next: () => {
        this.toast('Nota devuelta al vendedor', false);
        this.seleccionada.set(null);
        this.procesando.set(false);
        this.cargar(false);
      },
      error: err => {
        this.procesando.set(false);
        this.toast(getErrorMessage(err, 'No se pudo rechazar la nota'));
      },
    });
  }

  cobrar(): void {
    const orden = this.seleccionada();
    if (!orden || this.procesando()) return;
    const error = this.validarPagos(orden);
    if (error) {
      this.toast(error);
      return;
    }
    this.procesando.set(true);
    const payload = this.pagos.map(({ id: _id, ...pago }) => ({
      ...pago,
      referencia: pago.referencia?.trim() || undefined,
    }));
    this.cajero.cobrar(orden, payload).subscribe({
      next: venta => {
        this.toast(`Venta #${venta.numero_nota} cobrada correctamente`, false);
        this.seleccionada.set(null);
        this.procesando.set(false);
        this.cargar(false);
      },
      error: err => {
        this.procesando.set(false);
        this.toast(getErrorMessage(err, 'No se pudo confirmar el cobro'));
        this.cargar(false);
      },
    });
  }

  agregarPago(): void {
    this.pagos.push({ id: ++this.pagoId, metodo_pago: 'qr', monto: 0, referencia: '' });
  }

  quitarPago(id: number): void {
    if (this.pagos.length <= 1) return;
    this.pagos = this.pagos.filter(p => p.id !== id);
  }

  cambio(): number {
    return this.pagos
      .filter(p => p.metodo_pago === 'efectivo')
      .reduce((suma, p) => suma + Math.max(0, Number(p.monto_recibido || 0) - Number(p.monto || 0)), 0);
  }

  totalPagos(): number {
    return this.pagos.reduce((suma, p) => suma + Number(p.monto || 0), 0);
  }

  tiempoRestante(orden: OrdenCobro): string {
    if (!orden.expira_en) return '—';
    const ms = new Date(orden.expira_en).getTime() - this.ahora();
    if (ms <= 0) return 'Vencida';
    const min = Math.floor(ms / 60000);
    const seg = Math.floor((ms % 60000) / 1000);
    return `${min}:${String(seg).padStart(2, '0')}`;
  }

  private inicializarPago(total: number): void {
    this.pagos = [{ id: ++this.pagoId, metodo_pago: 'efectivo', monto: Number(total), monto_recibido: Number(total) }];
  }

  private validarPagos(orden: OrdenCobro): string | null {
    if (!this.pagos.length) return 'Agregue al menos un método de pago';
    if (this.pagos.some(p => Number(p.monto) <= 0)) return 'Cada pago debe ser mayor a cero';
    if (Math.abs(this.totalPagos() - Number(orden.total)) > 0.009) return 'La suma de pagos debe coincidir con el total';
    for (const pago of this.pagos) {
      if (pago.metodo_pago === 'efectivo' && Number(pago.monto_recibido || 0) < Number(pago.monto)) return 'El efectivo recibido es insuficiente';
      if (['qr', 'transferencia', 'tarjeta'].includes(pago.metodo_pago) && !pago.referencia?.trim()) return `Ingrese la referencia de ${pago.metodo_pago}`;
    }
    return null;
  }

  private toast(mensaje: string, error = true): void {
    this.snack.open(mensaje, 'Cerrar', { duration: error ? 5000 : 3000, panelClass: error ? ['snack-error'] : ['snack-success'] });
  }
}
