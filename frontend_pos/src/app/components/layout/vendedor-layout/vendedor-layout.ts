import { Component, ViewChild, HostListener, inject, OnInit, OnDestroy, ChangeDetectorRef } from '@angular/core';
import { CommonModule } from '@angular/common';
import { MatIconModule } from '@angular/material/icon';
import { MatButtonModule } from '@angular/material/button';
import { MatMenuModule } from '@angular/material/menu';
import { MatDividerModule } from '@angular/material/divider';
import { MatTooltipModule } from '@angular/material/tooltip';
import { RouterOutlet, RouterLink, RouterLinkActive, Router, NavigationEnd } from '@angular/router';
import { Subscription } from 'rxjs';
import { AuthService } from '../../../services/auth.service';
import { User } from '../../../services/auth.service';
import { WebSocketService } from '../../../services/websocket.service';
import { NotificationService } from '../../../services/notification.service';
import { NotificacionesPanelComponent } from '../../shared/notificaciones-panel/notificaciones-panel';
import { CajaService, SesionCaja } from '../../../services/caja.service';
import { ConfiguracionModalComponent } from '../../shared/configuracion-modal/configuracion-modal';
import { SyncStatusService } from '../../../services/sync-status.service';
import { Solicitud, SolicitudesService } from '../../../services/solicitudes.service';
import { SystemShutdownService, SystemShutdownStatus } from '../../../services/system-shutdown.service';

@Component({
  selector: 'app-vendedor-layout',
  standalone: true,
  imports: [
    CommonModule, MatIconModule, MatButtonModule, MatMenuModule,
    MatDividerModule, MatTooltipModule,
    RouterOutlet, RouterLink, RouterLinkActive, ConfiguracionModalComponent,
    NotificacionesPanelComponent
  ],
  templateUrl: './vendedor-layout.html',
  styleUrl: './vendedor-layout.scss'
})
export class VendedorLayout implements OnInit, OnDestroy {
  @ViewChild('configModal') configModal!: ConfiguracionModalComponent;
  sidenavCollapsed = true;
  isMobileView = typeof window !== 'undefined' ? window.innerWidth <= 900 : false;
  isMobileMenuOpen = false;

  navItems = [
    { label: 'Dashboard', icon: 'dashboard', link: '/vendedor/dashboard', perms: ['dashboard'] },
    { label: 'Punto de Venta', icon: 'point_of_sale', link: '/vendedor/ventas', perms: ['ventas'] },
    { label: 'Cobros', icon: 'payments', link: '/vendedor/cobros', perms: ['cajero'] },
    { label: 'Caja / Arqueo', icon: 'account_balance_wallet', link: '/vendedor/caja', perms: ['caja'] },
    { label: 'Historial Ventas', icon: 'receipt_long', link: '/vendedor/historial-ventas', perms: ['ventas_historial'] },
    { label: 'Buzón', icon: 'inbox', link: '/vendedor/solicitudes', perms: ['solicitudes'] },
    { label: 'Stock', icon: 'inventory_2', link: '/vendedor/stock', perms: ['inventario'] },
    { label: 'Órdenes Inventario', icon: 'assignment', link: '/vendedor/ordenes-inventario', perms: ['operaciones'] },
    { label: 'Notas', icon: 'sticky_note_2', link: '/vendedor/notas', perms: ['notas'] },
  ];

  mobileNavItems = [
    { label: 'Inicio', icon: 'dashboard', link: '/vendedor/dashboard', perms: ['dashboard'] },
    { label: 'Ventas', icon: 'point_of_sale', link: '/vendedor/ventas', perms: ['ventas'] },
    { label: 'Cobros', icon: 'payments', link: '/vendedor/cobros', perms: ['cajero'] },
    { label: 'Caja', icon: 'account_balance_wallet', link: '/vendedor/caja', perms: ['caja'] },
    { label: 'Stock', icon: 'inventory_2', link: '/vendedor/stock', perms: ['inventario'] },
    { label: 'Más', icon: 'menu', link: '/vendedor/ordenes-inventario', perms: ['operaciones'] },
  ];

