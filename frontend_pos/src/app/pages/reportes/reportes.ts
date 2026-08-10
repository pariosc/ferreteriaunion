import { Component, inject, signal } from '@angular/core';
import { CommonModule } from '@angular/common';
import { FormsModule } from '@angular/forms';
import { HttpClient, HttpParams } from '@angular/common/http';
import { finalize } from 'rxjs/operators';

import { MatCardModule } from '@angular/material/card';
import { MatIconModule } from '@angular/material/icon';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatSelectModule } from '@angular/material/select';
import { MatButtonModule } from '@angular/material/button';
import { MatTooltipModule } from '@angular/material/tooltip';
import { MatSnackBar, MatSnackBarModule } from '@angular/material/snack-bar';

import { InventarioService, Categoria, Producto } from '../../services/inventario.service';
import { SucursalesService, Sucursal, Almacen } from '../../services/sucursales.service';
import { ReportingService, DocHeader } from '../../services/reporting.service';
import { getErrorMessage } from '../../utils/http-error';
import { AutoSelectDirective } from '../../directives/auto-select.directive';

type ComparativoLitrosResp = {
  desde: string;
  hasta: string;
  resumen: {
    consumo_litros: number;
    salidas_litros: number;
    diferencia_litros: number;
    cobertura_pct: number;
  };
  consumo_por_categoria: { categoria_id: string; categoria_nombre: string; litros: number }[];
  salidas_por_categoria: { categoria_id: string; categoria_nombre: string; litros: number }[];
  consumo_top_productos: { producto_id: string; codigo?: string; nombre: string; litros: number }[];
  salidas_top_productos: { producto_id: string; codigo?: string; nombre: string; litros: number }[];
  serie_diaria: { fecha: string; consumo_litros: number; salidas_litros: number }[];
};

type ProductoClienteResp = {
  desde: string;
  hasta: string;
  productos: string[];
  rows: { cliente_id?: string; cliente_nombre: string; cliente_documento?: string; cantidad_total: number; litros_total: number }[];
};

type EntradasProveedorResp = {
  desde: string;
  hasta: string;
  resumen_total_bs: number;
  resumen_compras_count: number;
  por_proveedor: { proveedor_id: string; proveedor_nombre: string; compras_count: number; total_bs: number }[];
  top_productos: { proveedor_id: string; producto_id: string; producto_codigo?: string; producto_nombre: string; cantidad_total: number; total_bs: number }[];
};

type MargenProductoResp = {
  desde: string;
  hasta: string;
  rows: { producto_id: string; producto_codigo?: string; producto_nombre: string; cantidad_total: number; ventas_bs: number; costo_bs: number; ganancia_bs: number; margen_pct: number }[];
};

type TopClientesResp = {
  desde: string;
  hasta: string;
  rows: { cliente_id?: string; cliente_nombre: string; cliente_documento?: string; cliente_telefono?: string; ventas_count: number; total_bs: number; ticket_promedio_bs: number; ultima_compra?: string }[];
};

type TopProveedoresVentasResp = {
  desde: string;
  hasta: string;
  rows: { proveedor_id: string; proveedor_nombre: string; unidades_total: number; ventas_bs: number; ganancia_bs: number; margen_pct: number }[];
};

type VentasAnuladasResp = {
  desde: string;
  hasta: string;
  rows: { venta_id: string; numero_nota: number; creado_en: string; anulada_en?: string; cliente_nombre: string; vendedor_nombre: string; anulador_nombre?: string; motivo?: string; metodo_pago?: string; total_bs: number }[];
};

type ProductosSinRotacionResp = {
  desde: string;
  hasta: string;
  rows: { producto_id: string; producto_codigo?: string; producto_nombre: string; categoria_nombre?: string; proveedor_nombre?: string; stock_total: number; precio_venta: number; valor_stock_bs: number }[];
};

type ClientesInactivosResp = {
  desde: string;
  hasta: string;
  rows: { cliente_id: string; cliente_nombre: string; cliente_documento?: string; cliente_telefono?: string; ultima_compra?: string; dias_inactivo?: number; compras_historicas: number; total_historico_bs: number }[];
};

type VendedoresResp = {
  desde: string;
  hasta: string;
  rows: { vendedor_id: string; vendedor_nombre: string; tickets: number; ventas_bs: number; ganancia_bs: number; ticket_promedio_bs: number; margen_pct: number }[];
};

type DescuentosResp = {
  desde: string;
  hasta: string;
  rows: { venta_id: string; numero_nota: number; creado_en: string; cliente_nombre: string; vendedor_nombre: string; total_bs: number; descuento_bs: number; descuento_tipo?: string; metodo_pago?: string }[];
};

type RentabilidadCategoriasResp = {
  desde: string;
  hasta: string;
  rows: { categoria_id?: string; categoria_nombre: string; unidades_total: number; ventas_bs: number; costo_bs: number; ganancia_bs: number; margen_pct: number }[];
};

type StockCriticoResp = {
  rows: { producto_id: string; producto_codigo?: string; producto_nombre: string; categoria_nombre?: string; almacen_nombre: string; sucursal_nombre: string; stock: number; stock_minimo: number; faltante: number; estado: string }[];
};

type DevolucionesResp = {
  desde: string;
  hasta: string;
  rows: { devolucion_id: string; numero_nota: number; venta_numero_nota?: number; creado_en: string; cliente_nombre: string; usuario_nombre: string; motivo: string; tipo_reembolso?: string; total_bs: number }[];
};

type DeliveryReporteResp = {
  desde: string;
  hasta: string;
  rows: { estado_delivery: string; proformas_count: number; total_bs: number; monto_a_cobrar_bs: number; monto_cobrado_bs: number; convertidas_count: number }[];
};

type SolicitudesReporteResp = {
  desde: string;
  hasta: string;
  rows: { modulo: string; estado: string; prioridad: string; solicitudes_count: number; resueltas_count: number }[];
};

type MetodosPagoResp = {
  desde: string;
  hasta: string;
  rows: { metodo_pago: string; ventas_count: number; total_bs: number; ticket_promedio_bs: number }[];
};

@Component({
  selector: 'app-reportes',
  standalone: true,
  imports: [
    CommonModule,
    FormsModule,
    MatCardModule,
    MatIconModule,
    MatFormFieldModule,
    MatSelectModule,
    MatButtonModule,
    MatTooltipModule,
    MatSnackBarModule,
    AutoSelectDirective,
  ],
  templateUrl: './reportes.html',
  styleUrl: './reportes.scss',
})
export class Reportes {
  private http = inject(HttpClient);
  private snackBar = inject(MatSnackBar);
  private inv = inject(InventarioService);
  private sucSrv = inject(SucursalesService);
  private reporting = inject(ReportingService);

  categorias = signal<Categoria[]>([]);
  productos = signal<Producto[]>([]);
  sucursales = signal<Sucursal[]>([]);
  almacenes = signal<Almacen[]>([]);

  loading = signal(false);
  data = signal<ComparativoLitrosResp | null>(null);
  dataProductoCliente = signal<ProductoClienteResp | null>(null);
  dataEntradasProveedor = signal<EntradasProveedorResp | null>(null);
  dataMargenProducto = signal<MargenProductoResp | null>(null);
  dataTopClientes = signal<TopClientesResp | null>(null);
  dataTopProveedoresVentas = signal<TopProveedoresVentasResp | null>(null);
  dataVentasAnuladas = signal<VentasAnuladasResp | null>(null);
  dataProductosSinRotacion = signal<ProductosSinRotacionResp | null>(null);
  dataClientesInactivos = signal<ClientesInactivosResp | null>(null);
  dataVendedores = signal<VendedoresResp | null>(null);
  dataDescuentos = signal<DescuentosResp | null>(null);
  dataRentabilidadCategorias = signal<RentabilidadCategoriasResp | null>(null);
  dataStockCritico = signal<StockCriticoResp | null>(null);
  dataDevoluciones = signal<DevolucionesResp | null>(null);
  dataDelivery = signal<DeliveryReporteResp | null>(null);
  dataSolicitudes = signal<SolicitudesReporteResp | null>(null);
  dataMetodosPago = signal<MetodosPagoResp | null>(null);

