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

  constructor(private authService: AuthService, private router: Router) {}

  clearError() {
    if (this.error) this.error = '';
  }

  onLogin(event: Event) {
    event.preventDefault();
    this.loading = true;
    this.error = '';

    this.authService.login(this.username, this.password).subscribe({
      next: (res) => {
        if (res.debe_cambiar_password) {
          this.router.navigate(['/cambiar-password']);
        } else {
          this.router.navigate([this.authService.getDefaultRoute()]);
        }
        this.loading = false;
      },
      error: (err) => {
        this.loading = false;
        this.error = getErrorMessage(err, 'Credenciales incorrectas');
      }
    });
  }
}
