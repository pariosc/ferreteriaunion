import { Component, computed, HostListener, inject, OnDestroy, signal } from '@angular/core';
import { CommonModule } from '@angular/common';
import { FormsModule } from '@angular/forms';
import { MatIconModule } from '@angular/material/icon';
import { MatButtonModule } from '@angular/material/button';
import { MatSnackBar, MatSnackBarModule } from '@angular/material/snack-bar';
import { MatDialog, MatDialogModule } from '@angular/material/dialog';
import { AuthService } from '../../services/auth.service';
import { Solicitud, SolicitudEstado, SolicitudesService } from '../../services/solicitudes.service';
import { VentasService } from '../../services/ventas.service';
import { getErrorMessage } from '../../utils/http-error';
import { ActivatedRoute, Router } from '@angular/router';
import { ConfirmDialog } from '../../components/shared/confirm-dialog/confirm-dialog';
import { InputDialog } from '../../components/shared/input-dialog/input-dialog';
import { WebSocketService } from '../../services/websocket.service';
import { Subscription } from 'rxjs';

@Component({
  selector: 'app-solicitudes',
  standalone: true,
  imports: [CommonModule, FormsModule, MatIconModule, MatButtonModule, MatSnackBarModule, MatDialogModule],
  template: `
    <section class="requests-page">
      <header class="page-header">
        <div class="header-left">
          <div class="header-icon"><mat-icon>inbox</mat-icon></div>
          <div>
            <h1 class="page-title">Centro de solicitudes</h1>
            <p class="page-sub">{{ auth.isAdmin() ? 'Vista global de aprobaciones y pendientes del equipo.' : 'Envía solicitudes a administración y consulta su estado.' }}</p>
          </div>
        </div>
        <button class="primary" type="button" (click)="abrirNueva()">
          <mat-icon>add</mat-icon>
          Nueva solicitud
        </button>
      </header>

      <div class="filters">
        <label>
          Estado
          <select [(ngModel)]="estadoFiltro" (change)="cargar()">
            <option value="todos">Todos</option>
            <option value="pendiente">Pendiente</option>
            <option value="en_revision">En revisión</option>
            <option value="aprobada">Aprobada</option>
            <option value="rechazada">Rechazada</option>
            <option value="ejecutada">Ejecutada</option>
            <option value="cancelada">Cancelada</option>
          </select>
        </label>
        <label>
          Tipo
          <select [(ngModel)]="tipoFiltro" (change)="cargar()">
            <option value="todos">Todos</option>
            <option value="reposicion_stock">Reposición stock</option>
            <option value="correccion_venta">Corrección venta</option>
            <option value="anulacion_venta">Anulación venta</option>
            <option value="devolucion_venta">Devolución venta</option>
            <option value="ajuste_inventario">Ajuste inventario</option>
            <option value="otro">Otro</option>
          </select>
        </label>
        <label class="search">
          Buscar
          <input [(ngModel)]="busqueda" (keyup.enter)="cargar()" placeholder="Título, referencia o detalle">
        </label>
        <button class="ghost" type="button" (click)="cargar()"><mat-icon>search</mat-icon> Filtrar</button>
      </div>

      <div class="summary">
        <article><span>Pendientes</span><strong>{{ countEstado('pendiente') }}</strong></article>
        <article><span>En revisión</span><strong>{{ countEstado('en_revision') }}</strong></article>
        <article><span>Resueltas</span><strong>{{ resueltas() }}</strong></article>
      </div>

      <div class="list-card">
        <div class="list-head">
          <h2>{{ total() }} solicitudes</h2>
          <span>{{ auth.isAdmin() ? 'Vista administración' : 'Mis solicitudes' }}</span>
        </div>
        <article class="request-row" [class.selected]="s.id === selectedSolicitudId" *ngFor="let s of solicitudes()">
          <div class="main-info">
            <div class="topline">
              <span class="status" [ngClass]="s.estado">{{ estadoLabel(s.estado) }}</span>
              <span class="priority" [ngClass]="s.prioridad">{{ prioridadLabel(s.prioridad) }}</span>
              <small>{{ s.creado_en | date:'dd/MM/yyyy HH:mm' }}</small>
            </div>
            <h3>{{ s.titulo }}</h3>
            <p>{{ s.descripcion }}</p>
            <div class="meta">
              <span><mat-icon>category</mat-icon>{{ tipoLabel(s.tipo) }}</span>
              <span *ngIf="s.referencia_label"><mat-icon>tag</mat-icon>{{ s.referencia_label }}</span>
              <span *ngIf="s.solicitante_nombre"><mat-icon>person</mat-icon>{{ s.solicitante_nombre }}</span>
              <span *ngIf="s.sucursal_nombre"><mat-icon>store</mat-icon>{{ s.sucursal_nombre }}</span>
            </div>
            <div class="response" *ngIf="s.respuesta">
              <strong>Respuesta:</strong> {{ s.respuesta }}
            </div>
          </div>
          <div class="actions">
            <ng-container *ngIf="auth.isAdmin(); else vendedorActions">
              <button type="button" (click)="resolver(s, 'en_revision')" *ngIf="s.estado === 'pendiente'">Revisar</button>
              <button type="button" class="ok" (click)="resolver(s, 'aprobada')" *ngIf="puedeResolver(s)">Aprobar</button>
              <button type="button" class="done" (click)="resolver(s, 'ejecutada')" *ngIf="s.estado === 'aprobada' && !esSolicitudVenta(s)">Ejecutar</button>
              <button type="button" class="danger" (click)="resolver(s, 'rechazada')" *ngIf="puedeResolver(s)">Rechazar</button>
            </ng-container>
            <ng-template #vendedorActions>
              <button type="button" class="ok" (click)="ejecutarAutorizada(s)" *ngIf="puedeEjecutarAutorizada(s)">{{ accionAutorizadaLabel(s) }}</button>
              <button type="button" class="danger" (click)="resolver(s, 'cancelada')" *ngIf="s.estado === 'pendiente' || s.estado === 'en_revision'">Cancelar</button>
            </ng-template>
          </div>
        </article>
        <div class="empty" *ngIf="!loading() && solicitudes().length === 0">
          <mat-icon>inbox</mat-icon>
          <strong>No hay solicitudes</strong>
        </div>
        <div class="empty" *ngIf="loading()">
          <mat-icon>hourglass_top</mat-icon>
          <strong>Cargando solicitudes...</strong>
        </div>
      </div>

      <div class="modal" *ngIf="showForm" (click)="showForm = false">
        <form class="form-card" (click)="$event.stopPropagation()" (submit)="$event.preventDefault(); guardar()">
          <div class="modal-head">
            <h2>Nueva solicitud</h2>
            <button type="button" class="icon" (click)="showForm = false"><mat-icon>close</mat-icon></button>
          </div>
          <label>Tipo
            <select [(ngModel)]="form.tipo" name="tipo">
              <option value="reposicion_stock">Reposición stock</option>
              <option value="correccion_venta">Corrección venta</option>
              <option value="anulacion_venta">Anulación venta</option>
              <option value="devolucion_venta">Devolución venta</option>
              <option value="ajuste_inventario">Ajuste inventario</option>
              <option value="otro">Otro</option>
            </select>
          </label>
          <label>Prioridad
            <select [(ngModel)]="form.prioridad" name="prioridad">
              <option value="baja">Baja</option>
              <option value="normal">Normal</option>
              <option value="alta">Alta</option>
              <option value="urgente">Urgente</option>
            </select>
          </label>
          <label>Título
            <input [(ngModel)]="form.titulo" name="titulo" placeholder="Ej: Solicito reposición de base blanca">
          </label>
          <label>Referencia opcional
            <input [(ngModel)]="form.referencia_label" name="referencia" placeholder="Ej: Nota #123, Producto ABC">
          </label>
          <label>Detalle
            <textarea [(ngModel)]="form.descripcion" name="descripcion" rows="5" placeholder="Describe qué necesitas y por qué."></textarea>
          </label>
          <div class="modal-actions">
            <button type="button" class="ghost" (click)="showForm = false">Cancelar</button>
            <button type="submit" class="primary" [disabled]="!form.titulo.trim() || !form.descripcion.trim()">Enviar</button>
          </div>
        </form>
      </div>
    </section>
  `,
  styles: [`
    .requests-page { width:100%; min-height:100%; padding:0 0 32px; color:#111827; background:#F3F4F6; font-family:var(--font-sans,'Barlow','Inter',sans-serif); }
    .page-header { display:flex; justify-content:space-between; align-items:center; gap:12px; padding:22px 24px 18px; flex-wrap:wrap; }
    .header-left { display:flex; align-items:center; gap:12px; min-width:0; }
    .header-icon { width:40px; height:40px; border-radius:10px; background:rgba(232,0,14,.08); color:#E8000E; display:flex; align-items:center; justify-content:center; flex-shrink:0; }
    .header-icon mat-icon { font-size:22px; width:22px; height:22px; }
    .page-title { margin:0; font-size:1.4rem; font-weight:700; letter-spacing:-.02em; line-height:1.15; color:#111827; }
    .page-sub { margin:2px 0 0; color:#6B7280; font-size:.8rem; }
    .primary,.ghost,.actions button { border:0; border-radius:10px; min-height:40px; padding:10px 14px; display:inline-flex; align-items:center; gap:7px; cursor:pointer; font-weight:800; font-family:inherit; } .primary { background:#E8000E; color:#fff; } .ghost { background:#F3F4F6; color:#374151; }
    .filters,.summary,.list-card { background:#fff; border:1px solid #E5E7EB; border-radius:10px; box-shadow:none; margin-left:24px; margin-right:24px; }
    .filters { display:grid; grid-template-columns:minmax(160px,1fr) minmax(160px,1fr) minmax(220px,2fr) auto; gap:12px; align-items:end; padding:12px 16px; margin-bottom:14px; } label { display:grid; gap:6px; font-weight:800; color:#4B5563; font-size:.82rem; } input,select,textarea { width:100%; border:1px solid #D1D5DB; border-radius:10px; min-height:42px; padding:10px 12px; background:#F9FAFB; color:#111827; font-family:inherit; box-sizing:border-box; }
    .summary { display:grid; grid-template-columns:repeat(3,1fr); gap:1px; overflow:hidden; margin-bottom:14px; } .summary article { padding:14px 16px; display:grid; gap:4px; background:#fff; } .summary span { color:#6B7280; } .summary strong { font-size:1.55rem; }
    .list-card { overflow:hidden; } .list-head { display:flex; justify-content:space-between; padding:14px 16px; border-bottom:1px solid #E5E7EB; background:#F9FAFB; } .list-head h2 { margin:0; font-size:1.1rem; } .list-head span { color:#6B7280; }
    .request-row { display:grid; grid-template-columns:1fr auto; gap:18px; padding:16px 18px; border-bottom:1px solid #F3F4F6; } .request-row.selected { background:#EFF6FF; box-shadow:inset 4px 0 0 #2563EB; } .topline { display:flex; flex-wrap:wrap; gap:8px; align-items:center; } h3 { margin:8px 0 5px; } .main-info p { color:#4B5563; }
    .status,.priority { padding:5px 9px; border-radius:999px; font-size:.72rem; font-weight:900; } .status.pendiente { background:#FEF3C7; color:#92400E; } .status.en_revision { background:#DBEAFE; color:#1D4ED8; } .status.aprobada,.status.ejecutada { background:#D1FAE5; color:#065F46; } .status.rechazada,.status.cancelada { background:#FEE2E2; color:#991B1B; } .priority { background:#F3F4F6; color:#374151; } .priority.alta,.priority.urgente { background:#FEE2E2; color:#991B1B; }
    .meta { display:flex; flex-wrap:wrap; gap:10px; color:#6B7280; font-size:.83rem; } .meta span { display:inline-flex; align-items:center; gap:4px; } .meta mat-icon { font-size:17px; width:17px; height:17px; } .response { margin-top:10px; padding:10px; border-radius:12px; background:#F3F4F6; color:#374151; }
    .actions { display:grid; gap:8px; align-content:start; min-width:110px; } .actions button { background:#F3F4F6; color:#374151; justify-content:center; } .actions .ok { background:#D1FAE5; color:#065F46; } .actions .done { background:#DBEAFE; color:#1D4ED8; } .actions .danger { background:#FEE2E2; color:#991B1B; }
    .empty { display:grid; place-items:center; gap:8px; padding:38px; color:#6B7280; }
    .modal { position:fixed; inset:0; background:rgba(0,0,0,.45); display:grid; place-items:center; z-index:500; padding:16px; } .form-card { width:min(620px,96vw); background:#fff; border-radius:22px; padding:18px; display:grid; gap:12px; box-shadow:0 24px 70px rgba(0,0,0,.25); } .modal-head,.modal-actions { display:flex; justify-content:space-between; align-items:center; gap:12px; } .modal-head h2 { margin:0; } .icon { border:0; background:#F3F4F6; border-radius:10px; width:40px; height:40px; display:grid; place-items:center; }
    @media (max-width: 1024px) { .page-header{padding:18px 18px 14px}.filters,.summary,.list-card{margin-left:18px;margin-right:18px}.filters{grid-template-columns:repeat(2,minmax(0,1fr));}.filters .search{grid-column:1 / -1}.filters .ghost{justify-content:center;min-height:42px} }
    @media (max-width: 900px) { .request-row { grid-template-columns:1fr; flex-direction:column; align-items:flex-start; } .filters,.summary { grid-template-columns:1fr; } .request-row{border:1px solid #E5E7EB;border-left:5px solid #E8000E;border-radius:12px;margin:10px 12px;padding:14px;box-shadow:none}.list-card{background:transparent;border:0;box-shadow:none;overflow:visible}.list-head{background:#fff;border:1px solid #E5E7EB;border-radius:12px;margin-bottom:10px}.actions { display:grid; grid-template-columns:repeat(2,minmax(0,1fr)); width:100%; min-width:0; } .actions button{justify-content:center;min-height:40px}.modal{align-items:start;overflow:auto}.form-card{max-height:calc(100vh - 32px);overflow:auto} }
    @media (max-width: 640px) { .page-header{align-items:flex-start;padding:14px 12px 12px}.header-left{align-items:flex-start}.header-icon{width:38px;height:38px}.page-title{font-size:1.28rem}.page-header .primary{width:100%;justify-content:center}.filters,.summary,.list-card{margin-left:12px;margin-right:12px}.filters{padding:12px} input,select,textarea{font-size:16px}.summary{gap:8px;background:transparent;border:0;box-shadow:none}.summary article{border:1px solid #E5E7EB;border-radius:12px}.list-head{align-items:flex-start;flex-direction:column;gap:4px}.topline{align-items:flex-start;flex-direction:column}.meta{flex-direction:column;gap:6px}.actions{grid-template-columns:1fr}.request-row{margin:10px 0}.form-card{width:100%;padding:14px;border-radius:18px}.modal-actions{align-items:stretch;flex-direction:column-reverse}.modal-actions button{justify-content:center;min-height:42px} }
    @media (max-width: 480px) { .filters,.summary,.list-card{margin-left:8px;margin-right:8px}.request-row{padding:12px}.form-card{border-radius:14px} }
  `]
})
export class SolicitudesPage implements OnDestroy {
  private solicitudesService = inject(SolicitudesService);
  private ventasService = inject(VentasService);
  private router = inject(Router);
  private route = inject(ActivatedRoute);
  private snack = inject(MatSnackBar);
  private dialog = inject(MatDialog);
  private ws = inject(WebSocketService);
  auth = inject(AuthService);

