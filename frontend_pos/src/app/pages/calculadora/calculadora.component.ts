import { Component, inject, signal, computed, effect } from '@angular/core';
import { CommonModule } from '@angular/common';
import { FormsModule } from '@angular/forms';
import { HttpClient } from '@angular/common/http';
import { MatIconModule } from '@angular/material/icon';
import { MatButtonModule } from '@angular/material/button';
import { MatSnackBar, MatSnackBarModule } from '@angular/material/snack-bar';
import { MatSelectModule } from '@angular/material/select';
import { MatTooltipModule } from '@angular/material/tooltip';
import { CalculadoraService, ConsumoBaseResponse, CuadreResponse, CuadreProductoRow } from '../../services/calculadora.service';
import { InventarioService, Producto, Almacen, Categoria } from '../../services/inventario.service';
import { SucursalesService, Sucursal } from '../../services/sucursales.service';
import { ReportingService } from '../../services/reporting.service';
import { AuthService } from '../../services/auth.service';
import { FilterPersistenceService } from '../../services/filter-persistence.service';
import { getErrorMessage } from '../../utils/http-error';

interface ItemConsumo {
  id: string;
  producto_id: string;
  producto_nombre: string;
  producto_codigo: string;
  cantidad: number;
  unidad: string;
  equivalencia_litros: number;
  stock_actual: number;
}

function toLocalYMD(d: Date): string {
  const y = d.getFullYear();
  const m = String(d.getMonth() + 1).padStart(2, '0');
  const dy = String(d.getDate()).padStart(2, '0');
  return `${y}-${m}-${dy}`;
}

@Component({
  selector: 'app-calculadora',
  standalone: true,
  imports: [
    CommonModule, FormsModule, MatIconModule, MatButtonModule,
    MatSnackBarModule, MatSelectModule, MatTooltipModule,
  ],
  templateUrl: './calculadora.component.html',
  styleUrls: ['./calculadora.component.scss']
})
export class CalculadoraComponent {
  private calculadoraService = inject(CalculadoraService);
  private inventarioService = inject(InventarioService);
  private sucursalesService = inject(SucursalesService);
  private reportingService = inject(ReportingService);
  private snackBar = inject(MatSnackBar);
  private http = inject(HttpClient);
  public authService = inject(AuthService);
  private filterPersistence = inject(FilterPersistenceService);

  canUsarCalculadora(): boolean {
    return this.authService.canAccess(['operaciones', 'inventario', 'calculadora']);
  }

  activeTab = signal(0);

  productos = signal<Producto[]>([]);
  almacenes = signal<Almacen[]>([]);
  categorias = signal<Categoria[]>([]);
  sucursales = signal<Sucursal[]>([]);
  stockData = signal<any[]>([]);

  consumoAlmacen = signal<string>('');
  consumoNota = signal<string>('');
  consumoItems = signal<ItemConsumo[]>([]);
  consumosRecientes = signal<ConsumoBaseResponse[]>([]);
  enviandoConsumo = signal(false);

  cuadreDesde = signal<string>(toLocalYMD(new Date()));
  cuadreHasta = signal<string>(toLocalYMD(new Date()));
  cuadreSucursal = signal<string>('');
  cuadreAlmacen = signal<string>('');
  cuadreCategorias = signal<string[]>([]);
  cuadreData = signal<CuadreResponse | null>(null);
  cargandoCuadre = signal(false);
  conteoFisico: { [producto_id: string]: number | undefined } = {};

  readonly UNIDADES = [
    { value: 'galon', label: 'Galón (3.6 L)' },
    { value: '0.9l', label: '0.9 L (1/4 galón)' },
    { value: '240ml', label: '240 ml' },
  ];

  constructor() {
    this.restoreFilters();
    this.inventarioService.getProductos().subscribe(d => this.productos.set(d));
    this.inventarioService.getAlmacenes().subscribe(d => this.almacenes.set(d));
    this.inventarioService.getCategorias().subscribe(d => this.categorias.set(d));
    this.sucursalesService.getSucursales().subscribe(d => this.sucursales.set(d));
    this.inventarioService.getStock().subscribe(d => this.stockData.set(d));
    setTimeout(() => {
      this.cargarConsumosRecientes();
      this.cargarCuadre();
    }, 500);

    effect(() => {
      this.filterPersistence.save('calculadora', {
        activeTab: this.activeTab(),
        consumoAlmacen: this.consumoAlmacen(),
        cuadreDesde: this.cuadreDesde(),
        cuadreHasta: this.cuadreHasta(),
        cuadreSucursal: this.cuadreSucursal(),
        cuadreAlmacen: this.cuadreAlmacen(),
        cuadreCategorias: this.cuadreCategorias(),
      });
    });
  }