  // filtros
  fechaInicioModel = '';
  fechaFinModel = '';

  selectedSucursal = signal<string>('');
  selectedAlmacen = signal<string>('');

  categoriasConsumo = signal<string[]>([]);
  categoriasSalidas = signal<string[]>([]);

  topN = signal(15);

  rangosRapidos = [
    { label: 'Hoy', tipo: 'today' },
    { label: 'Semana', tipo: 'week' },
    { label: 'Este mes', tipo: 'month' },
    { label: 'Mes anterior', tipo: 'prev_month' },
    { label: '30 dias', tipo: 'days_30' },
    { label: '90 dias', tipo: 'days_90' },
    { label: '180 dias', tipo: 'days_180' },
    { label: 'Año', tipo: 'year' },
  ];

  // reporte producto por cliente
  productosSeleccionados = signal<string[]>([]);
  margenCategoriaIds = signal<string[]>([]);

  constructor() {
    const today = new Date();
    const yyyy = today.getFullYear();
    const mm = String(today.getMonth() + 1).padStart(2, '0');
    const dd = String(today.getDate()).padStart(2, '0');
    this.fechaInicioModel = `${yyyy}-${mm}-01`;
    this.fechaFinModel = `${yyyy}-${mm}-${dd}`;

    this.inv.getCategorias().subscribe({
      next: (cats) => {
        const sorted = [...(cats || [])].sort((a, b) => (a.nombre || '').localeCompare(b.nombre || ''));
        this.categorias.set(sorted);

        const consumo = sorted.filter(c => c.tipo_uso === 'preparado').map(c => c.id);
        const salidas = sorted.filter(c => c.tipo_uso === 'base').map(c => c.id);
        if (consumo.length) this.categoriasConsumo.set(consumo);
        if (salidas.length) this.categoriasSalidas.set(salidas);
      },
      error: () => this.toast('Error cargando categorias', 'error'),
    });

    this.inv.getProductos().subscribe({
      next: (prods) => {
        const sorted = [...(prods || [])].sort((a, b) => (a.nombre || '').localeCompare(b.nombre || ''));
        this.productos.set(sorted);
        // sugerencia: auto-seleccionar thinner si existe
        const thinner = sorted.find(p => /thinner/i.test(p.nombre) || /thinner/i.test(p.codigo || ''));
        if (thinner) this.productosSeleccionados.set([thinner.id]);
      },
    });

    this.sucSrv.getSucursales(true).subscribe({
      next: (s) => this.sucursales.set(s || []),
    });
    this.sucSrv.getAlmacenes(true).subscribe({
      next: (a) => this.almacenes.set(a || []),
    });
  }

  onSucursalChange(id: string) {
    this.selectedSucursal.set(id);
    this.selectedAlmacen.set('');
  }

  aplicarRangoRapido(tipo: string) {
    const today = new Date();
    let inicio = new Date(today);
    let fin = new Date(today);

    if (tipo === 'week') {
      const day = today.getDay() || 7;
      inicio = new Date(today.getFullYear(), today.getMonth(), today.getDate() - day + 1);
    } else if (tipo === 'month') {
      inicio = new Date(today.getFullYear(), today.getMonth(), 1);
    } else if (tipo === 'prev_month') {
      inicio = new Date(today.getFullYear(), today.getMonth() - 1, 1);
      fin = new Date(today.getFullYear(), today.getMonth(), 0);
    } else if (tipo === 'days_30') {
      inicio = new Date(today.getFullYear(), today.getMonth(), today.getDate() - 30);
    } else if (tipo === 'days_90') {
      inicio = new Date(today.getFullYear(), today.getMonth(), today.getDate() - 90);
    } else if (tipo === 'days_180') {
      inicio = new Date(today.getFullYear(), today.getMonth(), today.getDate() - 180);
    } else if (tipo === 'year') {
      inicio = new Date(today.getFullYear(), 0, 1);
    }

    this.fechaInicioModel = this.formatDate(inicio);
    this.fechaFinModel = this.formatDate(fin);
  }

  onTopNChange(value: string | number) {
    const n = Number(value);
    this.topN.set(Number.isFinite(n) ? Math.max(1, Math.min(500, Math.trunc(n))) : 15);
  }

  get almacenesFiltrados(): Almacen[] {
    const sid = this.selectedSucursal();
    if (!sid) return this.almacenes();
    return this.almacenes().filter(a => a.sucursal_id === sid);
  }

  get categoriasPreparados(): Categoria[] {
    return this.categorias().filter(c => c.tipo_uso === 'preparado');
  }

  get categoriasBase(): Categoria[] {
    return this.categorias().filter(c => c.tipo_uso === 'base');
  }

  private formatDate(d: Date): string {
    const yyyy = d.getFullYear();
    const mm = String(d.getMonth() + 1).padStart(2, '0');
    const dd = String(d.getDate()).padStart(2, '0');
    return `${yyyy}-${mm}-${dd}`;
  }

  private buildScopedParams(topN = this.topN()): HttpParams {
    let params = new HttpParams()
      .set('desde', this.fechaInicioModel)
      .set('hasta', this.fechaFinModel)
      .set('top_n', String(topN));
    const sucursalId = this.selectedSucursal();
    const almacenId = this.selectedAlmacen();
    if (almacenId) params = params.set('almacen_id', almacenId);
    else if (sucursalId) params = params.set('sucursal_id', sucursalId);
    return params;
  }

  private validarFechas(): boolean {
    if (!this.fechaInicioModel || !this.fechaFinModel) {
      this.toast('Selecciona un rango de fechas', 'error');
      return false;
    }
    return true;
  }

  generar() {
    if (!this.fechaInicioModel || !this.fechaFinModel) {
      this.toast('Selecciona un rango de fechas', 'error');
      return;
    }
    if (this.categoriasConsumo().length === 0 || this.categoriasSalidas().length === 0) {
      this.toast('Selecciona categorias para Consumo y para Salidas', 'error');
      return;
    }

    let params = new HttpParams()
      .set('desde', this.fechaInicioModel)
      .set('hasta', this.fechaFinModel)
      .set('top_n', String(this.topN()));

    const sucursalId = this.selectedSucursal();
    const almacenId = this.selectedAlmacen();
    if (almacenId) params = params.set('almacen_id', almacenId);
    else if (sucursalId) params = params.set('sucursal_id', sucursalId);

    for (const id of this.categoriasConsumo()) params = params.append('categorias_consumo', id);
    for (const id of this.categoriasSalidas()) params = params.append('categorias_salidas', id);

    this.loading.set(true);
    this.http
      .get<ComparativoLitrosResp>('/reports/comparativo-litros', { params })
      .pipe(finalize(() => this.loading.set(false)))
      .subscribe({
        next: (d) => this.data.set(d),
        error: (err) => this.toast(getErrorMessage(err, 'Error generando reporte'), 'error'),
      });
  }