  solicitudes = signal<Solicitud[]>([]);
  total = signal(0);
  loading = signal(false);
  showForm = false;
  estadoFiltro = 'todos';
  tipoFiltro = 'todos';
  busqueda = '';
  form = this.emptyForm();
  private refreshInterval: ReturnType<typeof setInterval> | null = null;
  private refreshTimer: ReturnType<typeof setTimeout> | null = null;
  private wsSubs: Subscription[] = [];
  selectedSolicitudId = '';

  resueltas = computed(() => this.solicitudes().filter(s => ['aprobada', 'rechazada', 'ejecutada', 'cancelada'].includes(s.estado)).length);

  constructor() {
    this.route.queryParams.subscribe(params => {
      this.selectedSolicitudId = params['solicitud_id'] || '';
      if (this.selectedSolicitudId) this.estadoFiltro = 'todos';
      this.cargar(true);
    });
    this.cargar();
    this.refreshInterval = setInterval(() => this.cargar(true), 15000);
    this.wsSubs = [
      this.ws.on('solicitud_creada').subscribe(() => this.refreshLive()),
      this.ws.on('solicitud_actualizada').subscribe(() => this.refreshLive()),
    ];
  }

  ngOnDestroy() {
    if (this.refreshInterval) clearInterval(this.refreshInterval);
    if (this.refreshTimer) clearTimeout(this.refreshTimer);
    this.wsSubs.forEach(s => s.unsubscribe());
  }

