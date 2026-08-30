import { Component } from '@angular/core';
import { CommonModule } from '@angular/common';
import { Router } from '@angular/router';
import { MatCardModule } from '@angular/material/card';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatInputModule } from '@angular/material/input';
import { MatIconModule } from '@angular/material/icon';
import { MatButtonModule } from '@angular/material/button';
import { MatSnackBar, MatSnackBarModule } from '@angular/material/snack-bar';
import { FormsModule, ReactiveFormsModule, FormBuilder, FormGroup, Validators } from '@angular/forms';
import { AuthService } from '../../services/auth.service';
import { getErrorMessage } from '../../utils/http-error';

@Component({
  selector: 'app-cambiar-password',
  standalone: true,
  imports: [
    CommonModule, MatCardModule, MatFormFieldModule, MatInputModule, MatIconModule,
    MatButtonModule, FormsModule, ReactiveFormsModule, MatSnackBarModule
  ],
  template: `
    <div class="change-password-container">
      <mat-card class="change-password-card">
        <mat-card-header>
          <mat-card-title>
            <mat-icon>lock</mat-icon>
            Cambio de Contraseña Obligatorio
          </mat-card-title>
          <mat-card-subtitle>
            Debe cambiar su contraseña antes de continuar
          </mat-card-subtitle>
        </mat-card-header>
        
        <mat-card-content>
          <form [formGroup]="form" class="password-form">
            <mat-form-field appearance="outline" class="full-width">
              <mat-label>Nueva contraseña</mat-label>
              <input matInput [type]="hidePassword ? 'password' : 'text'" formControlName="password" required>
              <button mat-icon-button matSuffix (click)="hidePassword = !hidePassword" type="button">
                <mat-icon>{{ hidePassword ? 'visibility_off' : 'visibility' }}</mat-icon>
              </button>
              <mat-error *ngIf="form.get('password')?.hasError('required')">
                La contraseña es requerida
              </mat-error>
              <mat-error *ngIf="form.get('password')?.hasError('minlength')">
                Mínimo 4 caracteres
              </mat-error>
            </mat-form-field>

            <mat-form-field appearance="outline" class="full-width">
              <mat-label>Confirmar contraseña</mat-label>
              <input matInput [type]="hidePassword ? 'password' : 'text'" formControlName="confirmPassword" required>
              <button mat-icon-button matSuffix (click)="hidePassword = !hidePassword" type="button">
                <mat-icon>{{ hidePassword ? 'visibility_off' : 'visibility' }}</mat-icon>
              </button>
              <mat-error *ngIf="form.get('confirmPassword')?.hasError('required')">
                Debe confirmar la contraseña
              </mat-error>
            </mat-form-field>

            <div class="error-message" *ngIf="form.errors?.['passwordMismatch'] && form.get('confirmPassword')?.touched">
              Las contraseñas no coinciden
            </div>
          </form>
        </mat-card-content>

        <mat-card-actions align="end">
          <button mat-raised-button color="primary" [disabled]="!form.valid" (click)="onSubmit()">
            Cambiar Contraseña
          </button>
        </mat-card-actions>
      </mat-card>
    </div>
  `,
  styles: [`
    :host {
      --cp-surface: var(--fu-surface-2, #23262A);
      --cp-border: var(--fu-border, #34383C);
      --cp-text: var(--fu-text-primary, #F7F7F6);
      --cp-muted: var(--fu-text-muted, #8D9093);
      --cp-primary: var(--fu-primary, #FD7B41);
      --cp-danger: var(--fu-danger, #EF5350);
    }
    .change-password-container {
      display: flex;
      justify-content: center;
      align-items: center;
      min-height: 100vh;
      background: var(--fu-bg, #14171A);
      padding: 24px;
    }
    .change-password-card {
      width: 100%;
      max-width: 420px;
      padding: 24px;
      background: var(--cp-surface) !important;
      color: var(--cp-text);
      border: 1px solid var(--cp-border);
      border-radius: 14px;
    }
    mat-card-header {
      margin-bottom: 16px;
    }
    mat-card-title {
      display: flex;
      align-items: center;
      gap: 8px;
      color: var(--cp-text);
    }
    mat-card-title mat-icon { color: var(--cp-primary); }
    mat-card-subtitle {
      color: var(--cp-muted);
    }
    .password-form {
      display: flex;
      flex-direction: column;
      gap: 8px;
    }
    .full-width {
      width: 100%;
    }
    .error-message {
      color: var(--cp-danger);
      font-size: 12px;
      margin-top: 4px;
    }
  `]
})
export class CambiarPassword {
  form: FormGroup;
  hidePassword = true;

  constructor(
    private fb: FormBuilder,
    private authService: AuthService,
    private router: Router,
    private snackBar: MatSnackBar
  ) {
    this.form = this.fb.group({
      password: ['', [Validators.required, Validators.minLength(4)]],
      confirmPassword: ['', [Validators.required]]
    }, { validators: this.passwordMatchValidator });
  }

  passwordMatchValidator(form: FormGroup) {
    const password = form.get('password');
    const confirmPassword = form.get('confirmPassword');
    if (password && confirmPassword && password.value !== confirmPassword.value) {
      return { passwordMismatch: true };
    }
    return null;
  }

  onSubmit() {
    if (this.form.valid) {
      const newPassword = this.form.get('password')?.value;
      this.authService.changePassword(newPassword).subscribe({
        next: () => {
          this.snackBar.open('Contraseña cambiada correctamente', 'Cerrar', { duration: 4000 });
          this.router.navigate([this.authService.getDefaultRoute()]);
        },
        error: (err) => {
          this.snackBar.open(getErrorMessage(err, 'Error al cambiar la contraseña'), 'Cerrar', { duration: 4000 });
        }
      });
    }
  }
}
