import { Component } from '@angular/core';
import { CommonModule } from '@angular/common';
import { MatIconModule } from '@angular/material/icon';
import { MatButtonModule } from '@angular/material/button';
import { RouterLink } from '@angular/router';
import { AuthService } from '../../services/auth.service';

@Component({
  selector: 'app-acceso-denegado',
  standalone: true,
  imports: [CommonModule, MatIconModule, MatButtonModule, RouterLink],
  template: `
    <div class="denied-container">
      <div class="denied-card">
        <div class="denied-icon">
          <mat-icon>block</mat-icon>
        </div>
        <h1 class="denied-title">Acceso Denegado</h1>
        <p class="denied-message">
          No tienes permisos para acceder a esta página.
        </p>
        <button mat-raised-button color="primary" [routerLink]="homeLink">
          <mat-icon>home</mat-icon>
          Volver al Dashboard
        </button>
      </div>
    </div>
  `,
  styles: [`
    .denied-container {
      display: flex;
      justify-content: center;
      align-items: center;
      min-height: 60vh;
      padding: 20px;
    }
    .denied-card {
      text-align: center;
      max-width: 400px;
      padding: 40px;
    }
    .denied-icon {
      margin-bottom: 20px;
    }
    .denied-icon mat-icon {
      font-size: 64px;
      width: 64px;
      height: 64px;
      color: #f44336;
    }
    .denied-title {
      font-size: 32px;
      font-weight: 500;
      margin-bottom: 16px;
      color: #333;
    }
    .denied-message {
      font-size: 16px;
      color: #666;
      margin-bottom: 32px;
    }
    button {
      min-width: 200px;
    }
  `]
})
export class AccesoDenegado {
  constructor(private authService: AuthService) {}

  get homeLink(): string {
    return this.authService.getDefaultRoute();
  }
}
