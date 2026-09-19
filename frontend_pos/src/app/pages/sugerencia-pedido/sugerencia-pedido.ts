import { Component, Input, OnInit, inject, signal, computed } from '@angular/core';
import { CommonModule } from '@angular/common';
import { FormsModule } from '@angular/forms';
import { MatIconModule } from '@angular/material/icon';
import { MatSnackBar, MatSnackBarModule } from '@angular/material/snack-bar';
import {
  InventarioService,
  SugerenciaPedidoItem,
} from '../../services/inventario.service';
import { ReportingService, DocHeader } from '../../services/reporting.service';
import { AuthService } from '../../services/auth.service';
import { getErrorMessage } from '../../utils/http-error';
import { AutoSelectDirective } from '../../directives/auto-select.directive';

interface ItemVista extends SugerenciaPedidoItem {
  cantidad: number;
}

interface GrupoVista {
  proveedor_id: string | null;
  proveedor_nombre: string;
  expandido: boolean;
  enviando: boolean;
  borradorCreadoId: string | null;
  items: ItemVista[];
}

const COLS = ['Producto', 'Cantidad'];

@Component({
  selector: 'app-sugerencia-pedido',
  standalone: true,
  imports: [CommonModule, FormsModule, MatIconModule, MatSnackBarModule, AutoSelectDirective],
  templateUrl: './sugerencia-pedido.html',
  styleUrl: './sugerencia-pedido.scss',
})
export class SugerenciaPedido implements OnInit {
  @Input() embedded = false;
  private inv = inject(InventarioService);
  private reporting = inject(ReportingService);
  private snack = inject(MatSnackBar);
  auth = inject(AuthService);

  almacenes = signal<{ id: string; nombre: string }[]>([]);
  almacenId = signal<string>('');
  factor = signal<number>(2);

  loading = signal(false);
  yaGenerado = signal(false);
  generadoEn = signal<string>('');
  grupos = signal<GrupoVista[]>([]);

  /** Proveedor elegido en el desplegable: '__todos__' o una clave de proveedor. */
  proveedorSel = signal<string>('__todos__');
  categoriaSel = signal<string>('__todas__');
  marcaSel = signal<string>('__todas__');

  private provKey(g: GrupoVista): string {
    return g.proveedor_id ?? '__sin__';
  }

  /** Opciones del desplegable: proveedores presentes en el resultado. */
  proveedoresDisponibles = computed(() =>
    this.grupos().map(g => ({
      key: this.provKey(g),
      nombre: g.proveedor_nombre,
      items: this.itemsConCantidad(g),
    })),
  );

  categoriasDisponibles = computed(() => {
    const opciones = new Map<string, string>();
    for (const grupo of this.grupos()) {
      for (const item of grupo.items) {
        opciones.set(item.categoria_id || '__sin__', item.categoria_nombre || 'Sin categoría');
      }
    }
    return Array.from(opciones, ([key, nombre]) => ({ key, nombre }))
      .sort((a, b) => a.nombre.localeCompare(b.nombre, 'es', { sensitivity: 'base' }));
  });

  marcasDisponibles = computed(() => Array.from(new Set(
    this.grupos().flatMap(grupo => grupo.items.map(item => item.marca?.trim() || '__sin__'))
  )).sort((a, b) => {
    if (a === '__sin__') return 1;
    if (b === '__sin__') return -1;
    return a.localeCompare(b, 'es', { sensitivity: 'base' });
  }));

  /** Grupos visibles según el proveedor elegido. */
  gruposVisibles = computed(() => {
    const sel = this.proveedorSel();
    return this.grupos().filter(g =>
      (sel === '__todos__' || this.provKey(g) === sel) && this.itemsVisibles(g).length > 0
    );
  });

  itemsVisibles(g: GrupoVista): ItemVista[] {
    const categoria = this.categoriaSel();
    const marca = this.marcaSel();
    return g.items.filter(item => {
      const coincideCategoria = categoria === '__todas__'
        || (categoria === '__sin__' ? !item.categoria_id : item.categoria_id === categoria);
      const coincideMarca = marca === '__todas__'
        || (marca === '__sin__' ? !item.marca : item.marca === marca);
      return coincideCategoria && coincideMarca;
    });
  }

  limpiarFiltrosResultado(): void {
    this.proveedorSel.set('__todos__');
    this.categoriaSel.set('__todas__');
    this.marcaSel.set('__todas__');
  }

  canEnviar(): boolean {
    return this.auth.canAccess(['operaciones']);
  }

  ngOnInit() {
    this.inv.getAlmacenes().subscribe({
      next: (d: any[]) => this.almacenes.set((d || []).map(a => ({ id: a.id, nombre: a.nombre }))),
      error: () => {},
    });
  }

  nombreAlmacen(): string {
    const id = this.almacenId();
    if (!id) return 'Todos los almacenes';
    return this.almacenes().find(a => a.id === id)?.nombre || '—';
  }

