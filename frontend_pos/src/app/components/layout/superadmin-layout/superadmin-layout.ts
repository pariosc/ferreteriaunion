import { Component, HostListener, OnDestroy } from '@angular/core';
import { CommonModule } from '@angular/common';
import { Router, RouterLink, RouterLinkActive, RouterOutlet } from '@angular/router';
import { MatIconModule } from '@angular/material/icon';
import { MatButtonModule } from '@angular/material/button';
import { MatMenuModule } from '@angular/material/menu';
import { Subscription } from 'rxjs';
import { AuthService, User } from '../../../services/auth.service';

@Component({
  selector: 'app-superadmin-layout',
  standalone: true,
  imports: [CommonModule, RouterOutlet, RouterLink, RouterLinkActive, MatIconModule, MatButtonModule, MatMenuModule],
  templateUrl: './superadmin-layout.html',
  styleUrl: './superadmin-layout.scss'
})
export class SuperadminLayout implements OnDestroy {
  currentUser: User | null = null;
  private userSub: Subscription;
  isMobileView = typeof window !== 'undefined' ? window.innerWidth <= 860 : false;
  isMobileMenuOpen = false;

  navItems = [
    { label: 'Inicio', icon: 'home', link: '/panel-superadmin/inicio' },
    { label: 'Administradores', icon: 'admin_panel_settings', link: '/panel-superadmin/administradores' },
    { label: 'Catálogo', icon: 'inventory_2', link: '/panel-superadmin/catalogo' },
    { label: 'Asignaciones', icon: 'account_tree', link: '/panel-superadmin/asignaciones' },
    { label: 'Transferencias', icon: 'swap_horiz', link: '/panel-superadmin/transferencias' },
    { label: 'Seguridad', icon: 'security', link: '/panel-superadmin/seguridad' },
    { label: 'Backups', icon: 'backup', link: '/panel-superadmin/backups' },
    { label: 'Auditoría', icon: 'manage_search', link: '/panel-superadmin/auditoria' },
  ];

  constructor(private authService: AuthService, private router: Router) {
    this.currentUser = authService.getUser();
    this.userSub = authService.user$.subscribe(user => this.currentUser = user);
  }

  ngOnDestroy() {
    this.userSub.unsubscribe();
  }

  @HostListener('window:resize')
  onResize() {
    this.isMobileView = window.innerWidth <= 860;
    if (!this.isMobileView) this.isMobileMenuOpen = false;
  }

  toggleMobileMenu() {
    this.isMobileMenuOpen = !this.isMobileMenuOpen;
  }

  closeMobileMenu() {
    this.isMobileMenuOpen = false;
  }

  logout() {
    this.closeMobileMenu();
    this.authService.logout();
    this.router.navigate(['/login']);
  }
}