  private ws = inject(WebSocketService);
  syncStatus = inject(SyncStatusService);
  notiService = inject(NotificationService);
  private shutdownService = inject(SystemShutdownService);
  online$ = this.ws.connectionStatus$;
  user: User | null = null;
  sucursalNombre = sessionStorage.getItem('sucursal_nombre') || 'Sucursal';
  reloj = '';
  cajaActiva: SesionCaja | null = null;
  cajaEstado: string | null = null;
  private intervaloReloj: ReturnType<typeof setInterval> | null = null;
  private routerSub: Subscription | null = null;
  private wsSubs: Subscription[] = [];
  solicitudesNav: Solicitud[] = [];
  solicitudesAbiertas = 0;
  private solicitudesInterval: ReturnType<typeof setInterval> | null = null;

  constructor(
    public authService: AuthService,
    private router: Router,
    private cajaService: CajaService,
    private solicitudesService: SolicitudesService,
    private cdr: ChangeDetectorRef
  ) {
    this.user = this.loadUser();
    this.authService.user$.subscribe(user => {
      this.user = user;
      this.sucursalNombre = sessionStorage.getItem('sucursal_nombre') || 'Sucursal';
    });
    this.syncViewport();
    setTimeout(() => this.ws.connect(), 300);
  }

  ngOnInit() {
    this.wsSubs.push(this.shutdownService.closed$.subscribe(status => this.cerrarPorApagado(status)));
    this.shutdownService.load().subscribe({ error: () => {} });
    setTimeout(() => this.actualizarReloj());
    this.intervaloReloj = setInterval(() => this.actualizarReloj(), 30000);
    setTimeout(() => this.cargarCajaActiva());
    this.cargarSolicitudesNav();
    this.solicitudesInterval = setInterval(() => this.cargarSolicitudesNav(), 15000);
    this.wsSubs.push(
      this.ws.on('solicitud_creada').subscribe(() => this.cargarSolicitudesNav()),
      this.ws.on('solicitud_actualizada').subscribe(() => this.cargarSolicitudesNav()),
      this.ws.on('caja_abierta').subscribe(() => this.cargarCajaActiva()),
      this.ws.on('caja_cerrada').subscribe(() => this.cargarCajaActiva()),
      this.ws.on('system_shutdown_updated').subscribe(message => this.shutdownService.applyStatus(message.data)),
    );
    this.routerSub = this.router.events.subscribe(event => {
      if (event instanceof NavigationEnd) {
        setTimeout(() => this.cargarCajaActiva());
        this.cargarSolicitudesNav();
      }
    });
  }

  ngOnDestroy() {
    if (this.intervaloReloj) clearInterval(this.intervaloReloj);
    if (this.solicitudesInterval) clearInterval(this.solicitudesInterval);
    this.routerSub?.unsubscribe();
    this.wsSubs.forEach(s => s.unsubscribe());
    this.ws.disconnect();
  }

  private cargarSolicitudesNav() {
    if (!this.authService.canAccess(['solicitudes'])) return;
    this.solicitudesService.listar({ estado: 'todos', limit: 8 }).subscribe({
      next: res => {
        setTimeout(() => {
          const rows = res.solicitudes || [];
          this.solicitudesNav = rows;
          this.solicitudesAbiertas = rows.filter(s => ['pendiente', 'en_revision', 'aprobada'].includes(s.estado)).length;
          this.cdr.detectChanges();
        });
      },
      error: () => {}
    });
  }

  abrirSolicitudNav(s: Solicitud) {
    this.router.navigate(['/vendedor/solicitudes'], { queryParams: { solicitud_id: s.id } });
  }

  irBuzon() {
    this.router.navigate(['/vendedor/solicitudes']);
  }

  estadoSolicitudLabel(estado: string): string {
    return ({ pendiente: 'Pendiente', en_revision: 'En revisión', aprobada: 'Aprobada', rechazada: 'Rechazada', ejecutada: 'Ejecutada', cancelada: 'Cancelada' } as any)[estado] || estado;
  }

