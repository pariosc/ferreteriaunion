import { Component, ElementRef, Inject, ViewChild } from '@angular/core';
import { CommonModule } from '@angular/common';
import { MAT_DIALOG_DATA, MatDialogModule, MatDialogRef } from '@angular/material/dialog';
import { MatButtonModule } from '@angular/material/button';
import { MatIconModule } from '@angular/material/icon';
import { MatSnackBar, MatSnackBarModule } from '@angular/material/snack-bar';

export interface TempPasswordDialogData {
  title: string;
  username?: string;
  password: string;
}

@Component({
  selector: 'app-temp-password-dialog',
  standalone: true,
  imports: [CommonModule, MatDialogModule, MatButtonModule, MatIconModule, MatSnackBarModule],
  template: `
    <h2 mat-dialog-title>{{ data.title }}</h2>
    <mat-dialog-content>
      <p class="hint" *ngIf="data.username">Usuario: <strong>{{ data.username }}</strong></p>
      <p class="hint">Copia esta contraseña temporal y envíala al usuario. Debe cambiarla al ingresar.</p>

      <div class="password-box">
        <input #passwordInput class="password-input" readonly [value]="data.password" (focus)="selectPassword()">
        <button mat-raised-button color="primary" type="button" (click)="copyPassword()">
          <mat-icon>content_copy</mat-icon>
          Copiar
        </button>
      </div>
    </mat-dialog-content>
    <mat-dialog-actions align="end">
      <button mat-button mat-dialog-close>Cerrar</button>
    </mat-dialog-actions>
  `,
  styles: [`
    .hint { margin: 0 0 12px; color: var(--fu-text-secondary, #B8B9BA); font-size: 0.92rem; }
    .hint strong { color: var(--fu-text-primary, #F7F7F6); }
    .password-box { display: flex; align-items: center; gap: 10px; margin-top: 14px; }
    .password-input {
      flex: 1; min-width: 220px;
      border: 1px solid var(--fu-border, #34383C); border-radius: 8px;
      padding: 10px 12px;
      font-family: 'Courier New', monospace; font-size: 1rem; font-weight: 700; letter-spacing: .5px;
      color: var(--fu-primary, #FD7B41);
      background: var(--fu-surface-1, #2B2E31);
      outline: none;
    }
    button mat-icon { margin-right: 6px; }
    @media (max-width: 560px) { .password-box { flex-direction: column; align-items: stretch; } .password-input { min-width: 0; width: 100%; } }
  `]
})
export class TempPasswordDialog {
  @ViewChild('passwordInput') passwordInput?: ElementRef<HTMLInputElement>;

  constructor(
    @Inject(MAT_DIALOG_DATA) public data: TempPasswordDialogData,
    private dialogRef: MatDialogRef<TempPasswordDialog>,
    private snackBar: MatSnackBar
  ) {}

  selectPassword() {
    this.passwordInput?.nativeElement.select();
  }

  async copyPassword() {
    try {
      await navigator.clipboard.writeText(this.data.password);
      this.snackBar.open('Contraseña copiada', 'Cerrar', { duration: 2000 });
    } catch {
      this.selectPassword();
      this.snackBar.open('No se pudo copiar automáticamente. Usa Ctrl+C.', 'Cerrar', { duration: 4000 });
    }
  }
}
