import { Component, OnDestroy, inject, signal } from '@angular/core';
import { CommonModule } from '@angular/common';
import { MatIconModule } from '@angular/material/icon';
import { MatButtonModule } from '@angular/material/button';
import { Router } from '@angular/router';
import { NotificationService } from '../../../services/notification.service';
import { NOTIFICACION_TIPO_ROUTES, NOTIFICACION_TIPO_LABELS } from './notificaciones-panel.utils';

@Component({
  selector: 'app-notificaciones-panel',
  standalone: true,
  imports: [CommonModule, MatIconModule, MatButtonModule],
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

  getTipoIcon(tipo: string): string {
    const iconMap: Record<string, string> = {
      venta: 'point_of_sale',
      venta_anulada: 'cancel',
      entrada: 'inventory',
      compra: 'shopping_cart',
      transferencia: 'swap_horiz',
      alerta: 'warning',
    };
    return iconMap[tipo] || 'notifications';
  }

  getTipoLabel(tipo: string): string {
    return (NOTIFICACION_TIPO_LABELS as Record<string, string>)[tipo] || tipo;
  }

  irA(n: any) {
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
