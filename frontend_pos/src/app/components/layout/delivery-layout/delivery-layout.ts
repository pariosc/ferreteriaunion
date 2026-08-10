import { Component, HostListener, inject } from '@angular/core';
import { CommonModule } from '@angular/common';
import { Router, RouterLink, RouterLinkActive, RouterOutlet } from '@angular/router';
import { MatIconModule } from '@angular/material/icon';
import { MatButtonModule } from '@angular/material/button';
import { AuthService } from '../../../services/auth.service';
import { WebSocketService } from '../../../services/websocket.service';

@Component({
  selector: 'app-delivery-layout',
  standalone: true,
  imports: [CommonModule, RouterOutlet, RouterLink, RouterLinkActive, MatIconModule, MatButtonModule],
  templateUrl: './delivery-layout.html',
  styleUrl: './delivery-layout.scss'
})
export class DeliveryLayout {
  authService = inject(AuthService);
  private ws = inject(WebSocketService);
  private router = inject(Router);
  sidenavCollapsed = true;
  isMobileView = typeof window !== 'undefined' ? window.innerWidth <= 900 : false;
  isMobileMenuOpen = false;
  sucursalNombre = localStorage.getItem('sucursal_nombre') || 'Sucursal';
  navItems = [
    { label: 'Mis Entregas', icon: 'local_shipping', link: '/delivery/mis-entregas' },
    { label: 'POS Proformas', icon: 'two_wheeler', link: '/delivery/pos' },
    { label: 'Registrar Visita', icon: 'location_on', link: '/delivery/registrar-visita' },
  ];

  constructor() {
    this.ws.connect();
  }

  @HostListener('window:resize')
  onResize() {
    this.isMobileView = typeof window !== 'undefined' ? window.innerWidth <= 900 : false;
    if (!this.isMobileView) this.isMobileMenuOpen = false;
  }

  toggleSidenav() {
    if (this.isMobileView) {
      this.isMobileMenuOpen = !this.isMobileMenuOpen;
      return;
    }
    this.sidenavCollapsed = !this.sidenavCollapsed;
  }

  closeMobileMenu() { this.isMobileMenuOpen = false; }

  getUserInitials(): string {
    const user = this.authService.getUser();
    const source = (user?.nombreCompleto || user?.username || '').trim();
    if (!source) return 'D';
    return source.split(/\s+/).slice(0, 2).map(part => part[0]).join('').toUpperCase();
  }

  getUserName(): string {
    const user = this.authService.getUser();
    return user?.nombreCompleto || user?.username || 'Delivery';
  }

  logout() {
    this.authService.logout();
    this.router.navigate(['/login']);
  }
}