  generarProductoCliente() {
    if (!this.fechaInicioModel || !this.fechaFinModel) {
      this.toast('Selecciona un rango de fechas', 'error');
      return;
    }
    if (this.productosSeleccionados().length === 0) {
      this.toast('Selecciona al menos un producto', 'error');
      return;
    }

    let params = new HttpParams().set('desde', this.fechaInicioModel).set('hasta', this.fechaFinModel);
    const sucursalId = this.selectedSucursal();
    const almacenId = this.selectedAlmacen();
    if (almacenId) params = params.set('almacen_id', almacenId);
    else if (sucursalId) params = params.set('sucursal_id', sucursalId);
    for (const id of this.productosSeleccionados()) params = params.append('producto_ids', id);

    this.loading.set(true);
    this.http
      .get<ProductoClienteResp>('/reports/producto-por-cliente', { params })
      .pipe(finalize(() => this.loading.set(false)))
      .subscribe({
        next: (d) => this.dataProductoCliente.set(d),
        error: (err) => this.toast(getErrorMessage(err, 'Error generando reporte'), 'error'),
      });
  }

  imprimirProductoClientePdf() {
    const d = this.dataProductoCliente();
    if (!d) return;
    const header: DocHeader = {
      title: 'REPORTE MENSUAL POR CLIENTE (PRODUCTO)',
      subtitle: 'Saavedra Colors',
      filters: [
        { label: 'Desde', value: d.desde },
        { label: 'Hasta', value: d.hasta },
      ],
    };
    const columns = [
      { header: 'Cliente', width: 70 },
      { header: 'Documento (NIT/CI)', width: 45 },
      { header: 'Cantidad', width: 30 },
      { header: 'Litros', width: 30 },
    ];
    const data = d.rows.map(r => ({
      Cliente: r.cliente_nombre,
      'Documento (NIT/CI)': r.cliente_documento || '-',
      Cantidad: r.cantidad_total.toFixed(3),
      Litros: r.litros_total.toFixed(3),
    }));
    this.reporting.imprimirPdf(header, columns, data, `producto_por_cliente_${d.desde}_${d.hasta}.pdf`, 'portrait');
  }

  exportarProductoClienteExcel() {
    const d = this.dataProductoCliente();
    if (!d) return;
    const header: DocHeader = {
      title: 'Producto por Cliente',
      subtitle: 'Reporte mensual',
      filters: [
        { label: 'Desde', value: d.desde },
        { label: 'Hasta', value: d.hasta },
      ],
    };
    const columns = [
      { key: 'cliente', header: 'Cliente' },
      { key: 'doc', header: 'Documento (NIT/CI)' },
      { key: 'cantidad', header: 'Cantidad' },
      { key: 'litros', header: 'Litros' },
    ];
    const data = d.rows.map(r => ({
      cliente: r.cliente_nombre,
      doc: r.cliente_documento || '',
      cantidad: r.cantidad_total,
      litros: r.litros_total,
    }));
    this.reporting.generarExcel(header, columns, data, `producto_por_cliente_${d.desde}_${d.hasta}.xlsx`);
  }

  generarEntradasProveedor() {
    if (!this.fechaInicioModel || !this.fechaFinModel) {
      this.toast('Selecciona un rango de fechas', 'error');
      return;
    }
    let params = new HttpParams().set('desde', this.fechaInicioModel).set('hasta', this.fechaFinModel).set('top_n', '15');
    const sucursalId = this.selectedSucursal();
    const almacenId = this.selectedAlmacen();
    if (almacenId) params = params.set('almacen_id', almacenId);
    else if (sucursalId) params = params.set('sucursal_id', sucursalId);

    this.loading.set(true);
    this.http
      .get<EntradasProveedorResp>('/reports/compras-por-proveedor', { params })
      .pipe(finalize(() => this.loading.set(false)))
      .subscribe({
        next: (d) => this.dataEntradasProveedor.set(d),
        error: (err) => this.toast(getErrorMessage(err, 'Error generando reporte'), 'error'),
      });
  }

  imprimirEntradasProveedorPdf() {
    const d = this.dataEntradasProveedor();
    if (!d) return;
    const header: DocHeader = {
      title: 'ENTRADAS POR PROVEEDOR',
      subtitle: 'Saavedra Colors',
      filters: [
        { label: 'Desde', value: d.desde },
        { label: 'Hasta', value: d.hasta },
      ],
    };
    const columns = [
      { header: 'Proveedor', width: 70 },
      { header: '# Entradas', width: 25 },
      { header: 'Total (Bs)', width: 30 },
    ];
    const data = d.por_proveedor.map(r => ({
      Proveedor: r.proveedor_nombre,
      '# Entradas': String(r.compras_count),
      'Total (Bs)': r.total_bs.toFixed(2),
    }));
    this.reporting.imprimirPdf(header, columns, data, `entradas_proveedor_${d.desde}_${d.hasta}.pdf`, 'portrait');
  }

  exportarEntradasProveedorExcel() {
    const d = this.dataEntradasProveedor();
    if (!d) return;
    const header: DocHeader = {
      title: 'Entradas por Proveedor',
      subtitle: 'Reporte',
      filters: [
        { label: 'Desde', value: d.desde },
        { label: 'Hasta', value: d.hasta },
      ],
    };
    const columns = [
      { key: 'proveedor', header: 'Proveedor' },
      { key: 'compras', header: 'Entradas' },
      { key: 'total', header: 'Total (Bs)' },
    ];
    const data = d.por_proveedor.map(r => ({ proveedor: r.proveedor_nombre, compras: r.compras_count, total: r.total_bs }));
    this.reporting.generarExcel(header, columns, data, `entradas_proveedor_${d.desde}_${d.hasta}.xlsx`);
  }

  generarMargenProducto() {
    if (!this.fechaInicioModel || !this.fechaFinModel) {
      this.toast('Selecciona un rango de fechas', 'error');
      return;
    }
    let params = new HttpParams().set('desde', this.fechaInicioModel).set('hasta', this.fechaFinModel).set('top_n', '50');
    const sucursalId = this.selectedSucursal();
    const almacenId = this.selectedAlmacen();
    if (almacenId) params = params.set('almacen_id', almacenId);
    else if (sucursalId) params = params.set('sucursal_id', sucursalId);
    for (const id of this.margenCategoriaIds()) params = params.append('categoria_ids', id);

    this.loading.set(true);
    this.http
      .get<MargenProductoResp>('/reports/margen-por-producto', { params })
      .pipe(finalize(() => this.loading.set(false)))
      .subscribe({
        next: (d) => this.dataMargenProducto.set(d),
        error: (err) => this.toast(getErrorMessage(err, 'Error generando reporte'), 'error'),
      });
  }

  imprimirMargenProductoPdf() {
    const d = this.dataMargenProducto();
    if (!d) return;
    const header: DocHeader = {
      title: 'MARGEN POR PRODUCTO',
      subtitle: 'Saavedra Colors',
      filters: [
        { label: 'Desde', value: d.desde },
        { label: 'Hasta', value: d.hasta },
      ],
    };
    const columns = [
      { header: 'Producto', width: 70 },
      { header: 'Ventas (Bs)', width: 30 },
      { header: 'Ganancia (Bs)', width: 30 },
      { header: 'Margen %', width: 20 },
    ];
    const data = d.rows.map(r => ({
      Producto: `${r.producto_codigo ? r.producto_codigo + ' - ' : ''}${r.producto_nombre}`,
      'Ventas (Bs)': r.ventas_bs.toFixed(2),
      'Ganancia (Bs)': r.ganancia_bs.toFixed(2),
      'Margen %': r.margen_pct.toFixed(1),
    }));
    this.reporting.imprimirPdf(header, columns, data, `margen_producto_${d.desde}_${d.hasta}.pdf`, 'landscape');
  }

