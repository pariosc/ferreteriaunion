import { Component, ViewChild, HostListener, inject, OnInit, OnDestroy, afterNextRender, ChangeDetectorRef, ChangeDetectionStrategy } from '@angular/core';
import { CommonModule } from '@angular/common';
import { FormsModule } from '@angular/forms';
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
import { SucursalesService, Sucursal } from '../../../services/sucursales.service';
import { SucursalContextService } from '../../../services/sucursal-context.service';
import { SyncStatusService } from '../../../services/sync-status.service';
import { Solicitud, SolicitudesService } from '../../../services/solicitudes.service';
import { SystemShutdownService } from '../../../services/system-shutdown.service';

@Component({
  selector: 'app-admin-layout',
  standalone: true,
  imports: [
    CommonModule, FormsModule, MatIconModule, MatButtonModule, MatMenuModule,
    MatDividerModule, MatTooltipModule,
    RouterOutlet, RouterLink, RouterLinkActive, ConfiguracionModalComponent,
    NotificacionesPanelComponent
  ],
  templateUrl: './admin-layout.html',
  styleUrl: './admin-layout.scss',
  changeDetection: ChangeDetectionStrategy.OnPush
})
export class AdminLayout implements OnInit, OnDestroy {
  @ViewChild('configModal') configModal!: ConfiguracionModalComponent;
  sidenavCollapsed = true;
  isMobileView = typeof window !== 'undefined' ? window.innerWidth <= 900 : false;
  isMobileMenuOpen = false;

  navGroups = [
    { key: 'inicio', label: 'Inicio', icon: 'home', items: [
      { label: 'Dashboard', icon: 'dashboard', link: '/admin/dashboard', perms: ['dashboard'] },
    ]},
    { key: 'ventas', label: 'Ventas', icon: 'point_of_sale', items: [
      { label: 'Punto de Venta', icon: 'point_of_sale', link: '/admin/ventas', perms: ['ventas'] },
      { label: 'Cobros', icon: 'payments', link: '/admin/cobros', perms: ['cajero'] },
      { label: 'Caja', icon: 'account_balance_wallet', link: '/admin/caja', perms: ['caja'] },
      { label: 'Historial Ventas', icon: 'receipt_long', link: '/admin/historial-ventas', perms: ['ventas_historial'] },
    ]},
    { key: 'inventario', label: 'Inventario', icon: 'inventory', items: [
      { label: 'Inventario', icon: 'inventory', link: '/admin/inventario', perms: ['inventario'] },
      { label: 'Operaciones', icon: 'swap_horiz', link: '/admin/operaciones', perms: ['operaciones'] },
      { label: 'Transferencias externas', icon: 'account_tree', link: '/admin/interadmin', perms: ['operaciones'] },
    ]},
    { key: 'produccion', label: 'Producción', icon: 'factory', items: [
      { label: 'Buzón', icon: 'inbox', link: '/admin/solicitudes', perms: ['solicitudes'] },
      { label: 'Notas', icon: 'sticky_note_2', link: '/admin/notas', perms: ['notas'] },
    ]},
    { key: 'administracion', label: 'Administración', icon: 'admin_panel_settings', items: [
      { label: 'Administración', icon: 'admin_panel_settings', link: '/admin/administracion', perms: ['personas', 'clientes', 'sucursales'] },
    ]},
    { key: 'analisis', label: 'Análisis', icon: 'bar_chart', items: [
      { label: 'Reportes', icon: 'bar_chart', link: '/admin/reportes', perms: ['reportes'] },
    ]},
  ];

  navItems = this.navGroups.flatMap(group => group.items);
  openGroups: Record<string, boolean> = this.loadOpenGroups();

  mobileNavItems = [
    { label: 'Inicio', icon: 'dashboard', link: '/admin/dashboard', perms: ['dashboard'] },
    { label: 'Ventas', icon: 'point_of_sale', link: '/admin/ventas', perms: ['ventas'] },
    { label: 'Cobros', icon: 'payments', link: '/admin/cobros', perms: ['cajero'] },
    { label: 'Caja', icon: 'account_balance_wallet', link: '/admin/caja', perms: ['caja'] },
    { label: 'Buzón', icon: 'inbox', link: '/admin/solicitudes', perms: ['solicitudes'] },
    { label: 'Más', icon: 'menu', link: '/admin/operaciones', perms: ['operaciones'] },
  ];