  private refreshLive() {
    if (this.refreshTimer) clearTimeout(this.refreshTimer);
    this.refreshTimer = setTimeout(() => this.cargar(true), 350);
  }

  @HostListener('window:focus')
  onFocus() {
    this.cargar(true);
  }

  private emptyForm() {
    return { tipo: 'reposicion_stock', modulo: '', titulo: '', descripcion: '', prioridad: 'normal', referencia_label: '' };
  }

  cargar(silent = false) {
    if (!silent) this.loading.set(true);
    this.solicitudesService.listar({ estado: this.estadoFiltro, tipo: this.tipoFiltro, q: this.busqueda, limit: 100 }).subscribe({
      next: res => { this.solicitudes.set(res.solicitudes || []); this.total.set(res.total || 0); this.loading.set(false); },
      error: err => { this.loading.set(false); if (!silent) this.toast(getErrorMessage(err, 'Error cargando solicitudes'), 'error'); }
    });
  }

  abrirNueva() {
    this.form = this.emptyForm();
    this.showForm = true;
  }

  guardar() {
    this.solicitudesService.crear({ ...this.form, modulo: this.form.modulo || undefined, referencia_label: this.form.referencia_label || undefined }).subscribe({
      next: () => { this.showForm = false; this.toast('Solicitud enviada'); this.cargar(); },
      error: err => this.toast(getErrorMessage(err, 'No se pudo crear la solicitud'), 'error')
    });
  }