  exportarMargenProductoExcel() {
    const d = this.dataMargenProducto();
    if (!d) return;
    const header: DocHeader = {
      title: 'Margen por Producto',
      subtitle: 'Reporte',
      filters: [
        { label: 'Desde', value: d.desde },
        { label: 'Hasta', value: d.hasta },
      ],
    };
    const columns = [
      { key: 'codigo', header: 'Codigo' },
      { key: 'producto', header: 'Producto' },
      { key: 'cantidad', header: 'Cantidad' },
      { key: 'ventas', header: 'Ventas (Bs)' },
      { key: 'costo', header: 'Costo (Bs)' },
      { key: 'ganancia', header: 'Ganancia (Bs)' },
      { key: 'margen', header: 'Margen %' },
    ];
    const data = d.rows.map(r => ({
      codigo: r.producto_codigo || '',
      producto: r.producto_nombre,
      cantidad: r.cantidad_total,
      ventas: r.ventas_bs,
      costo: r.costo_bs,
      ganancia: r.ganancia_bs,
      margen: r.margen_pct,
    }));
    this.reporting.generarExcel(header, columns, data, `margen_producto_${d.desde}_${d.hasta}.xlsx`);
  }

  generarTopClientes() {
    if (!this.fechaInicioModel || !this.fechaFinModel) {
      this.toast('Selecciona un rango de fechas', 'error');
      return;
    }
    let params = new HttpParams()
      .set('desde', this.fechaInicioModel)
      .set('hasta', this.fechaFinModel)
      .set('top_n', String(this.topN()));
    const sucursalId = this.selectedSucursal();
    const almacenId = this.selectedAlmacen();
    if (almacenId) params = params.set('almacen_id', almacenId);
    else if (sucursalId) params = params.set('sucursal_id', sucursalId);

    this.loading.set(true);
    this.http
      .get<TopClientesResp>('/reports/top-clientes', { params })
      .pipe(finalize(() => this.loading.set(false)))
      .subscribe({
        next: (d) => this.dataTopClientes.set(d),
        error: (err) => this.toast(getErrorMessage(err, 'Error generando reporte'), 'error'),
      });
  }

  imprimirTopClientesPdf() {
    const d = this.dataTopClientes();
    if (!d) return;
    const header: DocHeader = {
      title: 'TOP CLIENTES POR VENTAS',
      subtitle: 'Saavedra Colors',
      filters: [
        { label: 'Desde', value: d.desde },
        { label: 'Hasta', value: d.hasta },
      ],
    };
    const columns = [
      { header: 'Cliente', width: 62 },
      { header: 'Documento', width: 28 },
      { header: '# Ventas', width: 22 },
      { header: 'Total (Bs)', width: 28 },
      { header: 'Ticket Prom.', width: 28 },
      { header: 'Ultima', width: 25 },
    ];
    const data = d.rows.map(r => ({
      Cliente: r.cliente_nombre,
      Documento: r.cliente_documento || '-',
      '# Ventas': String(r.ventas_count),
      'Total (Bs)': r.total_bs.toFixed(2),
      'Ticket Prom.': r.ticket_promedio_bs.toFixed(2),
      Ultima: r.ultima_compra || '-',
    }));
    this.reporting.imprimirPdf(header, columns, data, `top_clientes_${d.desde}_${d.hasta}.pdf`, 'landscape');
  }

  exportarTopClientesExcel() {
    const d = this.dataTopClientes();
    if (!d) return;
    const header: DocHeader = {
      title: 'Top Clientes por Ventas',
      subtitle: 'Reporte comercial',
      filters: [
        { label: 'Desde', value: d.desde },
        { label: 'Hasta', value: d.hasta },
      ],
    };
    const columns = [
      { key: 'cliente', header: 'Cliente' },
      { key: 'documento', header: 'Documento' },
      { key: 'telefono', header: 'Telefono' },
      { key: 'ventas', header: 'Ventas' },
      { key: 'total', header: 'Total (Bs)' },
      { key: 'ticket', header: 'Ticket promedio (Bs)' },
      { key: 'ultima', header: 'Ultima compra' },
    ];
    const data = d.rows.map(r => ({
      cliente: r.cliente_nombre,
      documento: r.cliente_documento || '',
      telefono: r.cliente_telefono || '',
      ventas: r.ventas_count,
      total: r.total_bs,
      ticket: r.ticket_promedio_bs,
      ultima: r.ultima_compra || '',
    }));
    this.reporting.generarExcel(header, columns, data, `top_clientes_${d.desde}_${d.hasta}.xlsx`);
  }

  generarTopProveedoresVentas() {
    if (!this.fechaInicioModel || !this.fechaFinModel) {
      this.toast('Selecciona un rango de fechas', 'error');
      return;
    }
    let params = new HttpParams()
      .set('desde', this.fechaInicioModel)
      .set('hasta', this.fechaFinModel)
      .set('top_n', String(this.topN()));
    const sucursalId = this.selectedSucursal();
    const almacenId = this.selectedAlmacen();
    if (almacenId) params = params.set('almacen_id', almacenId);
    else if (sucursalId) params = params.set('sucursal_id', sucursalId);

    this.loading.set(true);
    this.http
      .get<TopProveedoresVentasResp>('/reports/top-proveedores-ventas', { params })
      .pipe(finalize(() => this.loading.set(false)))
      .subscribe({
        next: (d) => this.dataTopProveedoresVentas.set(d),
        error: (err) => this.toast(getErrorMessage(err, 'Error generando reporte'), 'error'),
      });
  }

  imprimirTopProveedoresVentasPdf() {
    const d = this.dataTopProveedoresVentas();
    if (!d) return;
    const header: DocHeader = {
      title: 'TOP PROVEEDORES POR VENTAS',
      subtitle: 'Saavedra Colors',
      filters: [
        { label: 'Desde', value: d.desde },
        { label: 'Hasta', value: d.hasta },
      ],
    };
    const columns = [
      { header: 'Proveedor', width: 70 },
      { header: 'Unidades', width: 28 },
      { header: 'Ventas (Bs)', width: 32 },
      { header: 'Ganancia (Bs)', width: 32 },
      { header: 'Margen %', width: 24 },
    ];
    const data = d.rows.map(r => ({
      Proveedor: r.proveedor_nombre,
      Unidades: r.unidades_total.toFixed(3),
      'Ventas (Bs)': r.ventas_bs.toFixed(2),
      'Ganancia (Bs)': r.ganancia_bs.toFixed(2),
      'Margen %': r.margen_pct.toFixed(1),
    }));
    this.reporting.imprimirPdf(header, columns, data, `top_proveedores_ventas_${d.desde}_${d.hasta}.pdf`, 'landscape');
  }

  exportarTopProveedoresVentasExcel() {
    const d = this.dataTopProveedoresVentas();
    if (!d) return;
    const header: DocHeader = {
      title: 'Top Proveedores por Ventas',
      subtitle: 'Reporte comercial',
      filters: [
        { label: 'Desde', value: d.desde },
        { label: 'Hasta', value: d.hasta },
      ],
    };
    const columns = [
      { key: 'proveedor', header: 'Proveedor' },
      { key: 'unidades', header: 'Unidades' },
      { key: 'ventas', header: 'Ventas (Bs)' },
      { key: 'ganancia', header: 'Ganancia (Bs)' },
      { key: 'margen', header: 'Margen %' },
    ];
    const data = d.rows.map(r => ({
      proveedor: r.proveedor_nombre,
      unidades: r.unidades_total,
      ventas: r.ventas_bs,
      ganancia: r.ganancia_bs,
      margen: r.margen_pct,
    }));
    this.reporting.generarExcel(header, columns, data, `top_proveedores_ventas_${d.desde}_${d.hasta}.xlsx`);
  }

