import { Component, Output, EventEmitter, inject } from '@angular/core';
import { CommonModule } from '@angular/common';
import { MatToolbarModule } from '@angular/material/toolbar';
import { MatIconModule } from '@angular/material/icon';
import { MatButtonModule } from '@angular/material/button';
import { MatMenuModule } from '@angular/material/menu';
import { MatBadgeModule } from '@angular/material/badge';
import { MatTooltipModule } from '@angular/material/tooltip';
import { MatDividerModule } from '@angular/material/divider';
import { ThemeService } from '../../../services/theme.service';

@Component({
  selector: 'app-toolbar',
  standalone: true,
  imports: [
    CommonModule, MatToolbarModule, MatIconModule,
    MatButtonModule, MatMenuModule, MatBadgeModule, MatTooltipModule, MatDividerModule
  ],
  template: `
    <mat-toolbar class="toolbar">
      <button mat-icon-button (click)="toggleSidenav.emit()" matTooltip="Menú">
        <mat-icon>menu</mat-icon>
      </button>

      <div class="logo">
        <div class="logo-icon">
          <mat-icon>palette</mat-icon>
        </div>
        <span class="logo-text">Saavedra<span class="accent">Colors</span></span>
      </div>

      <span class="spacer"></span>

      <!-- Theme Toggle -->
      <button mat-icon-button (click)="themeService.toggle()" [matTooltip]="themeService.isDark() ? 'Modo claro' : 'Modo oscuro'">
        <mat-icon>{{ themeService.isDark() ? 'light_mode' : 'dark_mode' }}</mat-icon>
      </button>

      <!-- Notifications -->
      <button mat-icon-button [matMenuTriggerFor]="notificationMenu" matTooltip="Notificaciones" [matBadge]="notificaciones.length" matBadgeColor="warn">
        <mat-icon>notifications</mat-icon>
      </button>
      <mat-menu #notificationMenu="matMenu" class="notification-menu">
        <div class="menu-header">
          <span>Notificaciones</span>
          <button mat-button color="primary">Marcar todo</button>
        </div>
        <mat-divider></mat-divider>
        <button mat-menu-item *ngFor="let notif of notificaciones" class="notification-item">
          <mat-icon [class]="'notif-' + notif.tipo">{{ notif.icono }}</mat-icon>
          <div class="notif-content">
            <span class="notif-title">{{ notif.titulo }}</span>
            <span class="notif-time">{{ notif.tiempo }}</span>
          </div>
        </button>
        <div class="menu-footer" *ngIf="notificaciones.length === 0">
          <span class="text-muted">Sin notificaciones</span>
        </div>
      </mat-menu>

      <!-- User Menu -->
      <button mat-button [matMenuTriggerFor]="userMenu" class="user-btn">
        <div class="avatar">
          <span>BP</span>
        </div>
        <span class="user-name">Brayan Pari</span>
        <mat-icon>expand_more</mat-icon>
      </button>
      <mat-menu #userMenu="matMenu">
        <div class="user-menu-header">
          <div class="avatar large">
            <span>BP</span>
          </div>
          <div class="user-info">
            <span class="name">Brayan Pari</span>
            <span class="role">Administrador</span>
          </div>
        </div>
        <mat-divider></mat-divider>
        <button mat-menu-item>
          <mat-icon>person</mat-icon>
          <span>Mi perfil</span>
        </button>
        <button mat-menu-item>
          <mat-icon>settings</mat-icon>
          <span>Configuración</span>
        </button>
        <mat-divider></mat-divider>
        <button mat-menu-item class="logout-btn">
          <mat-icon>logout</mat-icon>
          <span>Cerrar sesión</span>
        </button>
      </mat-menu>
    </mat-toolbar>
  `,
  styles: [`
    .toolbar {
      position: sticky;
      top: 0;
      z-index: 100;
      padding: 0 16px;
      height: 64px;
      background: var(--bg-surface);
      border-bottom: 1px solid var(--border);
    }

    .logo {
      display: flex;
      align-items: center;
      gap: 10px;
      margin-left: 12px;
    }

    .logo-icon {
      width: 36px;
      height: 36px;
      background: linear-gradient(135deg, var(--primary) 0%, var(--primary-hover) 100%);
      border-radius: 10px;
      display: flex;
      align-items: center;
      justify-content: center;

      mat-icon {
        color: white;
        font-size: 20px;
        width: 20px;
        height: 20px;
      }
    }

    .logo-text {
      font-family: var(--font-display);
      font-size: 1.1rem;
      font-weight: 700;
      color: var(--text-primary);

      .accent {
        color: var(--primary);
      }
    }

    .spacer { flex: 1 1 auto; }

    .user-btn {
      display: flex;
      align-items: center;
      gap: 8px;
      padding: 4px 8px 4px 4px;
      border-radius: var(--radius-md);
      margin-left: 8px;

      &:hover {
        background: var(--bg-surface-hover);
      }

      .user-name {
        font-weight: 500;
        color: var(--text-primary);

        @media (max-width: 960px) {
          display: none;
        }
      }
    }

    .avatar {
      width: 32px;
      height: 32px;
      background: linear-gradient(135deg, var(--primary) 0%, var(--accent) 100%);
      border-radius: 8px;
      display: flex;
      align-items: center;
      justify-content: center;
      color: white;
      font-weight: 600;
      font-size: 0.8rem;

      &.large {
        width: 48px;
        height: 48px;
        border-radius: 12px;
        font-size: 1rem;
      }
    }

    // Notification Menu
    .menu-header {
      display: flex;
      justify-content: space-between;
      align-items: center;
      padding: 12px 16px;
      font-weight: 600;
    }

    .notification-item {
      display: flex;
      align-items: flex-start;
      gap: 12px;
      padding: 12px 16px;

      mat-icon {
        margin-top: 2px;

        &.notif-success { color: var(--success); }
        &.notif-warning { color: var(--warning); }
        &.notif-info { color: var(--info); }
        &.notif-danger { color: var(--danger); }
      }
    }

    .notif-content {
      display: flex;
      flex-direction: column;
      gap: 2px;
    }

    .notif-title {
      font-size: 0.85rem;
      color: var(--text-primary);
    }

    .notif-time {
      font-size: 0.7rem;
      color: var(--text-muted);
    }

    .menu-footer {
      padding: 16px;
      text-align: center;
    }

    // User Menu Header
    .user-menu-header {
      display: flex;
      align-items: center;
      gap: 12px;
      padding: 16px;
    }

    .user-info {
      display: flex;
      flex-direction: column;

      .name {
        font-weight: 600;
        color: var(--text-primary);
      }

      .role {
        font-size: 0.8rem;
        color: var(--primary);
      }
    }

    .logout-btn {
      color: var(--danger) !important;

      mat-icon { color: var(--danger); }
    }

    @media (max-width: 600px) {
      .toolbar {
        padding: 0 12px;
        height: 56px;
      }

      .logo-text {
        font-size: 1rem;
      }
    }
  `]
})
export class ToolbarComponent {
  @Output() toggleSidenav = new EventEmitter<void>();

  themeService = inject(ThemeService);

  notificaciones = [
    { icono: 'shopping_cart', titulo: 'Nueva venta registrada', tiempo: 'Hace 5 min', tipo: 'success' },
    { icono: 'warning', titulo: 'Stock bajo en producto', tiempo: 'Hace 1 hora', tipo: 'warning' },
    { icono: 'person_add', titulo: 'Nuevo cliente registrado', tiempo: 'Hace 2 horas', tipo: 'info' },
    { icono: 'receipt', titulo: 'Venta #1234 completada', tiempo: 'Hace 3 horas', tipo: 'success' },
    { icono: 'error', titulo: 'Error en pago', tiempo: 'Hace 5 horas', tipo: 'danger' },
  ];

}
