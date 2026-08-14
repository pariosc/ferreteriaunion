import { Component, Input } from '@angular/core';
import { CommonModule, CurrencyPipe, DecimalPipe } from '@angular/common';
import { MatCardModule } from '@angular/material/card';
import { MatIconModule } from '@angular/material/icon';
import { MatChipsModule } from '@angular/material/chips';
import { MatProgressBarModule } from '@angular/material/progress-bar';

@Component({
  selector: 'app-kpi-card',
  standalone: true,
  imports: [CommonModule, MatCardModule, MatIconModule, MatChipsModule, MatProgressBarModule],
  template: `
    <mat-card class="kpi-card" [class]="'color-' + color" [class.clickable]="clickeable" (click)="onClick()">
      <div class="kpi-icon" [style.background]="iconBg">
        <mat-icon>{{ icono }}</mat-icon>
      </div>
      <div class="kpi-content">
        <span class="kpi-label">{{ titulo }}</span>
        <span class="kpi-value">
          <span class="prefix" *ngIf="formato">{{ formato }}</span>
          <span class="value">{{ formattedValue }}</span>
        </span>
        <span class="kpi-subvalor" *ngIf="subvalor">{{ subvalor }}</span>
        
        <div class="kpi-footer" *ngIf="variacion !== undefined || tipoAlerta || estadoCaja">
          <mat-chip *ngIf="variacion !== undefined" 
                    class="variacion-chip" 
                    [class.positive]="variacion > 0" 
                    [class.negative]="variacion < 0">
            <mat-icon>{{ variacion > 0 ? 'trending_up' : 'trending_down' }}</mat-icon>
            {{ variacion > 0 ? '+' : '' }}{{ variacion | number:'1.1-1' }}%
          </mat-chip>
          
          <mat-chip *ngIf="tipoAlerta === 'error'" class="alerta-chip error">
            <mat-icon>warning</mat-icon>
            Requiere atención
          </mat-chip>
          
          <mat-chip *ngIf="estadoCaja === 'abierta'" class="estado-chip abierta">
            <mat-icon>circle</mat-icon>
            Abierta
          </mat-chip>
          
          <mat-chip *ngIf="estadoCaja === 'cerrada'" class="estado-chip cerrada">
            <mat-icon>circle</mat-icon>
            Cerrada
          </mat-chip>
        </div>
      </div>
    </mat-card>
  `,
  styles: [`
    .kpi-card {
      display: flex;
      align-items: flex-start;
      gap: 14px;
      padding: 16px;
      cursor: default;
      position: relative;
      overflow: hidden;
      background: var(--color-card);
      border: 1px solid var(--color-card-border);
      box-shadow: 0 2px 8px rgba(0,0,0,0.08);
      transition: all 200ms ease;

      &.clickable {
        cursor: pointer;
        &:hover {
          box-shadow: 0 4px 16px rgba(253, 123, 65, 0.12);
          border-color: var(--color-primary);
        }
      }

      &.color-red {
        border-top: 3px solid var(--color-primary);
      }
    }

    .color-blue .kpi-icon { background: linear-gradient(135deg, #2F81F7 0%, #58A6FF 100%); }
    .color-green .kpi-icon { background: linear-gradient(135deg, #3FB950 0%, #56D364 100%); }
    .color-orange .kpi-icon { background: linear-gradient(135deg, #D29922 0%, #E3B341 100%); }
    .color-red .kpi-icon { background: linear-gradient(135deg, #FD7B41 0%, #FF3333 100%); }

    .kpi-icon {
      width: 44px;
      height: 44px;
      border-radius: var(--radius-md);
      display: flex;
      align-items: center;
      justify-content: center;
      flex-shrink: 0;

      mat-icon {
        font-size: 22px;
        width: 22px;
        height: 22px;
        color: white;
      }
    }

    .kpi-content {
      display: flex;
      flex-direction: column;
      gap: 2px;
      min-width: 0;
      flex: 1;
    }

    .kpi-label {
      font-size: 0.75rem;
      color: var(--color-text-sec);
      font-weight: 500;
    }

    .kpi-value {
      font-family: var(--font-mono);
      font-size: 1.4rem;
      font-weight: 600;
      color: var(--color-primary);
      line-height: 1.2;
      display: flex;
      align-items: baseline;

      .prefix {
        font-size: 0.85rem;
        color: var(--color-text-sec);
        margin-right: 2px;
      }

      .value {
        font-family: var(--font-mono);
      }
    }

    .kpi-subvalor {
      font-size: 0.75rem;
      color: var(--color-label);
    }

    .kpi-footer {
      display: flex;
      gap: 6px;
      margin-top: 6px;
      flex-wrap: wrap;
    }

    .variacion-chip {
      font-size: 0.65rem;
      min-height: 22px;
      padding: 0 6px;

      mat-icon {
        font-size: 12px;
        width: 12px;
        height: 12px;
        margin-right: 2px;
      }

      &.positive {
        background: #FEE2E2 !important;
        color: var(--color-primary) !important;
      }

      &.negative {
        background: #FEE2E2 !important;
        color: var(--color-primary) !important;
      }
    }

    .alerta-chip.error {
      background: #FEE2E2 !important;
      color: var(--color-primary) !important;
      font-size: 0.65rem;
      min-height: 22px;
      padding: 0 6px;

      mat-icon {
        font-size: 12px;
        width: 12px;
        height: 12px;
        margin-right: 2px;
      }
    }

    .estado-chip {
      font-size: 0.65rem;
      min-height: 22px;
      padding: 0 6px;

      mat-icon {
        font-size: 8px;
        width: 8px;
        height: 8px;
        margin-right: 4px;
        animation: pulse 2s infinite;
      }

      &.abierta {
        background: #DCFCE7 !important;
        color: #166534 !important;
      }

      &.cerrada {
        background: #F3F4F6 !important;
        color: var(--color-text-sec) !important;
      }
    }

    @keyframes pulse {
      0%, 100% { opacity: 1; }
      50% { opacity: 0.5; }
    }

    @media (max-width: 600px) {
      .kpi-card {
        padding: 12px;
      }
      
      .kpi-icon {
        width: 36px;
        height: 36px;
        
        mat-icon {
          font-size: 18px;
          width: 18px;
          height: 18px;
        }
      }

      .kpi-value {
        font-size: 1.15rem;
      }
    }
  `]
})
export class KpiCard {
  @Input() titulo = '';
  @Input() valor = 0;
  @Input() subvalor = '';
  @Input() icono = 'analytics';
  @Input() variacion?: number;
  @Input() color: 'blue' | 'green' | 'orange' | 'red' = 'blue';
  @Input() formato = '';
  @Input() clickeable = false;
  @Input() tipoAlerta = ''; // 'error'
  @Input() estadoCaja = ''; // 'abierta' | 'cerrada'

  get iconBg(): string {
    const colors: Record<string, string> = {
      blue: 'linear-gradient(135deg, #2F81F7 0%, #58A6FF 100%)',
      green: 'linear-gradient(135deg, #3FB950 0%, #56D364 100%)',
      orange: 'linear-gradient(135deg, #D29922 0%, #E3B341 100%)',
      red: 'linear-gradient(135deg, #F85149 0%, #FF6B61 100%)'
    };
    return colors[this.color];
  }

  get formattedValue(): string {
    return this.valor.toLocaleString('es-BO');
  }

  onClick() {
    if (this.clickeable) {
      // Evento click
    }
  }
}