  generarVentasAnuladas() {
    if (!this.validarFechas()) return;
    this.loading.set(true);
    this.http.get<VentasAnuladasResp>('/reports/ventas-anuladas', { params: this.buildScopedParams(100) })
      .pipe(finalize(() => this.loading.set(false)))
      .subscribe({ next: d => this.dataVentasAnuladas.set(d), error: err => this.toast(getErrorMessage(err, 'Error generando reporte'), 'error') });
  }

  imprimirVentasAnuladasPdf() {
    const d = this.dataVentasAnuladas();
    if (!d) return;
    const header: DocHeader = { title: 'VENTAS ANULADAS', subtitle: 'Saavedra Colors', filters: [{ label: 'Desde', value: d.desde }, { label: 'Hasta', value: d.hasta }] };
    const columns = [{ header: 'Nota', width: 18 }, { header: 'Anulada', width: 26 }, { header: 'Cliente', width: 45 }, { header: 'Vendedor', width: 38 }, { header: 'Motivo', width: 55 }, { header: 'Total', width: 22 }];
    const data = d.rows.map(r => ({ Nota: String(r.numero_nota), Anulada: r.anulada_en || '-', Cliente: r.cliente_nombre, Vendedor: r.vendedor_nombre, Motivo: r.motivo || '-', Total: r.total_bs.toFixed(2) }));
    this.reporting.imprimirPdf(header, columns, data, `ventas_anuladas_${d.desde}_${d.hasta}.pdf`, 'landscape');
  }

  exportarVentasAnuladasExcel() {
    const d = this.dataVentasAnuladas();
    if (!d) return;
    const header: DocHeader = { title: 'Ventas anuladas', subtitle: 'Reporte', filters: [{ label: 'Desde', value: d.desde }, { label: 'Hasta', value: d.hasta }] };
    const columns = [{ key: 'nota', header: 'Nota' }, { key: 'fecha', header: 'Fecha venta' }, { key: 'anulada', header: 'Anulada' }, { key: 'cliente', header: 'Cliente' }, { key: 'vendedor', header: 'Vendedor' }, { key: 'anulador', header: 'Anulador' }, { key: 'motivo', header: 'Motivo' }, { key: 'total', header: 'Total (Bs)' }];
    const data = d.rows.map(r => ({ nota: r.numero_nota, fecha: r.creado_en, anulada: r.anulada_en || '', cliente: r.cliente_nombre, vendedor: r.vendedor_nombre, anulador: r.anulador_nombre || '', motivo: r.motivo || '', total: r.total_bs }));
    this.reporting.generarExcel(header, columns, data, `ventas_anuladas_${d.desde}_${d.hasta}.xlsx`);
  }

  generarProductosSinRotacion() {
    if (!this.validarFechas()) return;
    this.loading.set(true);
    this.http.get<ProductosSinRotacionResp>('/reports/productos-sin-rotacion', { params: this.buildScopedParams(100) })
      .pipe(finalize(() => this.loading.set(false)))
      .subscribe({ next: d => this.dataProductosSinRotacion.set(d), error: err => this.toast(getErrorMessage(err, 'Error generando reporte'), 'error') });
  }

  imprimirProductosSinRotacionPdf() {
    const d = this.dataProductosSinRotacion();
    if (!d) return;
    const header: DocHeader = { title: 'PRODUCTOS SIN ROTACION', subtitle: 'Saavedra Colors', filters: [{ label: 'Desde', value: d.desde }, { label: 'Hasta', value: d.hasta }] };
    const columns = [{ header: 'Producto', width: 72 }, { header: 'Categoria', width: 38 }, { header: 'Proveedor', width: 38 }, { header: 'Stock', width: 24 }, { header: 'Valor Stock', width: 28 }];
    const data = d.rows.map(r => ({ Producto: `${r.producto_codigo ? r.producto_codigo + ' - ' : ''}${r.producto_nombre}`, Categoria: r.categoria_nombre || '-', Proveedor: r.proveedor_nombre || '-', Stock: r.stock_total.toFixed(3), 'Valor Stock': r.valor_stock_bs.toFixed(2) }));
    this.reporting.imprimirPdf(header, columns, data, `productos_sin_rotacion_${d.desde}_${d.hasta}.pdf`, 'landscape');
  }

  exportarProductosSinRotacionExcel() {
    const d = this.dataProductosSinRotacion();
    if (!d) return;
    const header: DocHeader = { title: 'Productos sin rotacion', subtitle: 'Reporte', filters: [{ label: 'Desde', value: d.desde }, { label: 'Hasta', value: d.hasta }] };
    const columns = [{ key: 'codigo', header: 'Codigo' }, { key: 'producto', header: 'Producto' }, { key: 'categoria', header: 'Categoria' }, { key: 'proveedor', header: 'Proveedor' }, { key: 'stock', header: 'Stock' }, { key: 'precio', header: 'Precio venta' }, { key: 'valor', header: 'Valor stock' }];
    const data = d.rows.map(r => ({ codigo: r.producto_codigo || '', producto: r.producto_nombre, categoria: r.categoria_nombre || '', proveedor: r.proveedor_nombre || '', stock: r.stock_total, precio: r.precio_venta, valor: r.valor_stock_bs }));
    this.reporting.generarExcel(header, columns, data, `productos_sin_rotacion_${d.desde}_${d.hasta}.xlsx`);
  }

  generarClientesInactivos() {
    if (!this.validarFechas()) return;
    this.loading.set(true);
    this.http.get<ClientesInactivosResp>('/reports/clientes-inactivos', { params: this.buildScopedParams(100) })
      .pipe(finalize(() => this.loading.set(false)))
      .subscribe({ next: d => this.dataClientesInactivos.set(d), error: err => this.toast(getErrorMessage(err, 'Error generando reporte'), 'error') });
  }

  imprimirClientesInactivosPdf() {
    const d = this.dataClientesInactivos();
    if (!d) return;
    const header: DocHeader = { title: 'CLIENTES INACTIVOS', subtitle: 'Saavedra Colors', filters: [{ label: 'Desde', value: d.desde }, { label: 'Hasta', value: d.hasta }] };
    const columns = [{ header: 'Cliente', width: 65 }, { header: 'Documento', width: 30 }, { header: 'Telefono', width: 30 }, { header: 'Ultima compra', width: 30 }, { header: 'Dias', width: 18 }, { header: 'Hist. Bs', width: 28 }];
    const data = d.rows.map(r => ({ Cliente: r.cliente_nombre, Documento: r.cliente_documento || '-', Telefono: r.cliente_telefono || '-', 'Ultima compra': r.ultima_compra || '-', Dias: String(r.dias_inactivo ?? '-'), 'Hist. Bs': r.total_historico_bs.toFixed(2) }));
    this.reporting.imprimirPdf(header, columns, data, `clientes_inactivos_${d.desde}_${d.hasta}.pdf`, 'landscape');
  }

