import { CommonModule } from '@angular/common';
import { Component, OnDestroy, OnInit, computed, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { MatIconModule } from '@angular/material/icon';
import { MatSnackBar, MatSnackBarModule } from '@angular/material/snack-bar';
import { Subscription } from 'rxjs';

import { getErrorMessage } from '../../utils/http-error';
import { AuthService } from '../../services/auth.service';
import { Nota, NotaEstado, NotaPayload, NotaPrioridad, NotaReferencias, NotasService } from '../../services/notas.service';
import { Usuario, UsuariosService } from '../../services/usuarios.service';
import { WebSocketService } from '../../services/websocket.service';
import { coincideTodosLosTerminos, normalizarTexto } from '../../utils/normalizar-texto';

type NotaFiltro = 'todas' | NotaEstado | 'vencidas' | 'archivadas';

@Component({
  selector: 'app-notas',
  standalone: true,
  imports: [CommonModule, FormsModule, MatIconModule, MatSnackBarModule],
  templateUrl: './notas.component.html',
  styleUrl: './notas.component.scss',
})
export class NotasComponent implements OnInit, OnDestroy {
  private readonly notasService = inject(NotasService);
  private readonly usuariosService = inject(UsuariosService);
  private readonly auth = inject(AuthService);
  private readonly ws = inject(WebSocketService);
  private readonly snack = inject(MatSnackBar);
  private wsSubs: Subscription[] = [];

  notas = signal<Nota[]>([]);
  usuarios = signal<Usuario[]>([]);
  referencias = signal<NotaReferencias>({ clientes: [], proveedores: [], productos: [] });
  loading = signal(false);
  loadingSave = signal(false);
  error = signal('');
  filtro = signal<NotaFiltro>('todas');
  busqueda = signal('');
  showEditor = signal(false);
  editando = signal<Nota | null>(null);

  readonly referenciaTipos = [{ id: 'cliente', label: 'Cliente' }, { id: 'proveedor', label: 'Proveedor' }, { id: 'producto', label: 'Producto' }, { id: 'otro', label: 'Otro' }];
  readonly categorias = [
    { id: 'general', label: 'General' }, { id: 'pendientes', label: 'Pendientes' },
    { id: 'proveedores', label: 'Proveedores' }, { id: 'clientes', label: 'Clientes' },
    { id: 'compras', label: 'Compras' }, { id: 'inventario', label: 'Inventario' },
    { id: 'recordatorios', label: 'Recordatorios' },
  ];
  readonly prioridades: { id: NotaPrioridad; label: string }[] = [
    { id: 'baja', label: 'Baja' }, { id: 'media', label: 'Media' }, { id: 'alta', label: 'Alta' }, { id: 'urgente', label: 'Urgente' },
  ];

  form: NotaPayload & { fecha_limite_input: string } = this.formInicial();

  notasFiltradas = computed(() => {
    const q = normalizarTexto(this.busqueda().trim());
    const filtro = this.filtro();
    return this.notas().filter(n => {
      const matchesText = !q || coincideTodosLosTerminos(q, [n.titulo, n.contenido, n.categoria, n.responsable_nombre]);
      const vencida = this.estaVencida(n);
      const matchesFilter = filtro === 'todas' ? !n.esta_archivada :
        filtro === 'archivadas' ? n.esta_archivada : filtro === 'vencidas' ? vencida : n.estado === filtro && !n.esta_archivada;
      return matchesText && matchesFilter;
    }).sort((a, b) => Number(b.esta_fijada) - Number(a.esta_fijada) || new Date(b.actualizado_en || 0).getTime() - new Date(a.actualizado_en || 0).getTime());
  });

  pendientes = computed(() => this.notas().filter(n => !n.esta_archivada && ['pendiente', 'en_progreso'].includes(n.estado)).length);
  vencidas = computed(() => this.notas().filter(n => this.estaVencida(n)).length);
  completadas = computed(() => this.notas().filter(n => n.estado === 'completada').length);
  esAdmin(): boolean { return this.auth.isAdmin() || this.auth.isSuperadmin(); }

  ngOnInit() {
    this.cargar();
    if (this.esAdmin()) this.usuariosService.getUsuarios().subscribe({ next: rows => this.usuarios.set((rows || []).filter(u => u.esta_activo !== false)), error: () => {} });
    this.notasService.referencias().subscribe({ next: rows => this.referencias.set(rows), error: () => {} });
    this.wsSubs = [
      this.ws.on('nota_creada').subscribe(() => this.cargar(true)),
      this.ws.on('nota_actualizada').subscribe(() => this.cargar(true)),
    ];
  }

  ngOnDestroy() { this.wsSubs.forEach(subscription => subscription.unsubscribe()); }

  cargar(silencioso = false) {
    if (!silencioso) this.loading.set(true);
    this.error.set('');
    this.notasService.listar({ archivadas: this.filtro() === 'archivadas', solo_vencidas: this.filtro() === 'vencidas' }).subscribe({
      next: result => { this.notas.set(result.notas || []); this.loading.set(false); },
      error: err => { this.loading.set(false); this.error.set(getErrorMessage(err, 'No se pudieron cargar las notas')); },
    });
  }

  seleccionarFiltro(filtro: NotaFiltro) { this.filtro.set(filtro); this.cargar(); }

  abrirNueva() { this.editando.set(null); this.form = this.formInicial(); this.showEditor.set(true); }

  editar(nota: Nota) {
    this.editando.set(nota);
    this.form = {
      titulo: nota.titulo, contenido: nota.contenido, tipo: nota.tipo, estado: nota.estado, prioridad: nota.prioridad,
      categoria: nota.categoria, referencia_tipo: nota.referencia_tipo, referencia_id: nota.referencia_id, referencia_nombre: nota.referencia_nombre, monto: nota.monto, monto_pagado: nota.monto_pagado, moneda: nota.moneda, condicion_pago: nota.condicion_pago, color: nota.color, es_compartida: nota.es_compartida, responsable_id: nota.responsable_id,
      fecha_limite: nota.fecha_limite, fecha_limite_input: this.fechaInput(nota.fecha_limite),
    };
    this.showEditor.set(true);
  }

  cerrarEditor() { if (!this.loadingSave()) this.showEditor.set(false); }

  guardar() {
    if (!this.form.titulo.trim()) { this.toast('El título es obligatorio', 'error'); return; }
    if (this.form.es_compartida && !this.esAdmin()) { this.toast('Sólo administración puede compartir notas', 'error'); return; }
    const payload: NotaPayload = { ...this.form, titulo: this.form.titulo.trim(), contenido: this.form.contenido.trim(), fecha_limite: this.form.fecha_limite_input ? `${this.form.fecha_limite_input}T23:59:59-04:00` : null, monto: this.form.condicion_pago === 'sin_pago' ? null : (Number(this.form.monto) || null), monto_pagado: this.form.condicion_pago === 'sin_pago' ? 0 : (Number(this.form.monto_pagado) || 0) };
    delete (payload as any).fecha_limite_input;
    this.loadingSave.set(true);
    const request = this.editando() ? this.notasService.actualizar(this.editando()!.id, payload) : this.notasService.crear(payload);
    request.subscribe({ next: () => { this.loadingSave.set(false); this.showEditor.set(false); this.cargar(); this.toast(this.editando() ? 'Nota actualizada' : 'Nota creada'); }, error: err => { this.loadingSave.set(false); this.toast(getErrorMessage(err, 'No se pudo guardar la nota'), 'error'); } });
  }

  cambiarEstado(nota: Nota, estado: NotaEstado) {
    this.notasService.cambiarEstado(nota.id, estado).subscribe({ next: updated => this.reemplazar(updated), error: err => this.toast(getErrorMessage(err, 'No se pudo cambiar el estado'), 'error') });
  }

  toggleFijada(nota: Nota) { this.notasService.actualizar(nota.id, { esta_fijada: !nota.esta_fijada }).subscribe({ next: updated => this.reemplazar(updated), error: err => this.toast(getErrorMessage(err, 'No se pudo fijar la nota'), 'error') }); }

  archivar(nota: Nota) { this.notasService.actualizar(nota.id, { esta_archivada: !nota.esta_archivada }).subscribe({ next: updated => this.reemplazar(updated), error: err => this.toast(getErrorMessage(err, 'No se pudo archivar la nota'), 'error') }); }

  eliminar(nota: Nota) {
    if (!confirm(`¿Eliminar la nota “${nota.titulo}”?`)) return;
    this.notasService.eliminar(nota.id).subscribe({ next: () => { this.notas.update(rows => rows.filter(row => row.id !== nota.id)); this.toast('Nota eliminada'); }, error: err => this.toast(getErrorMessage(err, 'No se pudo eliminar la nota'), 'error') });
  }

  estadoLabel(estado: NotaEstado): string {
    return ({ pendiente: 'Pendiente', en_progreso: 'En progreso', completada: 'Completada', cancelada: 'Cancelada' } as Record<string, string>)[estado] || estado;
  }

  accionCompletar(_nota: Nota): string { return 'Completar'; }
  referenciasActuales() { return this.form.referencia_tipo === 'cliente' ? this.referencias().clientes : this.form.referencia_tipo === 'proveedor' ? this.referencias().proveedores : this.form.referencia_tipo === 'producto' ? this.referencias().productos : []; }
  saldoForm(): number { return Math.max((Number(this.form.monto) || 0) - (Number(this.form.monto_pagado) || 0), 0); }
  categoriaLabel(categoria: string): string { return this.categorias.find(c => c.id === categoria)?.label || categoria; }
  prioridadLabel(prioridad: string): string { return this.prioridades.find(p => p.id === prioridad)?.label || prioridad; }
  estaVencida(nota: Nota): boolean { return !!nota.fecha_limite && nota.estado !== 'completada' && nota.estado !== 'cancelada' && new Date(nota.fecha_limite).getTime() < Date.now(); }
  trackById(_index: number, nota: Nota) { return nota.id; }

  private reemplazar(updated: Nota) { this.notas.update(rows => rows.map(n => n.id === updated.id ? updated : n)); }
  private formInicial(): NotaPayload & { fecha_limite_input: string } { return { titulo: '', contenido: '', tipo: 'informativa', estado: 'pendiente', prioridad: 'media', categoria: 'general', referencia_tipo: null, referencia_id: null, referencia_nombre: null, monto: null, monto_pagado: 0, moneda: 'BOB', condicion_pago: 'sin_pago', color: 'azul', es_compartida: false, responsable_id: null, fecha_limite: null, fecha_limite_input: '' }; }
  private fechaInput(value: string | null): string { if (!value) return ''; const parts = new Intl.DateTimeFormat('en-CA', { timeZone: 'America/La_Paz', year: 'numeric', month: '2-digit', day: '2-digit' }).formatToParts(new Date(value)); const get = (type: string) => parts.find(p => p.type === type)?.value || ''; return `${get('year')}-${get('month')}-${get('day')}`; }
  private toast(message: string, type: 'success' | 'error' = 'success') { this.snack.open(message, 'Cerrar', { duration: 3200, panelClass: type === 'error' ? 'snack-error' : 'snack-ok' }); }
}
