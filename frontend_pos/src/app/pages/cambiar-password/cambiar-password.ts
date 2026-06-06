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
    .change-password-container {
      display: flex;
      justify-content: center;
      align-items: center;
      min-height: 100vh;
      background: #f5f5f5;
    }
    .change-password-card {
      width: 100%;
      max-width: 400px;
      padding: 24px;
      background: #ffffff;
      color: #000000;
    }
    mat-card-header {
      margin-bottom: 16px;
    }
    mat-card-title {
      display: flex;
      align-items: center;
      gap: 8px;
      color: #333333;
    }
    mat-card-subtitle {
      color: #666666;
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
      color: #f44336;
      font-size: 12px;
      margin-top: 4px;
    }
    ::ng-deep .mat-mdc-form-field {
      background-color: #ffffff !important;
    }
    ::ng-deep .mat-mdc-text-field-wrapper {
      background-color: #ffffff !important;
    }
    ::ng-deep .mat-mdc-form-field-flex {
      background-color: #ffffff !important;
    }
    ::ng-deep .mdc-text-field--outlined .mdc-notched-outline__leading,
    ::ng-deep .mdc-text-field--outlined .mdc-notched-outline__notch,
    ::ng-deep .mdc-text-field--outlined .mdc-notched-outline__trailing {
      border-color: #cccccc !important;
    }
    ::ng-deep .mat-mdc-form-field-label {
      color: #666666 !important;
    }
    ::ng-deep .mdc-text-field--focused .mdc-notched-outline__leading,
    ::ng-deep .mdc-text-field--focused .mdc-notched-outline__notch,
    ::ng-deep .mdc-text-field--focused .mdc-notched-outline__trailing {
      border-color: #1976d2 !important;
    }
    ::ng-deep input.mat-mdc-input-element {
      color: #000000 !important;
    }
    ::ng-deep .mat-mdc-form-field-icon-button {
      color: #666666;
    }
    ::ng-deep .mat-mdc-button.mat-primary {
      background-color: #1976d2 !important;
      color: #ffffff !important;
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
