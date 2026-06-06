import { Component, Input } from '@angular/core';
import { CommonModule } from '@angular/common';

@Component({
  selector: 'app-skeleton',
  standalone: true,
  imports: [CommonModule],
  template: `
    <div class="skeleton" [style.width]="width" [style.height]="height" [style.border-radius]="radius"></div>
  `,
  styles: [`
    .skeleton {
      background: linear-gradient(
        90deg,
        var(--bg-surface-hover) 25%,
        var(--border) 50%,
        var(--bg-surface-hover) 75%
      );
      background-size: 200% 100%;
      animation: shimmer 1.5s infinite linear;
    }

    @keyframes shimmer {
      0% {
        background-position: 200% 0;
      }
      100% {
        background-position: -200% 0;
      }
    }
  `]
})
export class Skeleton {
  @Input() width = '100%';
  @Input() height = '20px';
  @Input() radius = '8px';
}

@Component({
  selector: 'app-skeleton-card',
  standalone: true,
  imports: [CommonModule, Skeleton],
  template: `
    <div class="skeleton-card">
      <app-skeleton height="180px" radius="16px"></app-skeleton>
      <div class="skeleton-content">
        <app-skeleton width="60%" height="16px"></app-skeleton>
        <app-skeleton width="40%" height="12px"></app-skeleton>
      </div>
    </div>
  `,
  styles: [`
    .skeleton-card {
      padding: 16px;
      background: var(--bg-surface);
      border-radius: 16px;
      border: 1px solid var(--border);
    }
    .skeleton-content {
      display: flex;
      flex-direction: column;
      gap: 8px;
      margin-top: 12px;
    }
  `]
})
export class SkeletonCard {}

@Component({
  selector: 'app-skeleton-table',
  standalone: true,
  imports: [CommonModule, Skeleton],
  template: `
    <div class="skeleton-table">
      <div class="skeleton-header">
        <app-skeleton *ngFor="let col of columns" [width]="col" height="16px"></app-skeleton>
      </div>
      <div class="skeleton-row" *ngFor="let row of [1,2,3,4,5]">
        <app-skeleton *ngFor="let col of columns" [width]="col" height="14px"></app-skeleton>
      </div>
    </div>
  `,
  styles: [`
    .skeleton-table {
      padding: 16px;
    }
    .skeleton-header {
      display: flex;
      gap: 16px;
      margin-bottom: 16px;
    }
    .skeleton-row {
      display: flex;
      gap: 16px;
      margin-bottom: 12px;
    }
  `]
})
export class SkeletonTable {
  @Input() columns: string[] = ['20%', '25%', '20%', '15%', '20%'];
}