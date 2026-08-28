import { Component } from '@angular/core';
import { CommonModule } from '@angular/common';
import { Router } from '@angular/router';
import { MatCardModule } from '@angular/material/card';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatInputModule } from '@angular/material/input';
import { MatIconModule } from '@angular/material/icon';
import { MatButtonModule } from '@angular/material/button';
import { MatCheckboxModule } from '@angular/material/checkbox';
import { MatProgressSpinnerModule } from '@angular/material/progress-spinner';
import { FormsModule } from '@angular/forms';
import { AuthService } from '../../services/auth.service';
import { getErrorMessage } from '../../utils/http-error';

@Component({
  selector: 'app-login',
  standalone: true,
  imports: [
    CommonModule, MatCardModule, MatFormFieldModule, MatInputModule, MatIconModule,
    MatButtonModule, MatCheckboxModule, MatProgressSpinnerModule, FormsModule
  ],
  templateUrl: './login.html',
  styleUrl: './login.scss'
})
export class Login {
  username = '';
  password = '';
  hidePassword = true;
  loading = false;
  error = '';
  recordar = false;
  requiere2fa = false;
  totpCodigo = '';

  constructor(private authService: AuthService, private router: Router) {
    const recordado = localStorage.getItem('username');
    if (recordado) {
      this.username = recordado;
      this.recordar = true;
    }
  }

  clearError() {
    if (this.error) this.error = '';
  }

  onLogin(event: Event) {
    event.preventDefault();
    this.loading = true;
    this.error = '';

    this.authService.login(this.username, this.password, this.requiere2fa ? this.totpCodigo : undefined).subscribe({
      next: (res) => {
        this.loading = false;
        if (res.requiere_2fa) {
          this.requiere2fa = true;
          this.totpCodigo = '';
          return;
        }
        if (this.recordar) {
          localStorage.setItem('username', this.username);
        } else {
          localStorage.removeItem('username');
        }
        if (res.debe_cambiar_password) {
          this.router.navigate(['/cambiar-password']);
        } else {
          this.router.navigateByUrl(this.authService.getDefaultRoute(res.userRole));
        }
      },
      error: (err) => {
        this.loading = false;
        this.error = getErrorMessage(err, this.requiere2fa ? 'Código de verificación inválido' : 'Credenciales incorrectas');
      }
    });
  }

  volverAlPassword() {
    this.requiere2fa = false;
    this.totpCodigo = '';
    this.error = '';
  }
}