  private actualizarReloj() {
    setTimeout(() => {
      this.reloj = new Date().toLocaleTimeString('es-BO', {
      timeZone: 'America/La_Paz',
      hour: '2-digit',
      minute: '2-digit',
      hour12: false
      });
      this.cdr.detectChanges();
    });
  }

  private cargarCajaActiva() {
    this.sucursalNombre = sessionStorage.getItem('sucursal_nombre') || 'Sucursal';
    const sucursalId = sessionStorage.getItem('sucursal_id');
    if (!sucursalId) return;
    this.cajaService.getSesionActiva(sucursalId).subscribe({
      next: (sesion) => {
        setTimeout(() => {
          this.cajaActiva = sesion;
          this.cajaEstado = sesion?.estado || null;
          this.cdr.detectChanges();
        });
      },
      error: () => setTimeout(() => {
        this.cajaActiva = null;
        this.cajaEstado = null;
        this.cdr.detectChanges();
      })
    });
  }

  refreshConnections() {
    if (!this.ws.isConnected) this.ws.reconnect();
    this.syncStatus.requestRefresh();
    this.cargarCajaActiva();
  }

  getConnectionTooltip(online: boolean): string {
    const lastSync = this.syncStatus.lastSyncAt();
    const lastConnected = this.ws.lastConnectedAt();
    return [
      online ? 'Conexión en tiempo real activa' : 'Sin conexión en tiempo real',
      `Sucursal: ${this.sucursalNombre}`,
      lastConnected ? `Conectado: ${lastConnected.toLocaleTimeString('es-BO', { timeZone: 'America/La_Paz', hour: '2-digit', minute: '2-digit' })}` : 'Conectado: pendiente',
      lastSync ? `Última sincronización: ${lastSync.toLocaleTimeString('es-BO', { timeZone: 'America/La_Paz', hour: '2-digit', minute: '2-digit' })}` : 'Última sincronización: pendiente',
    ].join('\n');
  }

  @HostListener('window:resize')
  onResize() {
    this.syncViewport();
  }

  @HostListener('window:focus')
  onFocus() {
    this.authService.refreshContext();
    this.cargarCajaActiva();
    this.cargarSolicitudesNav();
  }

  private syncViewport() {
    this.isMobileView = typeof window !== 'undefined' ? window.innerWidth <= 900 : false;
    if (!this.isMobileView) {
      this.isMobileMenuOpen = false;
    }
  }

  private loadUser(): User | null {
    return this.authService.getUser();
  }

  getUserInitials(user: User | null): string {
    const source = (user?.nombreCompleto || user?.username || '').trim();
    if (!source) return 'U';
    return source
      .split(/\s+/)
      .slice(0, 2)
      .map(part => part[0])
      .join('')
      .toUpperCase();
  }

  getUserName(user: User | null): string {
    return user?.nombreCompleto || user?.username || 'Usuario';
  }

  getUserRoleLabel(user: User | null): string {
    return user?.rol ? user.rol.charAt(0).toUpperCase() + user.rol.slice(1) : 'Usuario';
  }

  toggleSidenav() {
    if (this.isMobileView) {
      this.isMobileMenuOpen = !this.isMobileMenuOpen;
      return;
    }
    this.sidenavCollapsed = !this.sidenavCollapsed;
  }

  closeMobileMenu() {
    this.isMobileMenuOpen = false;
  }

  onLogoError(event: Event) {
    const img = event.target as HTMLImageElement;
    img.style.display = 'none';
  }

  abrirConfiguracion(tabIndex = 0) {
    this.configModal?.abrir(tabIndex);
  }

  private cerrarPorApagado(status: SystemShutdownStatus) {
    sessionStorage.setItem('system_shutdown_info', JSON.stringify({
      code: 'SYSTEM_SHUTDOWN',
      message: 'El sistema está cerrado temporalmente para vendedores.',
      next_transition_at: status.next_transition_at,
      next_transition_action: status.next_transition_action,
    }));
    this.authService.logout();
    this.router.navigate(['/sistema-cerrado']);
  }

  logout() {
    this.closeMobileMenu();
    this.authService.logout();
    this.router.navigate(['/login']);
  }
}
