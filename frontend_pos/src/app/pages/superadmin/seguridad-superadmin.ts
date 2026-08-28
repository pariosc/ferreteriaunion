import { Component } from '@angular/core';
import { CommonModule } from '@angular/common';

import { SegSesiones } from './seg-sesiones';
import { SegDispositivos } from './seg-dispositivos';
import { SegConfiguracion } from './seg-configuracion';
import { SegRecuperacion } from './seg-recuperacion';

@Component({ selector: 'app-seguridad-superadmin', standalone: true, imports: [CommonModule, SegSesiones, SegDispositivos, SegConfiguracion, SegRecuperacion], template: `
  <section class="sa-page"><header class="sa-header"><div><h1>Seguridad</h1><p class="sub">Sesiones, dispositivos, whitelist, 2FA y recuperación de acceso.</p></div></header>
  <div class="sa-stack">
    <app-seg-sesiones></app-seg-sesiones>
    <app-seg-dispositivos></app-seg-dispositivos>
    <div class="grid-2"><app-seg-configuracion></app-seg-configuracion><app-seg-recuperacion></app-seg-recuperacion></div>
  </div>
  </section>
  `,
  styles: [`.sa-stack { display: flex; flex-direction: column; gap: 16px; }`]
})
export class SeguridadSuperadmin {}
