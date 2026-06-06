import { Component, ViewChild, HostListener, inject, OnInit, OnDestroy, ChangeDetectorRef } from '@angular/core';
import { CommonModule } from '@angular/common';
import { MatIconModule } from '@angular/material/icon';
import { MatButtonModule } from '@angular/material/button';
import { MatMenuModule } from '@angular/material/menu';
import { MatDividerModule } from '@angular/material/divider';
import { MatBadgeModule } from '@angular/material/badge';
import { MatTooltipModule } from '@angular/material/tooltip';
import { RouterOutlet, RouterLink, RouterLinkActive, Router, NavigationEnd } from '@angular/router';
import { Subscription } from 'rxjs';
import { AuthService } from '../../../services/auth.service';
import { User } from '../../../services/auth.service';
import { WebSocketService } from '../../../services/websocket.service';
import { CajaService, SesionCaja } from '../../../services/caja.service';
import { ConfiguracionModalComponent } from '../../shared/configuracion-modal/configuracion-modal';

@Component({
  selector: 'app-admin-layout',
  standalone: true,
  imports: [
    CommonModule, MatIconModule, MatButtonModule, MatMenuModule,
    MatDividerModule, MatBadgeModule, MatTooltipModule,
    RouterOutlet, RouterLink, RouterLinkActive, ConfiguracionModalComponent
  ],
  templateUrl: './admin-layout.html',
  styleUrl: './admin-layout.scss'
})
export class AdminLayout implements OnInit, OnDestroy {
  @ViewChild('configModal') configModal!: ConfiguracionModalComponent;
  sidenavCollapsed = true;
  isMobileView = typeof window !== 'undefined' ? window.innerWidth <= 900 : false;
  isMobileMenuOpen = false;

  navItems = [
    { label: 'Dashboard', icon: 'dashboard', link: '/admin/dashboard', perms: ['dashboard'] },
    { label: 'Punto de Venta', icon: 'point_of_sale', link: '/admin/ventas', perms: ['ventas'] },
    { label: 'Caja', icon: 'account_balance_wallet', link: '/admin/caja', perms: ['caja'] },
    { label: 'Historial Ventas', icon: 'receipt_long', link: '/admin/historial-ventas', perms: ['ventas_historial'] },
    { label: 'Operaciones', icon: 'swap_horiz', link: '/admin/operaciones', perms: ['operaciones'] },
    { label: 'Inventario', icon: 'inventory', link: '/admin/inventario', perms: ['inventario'] },
    { label: 'Personas', icon: 'people', link: '/admin/personas', perms: ['personas', 'clientes'] },
    { label: 'Sucursales', icon: 'store', link: '/admin/sucursales', perms: ['sucursales'] },
    { label: 'Reportes', icon: 'bar_chart', link: '/admin/reportes', perms: ['reportes'] },
  ];

  mobileNavItems = [
    { label: 'Inicio', icon: 'dashboard', link: '/admin/dashboard', perms: ['dashboard'] },
    { label: 'Ventas', icon: 'point_of_sale', link: '/admin/ventas', perms: ['ventas'] },
    { label: 'Caja', icon: 'account_balance_wallet', link: '/admin/caja', perms: ['caja'] },
    { label: 'Más', icon: 'menu', link: '/admin/operaciones', perms: ['operaciones'] },
  ];

  private ws = inject(WebSocketService);
  online$ = this.ws.connectionStatus$;
  user: User | null = null;
  sucursalNombre = localStorage.getItem('sucursal_nombre') || 'Sucursal';
  reloj = '';
  cajaActiva: SesionCaja | null = null;
  private intervaloReloj: ReturnType<typeof setInterval> | null = null;
  private routerSub: Subscription | null = null;

  constructor(
    public authService: AuthService,
    private router: Router,
    private cajaService: CajaService,
    private cdr: ChangeDetectorRef
  ) {
    this.user = this.loadUser();
    this.authService.user$.subscribe(user => this.user = user);
    this.ws.connect();
    this.syncViewport();
  }

  ngOnInit() {
    this.actualizarReloj();
    this.intervaloReloj = setInterval(() => this.actualizarReloj(), 30000);
    this.cargarCajaActiva();
    this.routerSub = this.router.events.subscribe(event => {
      if (event instanceof NavigationEnd) this.cargarCajaActiva();
    });
  }

  ngOnDestroy() {
    if (this.intervaloReloj) clearInterval(this.intervaloReloj);
    this.routerSub?.unsubscribe();
  }

  private actualizarReloj() {
    this.reloj = new Date().toLocaleTimeString('es-BO', {
      timeZone: 'America/La_Paz',
      hour: '2-digit',
      minute: '2-digit',
      hour12: false
    });
    this.cdr.detectChanges();
  }

  private cargarCajaActiva() {
    const sucursalId = localStorage.getItem('sucursal_id');
    if (!sucursalId) return;
    this.cajaService.getSesionActiva(sucursalId).subscribe({
      next: (sesion) => this.cajaActiva = sesion,
      error: () => this.cajaActiva = null
    });
  }

  @HostListener('window:resize')
  onResize() {
    this.syncViewport();
  }

  @HostListener('window:focus')
  onFocus() {
    this.cargarCajaActiva();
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

  logout() {
    this.closeMobileMenu();
    this.authService.logout();
    this.router.navigate(['/login']);
  }
}