  private ws = inject(WebSocketService);
  syncStatus = inject(SyncStatusService);
  notiService = inject(NotificationService);
  shutdownService = inject(SystemShutdownService);
  online$ = this.ws.connectionStatus$;
  user: User | null = null;
  sucursalNombre = sessionStorage.getItem('sucursal_nombre') || 'Sucursal';
  selectedSucursalId = sessionStorage.getItem('sucursal_id') || '';
  sucursales: Sucursal[] = [];
  cajaActiva: SesionCaja | null = null;
  private routerSub: Subscription | null = null;
  private userSub: Subscription | null = null;
  private sucursalSub: Subscription | null = null;
  private wsSubs: Subscription[] = [];
  activeUsers: any[] = [];
  activeUsersCount = 0;
  activeUsersTooltip = '';
  private activeUsersInterval: any = null;
  solicitudesNav: Solicitud[] = [];
  solicitudesAbiertas = 0;
  private solicitudesInterval: ReturnType<typeof setInterval> | null = null;

  constructor(
    public authService: AuthService,
    private router: Router,
    private cajaService: CajaService,
    private sucursalesService: SucursalesService,
    private sucursalContext: SucursalContextService,
    private solicitudesService: SolicitudesService,
    private cdr: ChangeDetectorRef
  ) {
    this.user = this.loadUser();
    this.userSub = this.authService.user$.subscribe(user => {
      this.user = user;
      this.sucursalNombre = sessionStorage.getItem('sucursal_nombre') || 'Sucursal';
      this.cdr.markForCheck();
    });
    this.sucursalSub = this.sucursalContext.sucursal$.subscribe(sucursal => {
      this.selectedSucursalId = sucursal?.id || '';
      this.sucursalNombre = sucursal?.nombre || 'Sucursal';
      this.cargarCajaActiva();
      this.cdr.markForCheck();
    });
    this.syncViewport();
    afterNextRender(() => {
      this.cargarSucursales();
      this.cargarCajaActiva();
      this.cargarUsuariosActivos();
      this.cargarSolicitudesNav();
      if (this.authService.isAdmin()) {
        this.shutdownService.load().subscribe({ error: () => {} });
      }
      this.activeUsersInterval = setInterval(() => this.cargarUsuariosActivos(), 30000);
      this.solicitudesInterval = setInterval(() => this.cargarSolicitudesNav(), 15000);
      // El handshake del WS se difiere para que no compita con la ráfaga de
      // peticiones HTTP de arriba: en el dev-server de Vite, abrir el socket
      // al mismo tiempo que ~10 XHR deja algunas colgadas en "pending" para
      // siempre (solo reproducible con admin, que dispara más peticiones
      // simultáneas al entrar que un vendedor).
      setTimeout(() => this.ws.connect(), 300);
      this.wsSubs = [
        this.ws.on('solicitud_creada').subscribe(() => this.cargarSolicitudesNav()),
        this.ws.on('solicitud_actualizada').subscribe(() => this.cargarSolicitudesNav()),
        this.ws.on('caja_abierta').subscribe(() => this.cargarCajaActiva()),
        this.ws.on('caja_cerrada').subscribe(() => this.cargarCajaActiva()),
        this.ws.on('system_shutdown_updated').subscribe(message => {
          this.shutdownService.applyStatus(message.data);
          this.cdr.markForCheck();
        }),
      ];
    });
  }

  ngOnInit() {
    this.routerSub = this.router.events.subscribe(event => {
      if (event instanceof NavigationEnd) {
        this.openGroupForRoute(event.urlAfterRedirects || event.url);
        this.cdr.markForCheck();
        setTimeout(() => this.cargarCajaActiva());
      }
    });
    this.openGroupForRoute(this.router.url);
  }

  ngOnDestroy() {
    this.routerSub?.unsubscribe();
    this.userSub?.unsubscribe();
    this.sucursalSub?.unsubscribe();
    clearInterval(this.activeUsersInterval);
    if (this.solicitudesInterval) clearInterval(this.solicitudesInterval);
    this.wsSubs.forEach(s => s.unsubscribe());
    this.ws.disconnect();
  }