  generar() {
    const f = Number(this.factor()) || 2;
    if (f < 1) { this.toast('El factor debe ser al menos 1', 'error'); return; }
    this.loading.set(true);
    this.inv.getSugerenciaPedido({ almacenId: this.almacenId() || undefined, factor: f }).subscribe({
      next: res => {
        this.generadoEn.set(res.generado_en);
        const grupos: GrupoVista[] = res.grupos.map(g => ({
          proveedor_id: g.proveedor_id,
          proveedor_nombre: g.proveedor_nombre,
          expandido: true,
          enviando: false,
          borradorCreadoId: null,
          items: g.items.map(i => ({ ...i, cantidad: i.cantidad_sugerida })),
        }));
        this.grupos.set(grupos);
        // Conservar el proveedor elegido si sigue presente; si no, volver a "Todos".
        const claves = new Set(grupos.map(g => g.proveedor_id ?? '__sin__'));
        if (this.proveedorSel() !== '__todos__' && !claves.has(this.proveedorSel())) {
          this.proveedorSel.set('__todos__');
        }
        const categorias = new Set(grupos.flatMap(g => g.items.map(i => i.categoria_id || '__sin__')));
        if (this.categoriaSel() !== '__todas__' && !categorias.has(this.categoriaSel())) {
          this.categoriaSel.set('__todas__');
        }
        const marcas = new Set(grupos.flatMap(g => g.items.map(i => i.marca?.trim() || '__sin__')));
        if (this.marcaSel() !== '__todas__' && !marcas.has(this.marcaSel())) {
          this.marcaSel.set('__todas__');
        }
        this.yaGenerado.set(true);
        this.loading.set(false);
      },
      error: err => {
        this.loading.set(false);
        this.toast(getErrorMessage(err, 'Error al generar la sugerencia'), 'error');
      },
    });
  }

  subtotalItem(i: ItemVista): number {
    return (Number(i.cantidad) || 0) * (Number(i.precio_estimado) || 0);
  }

  totalGrupo(g: GrupoVista): number {
    return this.itemsVisibles(g).reduce((s, i) => s + this.subtotalItem(i), 0);
  }

  itemsConCantidad(g: GrupoVista): number {
    return this.itemsVisibles(g).filter(i => (Number(i.cantidad) || 0) > 0).length;
  }

  totalGeneral(): number {
    return this.gruposVisibles().reduce((s, g) => s + this.totalGrupo(g), 0);
  }

  // ─── Exportar ───
  private filasExport(g: GrupoVista): Record<string, any>[] {
    return this.itemsVisibles(g)
      .filter(i => (Number(i.cantidad) || 0) > 0)
      .map(i => ({
        'Producto': i.producto_nombre,
        'Cantidad': Number(i.cantidad),
      }));
  }

  private headerExport(g: GrupoVista): DocHeader {
    return {
      title: 'Sugerencia de pedido',
      subtitle: g.proveedor_nombre,
    };
  }

  private slug(s: string): string {
    const base = (s || 'proveedor').toLowerCase().replace(/[^a-z0-9]+/g, '_').replace(/^_+|_+$/g, '');
    return base || 'proveedor';
  }

  exportarExcel(g: GrupoVista) {
    const filas = this.filasExport(g);
    if (!filas.length) { this.toast('No hay ítems con cantidad para exportar', 'error'); return; }
    this.reporting.generarExcel(
      this.headerExport(g),
      COLS.map(h => ({ key: h, header: h })),
      filas,
      `pedido_${this.slug(g.proveedor_nombre)}.xlsx`,
    );
  }

  exportarPdf(g: GrupoVista) {
    const filas = this.filasExport(g);
    if (!filas.length) { this.toast('No hay ítems con cantidad para exportar', 'error'); return; }
    const widths: Record<string, number> = { 'Producto': 130, 'Cantidad': 45 };
    this.reporting.generarPdf(
      this.headerExport(g),
      COLS.map(h => ({ header: h, width: widths[h] || 20 })),
      filas,
      `pedido_${this.slug(g.proveedor_nombre)}.pdf`,
      'portrait',
    );
  }

  // ─── Enviar a Operaciones (borrador de entrada) ───
  enviarAOperaciones(g: GrupoVista) {
    if (!g.proveedor_id) {
      this.toast('Estos productos no tienen proveedor asignado. Asignáselo en Productos antes de enviar.', 'error');
      return;
    }
    const items = this.itemsVisibles(g)
      .filter(i => (Number(i.cantidad) || 0) > 0)
      .map(i => ({
        producto_id: i.producto_id,
        cantidad: Number(i.cantidad),
        cantidad_presentacion: Number(i.cantidad),
        precio_compra: Number(i.precio_estimado) || 0,
        precio_venta: 0,
      }));
    if (!items.length) { this.toast('No hay ítems con cantidad para enviar', 'error'); return; }

    g.enviando = true;
    this.grupos.set([...this.grupos()]);
    this.inv.createOperacionBorrador({
      tipo_operacion: 'entrada',
      titulo: `Pedido sugerido — ${g.proveedor_nombre}`,
      estado: 'borrador',
      payload: {
        proveedor_id: g.proveedor_id,
        actualizar_precios: false,
        crear_lote: true,
        observaciones: 'Generado desde Sugerencia de pedido',
        items,
      },
    }).subscribe({
      next: b => {
        g.enviando = false;
        g.borradorCreadoId = b.id;
        this.grupos.set([...this.grupos()]);
        this.toast(`Borrador de entrada creado para ${g.proveedor_nombre}. Revisalo en Operaciones.`, 'check_circle');
      },
      error: err => {
        g.enviando = false;
        this.grupos.set([...this.grupos()]);
        this.toast(getErrorMessage(err, 'Error al crear el borrador'), 'error');
      },
    });
  }

  toast(msg: string, icon = 'check_circle') {
    this.snack.open(msg, 'Cerrar', {
      duration: 3800,
      panelClass: icon === 'error' ? 'snack-error' : 'snack-ok',
    });
  }
}
