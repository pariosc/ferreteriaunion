import { Component, Inject, signal } from '@angular/core';
import { CommonModule } from '@angular/common';
import { FormsModule } from '@angular/forms';
import { MAT_DIALOG_DATA, MatDialogModule, MatDialogRef } from '@angular/material/dialog';
import { MatButtonModule } from '@angular/material/button';
import { MatIconModule } from '@angular/material/icon';

export interface InputDialogData {
  title?: string;
  message?: string;
  label?: string;
  placeholder?: string;
  initialValue?: string;
  confirmText?: string;
  cancelText?: string;
  required?: boolean;
  rows?: number;
  inputType?: string;
  tone?: 'default' | 'danger';
  icon?: string;
}

@Component({
  selector: 'app-input-dialog',
  standalone: true,
  imports: [CommonModule, FormsModule, MatDialogModule, MatButtonModule, MatIconModule],
  template: `
    <h2 mat-dialog-title class="dialog-title" [class.danger]="data.tone === 'danger'">
      <mat-icon>{{ data.icon || (data.tone === 'danger' ? 'warning' : 'edit_note') }}</mat-icon>
      {{ data.title || 'Registrar información' }}
    </h2>
    <mat-dialog-content class="dialog-content">
      <p class="dialog-message" *ngIf="data.message">{{ data.message }}</p>
      <label>{{ data.label || 'Detalle' }}</label>
      <input
        *ngIf="(data.rows || 1) <= 1"
        [(ngModel)]="value"
        [type]="data.inputType || 'text'"
        [placeholder]="data.placeholder || ''"
        cdkFocusInitial>
      <textarea
        *ngIf="(data.rows || 1) > 1"
        [(ngModel)]="value"
        [rows]="data.rows || 4"
        [placeholder]="data.placeholder || ''"
        cdkFocusInitial></textarea>
    </mat-dialog-content>
    <mat-dialog-actions align="end">
      <button mat-button type="button" (click)="close(null)">{{ data.cancelText || 'Cancelar' }}</button>
      <button mat-raised-button [color]="data.tone === 'danger' ? 'warn' : 'primary'" type="button" [disabled]="data.required && !value().trim()" (click)="close(value().trim())">
        {{ data.confirmText || 'Aceptar' }}
      </button>
    </mat-dialog-actions>
  `,
  styles: [`
    .dialog-title { display:flex; align-items:center; gap:8px; color:#111827; }
    .dialog-title.danger { color:#b91c1c; }
    .dialog-content { display:grid; gap:10px; min-width:min(520px, 82vw); }
    .dialog-message { margin:0; color:#4B5563; white-space:pre-line; line-height:1.45; }
    label { font-weight:800; color:#374151; font-size:.85rem; }
    input, textarea { width:100%; box-sizing:border-box; border:1px solid #D1D5DB; border-radius:14px; padding:12px 14px; font:inherit; color:#111827; background:#F9FAFB; }
    textarea { resize:vertical; min-height:110px; }
    input:focus, textarea:focus { outline:2px solid #2563EB; outline-offset:2px; background:#fff; }
  `],
})
export class InputDialog {
  value = signal('');

  constructor(
    private dialogRef: MatDialogRef<InputDialog, string | null>,
    @Inject(MAT_DIALOG_DATA) public data: InputDialogData,
  ) {
    this.value.set(data.initialValue || '');
  }

  close(result: string | null) {
    this.dialogRef.close(result);
  }
}
