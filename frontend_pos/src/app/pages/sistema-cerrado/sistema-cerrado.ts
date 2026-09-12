import { Component } from '@angular/core';
import { Router } from '@angular/router';
import { MatIconModule } from '@angular/material/icon';

@Component({
  selector: 'app-sistema-cerrado',
  standalone: true,
  imports: [MatIconModule],
  template: `
    <main class="closed-page">
      <section class="closed-card">
        <div class="closed-icon"><mat-icon>power_settings_new</mat-icon></div>
        <span class="eyebrow">ACCESO TEMPORALMENTE CERRADO</span>
        <h1>El sistema está apagado para vendedores</h1>
        <p>Un administrador cerró temporalmente las operaciones. Tu sesión se cerró de forma segura.</p>
        <div class="notice">
          <mat-icon>admin_panel_settings</mat-icon>
          <span>Los administradores todavía pueden ingresar para volver a habilitar el sistema.</span>
        </div>
        <button type="button" (click)="volverAlIngreso()">
          <mat-icon>login</mat-icon>
          Volver al ingreso
        </button>
      </section>
    </main>
  `,
  styles: [`
    :host { display: block; min-height: 100vh; }
    .closed-page {
      min-height: 100vh;
      display: grid;
      place-items: center;
      padding: 24px;
      color: var(--fu-text-primary);
      background:
        radial-gradient(circle at 50% 18%, rgba(253,123,65,.16), transparent 28rem),
        var(--fu-bg-deep);
    }
    .closed-card {
      width: min(520px, 100%);
      padding: 36px;
      text-align: center;
      background: var(--fu-surface-3);
      border: 1px solid var(--fu-border);
      border-radius: var(--fu-radius-xl);
      box-shadow: var(--fu-shadow-md);
    }
    .closed-icon {
      width: 76px;
      height: 76px;
      margin: 0 auto 18px;
      display: grid;
      place-items: center;
      color: var(--fu-danger);
      background: var(--fu-danger-soft);
      border: 1px solid rgba(239,83,80,.32);
      border-radius: 24px;
    }
    .closed-icon mat-icon { width: 38px; height: 38px; font-size: 38px; }
    .eyebrow { color: var(--fu-primary); font-size: .72rem; font-weight: 900; letter-spacing: .12em; }
    h1 { margin: 9px 0 10px; font-size: clamp(1.45rem, 4vw, 2rem); line-height: 1.18; }
    p { margin: 0; color: var(--fu-text-secondary); line-height: 1.55; }
    .notice {
      display: flex;
      align-items: center;
      gap: 10px;
      margin: 24px 0;
      padding: 13px 14px;
      text-align: left;
      color: var(--fu-text-secondary);
      background: var(--fu-surface-2);
      border: 1px solid var(--fu-border);
      border-radius: var(--fu-radius-lg);
      font-size: .86rem;
    }
    .notice mat-icon { flex: 0 0 auto; color: var(--fu-primary); }
    button {
      min-height: 44px;
      padding: 0 18px;
      display: inline-flex;
      align-items: center;
      justify-content: center;
      gap: 8px;
      border: 1px solid rgba(253,123,65,.5);
      border-radius: var(--fu-radius-md);
      background: linear-gradient(135deg, var(--fu-primary), var(--fu-primary-hover));
      color: #17100c;
      font: inherit;
      font-weight: 900;
      cursor: pointer;
      box-shadow: 0 12px 28px rgba(253,123,65,.18);
    }
    @media (max-width: 560px) { .closed-card { padding: 28px 20px; } button { width: 100%; } }
  `],
})
export class SistemaCerrado {
  constructor(private router: Router) {}

  volverAlIngreso(): void {
    this.router.navigate(['/login']);
  }
}
