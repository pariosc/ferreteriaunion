import { Component, OnInit } from '@angular/core';
import { CommonModule } from '@angular/common';
import { FormsModule } from '@angular/forms';
import { MatButtonModule } from '@angular/material/button';
import { MatInputModule } from '@angular/material/input';
import { MatIconModule } from '@angular/material/icon';
import { MatSnackBar, MatSnackBarModule } from '@angular/material/snack-bar';
import { MatDialog, MatDialogModule } from '@angular/material/dialog';
import { finalize } from 'rxjs/operators';
import { SuperadminService } from '../../services/superadmin.service';
import { getErrorMessage } from '../../utils/http-error';
import { TempPasswordDialog } from '../usuarios/temp-password-dialog';

@Component({
  selector: 'app-seg-recuperacion',
  standalone: true,
  imports: [CommonModule, FormsModule, MatButtonModule, MatInputModule, MatIconModule, MatSnackBarModule, MatDialogModule],
  template: `
    <article class="card">
      <h2>Recuperación de Acceso</h2>
      <p class="muted">Genera una contraseña temporal para un usuario que perdió acceso a su cuenta. Deberá cambiarla en su próximo inicio de sesión.</p>
      <div class="form-row" style="gap: 16px;">
        <mat-form-field appearance="outline">
          <mat-label>Nombre de usuario</mat-label>
          <input matInput [(ngModel)]="username" placeholder="username" (keyup.enter)="recuperar()">
        </mat-form-field>
      </div>
      <div style="margin-top: 24px;">
        <button mat-raised-button color="primary" (click)="recuperar()" [disabled]="loading">Generar contraseña temporal</button>
        <button mat-stroked-button (click)="username = ''" [disabled]="loading">Cancelar</button>
      </div>
    </article>
  `
})
export class SegRecuperacion implements OnInit {
  username = '';
  loading = false;

  constructor(private superadmin: SuperadminService, private snack: MatSnackBar, private dialog: MatDialog) {}

  ngOnInit() {}

  recuperar() {
    const username = this.username.trim();
    if (!username) {
      this.snack.open('Ingrese el nombre de usuario', 'Cerrar', { duration: 3000 });
      return;
    }
    this.loading = true;
    this.superadmin.recuperarAcceso(username).pipe(finalize(() => this.loading = false)).subscribe({
      next: (data) => {
        this.dialog.open(TempPasswordDialog, {
          width: '480px',
          data: { title: 'Contraseña temporal generada', username: data.username, password: data.temp_password },
        });
        this.username = '';
      },
      error: (e) => {
        this.snack.open(getErrorMessage(e, 'Error en recuperación'), 'Cerrar', { duration: 3000 });
      }
    });
  }
}