  exportarClientesInactivosExcel() {
    const d = this.dataClientesInactivos();
    if (!d) return;
    const header: DocHeader = { title: 'Clientes inactivos', subtitle: 'Reporte', filters: [{ label: 'Desde', value: d.desde }, { label: 'Hasta', value: d.hasta }] };
    const columns = [{ key: 'cliente', header: 'Cliente' }, { key: 'documento', header: 'Documento' }, { key: 'telefono', header: 'Telefono' }, { key: 'ultima', header: 'Ultima compra' }, { key: 'dias', header: 'Dias inactivo' }, { key: 'compras', header: 'Compras historicas' }, { key: 'total', header: 'Total historico (Bs)' }];
    const data = d.rows.map(r => ({ cliente: r.cliente_nombre, documento: r.cliente_documento || '', telefono: r.cliente_telefono || '', ultima: r.ultima_compra || '', dias: r.dias_inactivo ?? '', compras: r.compras_historicas, total: r.total_historico_bs }));
    this.reporting.generarExcel(header, columns, data, `clientes_inactivos_${d.desde}_${d.hasta}.xlsx`);
  }

  generarVendedores() {
    if (!this.validarFechas()) return;
    this.loading.set(true);
    this.http.get<VendedoresResp>('/reports/vendedores', { params: this.buildScopedParams(50) })
      .pipe(finalize(() => this.loading.set(false)))
      .subscribe({ next: d => this.dataVendedores.set(d), error: err => this.toast(getErrorMessage(err, 'Error generando reporte'), 'error') });
  }

  imprimirVendedoresPdf() {
    const d = this.dataVendedores();
    if (!d) return;
    const header: DocHeader = { title: 'RENDIMIENTO DE VENDEDORES', subtitle: 'Saavedra Colors', filters: [{ label: 'Desde', value: d.desde }, { label: 'Hasta', value: d.hasta }] };
    const columns = [{ header: 'Vendedor', width: 65 }, { header: 'Tickets', width: 22 }, { header: 'Ventas', width: 30 }, { header: 'Ganancia', width: 30 }, { header: 'Ticket Prom.', width: 28 }, { header: 'Margen', width: 22 }];
    const data = d.rows.map(r => ({ Vendedor: r.vendedor_nombre, Tickets: String(r.tickets), Ventas: r.ventas_bs.toFixed(2), Ganancia: r.ganancia_bs.toFixed(2), 'Ticket Prom.': r.ticket_promedio_bs.toFixed(2), Margen: `${r.margen_pct.toFixed(1)}%` }));
    this.reporting.imprimirPdf(header, columns, data, `vendedores_${d.desde}_${d.hasta}.pdf`, 'landscape');
  }

  exportarVendedoresExcel() {
    const d = this.dataVendedores();
    if (!d) return;
    const header: DocHeader = { title: 'Rendimiento de vendedores', subtitle: 'Reporte', filters: [{ label: 'Desde', value: d.desde }, { label: 'Hasta', value: d.hasta }] };
    const columns = [{ key: 'vendedor', header: 'Vendedor' }, { key: 'tickets', header: 'Tickets' }, { key: 'ventas', header: 'Ventas' }, { key: 'ganancia', header: 'Ganancia' }, { key: 'ticket', header: 'Ticket promedio' }, { key: 'margen', header: 'Margen %' }];
    const data = d.rows.map(r => ({ vendedor: r.vendedor_nombre, tickets: r.tickets, ventas: r.ventas_bs, ganancia: r.ganancia_bs, ticket: r.ticket_promedio_bs, margen: r.margen_pct }));
    this.reporting.generarExcel(header, columns, data, `vendedores_${d.desde}_${d.hasta}.xlsx`);
  }

  generarDescuentos() {
    if (!this.validarFechas()) return;
    this.loading.set(true);
    this.http.get<DescuentosResp>('/reports/descuentos', { params: this.buildScopedParams(100) })
      .pipe(finalize(() => this.loading.set(false)))
      .subscribe({ next: d => this.dataDescuentos.set(d), error: err => this.toast(getErrorMessage(err, 'Error generando reporte'), 'error') });
  }

  imprimirDescuentosPdf() {
    const d = this.dataDescuentos();
    if (!d) return;
    const header: DocHeader = { title: 'DESCUENTOS OTORGADOS', subtitle: 'Saavedra Colors', filters: [{ label: 'Desde', value: d.desde }, { label: 'Hasta', value: d.hasta }] };
    const columns = [{ header: 'Nota', width: 18 }, { header: 'Fecha', width: 25 }, { header: 'Cliente', width: 55 }, { header: 'Vendedor', width: 38 }, { header: 'Total', width: 26 }, { header: 'Desc.', width: 24 }];
    const data = d.rows.map(r => ({ Nota: String(r.numero_nota), Fecha: r.creado_en, Cliente: r.cliente_nombre, Vendedor: r.vendedor_nombre, Total: r.total_bs.toFixed(2), 'Desc.': r.descuento_bs.toFixed(2) }));
    this.reporting.imprimirPdf(header, columns, data, `descuentos_${d.desde}_${d.hasta}.pdf`, 'landscape');
  }

  exportarDescuentosExcel() {
    const d = this.dataDescuentos();
    if (!d) return;
    const header: DocHeader = { title: 'Descuentos otorgados', subtitle: 'Reporte', filters: [{ label: 'Desde', value: d.desde }, { label: 'Hasta', value: d.hasta }] };
    const columns = [{ key: 'nota', header: 'Nota' }, { key: 'fecha', header: 'Fecha' }, { key: 'cliente', header: 'Cliente' }, { key: 'vendedor', header: 'Vendedor' }, { key: 'total', header: 'Total' }, { key: 'descuento', header: 'Descuento' }, { key: 'tipo', header: 'Tipo' }, { key: 'metodo', header: 'Metodo pago' }];
    const data = d.rows.map(r => ({ nota: r.numero_nota, fecha: r.creado_en, cliente: r.cliente_nombre, vendedor: r.vendedor_nombre, total: r.total_bs, descuento: r.descuento_bs, tipo: r.descuento_tipo || '', metodo: r.metodo_pago || '' }));
    this.reporting.generarExcel(header, columns, data, `descuentos_${d.desde}_${d.hasta}.xlsx`);
  }

  generarRentabilidadCategorias() {
    if (!this.validarFechas()) return;
    this.loading.set(true);
    this.http.get<RentabilidadCategoriasResp>('/reports/rentabilidad-categorias', { params: this.buildScopedParams(100) })
      .pipe(finalize(() => this.loading.set(false)))
      .subscribe({ next: d => this.dataRentabilidadCategorias.set(d), error: err => this.toast(getErrorMessage(err, 'Error generando reporte'), 'error') });
  }

  imprimirRentabilidadCategoriasPdf() {
    const d = this.dataRentabilidadCategorias();
    if (!d) return;
    const header: DocHeader = { title: 'RENTABILIDAD POR CATEGORIA', subtitle: 'Saavedra Colors', filters: [{ label: 'Desde', value: d.desde }, { label: 'Hasta', value: d.hasta }] };
    const columns = [{ header: 'Categoria', width: 70 }, { header: 'Unidades', width: 28 }, { header: 'Ventas', width: 32 }, { header: 'Costo', width: 32 }, { header: 'Ganancia', width: 32 }, { header: 'Margen', width: 22 }];
    const data = d.rows.map(r => ({ Categoria: r.categoria_nombre, Unidades: r.unidades_total.toFixed(3), Ventas: r.ventas_bs.toFixed(2), Costo: r.costo_bs.toFixed(2), Ganancia: r.ganancia_bs.toFixed(2), Margen: `${r.margen_pct.toFixed(1)}%` }));
    this.reporting.imprimirPdf(header, columns, data, `rentabilidad_categorias_${d.desde}_${d.hasta}.pdf`, 'landscape');
  }

