import { Component, OnDestroy, inject, signal } from '@angular/core';
import { CommonModule } from '@angular/common';
import { MatIconModule } from '@angular/material/icon';
import { MatButtonModule } from '@angular/material/button';
import { MatTooltipModule } from '@angular/material/tooltip';
import { Router } from '@angular/router';
import { NotificationService } from '../../../services/notification.service';
import { NOTIFICACION_TIPO_ROUTES, NOTIFICACION_TIPO_LABELS } from './notificaciones-panel.utils';

@Component({
  selector: 'app-notificaciones-panel',
  standalone: true,
  imports: [CommonModule, MatIconModule, MatButtonModule, MatTooltipModule],
  templateUrl: './notificaciones-panel.html',
  styleUrl: './notificaciones-panel.scss'
})
export class NotificacionesPanelComponent implements OnDestroy {
  notiService = inject(NotificationService);
  private router = inject(Router);
  private now = signal(Date.now());
  private nowInterval = setInterval(() => this.now.set(Date.now()), 30000);

  ngOnDestroy() {
    clearInterval(this.nowInterval);
  }

  get notificaciones() {
    return this.notiService.notificaciones();
  }

  get noLeidas() {
    return this.notiService.noLeidas();
  }

  private static ICONOS: Record<string, string> = {
    venta: 'point_of_sale',
    venta_anulada: 'cancel',
    venta_intercambio: 'swap_horizontal_circle',
    devolucion: 'assignment_return',
    entrada: 'inventory_2',
    compra: 'shopping_cart',
    operacion: 'inventory_2',
    operacion_solicitud: 'assignment',
    transferencia: 'local_shipping',
    interadmin: 'sync_alt',
    alerta: 'warning',
    stock: 'warning',
    caja: 'account_balance_wallet',
    usuario: 'person',
  };

  private static TONOS: Record<string, string> = {
    venta: 'success',
    compra: 'success',
    entrada: 'info',
    operacion: 'info',
    operacion_solicitud: 'info',
    devolucion: 'warn',
    venta_anulada: 'danger',
    alerta: 'danger',
    stock: 'danger',
    transferencia: 'accent',
    interadmin: 'accent',
    venta_intercambio: 'accent',
    caja: 'success',
  };

  getTipoIcon(tipo: string): string {
    return NotificacionesPanelComponent.ICONOS[tipo] || 'notifications';
  }

  getTipoTono(tipo: string): string {
    return NotificacionesPanelComponent.TONOS[tipo] || 'muted';
  }

  getTipoLabel(tipo: string): string {
    return (NOTIFICACION_TIPO_LABELS as Record<string, string>)[tipo] || tipo;
  }

  irA(n: any) {
    if (!n.leida) this.notiService.marcarLeida(n.id);
    const route = (NOTIFICACION_TIPO_ROUTES as Record<string, string>)[n.referencia_tipo];
    if (route && n.referencia_id) {
      this.router.navigate([route, n.referencia_id]);
    }
  }

  marcarLeida(event: Event, id: string) {
    event.stopPropagation();
    this.notiService.marcarLeida(id);
  }

  marcarTodasLeidas() {
    this.notiService.marcarTodasLeidas();
  }

  timeAgo(iso: string): string {
    const diff = this.now() - new Date(iso).getTime();
    const mins = Math.floor(diff / 60000);
    if (mins < 1) return 'ahora';
    if (mins < 60) return `hace ${mins} min`;
    const hrs = Math.floor(mins / 60);
    if (hrs < 24) return `hace ${hrs}h`;
    const days = Math.floor(hrs / 24);
    return `hace ${days}d`;
  }
}