  private restoreFilters() {
    const saved = this.filterPersistence.restore('calculadora');
    if (!saved) return;
    this.activeTab.set(saved['activeTab'] ?? 0);
    this.consumoAlmacen.set(saved['consumoAlmacen'] ?? '');
    this.cuadreDesde.set(saved['cuadreDesde'] ?? toLocalYMD(new Date()));
    this.cuadreHasta.set(saved['cuadreHasta'] ?? toLocalYMD(new Date()));
    this.cuadreSucursal.set(saved['cuadreSucursal'] ?? '');
    this.cuadreAlmacen.set(saved['cuadreAlmacen'] ?? '');
    this.cuadreCategorias.set(saved['cuadreCategorias'] ?? []);
  }

  get productosBases(): Producto[] {
    return this.productos().filter(p => p.controlar_stock !== false && p.esta_activo !== false);
  }

  get almacenesDisponibles(): Almacen[] {
    return this.almacenes();
  }

  get categoriasBases(): Categoria[] {
    return this.categorias().filter(c => {
      const n = (c.nombre || '').toLowerCase();
      return n.includes('base') || n.includes('barniz') || n.includes('pintura')
        || n.includes('esmalte') || n.includes('thinner') || n.includes('masilla')
        || n.includes('laca') || n.includes('fondo');
    });
  }

  get maxLitros(): number {
    const data = this.cuadreData();
    if (!data || data.serie_diaria.length === 0) return 1;
    return Math.max(
      ...data.serie_diaria.map(d => d.preparados_litros),
      ...data.serie_diaria.map(d => d.consumo_litros),
      0.1
    );
  }

  trackByItemId(_index: number, item: ItemConsumo) { return item.id; }
  trackByConsumoId(_index: number, c: ConsumoBaseResponse) { return c.id; }
  trackByProductoId(_index: number, p: CuadreProductoRow) { return p.producto_id; }

  private genId(): string {
    if (typeof crypto !== 'undefined' && crypto.randomUUID) {
      return crypto.randomUUID();
    }
    return `it-${Date.now()}-${Math.random().toString(36).slice(2)}`;
  }

  // ── Tab 1 lógica ──

  agregarItemConsumo() {
    this.consumoItems.update(items => [...items, {
      id: this.genId(),
      producto_id: '',
      producto_nombre: '',
      producto_codigo: '',
      cantidad: 1,
      unidad: '0.9l',
      equivalencia_litros: 1,
      stock_actual: 0,
    }]);
  }

  quitarItemConsumo(id: string) {
    this.consumoItems.update(items => items.filter(i => i.id !== id));
  }

  onProductoCambio(item: ItemConsumo) {
    const p = this.productos().find(pr => pr.id === item.producto_id);
    if (p) {
      item.producto_nombre = p.nombre;
      item.producto_codigo = p.codigo;
      item.equivalencia_litros = p.equivalencia_litros || 1;
      const sd = this.stockData();
      const s = sd.find((st: any) => st.producto_id === p.id && st.almacen_id === this.consumoAlmacen());
      item.stock_actual = s ? s.cantidad : 0;
    }
  }

  getLitrosConsumo(item: ItemConsumo): number {
    const factores: { [key: string]: number } = { galon: 3.6, '0.9l': 0.9, '240ml': 0.240 };
    return item.cantidad * (factores[item.unidad] || 1);
  }

  getCantidadProducto(item: ItemConsumo): number {
    const litros = this.getLitrosConsumo(item);
    return item.equivalencia_litros > 0 ? litros / item.equivalencia_litros : 0;
  }

  enviarConsumo() {
    const almacenId = this.consumoAlmacen();
    if (!almacenId) { this.snackBar.open('Selecciona un almacén', 'Cerrar', { duration: 3000 }); return; }
    const items = this.consumoItems();
    if (items.length === 0) { this.snackBar.open('Agrega al menos una base', 'Cerrar', { duration: 3000 }); return; }

    const invalids = items.filter(i => !i.producto_id || i.cantidad <= 0);
    if (invalids.length > 0) { this.snackBar.open('Completa todos los campos', 'Cerrar', { duration: 3000 }); return; }

    this.enviandoConsumo.set(true);
    const payload = {
      almacen_id: almacenId,
      items: items.map(i => ({
        producto_id: i.producto_id,
        cantidad_ingresada: i.cantidad,
        unidad_ingreso: i.unidad,
      })),
      nota: this.consumoNota() || undefined,
    };

    this.calculadoraService.registrarConsumo(payload).subscribe({
      next: (res) => {
        this.enviandoConsumo.set(false);
        const msg = res.fallidos > 0
          ? `${res.exitosos} bases registradas, ${res.fallidos} errores. ${res.mensajes.join('; ')}`
          : `${res.exitosos} bases pasadas a máquina correctamente`;
        this.snackBar.open(msg, 'Cerrar', { duration: 5000 });
        if (res.exitosos > 0) {
          this.consumoItems.set([]);
          this.cargarConsumosRecientes();
          this.inventarioService.getStock().subscribe(d => this.stockData.set(d));
        }
      },
      error: (err) => {
        this.enviandoConsumo.set(false);
        this.snackBar.open(getErrorMessage(err), 'Cerrar', { duration: 5000 });
      },
    });
  }