  resolver(s: Solicitud, estado: SolicitudEstado) {
    if (!this.auth.isAdmin()) {
      this.actualizarSolicitud(s, estado);
      return;
    }
    this.dialog.open(InputDialog, {
      width: '560px',
      data: {
        title: `${this.estadoLabel(estado)} solicitud`,
        message: `Agrega una respuesta o nota para ${s.referencia_label || s.titulo}.`,
        label: 'Respuesta o nota',
        placeholder: 'Ej: Autorizado para proceder...',
        initialValue: s.respuesta || '',
        confirmText: this.estadoLabel(estado),
        icon: estado === 'rechazada' ? 'block' : 'task_alt',
        tone: estado === 'rechazada' ? 'danger' : 'default',
        rows: 4,
      }
    }).afterClosed().subscribe(respuesta => {
      if (respuesta === undefined) return;
      this.actualizarSolicitud(s, estado, respuesta || undefined);
    });
  }

  private actualizarSolicitud(s: Solicitud, estado: SolicitudEstado, respuesta?: string) {
    this.solicitudesService.actualizarEstado(s.id, estado, respuesta).subscribe({
      next: () => { this.toast('Solicitud actualizada'); this.cargar(); },
      error: err => this.toast(getErrorMessage(err, 'No se pudo actualizar'), 'error')
    });
  }