  exportarRentabilidadCategoriasExcel() {
    const d = this.dataRentabilidadCategorias();
    if (!d) return;
    const header: DocHeader = { title: 'Rentabilidad por categoria', subtitle: 'Reporte', filters: [{ label: 'Desde', value: d.desde }, { label: 'Hasta', value: d.hasta }] };
    const columns = [{ key: 'categoria', header: 'Categoria' }, { key: 'unidades', header: 'Unidades' }, { key: 'ventas', header: 'Ventas' }, { key: 'costo', header: 'Costo' }, { key: 'ganancia', header: 'Ganancia' }, { key: 'margen', header: 'Margen %' }];
    const data = d.rows.map(r => ({ categoria: r.categoria_nombre, unidades: r.unidades_total, ventas: r.ventas_bs, costo: r.costo_bs, ganancia: r.ganancia_bs, margen: r.margen_pct }));
    this.reporting.generarExcel(header, columns, data, `rentabilidad_categorias_${d.desde}_${d.hasta}.xlsx`);
  }

  generarStockCritico() {
    this.loading.set(true);
    this.http.get<StockCriticoResp>('/reports/stock-critico', { params: this.buildScopedParams(200) })
      .pipe(finalize(() => this.loading.set(false)))
      .subscribe({ next: d => this.dataStockCritico.set(d), error: err => this.toast(getErrorMessage(err, 'Error generando reporte'), 'error') });
  }

  imprimirStockCriticoPdf() {
    const d = this.dataStockCritico();
    if (!d) return;
    const header: DocHeader = { title: 'STOCK CRITICO', subtitle: 'Saavedra Colors' };
    const columns = [{ header: 'Producto', width: 72 }, { header: 'Sucursal/Almacen', width: 55 }, { header: 'Stock', width: 24 }, { header: 'Min.', width: 24 }, { header: 'Faltante', width: 24 }];
    const data = d.rows.map(r => ({ Producto: `${r.producto_codigo ? r.producto_codigo + ' - ' : ''}${r.producto_nombre}`, 'Sucursal/Almacen': `${r.sucursal_nombre} / ${r.almacen_nombre}`, Stock: r.stock.toFixed(3), 'Min.': r.stock_minimo.toFixed(3), Faltante: r.faltante.toFixed(3) }));
    this.reporting.imprimirPdf(header, columns, data, 'stock_critico.pdf', 'landscape');
  }

  exportarStockCriticoExcel() {
    const d = this.dataStockCritico();
    if (!d) return;
    const header: DocHeader = { title: 'Stock critico', subtitle: 'Reporte' };
    const columns = [{ key: 'codigo', header: 'Codigo' }, { key: 'producto', header: 'Producto' }, { key: 'categoria', header: 'Categoria' }, { key: 'sucursal', header: 'Sucursal' }, { key: 'almacen', header: 'Almacen' }, { key: 'stock', header: 'Stock' }, { key: 'minimo', header: 'Stock minimo' }, { key: 'faltante', header: 'Faltante' }, { key: 'estado', header: 'Estado' }];
    const data = d.rows.map(r => ({ codigo: r.producto_codigo || '', producto: r.producto_nombre, categoria: r.categoria_nombre || '', sucursal: r.sucursal_nombre, almacen: r.almacen_nombre, stock: r.stock, minimo: r.stock_minimo, faltante: r.faltante, estado: r.estado }));
    this.reporting.generarExcel(header, columns, data, 'stock_critico.xlsx');
  }

  generarMetodosPago() {
    if (!this.validarFechas()) return;
    this.loading.set(true);
    this.http.get<MetodosPagoResp>('/reports/metodos-pago', { params: this.buildScopedParams(100) })
      .pipe(finalize(() => this.loading.set(false)))
      .subscribe({ next: d => this.dataMetodosPago.set(d), error: err => this.toast(getErrorMessage(err, 'Error generando reporte'), 'error') });
  }

  imprimirMetodosPagoPdf() {
    const d = this.dataMetodosPago();
    if (!d) return;
    const header: DocHeader = { title: 'METODOS DE PAGO', subtitle: 'Saavedra Colors', filters: [{ label: 'Desde', value: d.desde }, { label: 'Hasta', value: d.hasta }] };
    const columns = [{ header: 'Metodo', width: 55 }, { header: 'Ventas', width: 28 }, { header: 'Total', width: 35 }, { header: 'Ticket Prom.', width: 35 }];
    const data = d.rows.map(r => ({ Metodo: r.metodo_pago, Ventas: String(r.ventas_count), Total: r.total_bs.toFixed(2), 'Ticket Prom.': r.ticket_promedio_bs.toFixed(2) }));
    this.reporting.imprimirPdf(header, columns, data, `metodos_pago_${d.desde}_${d.hasta}.pdf`, 'portrait');
  }

  exportarMetodosPagoExcel() {
    const d = this.dataMetodosPago();
    if (!d) return;
    const header: DocHeader = { title: 'Metodos de pago', subtitle: 'Reporte', filters: [{ label: 'Desde', value: d.desde }, { label: 'Hasta', value: d.hasta }] };
    const columns = [{ key: 'metodo', header: 'Metodo' }, { key: 'ventas', header: 'Ventas' }, { key: 'total', header: 'Total' }, { key: 'ticket', header: 'Ticket promedio' }];
    const data = d.rows.map(r => ({ metodo: r.metodo_pago, ventas: r.ventas_count, total: r.total_bs, ticket: r.ticket_promedio_bs }));
    this.reporting.generarExcel(header, columns, data, `metodos_pago_${d.desde}_${d.hasta}.xlsx`);
  }

  generarDevoluciones() {
    if (!this.validarFechas()) return;
    this.loading.set(true);
    this.http.get<DevolucionesResp>('/reports/devoluciones', { params: this.buildScopedParams(200) })
      .pipe(finalize(() => this.loading.set(false)))
      .subscribe({ next: d => this.dataDevoluciones.set(d), error: err => this.toast(getErrorMessage(err, 'Error generando reporte'), 'error') });
  }

  imprimirDevolucionesPdf() {
    const d = this.dataDevoluciones();
    if (!d) return;
    const header: DocHeader = { title: 'DEVOLUCIONES', subtitle: 'Saavedra Colors', filters: [{ label: 'Desde', value: d.desde }, { label: 'Hasta', value: d.hasta }] };
    const columns = [{ header: 'Nota', width: 18 }, { header: 'Venta', width: 18 }, { header: 'Fecha', width: 24 }, { header: 'Cliente', width: 50 }, { header: 'Motivo', width: 58 }, { header: 'Total', width: 24 }];
    const data = d.rows.map(r => ({ Nota: String(r.numero_nota), Venta: r.venta_numero_nota ? String(r.venta_numero_nota) : '-', Fecha: r.creado_en, Cliente: r.cliente_nombre, Motivo: r.motivo, Total: r.total_bs.toFixed(2) }));
    this.reporting.imprimirPdf(header, columns, data, `devoluciones_${d.desde}_${d.hasta}.pdf`, 'landscape');
  }