  private cargarSolicitudesNav() {
    if (!this.authService.canAccess(['solicitudes'])) return;
    this.solicitudesService.listar({ estado: 'todos', limit: 8 }).subscribe({
      next: res => {
        const rows = res.solicitudes || [];
        this.solicitudesNav = rows;
        this.solicitudesAbiertas = rows.filter(s => ['pendiente', 'en_revision', 'aprobada'].includes(s.estado)).length;
        this.cdr.markForCheck();
      },
      error: () => {}
    });
  }

  abrirSolicitudNav(s: Solicitud) {
    this.router.navigate(['/admin/solicitudes'], { queryParams: { solicitud_id: s.id } });
  }

  irBuzon() {
    this.router.navigate(['/admin/solicitudes']);
  }

  estadoSolicitudLabel(estado: string): string {
    return ({ pendiente: 'Pendiente', en_revision: 'En revisión', aprobada: 'Aprobada', rechazada: 'Rechazada', ejecutada: 'Ejecutada', cancelada: 'Cancelada' } as any)[estado] || estado;
  }

  private cargarCajaActiva() {
    this.sucursalNombre = this.sucursalContext.nombre || 'Sucursal';
    const sucursalId = this.sucursalContext.id;
    if (!sucursalId) return;
    this.cajaService.getSesionActiva(sucursalId).subscribe({
      next: (sesion) => {
        setTimeout(() => {
          this.cajaActiva = sesion;
          this.cdr.markForCheck();
        });
      },
      error: () => { this.cajaActiva = null; this.cdr.markForCheck(); }
    });
  }

  private cargarSucursales() {
    this.sucursalesService.getSucursales(false).subscribe({
      next: sucursales => {
        this.sucursales = sucursales || [];
        const activa = this.sucursalContext.ensureSucursal(this.sucursales);
        this.selectedSucursalId = activa?.id || '';
        this.sucursalNombre = activa?.nombre || 'Sucursal';
        this.cdr.markForCheck();
      },
      error: () => {}
    });
  }

  onSucursalGlobalChange(sucursalId: string) {
    const sucursal = this.sucursales.find(s => s.id === sucursalId);
    if (!sucursal) return;
    this.sucursalContext.setSucursal(sucursal);
  }

  private cargarUsuariosActivos() {
    this.authService.getActiveUsers().subscribe({
      next: (res) => {
        const users = res.usuarios || [];
        setTimeout(() => {
          this.activeUsers = users;
          this.activeUsersCount = users.length;
          this.activeUsersTooltip = users
            .map((u: any) => u.nombreCompleto || u.username)
            .join('\n');
          this.cdr.markForCheck();
        });
      },
      error: () => {}
    });
  }

  refreshConnections() {
    if (!this.ws.isConnected) this.ws.reconnect();
    this.syncStatus.requestRefresh();
    this.cargarCajaActiva();
    this.cargarUsuariosActivos();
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

  visibleItems(group: { items: any[] }) {
    return group.items.filter(item => this.authService.canAccess(item.perms));
  }

  isGroupVisible(group: { items: any[] }) {
    return this.visibleItems(group).length > 0;
  }

  visibleCollapsedItems() {
    return this.navGroups.flatMap(group => this.visibleItems(group));
  }

  toggleGroup(key: string) {
    if (this.sidenavCollapsed && !this.isMobileView) return;
    this.openGroups[key] = !this.openGroups[key];
    localStorage.setItem('admin_sidebar_groups', JSON.stringify(this.openGroups));
  }

  isGroupOpen(key: string) {
    return this.openGroups[key] !== false;
  }

  private loadOpenGroups(): Record<string, boolean> {
    try {
      const saved = localStorage.getItem('admin_sidebar_groups');
      if (saved) return JSON.parse(saved);
    } catch {}
    return { inicio: true, ventas: true, inventario: true, produccion: false, administracion: false, analisis: false };
  }

  private openGroupForRoute(url: string) {
    const group = this.navGroups.find(g => g.items.some(item => url.startsWith(item.link)));
    if (!group || this.openGroups[group.key]) return;
    this.openGroups[group.key] = true;
    localStorage.setItem('admin_sidebar_groups', JSON.stringify(this.openGroups));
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

  abrirCierreSistema() {
    this.configModal?.abrir(3);
  }

  logout() {
    this.closeMobileMenu();
    this.authService.logout();
    this.router.navigate(['/login']);
  }
}