  puedeEjecutarAutorizada(s: Solicitud): boolean {
    return s.estado === 'aprobada' && !!s.referencia_id && this.esSolicitudVenta(s);
  }

  esSolicitudVenta(s: Solicitud): boolean {
    return ['correccion_venta', 'anulacion_venta', 'devolucion_venta'].includes(s.tipo);
  }

  accionAutorizadaLabel(s: Solicitud): string {
    return ({ correccion_venta: 'Corregir venta', anulacion_venta: 'Ejecutar anulación', devolucion_venta: 'Procesar devolución' } as any)[s.tipo] || 'Ejecutar';
  }

  ejecutarAutorizada(s: Solicitud) {
    if (!s.referencia_id) return;
    if (s.tipo === 'devolucion_venta') {
      this.router.navigate(['/vendedor/historial-ventas'], { queryParams: { solicitud_id: s.id, venta_id: s.referencia_id, accion: 'devolucion' } });
      return;
    }
    if (s.tipo === 'anulacion_venta') {
      this.dialog.open(InputDialog, {
        width: '560px',
        data: {
          title: 'Ejecutar anulación',
          message: 'Esta acción anulará la venta autorizada y restaurará el stock si la caja de esa venta sigue abierta.',
          label: 'Motivo de anulación',
          placeholder: 'Describe el motivo operativo...',
          initialValue: s.descripcion || '',
          confirmText: 'Anular venta',
          tone: 'danger',
          icon: 'cancel',
          required: true,
        }
      }).afterClosed().subscribe(motivo => {
        if (!motivo) return;
        this.ventasService.anularVenta(s.referencia_id!, motivo, s.id).subscribe({
          next: () => { this.toast('Venta anulada'); this.cargar(); },
          error: err => this.toast(getErrorMessage(err, 'No se pudo anular la venta'), 'error')
        });
      });
      return;
    }
    this.dialog.open(ConfirmDialog, {
      width: '520px',
      data: {
        title: 'Corregir venta autorizada',
        message: 'Se anulará la venta original y se abrirá el POS para emitir una nueva venta corregida. La venta original no se modifica directamente.',
        confirmText: 'Continuar',
        cancelText: 'Cancelar',
        icon: 'edit_note',
      }
    }).afterClosed().subscribe(ok => {
      if (!ok) return;
      this.ventasService.getVentaCompleta(s.referencia_id!).subscribe({
        next: completa => {
          this.ventasService.anularVenta(s.referencia_id!, 'Corrección de venta autorizada', s.id).subscribe({
            next: () => {
              sessionStorage.setItem('corregir_venta', JSON.stringify({
                cliente: completa.cliente_nombre ? { id: completa.cliente_id, nombre_completo: completa.cliente_nombre, nit: completa.cliente_nit || '' } : null,
                descuento: completa.descuento ?? null,
                descuentoTipo: completa.descuento_tipo ?? 'bs',
                metodoPago: completa.metodo_pago || 'efectivo',
                detalles: (completa.detalles || []).map((d: any) => ({
                  producto_id: d.producto_id,
                  cantidad: Number(d.cantidad),
                  precioUnitario: Number(d.precio_unitario),
                  subtotal: Number(d.subtotal),
                  nota_adicional: d.nota_adicional || '',
                  codigo_manual: d.producto_codigo || '',
                })),
              }));
              this.toast('Venta anulada. Abriendo POS para corrección...');
              this.router.navigate(['/vendedor/ventas'], { queryParams: { corregir: '1' } });
            },
            error: err => this.toast(getErrorMessage(err, 'No se pudo anular para corregir'), 'error')
          });
        },
        error: err => this.toast(getErrorMessage(err, 'No se pudo cargar la venta'), 'error')
      });
    });
  }

  puedeResolver(s: Solicitud): boolean {
    return s.estado === 'pendiente' || s.estado === 'en_revision';
  }

  countEstado(estado: SolicitudEstado): number { return this.solicitudes().filter(s => s.estado === estado).length; }
  estadoLabel(e: string): string { return ({ pendiente: 'Pendiente', en_revision: 'En revisión', aprobada: 'Aprobada', rechazada: 'Rechazada', ejecutada: 'Ejecutada', cancelada: 'Cancelada' } as any)[e] || e; }
  prioridadLabel(p: string): string { return ({ baja: 'Baja', normal: 'Normal', alta: 'Alta', urgente: 'Urgente' } as any)[p] || p; }
  tipoLabel(t: string): string { return ({ reposicion_stock: 'Reposición stock', correccion_venta: 'Corrección venta', anulacion_venta: 'Anulación venta', devolucion_venta: 'Devolución venta', ajuste_inventario: 'Ajuste inventario', otro: 'Otro' } as any)[t] || t; }
  toast(msg: string, tipo: 'success' | 'error' = 'success') { this.snack.open(msg, 'Cerrar', { duration: 3000, panelClass: tipo === 'error' ? ['snack-error'] : ['snack-success'] }); }
}