  exportarDevolucionesExcel() {
    const d = this.dataDevoluciones();
    if (!d) return;
    const header: DocHeader = { title: 'Devoluciones', subtitle: 'Reporte', filters: [{ label: 'Desde', value: d.desde }, { label: 'Hasta', value: d.hasta }] };
    const columns = [{ key: 'nota', header: 'Nota' }, { key: 'venta', header: 'Venta' }, { key: 'fecha', header: 'Fecha' }, { key: 'cliente', header: 'Cliente' }, { key: 'usuario', header: 'Usuario' }, { key: 'motivo', header: 'Motivo' }, { key: 'reembolso', header: 'Tipo reembolso' }, { key: 'total', header: 'Total' }];
    const data = d.rows.map(r => ({ nota: r.numero_nota, venta: r.venta_numero_nota || '', fecha: r.creado_en, cliente: r.cliente_nombre, usuario: r.usuario_nombre, motivo: r.motivo, reembolso: r.tipo_reembolso || '', total: r.total_bs }));
    this.reporting.generarExcel(header, columns, data, `devoluciones_${d.desde}_${d.hasta}.xlsx`);
  }

  generarDelivery() {
    if (!this.validarFechas()) return;
    this.loading.set(true);
    this.http.get<DeliveryReporteResp>('/reports/delivery', { params: this.buildScopedParams(100) })
      .pipe(finalize(() => this.loading.set(false)))
      .subscribe({ next: d => this.dataDelivery.set(d), error: err => this.toast(getErrorMessage(err, 'Error generando reporte'), 'error') });
  }

  imprimirDeliveryPdf() {
    const d = this.dataDelivery();
    if (!d) return;
    const header: DocHeader = { title: 'DELIVERY', subtitle: 'Saavedra Colors', filters: [{ label: 'Desde', value: d.desde }, { label: 'Hasta', value: d.hasta }] };
    const columns = [{ header: 'Estado', width: 45 }, { header: 'Proformas', width: 28 }, { header: 'Total', width: 32 }, { header: 'Cobrado', width: 32 }, { header: 'Ventas', width: 24 }];
    const data = d.rows.map(r => ({ Estado: r.estado_delivery, Proformas: String(r.proformas_count), Total: r.total_bs.toFixed(2), Cobrado: r.monto_cobrado_bs.toFixed(2), Ventas: String(r.convertidas_count) }));
    this.reporting.imprimirPdf(header, columns, data, `delivery_${d.desde}_${d.hasta}.pdf`, 'landscape');
  }

  exportarDeliveryExcel() {
    const d = this.dataDelivery();
    if (!d) return;
    const header: DocHeader = { title: 'Delivery', subtitle: 'Reporte', filters: [{ label: 'Desde', value: d.desde }, { label: 'Hasta', value: d.hasta }] };
    const columns = [{ key: 'estado', header: 'Estado' }, { key: 'proformas', header: 'Proformas' }, { key: 'total', header: 'Total' }, { key: 'cobrar', header: 'Monto a cobrar' }, { key: 'cobrado', header: 'Monto cobrado' }, { key: 'convertidas', header: 'Convertidas venta' }];
    const data = d.rows.map(r => ({ estado: r.estado_delivery, proformas: r.proformas_count, total: r.total_bs, cobrar: r.monto_a_cobrar_bs, cobrado: r.monto_cobrado_bs, convertidas: r.convertidas_count }));
    this.reporting.generarExcel(header, columns, data, `delivery_${d.desde}_${d.hasta}.xlsx`);
  }

  generarSolicitudesReporte() {
    if (!this.validarFechas()) return;
    this.loading.set(true);
    this.http.get<SolicitudesReporteResp>('/reports/solicitudes', { params: this.buildScopedParams(200) })
      .pipe(finalize(() => this.loading.set(false)))
      .subscribe({ next: d => this.dataSolicitudes.set(d), error: err => this.toast(getErrorMessage(err, 'Error generando reporte'), 'error') });
  }

  imprimirSolicitudesReportePdf() {
    const d = this.dataSolicitudes();
    if (!d) return;
    const header: DocHeader = { title: 'SOLICITUDES POR MODULO', subtitle: 'Saavedra Colors', filters: [{ label: 'Desde', value: d.desde }, { label: 'Hasta', value: d.hasta }] };
    const columns = [{ header: 'Modulo', width: 50 }, { header: 'Estado', width: 35 }, { header: 'Prioridad', width: 30 }, { header: 'Solicitudes', width: 30 }, { header: 'Resueltas', width: 30 }];
    const data = d.rows.map(r => ({ Modulo: r.modulo, Estado: r.estado, Prioridad: r.prioridad, Solicitudes: String(r.solicitudes_count), Resueltas: String(r.resueltas_count) }));
    this.reporting.imprimirPdf(header, columns, data, `solicitudes_${d.desde}_${d.hasta}.pdf`, 'landscape');
  }

  exportarSolicitudesReporteExcel() {
    const d = this.dataSolicitudes();
    if (!d) return;
    const header: DocHeader = { title: 'Solicitudes por modulo', subtitle: 'Reporte', filters: [{ label: 'Desde', value: d.desde }, { label: 'Hasta', value: d.hasta }] };
    const columns = [{ key: 'modulo', header: 'Modulo' }, { key: 'estado', header: 'Estado' }, { key: 'prioridad', header: 'Prioridad' }, { key: 'solicitudes', header: 'Solicitudes' }, { key: 'resueltas', header: 'Resueltas' }];
    const data = d.rows.map(r => ({ modulo: r.modulo, estado: r.estado, prioridad: r.prioridad, solicitudes: r.solicitudes_count, resueltas: r.resueltas_count }));
    this.reporting.generarExcel(header, columns, data, `solicitudes_${d.desde}_${d.hasta}.xlsx`);
  }

  imprimirPdf() {
    const d = this.data();
    if (!d) return;
    const header: DocHeader = {
      title: 'COMPARATIVO LITROS: PREPARADOS vs SALIDAS BASE',
      subtitle: 'Saavedra Colors',
      filters: [
        { label: 'Desde', value: d.desde },
        { label: 'Hasta', value: d.hasta },
      ],
    };

    const columns = [
      { header: 'Dia', width: 28 },
      { header: 'Consumo (L)', width: 40 },
      { header: 'Salidas (L)', width: 40 },
      { header: 'Diferencia (L)', width: 40 },
    ];

    const data = d.serie_diaria.map(row => ({
      Dia: row.fecha,
      'Consumo (L)': row.consumo_litros.toFixed(3),
      'Salidas (L)': row.salidas_litros.toFixed(3),
      'Diferencia (L)': (row.consumo_litros - row.salidas_litros).toFixed(3),
    }));

    this.reporting.imprimirPdf(header, columns, data, `comparativo_litros_${d.desde}_${d.hasta}.pdf`, 'landscape');
  }

  exportarExcel() {
    const d = this.data();
    if (!d) return;
    const header: DocHeader = {
      title: 'Comparativo Litros',
      subtitle: 'Preparados vs Salidas Base',
      filters: [
        { label: 'Desde', value: d.desde },
        { label: 'Hasta', value: d.hasta },
      ],
    };
    const columns = [
      { key: 'fecha', header: 'Dia' },
      { key: 'consumo', header: 'Consumo (L)' },
      { key: 'salidas', header: 'Salidas (L)' },
      { key: 'diff', header: 'Diferencia (L)' },
    ];
    const data = d.serie_diaria.map(r => ({
      fecha: r.fecha,
      consumo: r.consumo_litros,
      salidas: r.salidas_litros,
      diff: r.consumo_litros - r.salidas_litros,
    }));
    this.reporting.generarExcel(header, columns, data, `comparativo_litros_${d.desde}_${d.hasta}.xlsx`);
  }

  private toast(msg: string, tipo: 'success' | 'error' = 'success') {
    this.snackBar.open(msg, 'Cerrar', {
      duration: 3200,
      panelClass: tipo === 'error' ? ['snack-error'] : ['snack-success'],
    });
  }
}