  cargarConsumosRecientes() {
    const alm = this.consumoAlmacen();
    const hoy = toLocalYMD(new Date());
    this.calculadoraService.listarConsumos({
      almacen_id: alm || undefined,
      desde: hoy,
      hasta: hoy,
      limit: 50,
    }).subscribe({
      next: d => this.consumosRecientes.set(d),
      error: () => {},
    });
  }

  anularConsumo(c: ConsumoBaseResponse) {
    const motivo = prompt('Motivo de anulación:');
    if (!motivo) return;
    this.calculadoraService.anularConsumo(c.id, motivo).subscribe({
      next: () => {
        this.snackBar.open('Consumo anulado correctamente', 'Cerrar', { duration: 3000 });
        this.cargarConsumosRecientes();
        this.inventarioService.getStock().subscribe(d => this.stockData.set(d));
      },
      error: (err) => this.snackBar.open(getErrorMessage(err), 'Cerrar', { duration: 5000 }),
    });
  }

  onTabChange(tab: number) {
    this.activeTab.set(tab);
    if (tab === 0) this.cargarConsumosRecientes();
    if (tab === 1) this.cargarCuadre();
  }

  // ── Tab 2 lógica ──

  cargarCuadre() {
    this.cargandoCuadre.set(true);
    const params: any = {
      desde: this.cuadreDesde(),
      hasta: this.cuadreHasta(),
    };
    const sid = this.cuadreSucursal();
    const aid = this.cuadreAlmacen();
    if (sid) params.sucursal_id = sid;
    if (aid) params.almacen_id = aid;
    if (this.cuadreCategorias().length) params.categoria_ids = this.cuadreCategorias();

    this.calculadoraService.obtenerCuadre(params).subscribe({
      next: (d) => {
        this.cuadreData.set(d);
        this.cargandoCuadre.set(false);
        this.conteoFisico = {};
        d.productos.forEach(p => {
          this.conteoFisico[p.producto_id] = p.stock_sistema;
        });
      },
      error: (err) => {
        this.cargandoCuadre.set(false);
        this.snackBar.open(getErrorMessage(err), 'Cerrar', { duration: 5000 });
      },
    });
  }

  getDiferenciaFisicoSistema(): number {
    const data = this.cuadreData();
    if (!data) return 0;
    let diff = 0;
    data.productos.forEach(p => {
      const fisico = this.conteoFisico[p.producto_id] ?? p.stock_sistema;
      diff += (fisico - p.stock_sistema);
    });
    return diff;
  }

  getDiferenciaLitrosFisicoSistema(): number {
    const data = this.cuadreData();
    if (!data) return 0;
    let diff = 0;
    data.productos.forEach(p => {
      const fisico = this.conteoFisico[p.producto_id] ?? p.stock_sistema;
      if (p.stock_sistema > 0) {
        const litrosPorUnidad = p.stock_sistema_litros / p.stock_sistema;
        diff += (fisico - p.stock_sistema) * litrosPorUnidad;
      }
    });
    return diff;
  }

  exportarCuadreExcel() {
    const data = this.cuadreData();
    if (!data) return;
    const rows = data.productos.map(p => {
      const fisico = this.conteoFisico[p.producto_id] ?? p.stock_sistema;
      return {
        codigo: p.producto_codigo || '',
        producto: p.producto_nombre,
        stock_sistema: p.stock_sistema,
        stock_sistema_litros: p.stock_sistema_litros,
        pasado_maquina: p.pasado_maquina,
        pasado_maquina_litros: p.pasado_maquina_litros,
        conteo_fisico: fisico,
        diferencia: fisico - p.stock_sistema,
      };
    });

    this.reportingService.generarExcel(
      { title: 'Cuadre de Bases', subtitle: `${this.cuadreDesde()} - ${this.cuadreHasta()}` },
      [
        { key: 'codigo', header: 'Código' },
        { key: 'producto', header: 'Producto' },
        { key: 'stock_sistema', header: 'Stock Sistema' },
        { key: 'stock_sistema_litros', header: 'Stock (L)' },
        { key: 'pasado_maquina', header: 'Pasado Máquina' },
        { key: 'pasado_maquina_litros', header: 'P. Máquina (L)' },
        { key: 'conteo_fisico', header: 'Conteo Físico' },
        { key: 'diferencia', header: 'Diferencia' },
      ],
      rows,
      `cuadre_bases_${this.cuadreDesde()}_${this.cuadreHasta()}.xlsx`
    );
  }

  formatearLitros(l: number): string {
    if (Math.abs(l) >= 100) return l.toFixed(1);
    if (Math.abs(l) >= 10) return l.toFixed(2);
    return l.toFixed(3);
  }

  getPorcentajeDiferencia(valor: number, total: number): number {
    if (total <= 0) return 0;
    return Math.min(Math.abs(valor) / total * 100, 100);
  }
}
