import { Component, ViewChild, ElementRef, AfterViewInit, OnDestroy, HostListener, signal, computed, inject } from '@angular/core';
import { CommonModule } from '@angular/common';
import { FormsModule } from '@angular/forms';
import { HttpClient } from '@angular/common/http';
import { ActivatedRoute, Router } from '@angular/router';
import { MatIconModule } from '@angular/material/icon';
import { MatButtonModule } from '@angular/material/button';
import { MatDividerModule } from '@angular/material/divider';
import { MatTooltipModule } from '@angular/material/tooltip';
import { MatBadgeModule } from '@angular/material/badge';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatInputModule } from '@angular/material/input';
import { MatDialog, MatDialogModule } from '@angular/material/dialog';
import { MatSnackBar, MatSnackBarModule } from '@angular/material/snack-bar';
import { VentasService, ClienteBusqueda, OrdenEnEsperaResponse } from '../../services/ventas.service';
import { PreparadosService, OrdenPreparado } from '../../services/preparados.service';
import { ReportingService } from '../../services/reporting.service';
import { AuthService } from '../../services/auth.service';
import { FilterPersistenceService } from '../../services/filter-persistence.service';
import { SucursalContextService } from '../../services/sucursal-context.service';
import { PosSession, PosSessionService } from '../../services/pos-session.service';
import { SyncStatusService } from '../../services/sync-status.service';
import { BrowserMultiFormatReader } from '@zxing/browser';
import { BarcodeFormat, DecodeHintType } from '@zxing/library';
import { getErrorMessage } from '../../utils/http-error';
import { ConfirmDialog } from '../../components/shared/confirm-dialog/confirm-dialog';
import { forkJoin, Subscription } from 'rxjs';

interface Producto {
  id: string;
  codigo: string;
  nombre: string;
  color: string;
  precio: number;
  stock: number;
  categoria: string;
  categoria_id?: string;
  color_pastel?: string;
  unidad: string;
  costo?: number;
  controlar_stock?: boolean;
  equivalencia_litros?: number;
  usa_conversion?: boolean;
  unidad_venta?: string;
  factor_conversion?: number;
  codigo_barras?: string;
  imagen_url?: string;
  esPreparado?: boolean;
}

interface CarritoItem {
  posItemId?: string;
  lineId?: string;
  producto: Producto;
  cantidad: number;
  subtotal: number;
  precioUnitario: number;
  costoUnitario: number;
  nota_adicional?: string;
  codigo_manual?: string;
  cantidadLibreLitros?: boolean;
}

interface Categoria {
  id: string;
  nombre: string;
  color: string;
  cantidad: number;
}

interface Cliente {
  id: string;
  nombre_completo: string;
  nit?: string;
}

type NumericPadTargetType = 'price' | 'qty' | 'gallon' | 'received';

interface NumericPadTarget {
  type: NumericPadTargetType;
  item?: CarritoItem;
}

export interface OrdenEnEspera {
  id: string;
  fecha: string;
  cliente: { id: string; nombre_completo: string; nit?: string } | null;
  items: {
    producto: Producto;
    cantidad: number;
    subtotal: number;
    precioUnitario: number;
    costoUnitario: number;
    nota_adicional?: string;
    codigo_manual?: string;
    cantidadLibreLitros?: boolean;
  }[];
  total: number;
  descuento: number | null;
  descuentoTipo: 'bs' | '%';
  metodoPago: string;
}

@Component({
  selector: 'app-venta-rapida',
  standalone: true,
  imports: [CommonModule, FormsModule, MatIconModule, MatButtonModule, MatDividerModule, MatTooltipModule, MatBadgeModule, MatFormFieldModule, MatInputModule, MatDialogModule],
  template: `

<!-- ═══ FASE 1: SELECTOR DE CLIENTE MÓVIL ═══ -->
<ng-container *ngIf="isMobileView && !mobileClientConfirmed">
  <div class="mobile-client-pick">
    <div class="client-pick-header">
      <mat-icon>person</mat-icon>
      <h2>Seleccionar Cliente</h2>
    </div>

    <div class="sync-banner" *ngIf="carrito.length > 0 && clienteSincronizadoDelServidor">
      <mat-icon>sync</mat-icon>
      <span>Carrito sincronizado: {{ carrito.length }} producto{{ carrito.length !== 1 ? 's' : '' }}</span>
    </div>

    <div class="client-pick-search">
      <mat-icon>search</mat-icon>
      <input placeholder="Buscar cliente..." [(ngModel)]="clienteBusqueda" (input)="filtrarClientes()">
    </div>

    <button class="pick-default" (click)="confirmarCliente(null)">
      <mat-icon>person_outline</mat-icon>
      <span>Consumidor Final</span>
      <mat-icon>arrow_forward</mat-icon>
    </button>

    <button class="pick-synced" *ngIf="clienteSincronizadoDelServidor" (click)="confirmarCliente(clienteSincronizadoDelServidor)">
      <mat-icon>person</mat-icon>
      <span>{{ clienteSincronizadoDelServidor.nombre_completo }}</span>
      <small>(sesión activa)</small>
    </button>

    <div class="client-pick-results">
      <button *ngFor="let c of clientesFiltrados()" class="pick-result" (click)="confirmarCliente(c)">
        <span>{{ c.nombre_completo }}</span>
        <small>{{ c.nit || 'S/N' }}</small>
      </button>
    </div>

    <button class="pick-new" (click)="showClienteModal = true">
      <mat-icon>add</mat-icon> Nuevo Cliente
    </button>
  </div>

  <!-- Modal nuevo cliente (reutilizado) -->
  <div class="modal-overlay" *ngIf="showClienteModal" (click)="showClienteModal = false">
    <div class="modal-box" (click)="$event.stopPropagation()">
      <h3>Nuevo Cliente</h3>
      <div class="form-group">
        <label>Nombre completo</label>
        <input [(ngModel)]="nuevoCliente.nombre_completo" placeholder="Nombre del cliente">
      </div>
      <div class="form-group">
        <label>NIT</label>
        <input [(ngModel)]="nuevoCliente.nit" placeholder="NIT">
      </div>
      <div class="form-group">
        <label>Teléfono</label>
        <input [(ngModel)]="nuevoCliente.telefono" placeholder="Teléfono">
      </div>
      <div class="modal-actions">
        <button class="btn-cancel" (click)="showClienteModal = false">Cancelar</button>
        <button class="btn-confirm" (click)="agregarCliente()">Guardar</button>
      </div>
    </div>
  </div>
</ng-container>

<!-- ═══ FASE 2: POS NORMAL ═══ -->
<ng-container *ngIf="!isMobileView || mobileClientConfirmed">
<div class="pos-layout">

  <!-- ═══ PANEL IZQUIERDO — CATÁLOGO ═══ -->
  <section class="center-area" [class.has-scanner]="isMobileView && mobileScannerEnabled" [class.no-scanner]="isMobileView && !mobileScannerEnabled">

    <div class="mobile-scanner-panel" *ngIf="isMobileView && mobileScannerEnabled">
      <div class="mobile-scanner-view">
        <video #mobileScannerVideo autoplay playsinline muted></video>
        <div class="scanner-frame"></div>
      </div>
      <div class="mobile-scanner-status" [class.error]="mobileScannerError">
        <mat-icon>{{ mobileScannerError ? 'error_outline' : 'qr_code_scanner' }}</mat-icon>
        <span>{{ mobileScannerMessage }}</span>
        <button class="scanner-collapse-btn" (click)="toggleMobileScanner()" matTooltip="Cerrar cámara">
          <mat-icon>close</mat-icon>
        </button>
      </div>
    </div>

    <!-- Buscador -->
    <header class="search-header" *ngIf="!isMobileView || !mobileScannerEnabled">
      <div class="search-bar" [class.focused]="searchFocused">
        <mat-icon class="search-icon">search</mat-icon>
        <input #searchInput
          class="search-input"
          placeholder="Buscar nombre, código o barras..."
          [(ngModel)]="busqueda"
          (input)="onBuscarInput()"
          (focus)="searchFocused = true"
          (blur)="searchFocused = false"
          (keydown.escape)="busqueda = ''">
        <button *ngIf="busqueda" class="search-clear" (click)="busqueda = ''; searchInput.focus()">
          <mat-icon>close</mat-icon>
        </button>
        <button *ngIf="!isMobileView" class="search-camera" (click)="abrirScanner()" matTooltip="Escanear con cámara" [disabled]="!canVender()">
          <mat-icon>photo_camera</mat-icon>
        </button>
        <button *ngIf="isMobileView" class="search-camera" (click)="toggleMobileScanner()" [matTooltip]="mobileScannerEnabled ? 'Apagar cámara' : 'Escanear con cámara'" [disabled]="!canVender()">
          <mat-icon>{{ mobileScannerEnabled ? 'videocam_off' : 'photo_camera' }}</mat-icon>
        </button>
        <span class="search-hint" *ngIf="!busqueda && !searchFocused">ESC para limpiar</span>
      </div>
      <button class="mobile-cart-trigger" *ngIf="isMobileView" (click)="toggleMobileCart()">
        <mat-icon>shopping_cart</mat-icon>
        <span>{{ carrito.length }} item{{ carrito.length !== 1 ? 's' : '' }}</span>
        <strong>Bs {{ total | number:'1.2-2' }}</strong>
      </button>
    </header>

    <!-- Categorías -->
    <div class="categories-bar" *ngIf="!isMobileView || !mobileScannerEnabled">
      <button *ngFor="let cat of categorias()"
        class="cat-chip"
        [class.active]="categoriaSeleccionada === cat.id"
        [style.--cat-bg]="cat.color"
        (click)="selectCategoria(cat.id)">
        <span class="cat-name">{{ cat.nombre }}</span>
        <span class="cat-badge">{{ cat.cantidad }}</span>
      </button>
    </div>

    <!-- Breadcrumb -->
    <div class="breadcrumb" *ngIf="(!isMobileView || !mobileScannerEnabled) && categoriaSeleccionada !== 'todos'">
      <button class="bc-link" (click)="selectCategoria('todos')">
        <mat-icon>grid_view</mat-icon> Todos
      </button>
      <mat-icon class="bc-sep">chevron_right</mat-icon>
      <span class="bc-current">{{ categoriaActualNombre }}</span>
      <span class="bc-count">({{ productosFiltrados.length }})</span>
    </div>

    <!-- Grid de productos -->
    <div class="products-scroll" *ngIf="!isMobileView || !mobileScannerEnabled">
      <div class="products-grid">
        <div *ngFor="let p of productosFiltrados"
          class="product-card"
          [class.in-cart]="getCantidadEnCarrito(p) > 0"
          [class.agotado]="p.stock === 0 && p.controlar_stock !== false"
          [class.libre-stock]="p.controlar_stock === false"
          [matTooltip]="p.stock === 0 && p.controlar_stock !== false ? 'Sin stock' : (p.controlar_stock === false ? 'Sin control de stock' : '')"
          (click)="agregarAlCarrito(p)">

          <!-- Header: código + imagen -->
          <div class="product-header">
            <span class="product-code">{{ p.codigo }}</span>
            <ng-container *ngIf="p.imagen_url; else sinImg">
              <img [src]="backendUrl + p.imagen_url" class="product-thumb" alt="{{ p.nombre }}" loading="lazy">
            </ng-container>
            <ng-template #sinImg>
              <div class="product-monogram"
                [style.background]="p.color_pastel || getCategoriaColor(p.categoria)"
                [style.color]="getCategoriaTextColor(p.categoria)">
                {{ getInitials(p.nombre) }}
              </div>
            </ng-template>
          </div>

          <!-- Nombre -->
          <span class="product-name">{{ p.nombre }}</span>
          <span class="product-cat">{{ p.categoria }}</span>

          <!-- Pie: precio + badges derecha -->
          <div class="product-footer">
            <span class="product-price" [class.precio-variable]="p.precio === 0">
              {{ p.precio > 0 ? 'Bs ' + (usaConversionUnidad(p) ? (p.precio / (p.factor_conversion || 1) | number:'1.2-2') : p.precio) : 'Precio Variable' }}<span class="price-unit" *ngIf="p.precio > 0 && usaConversionUnidad(p)">/{{ p.unidad_venta || 'u' }}</span>
            </span>
            <span class="stock-badge servicio-badge" *ngIf="p.controlar_stock === false">∞ LIBRE</span>
            <span class="stock-badge" style="background:#EEE; color:#666;" *ngIf="p.controlar_stock !== false && p.stock === 0">AGOTADO</span>

            <!-- Agotado badge -->
            <span class="stock-badge agotado-badge" *ngIf="p.stock === 0 && p.controlar_stock !== false">AGOTADO</span>

            <!-- Stock bajo -->
            <span class="stock-badge warn-badge" *ngIf="p.stock > 0 && p.stock <= 3 && p.controlar_stock !== false">{{ p.stock }} restantes</span>

            <!-- Controles cantidad -->
            <div class="qty-controls" *ngIf="getCantidadEnCarrito(p) > 0" (click)="$event.stopPropagation()">
              <button class="qty-btn minus"
                (click)="cambiarCantidadCarrito(p, -getPasoCantidad(p))" [disabled]="!canVender()">−</button>
              <span class="qty-num">{{ usaConversionUnidad(p) ? (getCantidadEnCarrito(p) | number:'1.0-3') + ' ' + (p.unidad_venta || 'u') : (esProductoLiquido(p) ? formatCantidadComercial(getCantidadEnCarrito(p)) : formatCantidad(getCantidadEnCarrito(p))) }}</span>
              <button class="qty-btn plus"
                (click)="cambiarCantidadCarrito(p, getPasoCantidad(p))" [disabled]="!canVender()">+</button>
            </div>
          </div>
        </div>

        <!-- Estado vacío búsqueda -->
        <div class="empty-search" *ngIf="productosFiltrados.length === 0">
          <mat-icon>search_off</mat-icon>
          <p>Sin resultados para "{{ busqueda }}"</p>
          <button (click)="busqueda = ''">Limpiar búsqueda</button>
        </div>
      </div>
    </div>
  </section>

  <!-- ═══ PANEL DERECHO — CARRITO ═══ -->
  <div class="cart-mobile-overlay" *ngIf="isMobileView && mobileCartOpen" (click)="closeMobileCart()"></div>

  <aside class="cart-panel" [class.mobile-open]="mobileCartOpen">

    <!-- Header del carrito -->
    <div class="cart-header">
      <div class="cart-title">
        <mat-icon>shopping_cart</mat-icon>
        <span>{{ carrito.length }} Producto{{ carrito.length !== 1 ? 's' : '' }}</span>
        <span class="orden-num">#{{ numeroOrden }}</span>
        <button class="cart-sync-btn" (click)="abrirSyncModal()" matTooltip="Sincronizar carrito">
          <mat-icon>sync</mat-icon>
        </button>
        <button *ngIf="isMobileView" class="change-client-btn" (click)="cambiarClienteMobile()" matTooltip="Cambiar cliente">
          <mat-icon>edit</mat-icon>
        </button>
        <button class="cart-clear-btn" *ngIf="carrito.length > 0" (click)="nuevaVenta()" matTooltip="Limpiar carrito">
          <mat-icon>delete_outline</mat-icon>
        </button>
        <button class="cart-mobile-close" *ngIf="isMobileView" (click)="closeMobileCart()">
          <mat-icon>close</mat-icon>
        </button>
      </div>
      <div class="cliente-controls" *ngIf="!isMobileView">
        <select [(ngModel)]="clienteSeleccionado" (ngModelChange)="onClienteChange($event)" class="cliente-select">
          <option [ngValue]="null">Consumidor Final</option>
          <option *ngFor="let c of clientes()" [ngValue]="c">{{ c.nombre_completo }}</option>
        </select>
         <button class="btn-nuevo-cliente" (click)="showClienteModal = true"
           matTooltip="Agregar nuevo cliente"
           >
           + Cliente
          </button>
      </div>
      <div class="prepared-client-panel" *ngIf="clientePreparadosPanelVisible && preparadosCliente().length > 0">
        <div class="prepared-panel-head">
          <div>
            <strong>Preparados del cliente</strong>
            <span>A cuenta disponible: Bs {{ anticipoPreparadosDisponible() | number:'1.2-2' }}</span>
          </div>
          <button type="button" (click)="clientePreparadosPanelVisible = false"><mat-icon>close</mat-icon></button>
        </div>
        <div class="prepared-mini-list">
          <button type="button"
            *ngFor="let o of preparadosCliente()"
            class="prepared-mini-card"
            [class.selected]="isPreparadoCargado(o)"
            [class.ready]="o.estado === 'listo'"
            [class.pending]="o.estado === 'pendiente'"
            [class.work]="o.estado === 'en_preparacion'"
            [style.--prep-cat]="o.categoria_color || '#e5e7eb'"
            (click)="togglePreparadoCliente(o)">
            <span class="prep-num">#{{ o.numero_preparado }}</span>
            <span class="prep-main">{{ o.descripcion_preparado }}</span>
            <span class="prep-tags">
              <b>{{ o.cantidad | number:'1.0-3' }} L</b>
              <em>{{ estadoPreparadoLabel(o.estado) }}</em>
              <strong [class.paid]="o.pagado">{{ o.pagado ? 'Pagado' : 'Saldo Bs ' + (o.saldo | number:'1.2-2') }}</strong>
            </span>
          </button>
        </div>
        <button type="button" class="prepared-load-all" (click)="cargarPreparadosListosCliente()">
          <mat-icon>playlist_add_check</mat-icon> Cargar listos
        </button>
      </div>
    </div>

    <!-- Lista de ítems -->
    <div class="cart-items">
      <!-- Vacío -->
      <div class="cart-empty" *ngIf="carrito.length === 0">
        <mat-icon>shopping_cart</mat-icon>
        <p>Selecciona un producto del catálogo</p>
      </div>

      <!-- Ítems -->
      <div *ngFor="let item of carrito; let i = index"
        class="cart-item"
        [class.item-entering]="true">

<div class="item-top">
          <ng-container *ngIf="item.producto.imagen_url; else noImgItem">
            <img [src]="backendUrl + item.producto.imagen_url" class="item-thumb" alt="{{ item.producto.nombre }}">
          </ng-container>
          <ng-template #noImgItem>
            <div class="item-monogram-sm"
              [style.background]="item.producto.color_pastel || getCategoriaColor(item.producto.categoria)"
              [style.color]="getCategoriaTextColor(item.producto.categoria)">
              {{ getInitials(item.producto.nombre) }}
            </div>
          </ng-template>

          <!-- Nombre + nota inline compacta -->
          <div class="item-info">
            <div class="item-name-row">
              <span class="item-name">{{ item.producto.nombre }}</span>
              <!-- Color/nota inline para preparados o libre stock -->
              <div class="nota-wrap" *ngIf="item.producto.controlar_stock === false || item.producto.esPreparado">
                <div class="nota-fields">
                  <input class="nota-inline color-inline"
                    [ngModel]="item.nota_adicional"
                    (ngModelChange)="item.nota_adicional = $event"
                  (focus)="abrirColoresSugeridos(item.lineId || item.producto.id)"
                  (blur)="cerrarColoresSugeridos(item.lineId || item.producto.id); actualizarPosItem(item)"
                    placeholder="Color"
                    matTooltip="Color / nota">
                  <input class="nota-inline codigo-inline"
                    [ngModel]="item.codigo_manual"
                    (ngModelChange)="item.codigo_manual = $event"
                    (blur)="actualizarPosItem(item)"
                    placeholder="Código"
                    matTooltip="Código manual">
                </div>
                <div class="color-suggestions" *ngIf="colorSugeridoAbiertoFor === (item.lineId || item.producto.id)">
                  <button
                    *ngFor="let color of coloresPredeterminados"
                    type="button"
                    class="color-option"
                    (pointerdown)="$event.preventDefault(); seleccionarColorNota(item, color)">
                    {{ color }}
                  </button>
                </div>
              </div>
            </div>
            <span class="item-code">{{ item.producto.codigo }}</span>
          </div>
          <button class="item-delete" (click)="eliminarItem(i)" matTooltip="Eliminar" [disabled]="!canVender()">×</button>
        </div>

        <div class="item-bottom">
          <!-- Precio editable -->
          <div class="price-edit">
            <span class="price-label">Bs</span>
            <input type="number"
              class="price-input"
              [ngModel]="item.precioUnitario"
              (ngModelChange)="actualizarPrecio(item, $event)"
              min="0"
              placeholder="0"
              [readonly]="isMobileView"
              (click)="openNumericPad('price', item)"
              matTooltip="Precio negociado"
              [disabled]="!canVender()">
          </div>

          <!-- Cantidad editable -->
          <ng-container *ngIf="usaConversionUnidad(item.producto); else liquidBlock">
            <div class="qty-row">
              <button class="qty-sm minus" (click)="cambiarCantidad(item, -getPasoCantidad(item.producto))" [disabled]="!canVender()">−</button>
              <input type="number"
                class="qty-decimal-input"
                [value]="item.cantidad"
                (change)="cambiarCantidadInput(item, $event)"
                step="0.001"
                min="0.001"
                placeholder="0"
                [readonly]="isMobileView"
                (click)="openNumericPad('qty', item)"
                matTooltip="{{ item.producto.unidad_venta || '' }}"
                [disabled]="!canVender()">
              <span class="qty-suffix">{{ item.producto.unidad_venta || 'u' }}</span>
              <button class="qty-sm plus" (click)="cambiarCantidad(item, getPasoCantidad(item.producto))" [disabled]="!canVender()">+</button>
            </div>
          </ng-container>
          <ng-template #liquidBlock>
            <ng-container *ngIf="esProductoLiquido(item.producto); else cantidadNormal">
              <div class="liquid-block" [attr.data-liquid-product-id]="item.producto.id">
                <div class="qty-row qty-row-liquid">
                  <button class="qty-sm minus" (click)="cambiarCantidad(item, -getPasoCantidad(item.producto))" [disabled]="!canVender()">−</button>
                  <input type="number"
                    class="qty-gallon-input"
                    [ngModel]="getGalonesEnteros(item.cantidad)"
                    (ngModelChange)="setCantidadLiquida(item, +$event, getFraccionCantidad(item.cantidad))"
                    min="0"
                    step="1"
                    placeholder="0"
                    [readonly]="isMobileView"
                    (click)="openNumericPad('gallon', item)"
                    matTooltip="Galones enteros"
                    [disabled]="!canVender()">
                  <span class="qty-suffix">g</span>
                  <select class="qty-frac-select"
                    [ngModel]="getSelectorFraccionCantidad(item)"
                    (ngModelChange)="onFraccionLiquidaChange(item, $event)"
                    matTooltip="Fracción"
                    [disabled]="!canVender()">
                    <option *ngFor="let f of fraccionesGalon" [ngValue]="f.value">{{ f.label }}</option>
                  </select>
                  <button class="qty-sm plus" (click)="cambiarCantidad(item, getPasoCantidad(item.producto))" [disabled]="!canVender()">+</button>
                </div>
                <div class="free-liters-row" *ngIf="item.cantidadLibreLitros">
                  <span>Litros libres</span>
                  <input type="number"
                    class="free-liters-input"
                    [ngModel]="item.cantidad"
                    (ngModelChange)="setCantidadLibreLitros(item, $event)"
                    min="0.001"
                    step="0.001"
                    placeholder="0.000"
                    [disabled]="!canVender()">
                  <strong>L</strong>
                </div>
              </div>
            </ng-container>
          </ng-template>

          <ng-template #cantidadNormal>
            <div class="qty-row">
              <button class="qty-sm minus" (click)="cambiarCantidad(item, -getPasoCantidad(item.producto))" [disabled]="!canVender()">−</button>
              <input type="number"
                class="qty-decimal-input"
                [value]="item.cantidad"
                (change)="cambiarCantidadInput(item, $event)"
                step="0.001"
                min="0.001"
                placeholder="0"
                [readonly]="isMobileView"
                (click)="openNumericPad('qty', item)"
                matTooltip="Cantidad"
                [disabled]="!canVender()">
              <button class="qty-sm plus" (click)="cambiarCantidad(item, getPasoCantidad(item.producto))" [disabled]="!canVender()">+</button>
            </div>
          </ng-template>

          <!-- Subtotal -->
          <span class="item-total">Bs {{ item.subtotal | number:'1.2-2' }}</span>
        </div>
      </div>
    </div>

    <!-- Footer fijo -->
    <div class="cart-footer">

      <div class="cart-footer-total">
        <span>Total</span>
        <span class="total-valor mono">Bs {{ total | number:'1.2-2' }}</span>
      </div>

      <!-- Botón cobrar -->
      <button class="cobrar-btn"
        [disabled]="!canVender() || carrito.length === 0"
        (click)="abrirCobrarModal()">
        <mat-icon>point_of_sale</mat-icon>
        COBRAR Bs {{ total | number:'1.2-2' }}
      </button>

      <!-- Guardar/cargar proformas permanentes -->
      <div class="ordenes-row">
        <button class="cargar-btn" (click)="abrirOrdenesModal()" [matBadge]="ordenesCount" matBadgeColor="warn" matBadgeSize="small" [matBadgeHidden]="ordenesCount === 0">
          <mat-icon>list_alt</mat-icon> Cargar proforma
        </button>
        <button class="guardar-btn" [disabled]="!canVender() || carrito.length === 0" (click)="guardarOrden()">
          <mat-icon>save</mat-icon> Guardar proforma
        </button>
      </div>

    </div>
  </aside>
</div>

<button class="mobile-cart-bar" *ngIf="isMobileView && !mobileCartOpen" (click)="openMobileCart()">
  <span class="mobile-cart-bar__left">
    <mat-icon>shopping_cart</mat-icon>
    <span>{{ carrito.length }} producto{{ carrito.length !== 1 ? 's' : '' }}</span>
  </span>
  <span class="mobile-cart-bar__right">Bs {{ total | number:'1.2-2' }}</span>
</button>

<div class="keypad-overlay" *ngIf="showNumericPad" (click)="closeNumericPad()">
  <div class="keypad-sheet" (click)="$event.stopPropagation()">
    <div class="keypad-header">
      <div>
        <strong>{{ numericPadTitle }}</strong>
        <div class="keypad-sub">{{ numericPadSubtitle }}</div>
      </div>
      <button class="keypad-close" (click)="closeNumericPad()">
        <mat-icon>close</mat-icon>
      </button>
    </div>
    <div class="keypad-display">{{ numericPadValue || '0' }}</div>
    <div class="keypad-grid">
      <button type="button" class="keypad-key" (click)="appendNumericPad('7')">7</button>
      <button type="button" class="keypad-key" (click)="appendNumericPad('8')">8</button>
      <button type="button" class="keypad-key" (click)="appendNumericPad('9')">9</button>
      <button type="button" class="keypad-key keypad-key--danger" (click)="backspaceNumericPad()"><mat-icon>backspace</mat-icon></button>
      <button type="button" class="keypad-key" (click)="appendNumericPad('4')">4</button>
      <button type="button" class="keypad-key" (click)="appendNumericPad('5')">5</button>
      <button type="button" class="keypad-key" (click)="appendNumericPad('6')">6</button>
      <button type="button" class="keypad-key keypad-key--muted" (click)="clearNumericPad()">C</button>
      <button type="button" class="keypad-key" (click)="appendNumericPad('1')">1</button>
      <button type="button" class="keypad-key" (click)="appendNumericPad('2')">2</button>
      <button type="button" class="keypad-key" (click)="appendNumericPad('3')">3</button>
      <button type="button" class="keypad-key keypad-key--muted" (click)="appendNumericPad('00')">00</button>
      <button type="button" class="keypad-key keypad-key--wide" (click)="appendNumericPad('0')">0</button>
      <button type="button" class="keypad-key" (click)="appendNumericPad('.')">.</button>
      <button type="button" class="keypad-key keypad-key--success" (click)="applyNumericPad()"><mat-icon>check</mat-icon></button>
    </div>
  </div>
</div>

<!-- ═══ MODAL NUEVO CLIENTE ═══ -->
<div class="modal-overlay" *ngIf="showClienteModal" (click)="showClienteModal = false">
  <div class="modal-box" (click)="$event.stopPropagation()">
    <div class="modal-header">
      <h3>Nuevo Cliente</h3>
      <button class="modal-close" (click)="showClienteModal = false">×</button>
    </div>
    <div class="modal-body">
      <div class="form-group">
        <label>Nombre completo *</label>
        <input type="text" [(ngModel)]="nuevoCliente.nombre_completo"
          class="form-input" placeholder="Ej: Juan Mamani">
      </div>
      <div class="form-group">
        <label>NIT / CI</label>
        <input type="text" [(ngModel)]="nuevoCliente.nit"
          class="form-input" placeholder="Opcional">
      </div>
    </div>
    <div class="modal-footer">
      <button class="btn-cancel" (click)="showClienteModal = false">Cancelar</button>
      <button class="btn-save" (click)="agregarCliente()"
        [disabled]="!nuevoCliente.nombre_completo.trim()">
        Guardar
      </button>
    </div>
  </div>
</div>

<!-- ═══ MODAL ESCÁNER CÁMARA ═══ -->
<div class="modal-overlay scanner-overlay" *ngIf="showScannerModal" (click)="cerrarScanner()">
  <div class="scanner-box" (click)="$event.stopPropagation()">
    <button class="modal-close scanner-close" (click)="cerrarScanner()">×</button>
    <div class="scanner-view">
      <video #scannerVideo autoplay playsinline muted></video>
      <div class="scanner-frame"></div>
    </div>
    <p class="scanner-hint">Apunta al código de barras</p>
  </div>
</div>

<!-- ═══ MODAL SINCRONIZAR CARRITO ═══ -->
<div class="modal-overlay" *ngIf="showSyncModal" (click)="showSyncModal = false">
  <div class="modal-box sync-modal" (click)="$event.stopPropagation()">
    <div class="modal-header">
      <h3>Sincronizar carrito</h3>
      <button class="modal-close" (click)="showSyncModal = false">×</button>
    </div>
    <div class="sync-body">
      <p>Usa el carrito compartido para pasar la venta entre PC y móvil con el mismo usuario.</p>
      <div class="sync-stats">
        <span><strong>{{ carrito.length }}</strong> en este dispositivo</span>
        <span><strong>{{ carritoCompartidoCount }}</strong> compartidos</span>
      </div>
      <button class="sync-action sync-action--primary" (click)="enviarCarritoActual()" [disabled]="syncingCart || carrito.length === 0">
        <mat-icon>upload</mat-icon>
        Enviar este carrito
      </button>
      <button class="sync-action" (click)="traerCarritoCompartido()" [disabled]="syncingCart">
        <mat-icon>download</mat-icon>
        Traer carrito compartido
      </button>
    </div>
  </div>
</div>

<!-- ═══ MODAL ÓRDENES EN ESPERA ═══ -->
<div class="modal-overlay" *ngIf="showOrdenesModal" (click)="cerrarOrdenesModal()">
  <div class="modal-box" style="width: 480px" (click)="$event.stopPropagation()">
    <div class="modal-header">
      <h3>Proformas guardadas</h3>
      <button class="modal-close" (click)="cerrarOrdenesModal()">×</button>
    </div>
    <div class="modal-body">
      <div class="empty-ordenes" *ngIf="ordenesEnEspera().length === 0">
        <mat-icon>inbox</mat-icon>
        <p>No hay proformas guardadas</p>
      </div>
      <table class="ordenes-table" *ngIf="ordenesEnEspera().length > 0">
        <thead>
          <tr>
            <th>Hora</th>
            <th>Cliente</th>
            <th>Items</th>
            <th>Total</th>
            <th>Acciones</th>
          </tr>
        </thead>
        <tbody>
          <tr *ngFor="let o of ordenesEnEspera()">
            <td class="mono text-sm">{{ o.fecha }}</td>
            <td>{{ o.cliente?.nombre_completo || 'Consumidor Final' }}</td>
            <td class="mono text-center">{{ o.items.length }}</td>
            <td class="mono text-red font-bold">Bs {{ o.total.toFixed(2) }}</td>
            <td>
              <div class="orden-actions">
                <button class="btn-recuperar" (click)="recuperarOrden(o)" matTooltip="Cargar proforma">
                  <mat-icon>restore</mat-icon>
                </button>
                <button class="btn-eliminar" (click)="eliminarOrden(o)" matTooltip="Eliminar proforma">
                  <mat-icon>delete_outline</mat-icon>
                </button>
              </div>
            </td>
          </tr>
        </tbody>
      </table>
    </div>
    <div class="modal-footer">
      <button class="btn-cancel" (click)="cerrarOrdenesModal()">Cerrar</button>
    </div>
  </div>
</div>

<!-- ═══ MODAL POST-VENTA ═══ -->
<div class="modal-overlay" *ngIf="showPostVentaModal()" (click)="showPostVentaModal.set(false)">
  <div class="modal-box modal-sm-center" (click)="$event.stopPropagation()">
    <div class="post-venta-body">
      <div class="post-venta-icon">
        <mat-icon>check_circle</mat-icon>
      </div>
      <h3 class="post-venta-title">Venta Exitosa</h3>
      <p class="post-venta-sub">Venta #{{ lastVentaResultado?.numero_nota }} guardada correctamente.</p>
      <p class="post-venta-question">¿Imprimir comprobante?</p>
      <div class="post-venta-actions">
        <button class="btn-post-ticket" (click)="postVentaImprimir('ticket')">
          <mat-icon>receipt_long</mat-icon>
          Ticket 80mm
        </button>
        <button class="btn-post-nota" (click)="postVentaImprimir('nota')">
          <mat-icon>description</mat-icon>
          Nota Carta
        </button>
      </div>
      <button class="btn-post-cerrar" (click)="postVentaCerrarSinImprimir()">
        Cerrar sin imprimir
      </button>
    </div>
  </div>
</div>

<!-- ═══ MODAL POST-VENTA ═══ -->
<div class="modal-overlay" *ngIf="showPostVentaModal()" (click)="showPostVentaModal.set(false)">
  <div class="modal-box modal-sm-center" (click)="$event.stopPropagation()">
    <div class="post-venta-body">
      <div class="post-venta-icon">
        <mat-icon>check_circle</mat-icon>
      </div>
      <h3 class="post-venta-title">Venta Exitosa</h3>
      <p class="post-venta-sub">Venta #{{ lastVentaResultado?.numero_nota }} guardada correctamente.</p>
      <p class="post-venta-question">¿Imprimir comprobante?</p>
      <div class="post-venta-actions">
        <button class="btn-post-ticket" (click)="postVentaImprimir('ticket')">
          <mat-icon>receipt_long</mat-icon>
          Ticket 80mm
        </button>
        <button class="btn-post-nota" (click)="postVentaImprimir('nota')">
          <mat-icon>description</mat-icon>
          Nota Carta
        </button>
      </div>
      <button class="btn-post-cerrar" (click)="postVentaCerrarSinImprimir()">
        Cerrar sin imprimir
      </button>
    </div>
  </div>
</div>

<!-- ═══ MODAL COBRAR ═══ -->
<div class="modal-overlay" *ngIf="showCobrarModal" (click)="showCobrarModal = false">
  <div class="modal-box cobrar-modal" (click)="$event.stopPropagation()">
    <div class="modal-header">
      <h3>Cobrar Venta</h3>
      <button class="modal-close" (click)="showCobrarModal = false">×</button>
    </div>

    <div class="cobrar-body">

      <div class="cobrar-items">
        <div *ngFor="let item of carrito" class="cobrar-item">
          <span class="cobrar-item-info">
            <span class="cobrar-item-qty">{{ usaConversionUnidad(item.producto) ? (item.cantidad | number:'1.0-3') + ' ' + (item.producto.unidad_venta || 'u') : (esProductoLiquido(item.producto) ? formatCantidadComercial(item.cantidad) : formatCantidad(item.cantidad)) }}</span>
            <span class="cobrar-item-name">{{ item.producto.nombre }}</span>
            <span *ngIf="item.nota_adicional" class="cobrar-item-nota">{{ item.nota_adicional }}</span>
          </span>
          <span class="cobrar-item-price mono">Bs {{ item.subtotal | number:'1.2-2' }}</span>
        </div>
      </div>

      <div class="cobrar-totals">
        <div class="cobrar-total-row">
          <span>Subtotal</span>
          <span class="mono">Bs {{ subtotal | number:'1.2-2' }}</span>
        </div>
        <div class="cobrar-total-row descuento">
          <span>Descuento</span>
          <div class="desc-input-wrap">
            <button class="desc-toggle" [class.active]="descuentoTipo === 'bs'" (click)="setDescuentoTipo('bs')" [disabled]="!canVender()">Bs</button>
            <button class="desc-toggle" [class.active]="descuentoTipo === '%'" (click)="toggleDescuentoTipo()" [disabled]="!canVender()">%</button>
            <input type="number" [ngModel]="descuento ?? ''"
              (ngModelChange)="onDescuentoChange($event)"
              class="desc-input" placeholder="0" min="0" [disabled]="!canVender()"
              [max]="descuentoTipo === '%' ? 100 : subtotal">
            <span class="desc-preview" *ngIf="descuento && descuentoTipo === '%'">
              = Bs {{ (subtotal * descuento / 100).toFixed(2) }}
            </span>
            <span class="desc-preview" *ngIf="descuento && descuentoTipo === 'bs'">
              = {{ (descuento / subtotal * 100).toFixed(1) }}%
            </span>
          </div>
        </div>
        <div class="cobrar-total-row acuenta" *ngIf="acuentaAplicado > 0">
          <span>A cuenta aplicado</span>
          <span class="mono">- Bs {{ acuentaAplicado | number:'1.2-2' }}</span>
        </div>
        <div class="cobrar-total-divider"></div>
        <div class="cobrar-total-row cobrar-total-final">
          <span>TOTAL A COBRAR</span>
          <span class="cobrar-total-valor mono">Bs {{ total | number:'1.2-2' }}</span>
        </div>
      </div>

      <div class="cobrar-pago">
        <span class="cobrar-label">Método de pago</span>
        <div class="pago-icons">
          <button class="pago-icon-btn" [class.active]="metodoPago === 'efectivo'" (click)="seleccionarMetodoPago('efectivo')" title="Efectivo" [disabled]="!canVender()">
            <mat-icon>payments</mat-icon>
          </button>
          <button class="pago-icon-btn" [class.active]="metodoPago === 'tarjeta'" (click)="seleccionarMetodoPago('tarjeta')" title="Tarjeta" [disabled]="!canVender()">
            <mat-icon>credit_card</mat-icon>
          </button>
          <button class="pago-icon-btn" [class.active]="metodoPago === 'qr'" (click)="seleccionarMetodoPago('qr')" title="QR" [disabled]="!canVender()">
            <mat-icon>qr_code</mat-icon>
          </button>
          <button class="pago-icon-btn" [class.active]="metodoPago === 'transferencia'" (click)="seleccionarMetodoPago('transferencia')" title="Transferencia" [disabled]="!canVender()">
            <mat-icon>account_balance</mat-icon>
          </button>
        </div>
      </div>

      <div class="cobrar-recibido" *ngIf="metodoPago === 'efectivo'">
        <div class="recibido-row">
          <label>Recibido</label>
          <input type="number"
            [ngModel]="montoRecibido ?? ''"
            (ngModelChange)="montoRecibido = $event ? +$event : null; calcularCambio()"
            class="recibido-input"
            placeholder="0"
            inputmode="decimal"
            [readonly]="isMobileView"
            (click)="openNumericPad('received')"
            >
        </div>
        <div class="recibido-shortcuts">
          <button type="button" class="recibido-chip"
            *ngFor="let monto of getMontosRapidos()"
            (click)="setMontoRecibido(monto)"
            [disabled]="!canVender()">
            Bs {{ monto | number:'1.0-2' }}
          </button>
        </div>
        <div class="cambio-row" *ngIf="montoRecibido">
          <span class="cambio-label">Cambio</span>
          <span class="cambio-valor" [class.negativo]="cambioCalc() < 0">
            Bs {{ cambioCalc() < 0 ? '— Monto insuficiente' : (cambioCalc() | number:'1.2-2') }}
          </span>
        </div>
      </div>

    </div>

    <div class="modal-footer cobrar-footer">
      <button class="btn-cancel" (click)="showCobrarModal = false">Cancelar</button>
      <button class="btn-confirmar-cobro"
        [disabled]="!canVender() || carrito.length === 0 || (metodoPago === 'efectivo' && (montoRecibido ?? 0) < total)"
        (click)="confirmarCobro()">
        <mat-icon>check_circle</mat-icon>
        COBRAR Bs {{ total | number:'1.2-2' }}
      </button>
    </div>
  </div>
</div>

</ng-container>

<!-- ═══ TOAST NOTIFICACIÓN ═══ -->
<div class="toast" [class.visible]="toastVisible()">
  <mat-icon>{{ toastIcon }}</mat-icon>
  <span>{{ toastMsg }}</span>
</div>

`,
  styles: [`
/* ═══════════════════════════════════════════════════════
   HOST — ocupa exactamente el espacio bajo el toolbar
═══════════════════════════════════════════════════════ */
:host {
  display: block;
  height: calc(100vh - 64px);
  height: calc(100dvh - 64px);
  overflow: hidden;
  --red:       #E8000E;
  --red-dim:   rgba(232, 0, 14, 0.10);
  --red-glow:  rgba(232, 0, 14, 0.25);
  --border:    #E5E7EB;
  --bg:        #F3F4F6;
  --white:     #FFFFFF;
  --text:      #111827;
  --muted:     #6B7280;
  --surface:   #F9FAFB;
  --success:   #059669;
  --radius:    8px;
}

/* ═══════════════════════════════════════════════════════
   LAYOUT PRINCIPAL
═══════════════════════════════════════════════════════ */
.pos-layout {
  display: flex;
  width: 100%;
  height: 100%;
  overflow: hidden;
  background: var(--bg);
}

/* ═══════════════════════════════════════════════════════
   PANEL IZQUIERDO
═══════════════════════════════════════════════════════ */
.center-area {
  flex: 1;
  min-width: 0;
  display: flex;
  flex-direction: column;
  height: 100%;
  overflow: hidden;
  background: var(--white);
}

/* Buscador */
.search-header {
  flex-shrink: 0;
  padding: 12px 16px 10px;
  background: var(--white);
  border-bottom: 1px solid var(--border);
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.mobile-cart-trigger { display: none; }

.search-bar {
  display: flex;
  align-items: center;
  background: var(--bg);
  border-radius: var(--radius);
  padding: 0 12px;
  height: 40px;
  border: 1.5px solid transparent;
  transition: all 150ms ease;
  gap: 8px;
}

.search-bar.focused,
.search-bar:focus-within {
  border-color: var(--red);
  background: var(--white);
  box-shadow: 0 0 0 3px var(--red-dim);
}

.search-icon { font-size: 20px; width: 20px; height: 20px; color: var(--muted); flex-shrink: 0; }

.search-input {
  flex: 1;
  border: none;
  outline: none;
  background: transparent;
  font-size: 0.92rem;
  color: var(--text);
}

.search-clear {
  width: 20px; height: 20px;
  border: none; background: #E5E7EB;
  border-radius: 50%; cursor: pointer;
  display: flex; align-items: center; justify-content: center;
  flex-shrink: 0;
  mat-icon { font-size: 13px; color: var(--muted); }
}

.search-camera {
  width: 28px; height: 28px;
  border: none; background: transparent;
  border-radius: 6px; cursor: pointer;
  display: flex; align-items: center; justify-content: center;
  flex-shrink: 0;
  color: var(--muted);
  transition: all 0.15s;
  mat-icon { font-size: 18px; width: 18px; height: 18px; }
  &:hover { color: var(--red); background: var(--red-dim); }
}

.search-hint {
  font-size: 0.7rem;
  color: #C0C0C0;
  flex-shrink: 0;
  white-space: nowrap;
}

/* Categorías */
.categories-bar {
  flex-shrink: 0;
  display: flex;
  gap: 6px;
  padding: 10px 16px;
  overflow-x: auto;
  background: var(--white);
  border-bottom: 1px solid var(--border);
  scrollbar-width: none;
}
.categories-bar::-webkit-scrollbar { display: none; }

.cat-chip {
  display: flex;
  align-items: center;
  gap: 6px;
  padding: 5px 12px;
  background: var(--cat-bg, #E5E7EB);
  border: 1.5px solid transparent;
  border-radius: 20px;
  cursor: pointer;
  white-space: nowrap;
  transition: all 150ms ease;
  flex-shrink: 0;
}

.cat-chip:hover { transform: translateY(-1px); box-shadow: 0 2px 8px rgba(0,0,0,0.08); }

.cat-chip.active {
  border-color: var(--red);
  box-shadow: 0 0 0 2px var(--red-dim);
}

.cat-name { font-size: 0.82rem; font-weight: 600; color: #374151; }
.cat-badge {
  font-size: 0.7rem;
  background: rgba(0,0,0,0.1);
  color: #374151;
  padding: 1px 6px;
  border-radius: 10px;
  font-weight: 600;
}

/* Breadcrumb */
.breadcrumb {
  flex-shrink: 0;
  display: flex;
  align-items: center;
  gap: 4px;
  padding: 6px 16px;
  background: var(--surface);
  border-bottom: 1px solid var(--border);
  font-size: 0.78rem;
}

.bc-link {
  display: flex; align-items: center; gap: 2px;
  border: none; background: none; cursor: pointer;
  color: var(--red); font-size: 0.78rem; font-weight: 500;
  mat-icon { font-size: 14px; }
}

.bc-sep { font-size: 16px; color: #CCC; }
.bc-current { font-weight: 600; color: var(--text); }
.bc-count { color: var(--muted); }

/* Grid productos — zona scrollable */
.products-scroll {
  flex: 1;
  min-height: 0;
  overflow-y: auto;
  padding: 12px 16px 20px;
  scrollbar-width: thin;
  scrollbar-color: rgba(232,0,14,0.2) transparent;
}
.products-scroll::-webkit-scrollbar { width: 4px; }
.products-scroll::-webkit-scrollbar-thumb { background: rgba(232,0,14,0.2); border-radius: 4px; }

.products-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(148px, 1fr));
  gap: 10px;
}

/* Tarjeta de producto */
.product-card {
  background: var(--white);
  border-radius: var(--radius);
  padding: 11px;
  border: 1.5px solid var(--border);
  cursor: pointer;
  transition: all 160ms ease;
  display: flex;
  flex-direction: column;
  gap: 4px;
  user-select: none;
}

.product-card:hover {
  border-color: var(--red);
  transform: translateY(-2px);
  box-shadow: 0 4px 14px var(--red-dim);
}

.product-card.in-cart {
  border-color: var(--red);
  background: #FFF8F8;
}

.product-card.agotado {
  opacity: 0.4;
  cursor: not-allowed;
  pointer-events: none;
}

.product-card.libre-stock {
  cursor: pointer;
  opacity: 1;
}

.product-card.libre-stock:hover {
  border-color: var(--red);
  transform: translateY(-2px);
  box-shadow: 0 4px 14px var(--red-dim);
}

.product-icon-placeholder {
  background: #F3F4F6;
  border-radius: 6px;
  display: flex;
  align-items: center;
  justify-content: center;
  svg {
    width: 22px;
    height: 22px;
    color: #9CA3AF;
  }
}

.shortcuts-row {
  display: flex;
  gap: 4px;
  margin-top: 4px;
  flex-wrap: wrap;
}

.vol-select {
  margin-top: 4px;
  width: 100%;
  padding: 3px 6px;
  border: 1px solid var(--border);
  border-radius: 5px;
  font-size: 0.75rem;
  font-weight: 600;
  color: var(--text);
  background: #F9FAFB;
  cursor: pointer;
  outline: none;
  &:focus { border-color: var(--red); }
}

.liquid-block {
  display: flex;
  flex-direction: column;
  gap: 4px;
  align-items: flex-start;
  min-width: 0;
}

.qty-row-liquid {
  display: flex;
  align-items: center;
  gap: 4px;
  padding: 2px 4px;
  flex-wrap: nowrap;
  width: fit-content;
  border-radius: 8px;
  background: linear-gradient(180deg, #FFFFFF 0%, #F9FAFB 100%);
  box-shadow: inset 0 0 0 1px rgba(209, 213, 219, 0.9);
}

.qty-gallon-input {
  width: 24px;
  border: none;
  outline: none;
  background: transparent;
  font-size: 0.74rem;
  font-weight: 700;
  font-family: 'JetBrains Mono', monospace;
  text-align: center;
  color: var(--text);

  &::-webkit-inner-spin-button,
  &::-webkit-outer-spin-button {
    -webkit-appearance: none;
    margin: 0;
  }

  &:focus { outline: 1px solid var(--red); border-radius: 3px; }
}

.qty-suffix {
  font-size: 0.64rem;
  font-weight: 700;
  color: var(--muted);
  letter-spacing: -0.02em;
}

.qty-frac-select {
  width: 74px;
  padding: 2px 16px 2px 4px;
  border: 1px solid rgba(209, 213, 219, 0.6);
  border-radius: 6px;
  font-size: 0.64rem;
  font-weight: 600;
  color: var(--text);
  background: rgba(255, 255, 255, 0.88);
  cursor: pointer;
  outline: none;
  appearance: none;
  background-image: linear-gradient(45deg, transparent 50%, #6B7280 50%), linear-gradient(135deg, #6B7280 50%, transparent 50%);
  background-position: calc(100% - 9px) 55%, calc(100% - 4px) 55%;
  background-size: 4px 4px, 4px 4px;
  background-repeat: no-repeat;

  &:focus { border-color: var(--red); background: rgba(232, 0, 14, 0.04); }
}

.free-liters-row {
  display: flex;
  align-items: center;
  gap: 6px;
  padding: 3px 6px;
  border: 1px dashed rgba(232, 0, 14, 0.45);
  border-radius: 7px;
  background: rgba(232, 0, 14, 0.04);
  font-size: 0.68rem;
  font-weight: 700;
  color: var(--text2);
}

.free-liters-input {
  width: 64px;
  border: 1px solid rgba(209, 213, 219, 0.85);
  border-radius: 5px;
  padding: 3px 5px;
  font-size: 0.72rem;
  font-family: 'JetBrains Mono', monospace;
  font-weight: 700;
  text-align: right;
  outline: none;

  &:focus {
    border-color: var(--red);
  }
}

.shortcut-pill {
  font-size: 0.65rem;
  font-weight: 600;
  padding: 2px 7px;
  border: 1px solid #D1D5DB;
  border-radius: 12px;
  background: #F9FAFB;
  color: #374151;
  cursor: pointer;
  transition: all 120ms;
  &:hover { background: #E5E7EB; border-color: #9CA3AF; }
  &:active { background: #D1D5DB; }
}

.shortcuts-row {
  display: flex;
  gap: 4px;
  margin-top: 4px;
  flex-wrap: wrap;
}

.product-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-bottom: 2px;
}

.product-code {
  font-size: 0.68rem;
  font-family: 'JetBrains Mono', 'Roboto Mono', monospace;
  color: var(--muted);
  background: var(--bg);
  padding: 2px 5px;
  border-radius: 3px;
}

.product-swatch {
  width: 22px; height: 22px;
  border-radius: 50%;
  flex-shrink: 0;
}

.product-image {
  width: 36px;
  height: 36px;
  object-fit: cover;
  border-radius: 6px;
  border: 1px solid #eee;
}

.product-name {
  font-size: 0.85rem;
  font-weight: 600;
  color: var(--text);
  line-height: 1.3;
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
  overflow: hidden;
}

.product-cat {
  font-size: 0.7rem;
  color: var(--muted);
}

.product-footer {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-top: 4px;
  flex-wrap: wrap;
  gap: 4px;
}

.product-price {
  font-size: 0.95rem;
  font-weight: 700;
  color: #374151;
  font-family: 'JetBrains Mono', 'Roboto Mono', monospace;
  &.precio-variable {
    font-size: 0.72rem;
    color: #9CA3AF;
    font-weight: 500;
  }
  .price-unit {
    font-size: 0.7rem;
    font-weight: 500;
    color: #9CA3AF;
  }
}

.product-thumb {
  width: 52px;
  height: 52px;
  object-fit: cover;
  border-radius: 8px;
  flex-shrink: 0;
  border: 1px solid var(--border);
}

.product-monogram {
  width: 52px;
  height: 52px;
  border-radius: 8px;
  flex-shrink: 0;
  display: flex;
  align-items: center;
  justify-content: center;
  font-size: 1.1rem;
  font-weight: 800;
  font-family: 'Barlow Condensed', 'Bebas Neue', sans-serif;
  letter-spacing: 0.5px;
}

.item-monogram-sm {
  width: 18px;
  height: 18px;
  border-radius: 3px;
  flex-shrink: 0;
  display: flex;
  align-items: center;
  justify-content: center;
  font-size: 0.55rem;
  font-weight: 800;
  font-family: 'Barlow Condensed', 'Bebas Neue', sans-serif;
  letter-spacing: 0.3px;
}

.product-icon-placeholder {
  width: 28px;
  height: 28px;
  border-radius: 5px;
  background: #F3F4F6;
  display: flex;
  align-items: center;
  justify-content: center;
  svg {
    width: 16px;
    height: 16px;
    color: #9CA3AF;
  }
}

.stock-badge {
  font-size: 0.65rem;
  font-weight: 700;
  padding: 2px 6px;
  border-radius: 10px;
}

 .agotado-badge { background: #FEE2E2; color: #991B1B; }
 .warn-badge    { background: #FEF3C7; color: #92400E; }
 .servicio-badge { background: #DBEAFE; color: #1E40AF; font-size: 0.6rem; }
    
    /* Nota adicional para colores preparados */
    .nota-adicional-row {
      margin-top: 8px;
      margin-bottom: 4px;
    }
    
    .nota-field {
      width: 100%;
    }
    
    .nota-field .mat-form-field-wrapper {
      padding-bottom: 0;
    }
    
    .nota-field .mat-form-field-infix {
      padding: 8px 0;
      border-top: 0;
    }

/* Controles cantidad en la card */
.qty-controls {
  display: flex;
  align-items: center;
  gap: 2px;
  background: var(--bg);
  border-radius: 5px;
  padding: 2px;
}

.qty-btn {
  width: 22px; height: 22px;
  border: none; border-radius: 4px;
  cursor: pointer; font-size: 15px; font-weight: 700;
  display: flex; align-items: center; justify-content: center;
  transition: all 120ms;
}
.qty-btn.minus { background: var(--white); color: #555; }
.qty-btn.minus:hover { background: #F3F4F6; }
.qty-btn.plus  { background: var(--red); color: white; }
.qty-btn.plus:hover { filter: brightness(1.1); }

.qty-num {
  min-width: 20px; text-align: center;
  font-size: 0.82rem; font-weight: 700;
  font-family: 'JetBrains Mono', monospace;
  color: var(--text);
}

/* Estado vacío */
.empty-search {
  grid-column: 1 / -1;
  display: flex; flex-direction: column;
  align-items: center; justify-content: center;
  padding: 48px 24px; gap: 10px;
  color: var(--muted);
  mat-icon { font-size: 40px; width: 40px; height: 40px; opacity: 0.3; }
  p { font-size: 0.9rem; }
  button {
    padding: 6px 16px; border: 1px solid var(--border);
    border-radius: 6px; background: none; cursor: pointer;
    font-size: 0.82rem; color: var(--red);
    &:hover { background: var(--red-dim); }
  }
}

/* ═══════════════════════════════════════════════════════
   PANEL DERECHO — CARRITO
═══════════════════════════════════════════════════════ */
.cart-panel {
  width: 400px;
  flex-shrink: 0;
  display: flex;
  flex-direction: column;
  height: 100%;          /* ← CLAVE */
  overflow: hidden;
  background: var(--white);
  border-left: 1px solid var(--border);
}

.cart-mobile-overlay { display: none; }

/* Header carrito */
.cart-header {
  flex-shrink: 0;
  padding: 10px 14px;
  border-bottom: 1px solid var(--border);
  background: var(--surface);
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.cart-title {
  display: flex;
  align-items: center;
  gap: 6px;
  font-weight: 700;
  font-size: 0.9rem;
  color: var(--text);
  mat-icon { color: var(--red); font-size: 20px; }
}

.cart-mobile-close { display: none; }

.orden-num {
  margin-left: auto;
  font-size: 0.75rem;
  font-family: 'JetBrains Mono', monospace;
  color: var(--muted);
  background: var(--bg);
  padding: 2px 8px;
  border-radius: 10px;
}

.cart-clear-btn {
  display: flex;
  align-items: center;
  justify-content: center;
  width: 30px; height: 30px;
  border: none;
  background: transparent;
  border-radius: 6px;
  cursor: pointer;
  color: var(--muted);
  transition: all 0.15s;
  mat-icon { font-size: 18px; width: 18px; height: 18px; }
  &:hover { color: var(--red); background: var(--red-dim); }
}

.cart-sync-btn {
  display: flex;
  align-items: center;
  justify-content: center;
  width: 30px;
  height: 30px;
  border: none;
  background: #EEF2FF;
  color: #3730A3;
  border-radius: 6px;
  cursor: pointer;
  transition: all 0.15s;
  mat-icon { font-size: 18px; width: 18px; height: 18px; }
  &:hover { background: #E0E7FF; color: #312E81; }
}

.sync-modal {
  width: min(380px, calc(100vw - 24px));
}

.sync-body {
  display: grid;
  gap: 12px;
  padding: 16px;

  p {
    margin: 0;
    color: var(--muted);
    font-size: 0.88rem;
    line-height: 1.35;
  }
}

.sync-stats {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 8px;

  span {
    padding: 10px;
    border: 1px solid var(--border);
    border-radius: 10px;
    background: var(--surface);
    color: var(--muted);
    font-size: 0.78rem;
    text-align: center;
  }

  strong {
    display: block;
    color: var(--text);
    font-size: 1.2rem;
  }
}

.sync-action {
  min-height: 44px;
  border: 1px solid var(--border);
  border-radius: 10px;
  background: var(--white);
  color: var(--text);
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 8px;
  font-weight: 800;
  cursor: pointer;

  &:disabled {
    opacity: 0.5;
    cursor: not-allowed;
  }
}

.sync-action--primary {
  border-color: var(--red);
  background: var(--red);
  color: white;
}

.cliente-controls {
  display: flex;
  gap: 6px;
  align-items: center;
}

.cliente-select {
  flex: 1;
  padding: 6px 10px;
  border: 1px solid var(--border);
  border-radius: var(--radius);
  font-size: 0.8rem;
  color: var(--text);
  background: var(--white);
  outline: none;
  &:focus { border-color: var(--red); }
}

.btn-nuevo-cliente {
  padding: 6px 10px;
  border: 1.5px solid var(--red);
  background: var(--white);
  border-radius: var(--radius);
  font-size: 0.75rem;
  font-weight: 600;
  color: var(--red);
  cursor: pointer;
  white-space: nowrap;
  transition: all 150ms;
  &:hover { background: var(--red); color: white; }
}

.prepared-client-panel {
  margin-top: 8px;
  border: 1px solid #dbeafe;
  border-radius: 12px;
  background: #f8fbff;
  padding: 8px;
}

.prepared-panel-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  margin-bottom: 8px;
  color: var(--text);
  strong { display: block; font-size: 0.82rem; }
  span { display: block; font-size: 0.72rem; color: #2563eb; font-weight: 700; }
  button { border: 0; background: transparent; cursor: pointer; color: var(--muted); }
  mat-icon { font-size: 18px; width: 18px; height: 18px; }
}

.prepared-mini-list { display: flex; flex-direction: column; gap: 6px; max-height: 220px; overflow: auto; }

.prepared-mini-card {
  border: 1px solid var(--border);
  border-left: 5px solid var(--prep-cat, #e5e7eb);
  border-radius: 10px;
  background: var(--white);
  padding: 8px;
  text-align: left;
  cursor: pointer;
  display: grid;
  gap: 4px;
  color: var(--text);
  &.ready { box-shadow: inset 0 0 0 999px rgba(5, 150, 105, 0.06); }
  &.pending { box-shadow: inset 0 0 0 999px rgba(245, 158, 11, 0.07); }
  &.work { box-shadow: inset 0 0 0 999px rgba(37, 99, 235, 0.06); }
  &.selected { outline: 2px solid #059669; background: #ecfdf5; }
}

.prep-num { color: var(--red); font-weight: 900; font-size: 0.82rem; }
.prep-main { font-weight: 800; font-size: 0.82rem; }
.prep-tags { display: flex; flex-wrap: wrap; gap: 5px; align-items: center; font-size: 0.7rem; }
.prep-tags b, .prep-tags em, .prep-tags strong { border-radius: 999px; padding: 3px 6px; font-style: normal; }
.prep-tags b { background: #eef2ff; color: #3730a3; }
.prep-tags em { background: #f3f4f6; color: #374151; }
.prep-tags strong { background: #fff7ed; color: #9a3412; }
.prep-tags strong.paid { background: #dcfce7; color: #166534; }
.prepared-load-all { margin-top: 8px; width: 100%; height: 34px; border: 0; border-radius: 9px; background: #111827; color: white; font-weight: 800; display: flex; align-items: center; justify-content: center; gap: 6px; cursor: pointer; }
.prepared-load-all mat-icon { font-size: 18px; width: 18px; height: 18px; }

/* Lista ítems — ÚNICA zona scrollable del carrito */
.cart-items {
  flex: 1;
  min-height: 0;         /* ← CRÍTICO */
  overflow-y: auto;
  scrollbar-width: thin;
  scrollbar-color: rgba(232,0,14,0.15) transparent;
}
.cart-items::-webkit-scrollbar { width: 3px; }
.cart-items::-webkit-scrollbar-thumb { background: rgba(232,0,14,0.2); border-radius: 3px; }

.cart-empty {
  height: 100%;
  display: flex; flex-direction: column;
  align-items: center; justify-content: center;
  gap: 8px; color: #CCC;
  mat-icon { font-size: 44px; width: 44px; height: 44px; }
  p { font-size: 0.85rem; color: #BBB; text-align: center; }
}

.cart-item {
  padding: 10px 14px;
  border-bottom: 1px solid #F5F5F5;
  transition: background 130ms;
  display: flex;
  flex-direction: column;
  gap: 6px;
  &:hover { background: #FFFAFA; }
}

.item-top {
  display: flex;
  align-items: center;
  gap: 8px;
}

.item-icon-only {
  width: 18px; height: 18px;
  border-radius: 4px; flex-shrink: 0;
  background: #F3F4F6;
  display: flex; align-items: center; justify-content: center;
  svg { width: 12px; height: 12px; color: #9CA3AF; }
}

.item-thumb {
  width: 32px; height: 32px;
  border-radius: 5px; flex-shrink: 0;
  object-fit: cover;
  border: 1px solid var(--border);
}

.item-monogram-sm {
  width: 32px; height: 32px;
  border-radius: 5px; flex-shrink: 0;
  display: flex;
  align-items: center;
  justify-content: center;
  font-size: 0.72rem;
  font-weight: 800;
  font-family: 'Barlow Condensed', 'Bebas Neue', sans-serif;
  letter-spacing: 0.3px;
}

.item-name-row {
  display: flex;
  align-items: center;
  gap: 4px;
  flex-wrap: wrap;
}

.nota-inline {
  height: 18px;
  padding: 1px 5px;
  font-size: 0.65rem;
  font-family: 'JetBrains Mono', monospace;
  border: 1px solid #D1D5DB;
  border-radius: 4px;
  background: #F9FAFB;
  color: var(--text);
  outline: none;
  max-width: 100px;
  &::placeholder { color: #9CA3AF; font-size: 0.6rem; }
  &:focus { border-color: var(--red); background: white; }
}

.nota-wrap {
  position: relative;
  display: inline-flex;
  flex-direction: column;
}

.nota-fields {
  display: flex;
  align-items: center;
  gap: 4px;
}

.color-suggestions {
  position: absolute;
  top: calc(100% + 4px);
  left: 0;
  z-index: 20;
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 4px;
  padding: 6px;
  width: 220px;
  max-width: 280px;
  background: #FFFFFF;
  border: 1px solid #E5E7EB;
  border-radius: 10px;
  box-shadow: 0 10px 24px rgba(0,0,0,0.12);
}

.color-option {
  border: 1px solid #E5E7EB;
  background: #F9FAFB;
  border-radius: 999px;
  padding: 4px 8px;
  font-size: 0.66rem;
  font-weight: 600;
  color: #374151;
  cursor: pointer;
  text-align: left;

  &:hover {
    border-color: var(--red);
    color: var(--red);
    background: #FEE2E2;
  }
}

.color-inline { width: 82px; }
.codigo-inline { width: 72px; }

.item-info {
  flex: 1; min-width: 0;
  display: flex; flex-direction: column;
  .item-name {
    font-size: 0.82rem; font-weight: 600;
    color: var(--text);
    white-space: nowrap; overflow: hidden; text-overflow: ellipsis;
  }
  .item-code {
    font-size: 0.68rem;
    font-family: 'JetBrains Mono', monospace;
    color: var(--muted);
  }
}

.item-delete {
  width: 22px; height: 22px;
  border: none; background: transparent;
  color: #CCC; cursor: pointer;
  font-size: 18px; line-height: 1;
  border-radius: 50%;
  display: flex; align-items: center; justify-content: center;
  transition: all 130ms;
  flex-shrink: 0;
  &:hover { background: #FEE2E2; color: var(--red); }
}

.item-bottom {
  display: flex;
  align-items: center;
  gap: 4px;
}

.price-edit {
  display: flex;
  align-items: center;
  background: var(--bg);
  border: 1px solid var(--border);
  border-radius: 5px;
  padding: 0 4px;
  height: 24px;
  flex-shrink: 0;
  &:focus-within { border-color: var(--red); }
}

.price-label { font-size: 0.75rem; color: var(--muted); }

.price-input {
  width: 42px; border: none; outline: none;
  background: transparent; font-size: 0.76rem;
  font-family: 'JetBrains Mono', monospace;
  text-align: right; color: var(--text);
}

.qty-row {
  display: flex;
  align-items: center;
  background: var(--bg);
  border: 1px solid var(--border);
  border-radius: 5px;
  overflow: hidden;
  flex-shrink: 0;
}

.qty-sm {
  width: 22px; height: 26px;
  border: none; background: transparent;
  cursor: pointer; font-size: 14px; font-weight: 700;
  color: var(--muted); transition: all 120ms;
  &.minus:hover { background: #F3F4F6; color: var(--text); }
  &.plus:hover  { background: var(--red); color: white; }
}

.qty-val {
  min-width: 24px; text-align: center;
  font-size: 0.82rem; font-weight: 700;
  font-family: 'JetBrains Mono', monospace;
}

.qty-decimal-input {
  width: 56px; border: none; outline: none;
  background: transparent; font-size: 0.82rem; font-weight: 700;
  font-family: 'JetBrains Mono', monospace; text-align: center;
  color: var(--text);
  &::-webkit-inner-spin-button, &::-webkit-outer-spin-button { -webkit-appearance: none; }
  &:focus { outline: 1px solid var(--red); border-radius: 3px; }
}

.item-total {
  margin-left: auto;
  font-size: 0.88rem; font-weight: 700;
  color: var(--red);
  font-family: 'JetBrains Mono', monospace;
  flex-shrink: 0;
}

/* ═══════════════════════════════════════════════════════
   FOOTER DEL CARRITO — SIEMPRE VISIBLE ABAJO
═══════════════════════════════════════════════════════ */
.cart-footer {
  flex-shrink: 0;        /* ← NUNCA se encoge */
  display: flex;
  flex-direction: column;
  gap: 10px;
  padding: 12px 14px;
  background: var(--white);
  border-top: 1.5px solid var(--border);
  box-shadow: 0 -4px 16px rgba(0,0,0,0.04);
}

.cart-footer-total {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 4px 0;
  span:first-child {
    font-size: 0.88rem;
    font-weight: 600;
    color: var(--text);
  }
  .total-valor {
    font-size: 1.25rem;
    font-weight: 700;
    color: var(--red);
    font-family: 'JetBrains Mono', monospace;
  }
}

/* Totales */
.totals { display: flex; flex-direction: column; gap: 2px; }

.total-row {
  display: flex;
  justify-content: space-between;
  align-items: center;
  font-size: 0.85rem;
  color: var(--muted);
  padding: 3px 0;
}

.total-row.descuento { align-items: center; }

.desc-input-wrap {
  display: flex; align-items: center;
  background: var(--bg); border: 1px solid var(--border);
  border-radius: 5px; padding: 0 8px; height: 28px;
  &:focus-within { border-color: var(--red); }
}
.desc-toggle {
  font-size: 0.7rem; font-weight: 700;
  padding: 2px 6px; border-radius: 3px;
  border: 1px solid var(--border); background: var(--bg);
  color: var(--muted); cursor: pointer; margin-right: 4px;
  &.active { background: var(--red); color: white; border-color: var(--red); }
  &:hover { border-color: var(--red); }
}
.desc-prefix { font-size: 0.75rem; color: var(--muted); }
.desc-input {
  width: 50px; border: none; outline: none;
  background: transparent; font-size: 0.82rem;
  text-align: right; color: var(--text);
  font-family: 'JetBrains Mono', monospace;
}
.desc-preview {
  font-size: 0.65rem; color: var(--muted);
  margin-left: 4px; white-space: nowrap;
}

.total-divider {
  height: 1.5px; background: var(--border);
  margin: 4px 0;
}

.total-row.total-final {
  font-size: 1.05rem;
  font-weight: 700;
  color: var(--text);
}
.total-valor {
  font-size: 1.15rem;
  font-weight: 700;
  color: var(--red);
  font-family: 'JetBrains Mono', monospace;
}
.mono { font-family: 'JetBrains Mono', monospace; }

/* Métodos de pago */
.metodos {
  display: flex;
  gap: 6px;
}

.pago-icons {
  display: flex;
  gap: 4px;
  align-items: center;
}

.pago-icon-btn {
  width: 28px;
  height: 28px;
  border: 1.5px solid var(--border);
  border-radius: 6px;
  background: var(--surface);
  color: var(--muted);
  display: flex;
  align-items: center;
  justify-content: center;
  cursor: pointer;
  transition: all 150ms;
  mat-icon { font-size: 15px; width: 15px; height: 15px; }
  &:hover { border-color: #374151; color: #374151; }
  &.active { background: #374151; border-color: #374151; color: white; }
}

.metodo-btn {
  flex: 1;
  height: 36px;
  border: 1.5px solid #D1D5DB;
  border-radius: var(--radius);
  background: #FFFFFF;
  color: #6B7280;
  font-size: 0.75rem;
  font-weight: 600;
  cursor: pointer;
  display: flex; align-items: center; justify-content: center; gap: 4px;
  transition: all 150ms;
  mat-icon { font-size: 16px; width: 16px; height: 16px; }
  &:hover { border-color: #374151; color: #374151; background: #F9FAFB; }
  &.active { background: #374151; border-color: #374151; color: white; }
}

.metodo-select {
  flex: 1;
  height: 36px;
  border: 1.5px solid var(--border);
  border-radius: var(--radius);
  background: #F9FAFB;
  color: var(--text);
  font-size: 0.75rem;
  font-weight: 600;
  padding: 0 8px;
  cursor: pointer;
  outline: none;
  &:focus { border-color: #374151; background: white; }
}

/* Monto recibido */
.recibido-section {
  display: flex; flex-direction: column; gap: 5px;
}

.recibido-shortcuts {
  display: flex;
  gap: 6px;
  flex-wrap: wrap;
}

.recibido-chip {
  border: 1px solid var(--border);
  background: var(--surface);
  color: var(--text);
  border-radius: 999px;
  padding: 6px 10px;
  font-size: 0.76rem;
  font-weight: 700;
  font-family: 'JetBrains Mono', monospace;
  cursor: pointer;
  transition: all 150ms;

  &:hover:not(:disabled) {
    border-color: var(--red);
    color: var(--red);
    background: var(--white);
  }

  &:disabled {
    opacity: 0.45;
    cursor: not-allowed;
  }
}

.recibido-row {
  display: flex; align-items: center; gap: 10px;
  label { font-size: 0.82rem; color: var(--muted); min-width: 60px; }
}

.recibido-input {
  flex: 1; height: 36px;
  border: 1.5px solid var(--border); border-radius: var(--radius);
  padding: 0 12px; background: var(--bg);
  font-size: 0.95rem; font-family: 'JetBrains Mono', monospace;
  font-weight: 600; color: var(--text);
  text-align: right; outline: none;
  transition: border-color 150ms;
  &:focus { border-color: var(--red); background: var(--white); box-shadow: 0 0 0 3px var(--red-dim); }
}

.recibido-input::-webkit-outer-spin-button,
.recibido-input::-webkit-inner-spin-button,
.desc-input::-webkit-outer-spin-button,
.desc-input::-webkit-inner-spin-button,
.price-input::-webkit-outer-spin-button,
.price-input::-webkit-inner-spin-button,
.qty-decimal-input::-webkit-outer-spin-button,
.qty-decimal-input::-webkit-inner-spin-button {
  -webkit-appearance: none;
  margin: 0;
}

.cambio-row {
  display: flex; justify-content: space-between;
  align-items: center; padding: 4px 6px;
  background: #ECFDF5; border-radius: 5px;
}

.cambio-label { font-size: 0.78rem; color: #065F46; font-weight: 500; }

.cambio-valor {
  font-size: 0.9rem; font-weight: 700;
  color: var(--success);
  font-family: 'JetBrains Mono', monospace;
  &.negativo { color: var(--red); background: var(--red-dim); padding: 2px 8px; border-radius: 4px; }
}

/* Botón COBRAR */
.cobrar-btn {
  width: 100%; height: 50px;
  background: var(--red); color: white;
  border: none; border-radius: var(--radius);
  font-size: 1rem; font-weight: 700;
  letter-spacing: 0.06em; cursor: pointer;
  display: flex; align-items: center; justify-content: center; gap: 8px;
  box-shadow: 0 4px 14px var(--red-glow);
  transition: all 180ms ease;
  mat-icon { font-size: 20px; }
  &:hover:not(:disabled) {
    filter: brightness(1.08);
    transform: translateY(-1px);
    box-shadow: 0 6px 20px rgba(232,0,14,0.35);
  }
  &:active:not(:disabled) { transform: translateY(0); }
  &:disabled {
    background: #E5E7EB; color: #9CA3AF;
    box-shadow: none; cursor: not-allowed;
  }
}

.guardar-btn {
  flex: 1; height: 32px;
  background: transparent; border: 1px solid var(--border);
  border-radius: var(--radius); color: var(--muted);
  font-size: 0.78rem; cursor: pointer;
  display: flex; align-items: center; justify-content: center; gap: 4px;
  transition: all 150ms;
  mat-icon { font-size: 15px; }
  &:hover:not(:disabled) { border-color: var(--red); color: var(--red); }
  &:disabled { opacity: 0.4; cursor: not-allowed; }
}

.ordenes-row {
  display: flex; gap: 6px;
}

.cargar-btn {
  height: 32px; padding: 0 10px;
  background: var(--surface); border: 1px solid var(--border);
  border-radius: var(--radius); color: var(--text);
  font-size: 0.78rem; font-weight: 500; cursor: pointer;
  display: flex; align-items: center; justify-content: center; gap: 4px;
  transition: all 150ms;
  mat-icon { font-size: 15px; }
  &:hover { border-color: var(--red); color: var(--red); }
}

.mobile-cart-bar { display: none; }

.keypad-overlay {
  position: fixed;
  inset: 0;
  background: rgba(0, 0, 0, 0.5);
  z-index: 1200;
  display: flex;
  align-items: flex-end;
  justify-content: center;
}

.keypad-sheet {
  width: min(420px, 100%);
  background: var(--white);
  border-radius: 18px 18px 0 0;
  padding: 14px 14px calc(14px + env(safe-area-inset-bottom));
  box-shadow: 0 -18px 40px rgba(0, 0, 0, 0.22);
}

.keypad-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  margin-bottom: 10px;
}

.keypad-sub {
  font-size: 0.76rem;
  color: var(--muted);
  margin-top: 2px;
}

.keypad-close {
  width: 34px;
  height: 34px;
  border: none;
  border-radius: 50%;
  background: var(--bg);
  color: var(--muted);
  display: flex;
  align-items: center;
  justify-content: center;
}

.keypad-display {
  min-height: 54px;
  border: 1.5px solid var(--border);
  border-radius: 12px;
  background: var(--surface);
  display: flex;
  align-items: center;
  justify-content: flex-end;
  padding: 0 14px;
  font-size: 1.4rem;
  font-weight: 800;
  font-family: 'JetBrains Mono', monospace;
  color: var(--text);
  margin-bottom: 12px;
}

.keypad-grid {
  display: grid;
  grid-template-columns: repeat(4, 1fr);
  gap: 8px;
}

.keypad-key {
  min-height: 52px;
  border: 1px solid var(--border);
  border-radius: 12px;
  background: var(--white);
  color: var(--text);
  font-size: 1.05rem;
  font-weight: 800;
  font-family: 'JetBrains Mono', monospace;
}

.keypad-key--wide {
  grid-column: span 2;
}

.keypad-key--danger {
  color: var(--red);
  background: #FEF2F2;
}

.keypad-key--muted {
  background: var(--surface);
  color: var(--muted);
}

.keypad-key--success {
  background: var(--red);
  color: white;
}

/* ═══ MODAL ÓRDENES ═══ */
.empty-ordenes {
  display: flex; flex-direction: column;
  align-items: center; justify-content: center;
  padding: 40px; gap: 10px; color: var(--muted);
  mat-icon { font-size: 40px; width: 40px; height: 40px; opacity: 0.3; }
  p { font-size: 0.88rem; color: #AAA; }
}

.ordenes-table {
  width: 100%; border-collapse: collapse;
  font-size: 0.82rem;
  th {
    text-align: left; padding: 8px 10px;
    background: var(--bg); color: var(--muted);
    font-size: 0.72rem; font-weight: 600;
    text-transform: uppercase; letter-spacing: 0.05em;
    border-bottom: 1px solid var(--border);
  }
  td {
    padding: 8px 10px;
    border-bottom: 1px solid #F5F5F5;
    color: var(--text);
  }
  tr:hover td { background: #FAFAFA; }
}

.mono { font-family: 'JetBrains Mono', 'Roboto Mono', monospace; }
.text-sm { font-size: 0.72rem; }
.text-center { text-align: center; }
.text-red { color: var(--red); }
.font-bold { font-weight: 700; }

.orden-actions {
  display: flex; gap: 4px; align-items: center;
}

.btn-recuperar {
  width: 28px; height: 28px;
  border: 1px solid #059669; background: #ECFDF5;
  border-radius: 5px; cursor: pointer;
  display: flex; align-items: center; justify-content: center;
  color: #059669; transition: all 120ms;
  mat-icon { font-size: 16px; }
  &:hover { background: #059669; color: white; }
}

.btn-eliminar {
  width: 28px; height: 28px;
  border: 1px solid #991B1B; background: #FEF2F2;
  border-radius: 5px; cursor: pointer;
  display: flex; align-items: center; justify-content: center;
  color: #991B1B; transition: all 120ms;
  mat-icon { font-size: 16px; }
  &:hover { background: #991B1B; color: white; }
}

/* ═══ MODAL POST-VENTA ═══ */
.modal-sm-center {
  width: 360px;
  text-align: center;
}

.post-venta-body {
  padding: 28px 24px;
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 12px;
}

.post-venta-icon {
  mat-icon {
    font-size: 48px;
    width: 48px;
    height: 48px;
    color: var(--success);
  }
}

.post-venta-title {
  margin: 0;
  font-size: 1.1rem;
  font-weight: 700;
  color: var(--text);
}

.post-venta-sub {
  margin: 0;
  font-size: 0.82rem;
  color: var(--muted);
}

.post-venta-question {
  margin: 0;
  font-size: 0.9rem;
  font-weight: 600;
  color: var(--text);
}

.post-venta-actions {
  display: flex;
  gap: 10px;
  width: 100%;
}

.btn-post-ticket,
.btn-post-nota {
  flex: 1;
  padding: 12px 8px;
  border-radius: var(--radius);
  border: none;
  font-size: 0.82rem;
  font-weight: 600;
  cursor: pointer;
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 4px;
  transition: all 150ms;
  mat-icon { font-size: 24px; }
}

.btn-post-ticket {
  background: #FEF2F2;
  color: #991B1B;
  &:hover { background: #FEE2E2; filter: brightness(0.95); }
}

.btn-post-nota {
  background: #EFF6FF;
  color: #1E40AF;
  &:hover { background: #DBEAFE; filter: brightness(0.95); }
}

.btn-post-cerrar {
  border: none;
  background: transparent;
  color: var(--muted);
  font-size: 0.78rem;
  cursor: pointer;
  padding: 6px;
  &:hover { color: var(--text); }
}

/* ═══ TOAST */

/* ═══════════════════════════════════════════════════════
   MODAL NUEVO CLIENTE
═══════════════════════════════════════════════════════ */
.modal-overlay {
  position: fixed; inset: 0;
  background: rgba(0,0,0,0.45);
  display: flex; align-items: center; justify-content: center;
  z-index: 1000;
  animation: fadeIn 150ms ease;
}

.modal-box {
  background: var(--white);
  border-radius: 12px; width: 360px;
  box-shadow: 0 20px 60px rgba(0,0,0,0.2);
  animation: slideUp 200ms ease;
}

.modal-header {
  display: flex; justify-content: space-between; align-items: center;
  padding: 16px 20px; border-bottom: 1px solid var(--border);
  h3 { margin: 0; font-size: 1rem; color: var(--text); font-weight: 700; }
}

.modal-close {
  width: 28px; height: 28px;
  border: none; background: var(--bg);
  border-radius: 50%; font-size: 1.2rem;
  cursor: pointer; color: var(--muted);
  display: flex; align-items: center; justify-content: center;
  &:hover { background: #FEE2E2; color: var(--red); }
}

.modal-body { padding: 20px; }

.form-group {
  margin-bottom: 14px;
  label { display: block; font-size: 0.82rem; font-weight: 500; color: #374151; margin-bottom: 5px; }
}

.form-input {
  width: 100%; padding: 9px 12px;
  border: 1.5px solid var(--border); border-radius: var(--radius);
  font-size: 0.88rem; color: var(--text); outline: none;
  box-sizing: border-box;
  &:focus { border-color: var(--red); box-shadow: 0 0 0 3px var(--red-dim); }
}

.modal-footer {
  display: flex; gap: 10px; padding: 14px 20px;
  border-top: 1px solid var(--border);
}

.btn-cancel {
  flex: 1; padding: 9px;
  border: 1px solid var(--border); background: var(--white);
  border-radius: var(--radius); font-size: 0.88rem;
  cursor: pointer; color: #374151;
  &:hover { background: var(--bg); }
}

.btn-save {
  flex: 1; padding: 9px;
  border: none; background: var(--red);
  border-radius: var(--radius); font-size: 0.88rem;
  font-weight: 600; cursor: pointer; color: white;
  &:hover:not(:disabled) { filter: brightness(1.08); }
  &:disabled { background: #E5E7EB; color: #9CA3AF; cursor: not-allowed; }
}

/* ═══ MODAL COBRAR ═══ */
.cobrar-modal {
  width: 520px;
  max-height: 85vh;
  overflow: hidden;
  display: flex;
  flex-direction: column;
}

.cobrar-body {
  padding: 16px 20px;
  overflow-y: auto;
  display: flex;
  flex-direction: column;
  gap: 14px;
  scrollbar-width: thin;
  scrollbar-color: rgba(232,0,14,0.15) transparent;
  &::-webkit-scrollbar { width: 3px; }
  &::-webkit-scrollbar-thumb { background: rgba(232,0,14,0.2); border-radius: 3px; }
}

.cobrar-items {
  display: flex;
  flex-direction: column;
  gap: 4px;
  max-height: 180px;
  overflow-y: auto;
  padding-right: 4px;
  scrollbar-width: thin;
  scrollbar-color: rgba(232,0,14,0.10) transparent;
  &::-webkit-scrollbar { width: 3px; }
  &::-webkit-scrollbar-thumb { background: rgba(232,0,14,0.15); border-radius: 3px; }
}

.cobrar-item {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 6px 10px;
  background: var(--surface);
  border-radius: 6px;
  font-size: 0.82rem;
}

.cobrar-item-info {
  display: flex;
  align-items: center;
  gap: 6px;
  min-width: 0;
  flex: 1;
}

.cobrar-item-qty {
  font-weight: 700;
  color: var(--muted);
  font-family: 'JetBrains Mono', monospace;
  font-size: 0.76rem;
  white-space: nowrap;
  flex-shrink: 0;
}

.cobrar-item-name {
  color: var(--text);
  font-weight: 500;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
  min-width: 0;
}

.cobrar-item-nota {
  font-size: 0.68rem;
  color: var(--red);
  font-weight: 600;
  white-space: nowrap;
  flex-shrink: 0;
}

.cobrar-item-price {
  font-size: 0.82rem;
  font-weight: 700;
  color: var(--text);
  font-family: 'JetBrains Mono', monospace;
  flex-shrink: 0;
  margin-left: 8px;
}

.cobrar-totals {
  display: flex;
  flex-direction: column;
  gap: 4px;
  padding: 0 4px;
}

.cobrar-total-row {
  display: flex;
  justify-content: space-between;
  align-items: center;
  font-size: 0.88rem;
  color: var(--muted);
  padding: 3px 0;
}

.cobrar-total-row.descuento {
  align-items: center;
}

.cobrar-total-divider {
  height: 1.5px;
  background: var(--border);
  margin: 4px 0;
}

.cobrar-total-final {
  font-size: 1.1rem;
  font-weight: 700;
  color: var(--text);
}

.cobrar-total-valor {
  font-size: 1.2rem;
  font-weight: 700;
  color: var(--red);
  font-family: 'JetBrains Mono', monospace;
}

.cobrar-pago {
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.cobrar-label {
  font-size: 0.8rem;
  font-weight: 600;
  color: var(--muted);
  text-transform: uppercase;
  letter-spacing: 0.04em;
}

.cobrar-recibido {
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.cobrar-footer {
  display: flex;
  gap: 10px;
  padding: 14px 20px;
  border-top: 1.5px solid var(--border);
  flex-shrink: 0;
}

.btn-confirmar-cobro {
  flex: 2;
  padding: 12px;
  border: none;
  background: var(--red);
  border-radius: var(--radius);
  font-size: 0.95rem;
  font-weight: 700;
  color: white;
  cursor: pointer;
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 6px;
  transition: all 150ms;
  mat-icon { font-size: 20px; }
  &:hover:not(:disabled) {
    filter: brightness(1.08);
    box-shadow: 0 4px 14px var(--red-glow);
  }
  &:disabled {
    background: #E5E7EB;
    color: #9CA3AF;
    cursor: not-allowed;
  }
}

@media (max-width: 900px) {
  .cobrar-modal {
    width: 100%;
    max-height: 85dvh;
    border-radius: 16px 16px 0 0;
    margin-top: auto;
  }
  .cobrar-body {
    padding: 12px 16px;
  }
  .cobrar-footer {
    padding: 12px 16px;
  }
}

/* ═══════════════════════════════════════════════════════
   TOAST
═══════════════════════════════════════════════════════ */
.toast {
  position: fixed; bottom: 24px; left: 50%; transform: translateX(-50%) translateY(80px);
  background: #1F2937; color: white;
  padding: 10px 20px; border-radius: 8px;
  display: flex; align-items: center; gap: 8px;
  font-size: 0.88rem; font-weight: 500;
  box-shadow: 0 8px 24px rgba(0,0,0,0.2);
  transition: transform 280ms cubic-bezier(0.34, 1.56, 0.64, 1), opacity 250ms;
  opacity: 0; z-index: 2000; pointer-events: none;
  mat-icon { font-size: 18px; }
  &.visible { transform: translateX(-50%) translateY(0); opacity: 1; }
}

/* ═══════════════════════════════════════════════════════
   ANIMACIONES
═══════════════════════════════════════════════════════ */
@keyframes fadeIn  { from { opacity: 0; } to { opacity: 1; } }
@keyframes slideUp { from { transform: translateY(16px); opacity: 0; } to { transform: translateY(0); opacity: 1; } }

/* ═══════════════════════════════════════════════════════
   RESPONSIVE
═══════════════════════════════════════════════════════ */
@media (max-width: 1100px) {
  .cart-panel { width: 340px; }
}

@media (max-width: 900px) {
  :host { height: calc(100dvh - 56px); }
  .pos-layout {
    display: flex;
    flex-direction: column;
    position: relative;
  }
  .center-area {
    flex: 0 0 30dvh;
    height: auto;
    min-height: 210px;
    max-height: 32dvh;
    border-bottom: 1px solid var(--border);
  }
  .center-area.has-scanner {
    flex: 0 0 30dvh;
    min-height: 210px;
    max-height: 32dvh;
  }
  .center-area.no-scanner {
    flex: 0 0 30dvh;
    min-height: 210px;
    max-height: 32dvh;
  }
  .search-header {
    padding: 8px 10px 6px;
    gap: 0;
  }
  .search-bar {
    height: 42px;
    padding: 0 10px;
  }
  .search-camera {
    width: 42px;
    height: 42px;
    margin-right: -10px;
    border-left: 1px solid var(--border);
    border-radius: 0 var(--radius) var(--radius) 0;
    color: var(--red);
    background: var(--white);
    mat-icon { font-size: 22px; width: 22px; height: 22px; }
  }
  .search-hint {
    display: none;
  }
  .categories-bar {
    padding: 6px 10px;
    gap: 5px;
  }
  .cat-chip {
    padding: 4px 9px;
  }
  .cat-name {
    font-size: 0.75rem;
  }
  .cat-badge {
    font-size: 0.64rem;
    padding: 0 5px;
  }
  .breadcrumb {
    display: none;
  }
  .products-scroll {
    padding: 8px 10px 10px;
  }
  .products-grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
    gap: 7px;
  }
  .product-card {
    padding: 8px;
    gap: 3px;
  }
  .product-header {
    min-height: 28px;
  }
  .product-thumb,
  .product-monogram {
    width: 30px;
    height: 30px;
  }
  .product-code,
  .product-cat,
  .stock-badge {
    font-size: 0.62rem;
  }
  .product-name {
    font-size: 0.78rem;
    line-height: 1.15;
  }
  .product-footer {
    align-items: center;
  }
  .product-price {
    font-size: 0.78rem;
  }
  .mobile-scanner-panel {
    display: flex !important;
  }
  .mobile-cart-trigger {
    display: none;
    align-items: center;
    justify-content: space-between;
    gap: 10px;
    width: 100%;
    min-height: 42px;
    padding: 0 12px;
    border: 1.5px solid var(--border);
    border-radius: var(--radius);
    background: var(--surface);
    color: var(--text);
    font-size: 0.82rem;
    font-weight: 600;
    cursor: pointer;
  }
  .cart-mobile-overlay {
    display: none;
    position: fixed;
    inset: 56px 0 0 0;
    background: rgba(0, 0, 0, 0.45);
    z-index: 109;
  }
  .cart-panel {
    position: static;
    flex: 1 1 auto;
    width: 100%;
    min-height: 0;
    height: auto;
    border-left: none;
    border-top: 1.5px solid var(--border);
    z-index: 1;
    transform: none;
    transition: none;
    box-shadow: none;
  }
  .cart-header {
    padding: 7px 10px;
    gap: 5px;
  }
  .cart-title {
    font-size: 0.82rem;
    gap: 5px;
  }
  .cart-title mat-icon {
    font-size: 18px;
    width: 18px;
    height: 18px;
  }
  .orden-num {
    font-size: 0.68rem;
    padding: 1px 6px;
  }
  .cart-sync-btn,
  .change-client-btn,
  .cart-clear-btn {
    width: 34px;
    height: 34px;
  }
  .prepared-client-panel {
    margin-top: 4px;
    padding: 6px;
  }
  .prepared-mini-list {
    max-height: 88px;
  }
  .cart-item {
    padding: 7px 10px;
    gap: 5px;
  }
  .item-thumb,
  .item-monogram-sm {
    width: 28px;
    height: 28px;
  }
  .item-name {
    font-size: 0.78rem;
  }
  .item-code {
    font-size: 0.66rem;
  }
  .qty-sm {
    width: 34px;
    height: 32px;
    font-size: 17px;
  }
  .price-edit,
  .qty-row {
    min-height: 32px;
  }
  .cart-footer-total {
    padding: 0;
  }
  .cart-footer-total .total-valor {
    font-size: 1.08rem;
  }
  .cart-panel.mobile-open { transform: none; }
  .cart-mobile-close {
    display: none;
  }
  .mobile-cart-bar {
    display: none;
    position: fixed;
    align-items: center;
    justify-content: space-between;
    gap: 12px;
    min-height: 54px;
    padding: 0 14px;
    border: none;
    border-radius: 14px;
    background: var(--red);
    color: white;
    box-shadow: 0 10px 24px rgba(232, 0, 14, 0.35);
    font-size: 0.88rem;
    font-weight: 700;
    cursor: pointer;
  }
  .mobile-cart-bar__left { display: inline-flex; align-items: center; gap: 8px; }
  .mobile-cart-bar__right { font-family: 'JetBrains Mono', monospace; }
  .cart-footer {
    gap: 8px;
    padding: 8px 10px calc(8px + env(safe-area-inset-bottom));
  }
  .pago-icon-btn {
    width: 34px;
    height: 34px;
    mat-icon { font-size: 18px; width: 18px; height: 18px; }
  }
  .recibido-input {
    height: 42px;
    font-size: 1rem;
  }
  .cobrar-btn {
    height: 48px;
    font-size: 0.95rem;
  }
  .guardar-btn,
  .cargar-btn {
    height: 42px;
    font-weight: 700;
  }
}

.mobile-scanner-panel {
  display: none;
  flex: 1;
  min-height: 0;
  flex-direction: column;
  background: #050505;
}

.mobile-scanner-view {
  position: relative;
  flex: 1;
  min-height: 0;
  overflow: hidden;
  background: #000;

  video {
    width: 100%;
    height: 100%;
    object-fit: cover;
  }
}

.mobile-scanner-view .scanner-frame {
  width: min(46vw, 150px);
  height: min(46vw, 150px);
}

.mobile-scanner-status {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 8px;
  min-height: 42px;
  padding: 8px 12px;
  background: #111;
  color: #d1d5db;
  font-size: 0.84rem;
  font-weight: 700;

  mat-icon {
    color: #22c55e;
    font-size: 19px;
    width: 19px;
    height: 19px;
  }

  &.error {
    color: #fecaca;
    background: #3f0b0b;

    mat-icon { color: #f87171; }
  }
}

.scanner-collapse-btn {
  margin-left: auto;
  background: none;
  border: none;
  color: #d1d5db;
  cursor: pointer;
  display: flex;
  align-items: center;
  padding: 4px;

  mat-icon { font-size: 18px; width: 18px; height: 18px; }

  &:hover { color: #fff; }
}

/* ── Picker de cliente móvil ── */
.mobile-client-pick {
  display: flex;
  flex-direction: column;
  height: 100%;
  padding: 20px 16px;
  gap: 14px;
  overflow-y: auto;
  background: var(--white);
}

.client-pick-header {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 8px;
  padding: 12px 0;

  mat-icon {
    font-size: 48px;
    width: 48px;
    height: 48px;
    color: var(--red);
  }

  h2 {
    font-size: 1.3rem;
    font-weight: 700;
    color: var(--text);
    margin: 0;
  }
}

.sync-banner {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 12px 16px;
  background: #DBEAFE;
  color: #1E40AF;
  border-radius: 10px;
  font-size: 0.88rem;
  font-weight: 600;

  mat-icon { font-size: 20px; width: 20px; height: 20px; }
}

.client-pick-search {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 10px 14px;
  background: var(--bg);
  border-radius: 10px;
  border: 1.5px solid var(--border);

  mat-icon { color: var(--muted); font-size: 20px; width: 20px; height: 20px; }

  input {
    flex: 1;
    border: none;
    background: transparent;
    font-size: 0.95rem;
    color: var(--text);
    outline: none;
    font-family: inherit;

    &::placeholder { color: var(--muted); }
  }
}

.pick-default {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 10px;
  min-height: 56px;
  padding: 0 20px;
  border: none;
  border-radius: 12px;
  background: var(--red);
  color: white;
  font-size: 1.05rem;
  font-weight: 700;
  cursor: pointer;
  transition: filter 150ms;

  mat-icon { font-size: 22px; width: 22px; height: 22px; }

  &:hover { filter: brightness(1.08); }
}

.pick-synced {
  display: flex;
  align-items: center;
  gap: 10px;
  min-height: 48px;
  padding: 0 16px;
  border: 2px solid #2563EB;
  border-radius: 10px;
  background: #EFF6FF;
  color: #1E40AF;
  font-size: 0.95rem;
  font-weight: 600;
  cursor: pointer;
  transition: background 150ms;

  mat-icon { font-size: 20px; width: 20px; height: 20px; }

  small {
    margin-left: auto;
    font-weight: 400;
    opacity: 0.7;
  }

  &:hover { background: #DBEAFE; }
}

.client-pick-results {
  display: flex;
  flex-direction: column;
  gap: 6px;
  flex: 1;
  overflow-y: auto;
}

.pick-result {
  display: flex;
  align-items: center;
  justify-content: space-between;
  min-height: 44px;
  padding: 0 16px;
  border: 1.5px solid var(--border);
  border-radius: 8px;
  background: var(--surface);
  font-size: 0.93rem;
  font-weight: 500;
  color: var(--text);
  cursor: pointer;
  transition: background 120ms;

  small {
    color: var(--muted);
    font-size: 0.8rem;
  }

  &:hover { background: #F3F4F6; }
}

.pick-new {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 8px;
  min-height: 44px;
  border: 1.5px dashed var(--border);
  border-radius: 10px;
  background: transparent;
  color: var(--muted);
  font-size: 0.9rem;
  font-weight: 600;
  cursor: pointer;
  transition: all 150ms;

  mat-icon { font-size: 18px; width: 18px; height: 18px; }

  &:hover {
    border-color: var(--red);
    color: var(--red);
    background: var(--red-dim);
  }
}

.change-client-btn {
  display: flex;
  align-items: center;
  justify-content: center;
  width: 28px;
  height: 28px;
  border: none;
  border-radius: 6px;
  background: var(--bg);
  color: var(--muted);
  cursor: pointer;
  transition: all 120ms;

  mat-icon { font-size: 16px; width: 16px; height: 16px; }

  &:hover {
    background: var(--red-dim);
    color: var(--red);
  }
}

@media (max-width: 480px) {
  .products-grid { grid-template-columns: repeat(2, 1fr); }
  .cliente-controls {
    flex-wrap: wrap;
  }
  .cliente-select,
  .btn-nuevo-cliente {
    width: 100%;
  }
  .recibido-row {
    align-items: stretch;
    flex-direction: column;
    gap: 6px;
  }
  .recibido-row label {
    min-width: 0;
  }
  .recibido-shortcuts {
    overflow-x: auto;
    flex-wrap: nowrap;
    padding-bottom: 2px;
  }
  .recibido-chip {
    flex: 0 0 auto;
  }
  .ordenes-row {
    flex-direction: row;
  }
  .mobile-cart-bar {
    left: 8px;
    right: 8px;
    bottom: 8px;
  }
}

/* ── Scanner Cámara ── */
.scanner-overlay {
  z-index: 2000;
  background: rgba(0,0,0,0.85);
}

.scanner-box {
  position: relative;
  width: 90vw;
  max-width: 420px;
  background: #000;
  border-radius: 16px;
  overflow: hidden;
  padding: 0;
}

.scanner-close {
  position: absolute;
  top: 8px;
  right: 8px;
  z-index: 10;
  width: 32px; height: 32px;
  border: none;
  background: rgba(255,255,255,0.2);
  color: #fff;
  border-radius: 50%;
  font-size: 20px;
  cursor: pointer;
  display: flex; align-items: center; justify-content: center;
}

.scanner-view {
  position: relative;
  width: 100%;
  height: 280px;
  background: #000;

  video {
    width: 100%;
    height: 100%;
    object-fit: cover;
  }
}

.scanner-frame {
  position: absolute;
  top: 50%; left: 50%;
  transform: translate(-50%, -50%);
  width: min(70vw, 220px);
  height: min(70vw, 220px);
  border: 2px solid rgba(232,0,14,0.8);
  border-radius: 8px;
  box-shadow: 0 0 0 9999px rgba(0,0,0,0.4);
}

.scanner-hint {
  text-align: center;
  padding: 12px;
  margin: 0;
  font-size: 0.85rem;
  color: #aaa;
  background: #111;
}
  `]
})
export class VentaRapida implements AfterViewInit, OnDestroy {
  private ventasService = inject(VentasService);
  private posSessionService = inject(PosSessionService);
  private syncStatus = inject(SyncStatusService);
  private preparadosService = inject(PreparadosService);
  private dialog = inject(MatDialog);
  private snackBar = inject(MatSnackBar);
  private reportingService = inject(ReportingService);
  public authService = inject(AuthService);
  private route = inject(ActivatedRoute);
  private router = inject(Router);
  private filterPersistence = inject(FilterPersistenceService);
  private sucursalContext = inject(SucursalContextService);
  private posSession: PosSession | null = null;
  private posSessionSyncing = false;
  private restoredLocalCartWithItems = false;
  private posSessionSubs: Subscription[] = [];
  private syncRefreshSub: Subscription | null = null;

  canVender(): boolean { return true; }

  canCrearCliente(): boolean { return this.authService.canPage('ventas') || this.authService.canModuleAction('clientes', 'editar'); }

  backendUrl = '';
  coloresPredeterminados = ['Beige', 'Perlado', 'Aluminio', 'Gris', 'Plateado', 'Bronce', 'Blanco', 'Negro', 'Rojo', 'Azul', 'Amarillo', 'Verde'];
  isMobileView = typeof window !== 'undefined' ? window.innerWidth <= 900 : false;
  mobileCartOpen = false;
  showNumericPad = false;
  numericPadValue = '';
  numericPadTarget: NumericPadTarget | null = null;
  fraccionesGalon = [
    { label: 'Sin fracción', value: 0 },
    { label: '1/16', value: 0.225 },
    { label: '1/8', value: 0.45 },
    { label: '3/16', value: 0.675 },
    { label: '1/4', value: 0.9 },
    { label: '2/4', value: 1.8 },
    { label: '3/4', value: 2.7 },
    { label: 'Libre', value: -1 },
  ];
  colorSugeridoAbiertoFor: string | null = null;
  private liquidFocusTimer: ReturnType<typeof setTimeout> | null = null;

  @HostListener('window:resize')
  onResize() {
    this.syncViewport();
  }

  private syncViewport() {
    const wasMobile = this.isMobileView;
    this.isMobileView = typeof window !== 'undefined' ? window.innerWidth <= 900 : false;
    if (!this.isMobileView) {
      this.mobileCartOpen = false;
      this.detenerScannerMovil();
    }
  }

  private makeLineId(): string {
    return `line_${Date.now()}_${Math.random().toString(36).slice(2, 8)}`;
  }

  private ensureLineIds(items: CarritoItem[]) {
    return items.map(item => ({ ...item, lineId: item.lineId || this.makeLineId() }));
  }

  getInitials(nombre: string): string {
    return nombre.split(' ').slice(0, 2).map(w => w[0]).join('').toUpperCase();
  }

  getCategoriaColor(categoria: string): string {
    const cat = (categoria || '').toLowerCase();
    if (cat.includes('barniz')) return '#DBEAFE';
    if (cat.includes('pintura')) return '#FEF9C3';
    if (cat.includes('preparado')) return '#D1FAE5';
    if (cat.includes('esmalte')) return '#FEE2E2';
    if (cat.includes('thinner')) return '#F3E8FF';
    if (cat.includes('masilla')) return '#E5E7EB';
    return '#F9FAFB';
  }

  getCategoriaTextColor(categoria: string): string {
    const cat = (categoria || '').toLowerCase();
    if (cat.includes('barniz')) return '#1D4ED8';
    if (cat.includes('pintura')) return '#92400E';
    if (cat.includes('preparado')) return '#065F46';
    if (cat.includes('esmalte')) return '#991B1B';
    if (cat.includes('thinner')) return '#6B21A8';
    if (cat.includes('masilla')) return '#374151';
    return '#374151';
  }

  private categoriaSeVeComoPreparado(nombreCategoria?: string | null): boolean {
    const cat = (nombreCategoria || '').toLowerCase();
    return cat.includes('preparado') || cat.includes('matizado');
  }

  private isProductoPreparado(p: Producto): boolean {
    return p.controlar_stock === false || !!p.esPreparado || this.categoriaSeVeComoPreparado(p.categoria);
  }

  usaConversionUnidad(p: Producto): boolean {
    return p.usa_conversion === true && (p.factor_conversion || 1) > 1;
  }

  esProductoLiquido(p: Producto): boolean {
    return this.isProductoPreparado(p) ||
      (p.unidad || '').toLowerCase().includes('litro') || (p.unidad || '').toLowerCase() === 'l';
  }

  getPasoCantidad(p: Producto): number {
    if (this.usaConversionUnidad(p)) return 1;
    return this.esProductoLiquido(p) ? 0.9 : 1;
  }

  getPrecioBasePorUnidad(p: Producto): number {
    if (p.esPreparado) return 0.9;
    if (this.usaConversionUnidad(p) && p.factor_conversion) return p.factor_conversion;
    return this.esProductoLiquido(p) ? (p.equivalencia_litros || 0.9) : 1;
  }

  calcularSubtotalProducto(p: Producto, cantidad: number, precioUnitario: number): number {
    if (this.usaConversionUnidad(p)) {
      return Number((precioUnitario * cantidad).toFixed(2));
    }
    if (this.esProductoLiquido(p)) {
      const base = this.getPrecioBasePorUnidad(p) || 1;
      return Number((precioUnitario * (cantidad / base)).toFixed(2));
    }
    return Number((precioUnitario * cantidad).toFixed(2));
  }

  getGalonesEnteros(cantidad: number): number {
    return Math.max(0, Math.floor(cantidad / 3.6));
  }

  getFraccionCantidad(cantidad: number): number {
    const resto = Number((cantidad - (this.getGalonesEnteros(cantidad) * 3.6)).toFixed(3));
    const match = this.fraccionesGalon.find(f => Math.abs(f.value - resto) < 0.001);
    return match?.value ?? 0;
  }

  setCantidadLiquida(item: CarritoItem, galones: number, fraccion: number) {
    item.cantidadLibreLitros = false;
    const total = Number((Math.max(0, Number(galones) || 0) * 3.6 + Math.max(0, Number(fraccion) || 0)).toFixed(3));
    this.setCantidad(item, total);
  }

  getSelectorFraccionCantidad(item: CarritoItem): number {
    return item.cantidadLibreLitros ? -1 : this.getFraccionCantidad(item.cantidad);
  }

  onFraccionLiquidaChange(item: CarritoItem, value: number) {
    const fraccion = Number(value);
    if (fraccion === -1) {
      item.cantidadLibreLitros = true;
      this.setCantidad(item, Math.max(0.001, Number(item.cantidad || 0)));
      return;
    }

    this.setCantidadLiquida(item, this.getGalonesEnteros(item.cantidad), fraccion);
  }

  setCantidadLibreLitros(item: CarritoItem, value: number | string) {
    const litros = Number(Number(value).toFixed(3));
    if (isNaN(litros) || litros <= 0) return;
    item.cantidadLibreLitros = true;
    this.setCantidad(item, litros);
  }

  abrirColoresSugeridos(lineId: string) {
    this.colorSugeridoAbiertoFor = lineId;
  }

  cerrarColoresSugeridos(lineId: string) {
    setTimeout(() => {
      if (this.colorSugeridoAbiertoFor === lineId) {
        this.colorSugeridoAbiertoFor = null;
      }
    }, 120);
  }

  seleccionarColorNota(item: CarritoItem, color: string) {
    item.nota_adicional = color;
    this.colorSugeridoAbiertoFor = null;
    this.actualizarPosItem(item);
  }

  getNotaVentaItem(item: CarritoItem): string | undefined {
    const partes: string[] = [];
    if (item.nota_adicional?.trim()) partes.push(item.nota_adicional.trim());
    if (item.cantidadLibreLitros) partes.push(`Litros libres: ${Number(item.cantidad || 0).toFixed(3)} L`);
    return partes.length ? partes.join(' | ') : undefined;
  }

  formatCantidadComercial(qty: number): string {
    const galones = this.getGalonesEnteros(qty);
    const fraccion = this.getFraccionCantidad(qty);
    const label = this.fraccionesGalon.find(f => f.value === fraccion)?.label || '';
    if (galones === 0) return label || '0';
    if (!fraccion) return `${galones} g`;
    return `${galones} g + ${label}`;
  }

  focusLiquidEditor(productId: string) {
    if (this.liquidFocusTimer) clearTimeout(this.liquidFocusTimer);
    this.liquidFocusTimer = setTimeout(() => {
      const selector = `[data-liquid-product-id="${productId}"] .qty-gallon-input`;
      const input = document.querySelector(selector) as HTMLInputElement | null;
      input?.focus();
      input?.select();
    }, 0);
  }

  toggleDescuentoTipo() {
    if (this.descuentoTipo === 'bs') {
      this.descuentoTipo = '%';
      if (this.descuento && this.descuento > 100) this.descuento = 100;
    } else {
      this.descuentoTipo = 'bs';
    }
    this.actualizarMetaPosSession();
  }

  setDescuentoTipo(tipo: 'bs' | '%') {
    this.descuentoTipo = tipo;
    if (tipo === '%' && this.descuento && this.descuento > 100) this.descuento = 100;
    this.actualizarMetaPosSession();
  }

  onDescuentoChange(value: any) {
    this.descuento = value ? +value : null;
    this.actualizarMetaPosSession();
  }

  @ViewChild('searchInput') searchInput!: ElementRef<HTMLInputElement>;
  @ViewChild('scannerVideo') scannerVideo!: ElementRef<HTMLVideoElement>;
  @ViewChild('mobileScannerVideo') mobileScannerVideo?: ElementRef<HTMLVideoElement>;

  busqueda = '';
  searchFocused = false;
  categoriaSeleccionada = 'todos';
  metodoPago = 'efectivo';
descuento: number | null = null;
  descuentoTipo: 'bs' | '%' = 'bs';
  clienteSeleccionado: Cliente | null = null;
  montoRecibido: number | null = null;
cambio = 0;  // solo para el recibo impreso que se genera en string template
  ordenesPreparadoEnCobro: any[] = [];
  showClienteModal = false;
  toastVisible = signal(false);
  toastMsg = '';
  toastIcon = 'check_circle';
  private toastTimer: ReturnType<typeof setTimeout> | null = null;
  private toastShowTimer: ReturnType<typeof setTimeout> | null = null;
  nuevoCliente = { nombre_completo: '', nit: '', telefono: '' };
  numeroOrden = '';
  
  ordenesEnEspera = signal<OrdenEnEspera[]>([]);
  showOrdenesModal = false;
  
  showPostVentaModal = signal(false);
  showCobrarModal = false;
  showScannerModal = false;
  showSyncModal = false;
  syncingCart = false;
  lastVentaResultado: any = null;
  mobileScannerMessage = 'Iniciando cámara...';
  mobileScannerError = false;
  mobileScannerEnabled = false;
  mobileClientConfirmed = false;
  clienteBusqueda = '';
  clienteSincronizadoDelServidor: Cliente | null = null;

  private scannerRunning = false;
  private mobileScannerRunning = false;
  private scannerControls: any = null;
  private mobileScannerControls: any = null;
  private mobileBarcodeDetectorTimer: ReturnType<typeof setInterval> | null = null;
  private mobileScannerLastCode = '';
  private mobileScannerLastAt = 0;
  private scannerFormats = [
    BarcodeFormat.QR_CODE,
    BarcodeFormat.EAN_13,
    BarcodeFormat.EAN_8,
    BarcodeFormat.UPC_A,
    BarcodeFormat.UPC_E,
    BarcodeFormat.CODE_128,
    BarcodeFormat.CODE_39,
    BarcodeFormat.CODE_93,
    BarcodeFormat.ITF,
    BarcodeFormat.CODABAR,
    BarcodeFormat.DATA_MATRIX,
    BarcodeFormat.PDF_417,
  ];
  private codeReader = new BrowserMultiFormatReader(new Map<DecodeHintType, any>([
    [DecodeHintType.POSSIBLE_FORMATS, this.scannerFormats],
    [DecodeHintType.TRY_HARDER, true],
  ]), {
    delayBetweenScanAttempts: 120,
    delayBetweenScanSuccess: 700,
    tryPlayVideoTimeout: 5000,
  });

  private http = inject(HttpClient);
  private _scannerRemoteLast = 0;
  private _scannerRemoteTimer: any = null;

  selectedAlmacen = '';
  almacenes: any[] = [];
  loading = signal(false);

  sugerenciasClientes = signal<ClienteBusqueda[]>([]);
  mostrarSugerenciasCliente = signal(false);
  preparadosCliente = signal<OrdenPreparado[]>([]);
  anticipoPreparadosDisponible = signal(0);
  clientePreparadosPanelVisible = false;

  categorias = signal<Categoria[]>([]);
productos = signal<Producto[]>([]);
  clientes = signal<Cliente[]>([]);
  carrito: CarritoItem[] = [];

  get carritoCompartidoCount(): number {
    return this.posSession?.items?.length || 0;
  }

  private CLIENTE_DEFAULT = { id: '', nombre_completo: 'Consumidor Final', nit: '0' };
  private sucursalSub: Subscription | null = null;
  private sucursalActivaId = this.sucursalContext.id;

  ngAfterViewInit() {
    console.log('[POS] ngAfterViewInit');
    this.syncViewport();
    this.sucursalSub = this.sucursalContext.sucursal$.subscribe(sucursal => {
      const nextId = sucursal?.id || '';
      if (!nextId || nextId === this.sucursalActivaId) return;
      this.sucursalActivaId = nextId;
      this.resetVenta();
      this.filterPersistence.clear('pos_carrito');
      this.loadData();
      this.mostrarToast('Sucursal cambiada. Venta reiniciada', 'store');
    });
    this.loadData();
    this.cargarOrdenesEnEspera();
    this.resetVenta();
    setTimeout(() => this.searchInput?.nativeElement.focus(), 150);
    this.syncRefreshSub = this.syncStatus.refreshRequested$.subscribe(() => this.refrescarDesdeNavbar());
    window.addEventListener('keydown', this._onScannerKey, true);
    this._iniciarPollingRemoto();
  }

  ngOnDestroy() {
    window.removeEventListener('keydown', this._onScannerKey, true);
    this.sucursalSub?.unsubscribe();
    this.posSessionSubs.forEach(s => s.unsubscribe());
    this.syncRefreshSub?.unsubscribe();
    if (this.liquidFocusTimer) clearTimeout(this.liquidFocusTimer);
    if (this._scannerRemoteTimer) clearInterval(this._scannerRemoteTimer);
    if (this.toastTimer) clearTimeout(this.toastTimer);
    if (this.toastShowTimer) clearTimeout(this.toastShowTimer);
    this.detenerScannerMovil();
    this.detenerCamara();
  }

  private _iniciarPollingRemoto() {
    this._scannerRemoteTimer = setInterval(() => {
      this.http.get<{ barcode: string | null; timestamp: number }>(
        `/calculator/scanner/ultimo?desde=${this._scannerRemoteLast}`
      ).subscribe({
        next: (res) => {
          if (res.barcode && res.timestamp > this._scannerRemoteLast) {
            this._scannerRemoteLast = res.timestamp;
            this._buscarPorBarcodeScanner(res.barcode);
          }
        },
        error: () => {},
      });
    }, 1500);
  }

  async loadData() {
    this.loading.set(true);
    const sucursalId = this.sucursalContext.id;
    this.sucursalActivaId = sucursalId;

    this.ventasService.getAlmacenes().subscribe({
      next: (data) => {
        this.almacenes = data;
        if (data.length > 0) {
          // Buscar el almacén que pertenece a la sucursal del usuario
          if (sucursalId) {
            const found = data.find((a: any) => a.sucursal_id === sucursalId);
            if (!found) {
              this.selectedAlmacen = '';
              this.productos.set([]);
              this.loading.set(false);
              this.mostrarToast('No hay almacén disponible para la sucursal asignada. Verifique la sucursal del vendedor.', 'error');
              return;
            }
            this.selectedAlmacen = found.id;
          } else {
            this.selectedAlmacen = data[0].id;
          }
        }
        forkJoin({
          productos: this.ventasService.getProductos(),
          categorias: this.ventasService.getCategorias(),
          stock: this.ventasService.getStock(this.selectedAlmacen),
          clientes: this.ventasService.getClientes(),
        }).subscribe({
          next: ({ productos, categorias, stock, clientes }) => {
            const stockByProduct = new Map<string, number>();
            for (const s of stock || []) {
              stockByProduct.set(s.producto_id, Number(s.cantidad) || 0);
            }

            const cats = (categorias || []).map((c: any) => ({
              id: c.id,
              nombre: c.nombre,
              color: c.color || '#E5E7EB',
              cantidad: 0,
            }));
            this.categorias.set([{ id: 'todos', nombre: 'Todos', color: '#E5E7EB', cantidad: 0 }, ...cats]);

            const prods = (productos || []).map((p: any) => ({
              id: p.id,
              codigo: p.codigo,
              nombre: p.nombre,
              color: p.color || '#888888',
              precio: Number(p.precio_venta) || 0,
              costo: Number(p.precio_compra) || 0,
              stock: stockByProduct.get(p.id) ?? 0,
              categoria: p.categoria?.nombre || 'Sin categoría',
              color_pastel: p.categoria?.color_pastel || null,
              categoria_id: p.categoria_id,
              unidad: p.unidad || 'unidad',
              equivalencia_litros: Number(p.equivalencia_litros) || 1,
              usa_conversion: p.usa_conversion === true,
              unidad_venta: p.unidad_venta || p.unidad || 'unidad',
              factor_conversion: Number(p.factor_conversion) || 1,
              controlar_stock: p.controlar_stock,
              esPreparado: p.controlar_stock === false || this.categoriaSeVeComoPreparado(p.categoria?.nombre),
              codigo_barras: p.codigo_barras,
              imagen_url: p.imagen_url,
            }));
            this.productos.set(prods);
            this.actualizarConteoCategorias(prods);
            this.clientes.set(clientes || []);
            console.log('[POS] loadData completado, productos:', prods.length);
            this.restaurarEstadoCarrito();
            this.iniciarPosSessionCompartida();
            this.corregirPrecarga();
            this.cargarOrdenPreparadoDesdePOS();
            this.loading.set(false);
          },
          error: () => {
            this.mostrarToast('Error cargando datos de venta', 'error');
            this.loading.set(false);
          },
        });
      },
      error: () => {
        this.mostrarToast('Error cargando almacenes', 'error');
        this.loading.set(false);
      },
    });
  }

  private corregirPrecarga() {
    const raw = sessionStorage.getItem('corregir_venta');
    if (!raw) return;
    sessionStorage.removeItem('corregir_venta');

    try {
      const data = JSON.parse(raw);

      if (data.cliente) {
        this.clienteSeleccionado = data.cliente;
      }
      if (data.descuento !== null && data.descuento !== undefined) {
        this.descuento = data.descuento;
        this.descuentoTipo = data.descuentoTipo || 'bs';
      }
      this.metodoPago = data.metodoPago || 'efectivo';

      const prods = this.productos();
      this.carrito = (data.detalles || []).map((d: any) => {
        const p = prods.find(pr => pr.id === d.producto_id);
        const prod = p || {
          id: d.producto_id,
          codigo: d.codigo_manual || '',
          nombre: d.codigo_manual || d.producto_id.slice(0, 8),
          color: '#E8000E',
          precio: d.precioUnitario,
          stock: -1,
          categoria: '',
          unidad: 'L',
          controlar_stock: false,
          esPreparado: true,
        } as Producto;
        return {
          producto: prod,
          cantidad: d.cantidad,
          precioUnitario: d.precioUnitario,
          subtotal: d.subtotal,
          costoUnitario: 0,
          nota_adicional: d.nota_adicional || '',
          codigo_manual: d.codigo_manual || '',
        };
      });
    } catch (e) {
      console.error('Error precargando corrección:', e);
    }
    this.guardarEstadoCarrito();
  }

  private guardarEstadoCarrito() {
    const data = {
      carrito: this.carrito.map(item => ({
        producto_id: item.producto.id,
        cantidad: item.cantidad,
        precioUnitario: item.precioUnitario,
        subtotal: item.subtotal,
        costoUnitario: item.costoUnitario,
        nota_adicional: item.nota_adicional || '',
        codigo_manual: item.codigo_manual || '',
        cantidadLibreLitros: item.cantidadLibreLitros || false,
      })),
      cliente: this.clienteSeleccionado,
      descuento: this.descuento,
      descuentoTipo: this.descuentoTipo,
      metodoPago: this.metodoPago,
      selectedAlmacen: this.selectedAlmacen,
      ordenesPreparadoEnCobro: this.ordenesPreparadoEnCobro,
      sucursalId: this.sucursalContext.id,
      mobileClientConfirmed: this.mobileClientConfirmed,
      mobileScannerEnabled: this.mobileScannerEnabled,
    };
    console.log('[POS] guardarEstadoCarrito:', data.carrito.length, 'items');
    this.filterPersistence.save('pos_carrito', data);
  }

  private restaurarEstadoCarrito() {
    this.restoredLocalCartWithItems = false;
    const saved = this.filterPersistence.restore('pos_carrito') as {
      carrito?: any[];
      cliente?: any;
      descuento?: number | null;
      descuentoTipo?: string;
      metodoPago?: string;
      selectedAlmacen?: string;
      ordenesPreparadoEnCobro?: any[];
      sucursalId?: string;
      mobileClientConfirmed?: boolean;
      mobileScannerEnabled?: boolean;
    } | null;
    console.log('[POS] restaurarEstadoCarrito:', saved ? saved.carrito?.length : 'null', 'items');
    if (!saved?.carrito?.length) return;
    if (saved.sucursalId && saved.sucursalId !== this.sucursalContext.id) return;

    if (saved.descuento !== null && saved.descuento !== undefined) {
      this.descuento = saved.descuento;
      this.descuentoTipo = (saved.descuentoTipo || 'bs') as 'bs' | '%';
    }
    this.metodoPago = saved.metodoPago || 'efectivo';
    this.ordenesPreparadoEnCobro = saved.ordenesPreparadoEnCobro || [];
    if (saved.cliente) this.clienteSeleccionado = saved.cliente;
    if (saved.selectedAlmacen && this.almacenes.some((a: any) => a.id === saved.selectedAlmacen)) {
      this.selectedAlmacen = saved.selectedAlmacen;
    }
    if (saved.mobileClientConfirmed !== undefined) this.mobileClientConfirmed = saved.mobileClientConfirmed;
    if (saved.mobileScannerEnabled !== undefined) this.mobileScannerEnabled = saved.mobileScannerEnabled;

    const prods = this.productos();
    this.carrito = this.ensureLineIds((saved.carrito as any[]).map((d: any) => {
      const p = prods.find(pr => pr.id === d.producto_id);
      const prod = p || {
        id: d.producto_id,
        codigo: d.codigo_manual || '',
        nombre: d.codigo_manual || d.producto_id.slice(0, 8),
        color: '#E8000E',
        precio: d.precioUnitario,
        stock: -1,
        categoria: '',
        unidad: 'L',
        controlar_stock: false,
        esPreparado: true,
      } as Producto;
      return {
        producto: prod,
        cantidad: d.cantidad,
        precioUnitario: d.precioUnitario,
        subtotal: d.subtotal,
        costoUnitario: d.costoUnitario || 0,
        nota_adicional: d.nota_adicional || '',
        codigo_manual: d.codigo_manual || '',
        cantidadLibreLitros: d.cantidadLibreLitros || false,
      };
    }));
    this.restoredLocalCartWithItems = this.carrito.length > 0;
  }

  private iniciarPosSessionCompartida() {
    const sucursalId = this.sucursalContext.id;
    if (!sucursalId || !this.selectedAlmacen) return;

    this.posSessionService.connectRealtime();
    if (this.posSessionSubs.length === 0) {
      this.posSessionSubs.push(
        this.posSessionService.onCartUpdated().subscribe(msg => this.onPosSessionEvent(msg.data)),
        this.posSessionService.onCartCheckedOut().subscribe(msg => this.onPosSessionFinished(msg.data, 'Venta cobrada en otro dispositivo')),
        this.posSessionService.onCartCancelled().subscribe(msg => this.onPosSessionFinished(msg.data, 'Carrito cancelado en otro dispositivo')),
      );
    }

    this.recargarPosSession();
  }

  private recargarPosSession() {
    const sucursalId = this.sucursalContext.id;
    if (!sucursalId || !this.selectedAlmacen) return;
    this.posSessionService.getActive(sucursalId, this.selectedAlmacen).subscribe({
      next: session => {
        if (this.restoredLocalCartWithItems && this.carrito.length > 0 && (session.items || []).length === 0) {
          this.posSession = session;
          this.restoredLocalCartWithItems = false;
          this.reemplazarPosSessionConCarritoActual('Carrito local enviado al compartido');
          this.syncStatus.markSynced();
          return;
        }
        this.restoredLocalCartWithItems = false;
        this.aplicarPosSession(session);
        this.syncStatus.markSynced();
      },
      error: err => {
        this.mostrarToast(getErrorMessage(err, 'No se pudo sincronizar carrito'), 'error');
        this.syncStatus.markSynced();
      },
    });
  }

  private refrescarDesdeNavbar() {
    if (this.posSession) {
      this.recargarPosSession();
      return;
    }
    this.loadData();
  }

  private onPosSessionEvent(data: any) {
    if (!this.posSession || data?.session_id !== this.posSession.id) return;
    if (data?.version === this.posSession.version) return;
    this.recargarPosSession();
  }

  private onPosSessionFinished(data: any, message: string) {
    if (!this.posSession || data?.session_id !== this.posSession.id) return;
    this.posSession = null;
    this.resetVenta(false);
    this.mostrarToast(message, 'sync');
    this.recargarPosSession();
  }

  private aplicarPosSession(session: PosSession) {
    this.posSessionSyncing = true;
    const esCargaInicial = !this.posSession;
    this.posSession = session;
    this.metodoPago = session.metodo_pago || 'efectivo';
    this.descuento = session.descuento ?? null;
    this.descuentoTipo = (session.descuento_tipo || 'bs') as 'bs' | '%';

    const tieneItems = (session.items || []).length > 0;

    if (this.isMobileView && esCargaInicial && tieneItems && !this.mobileClientConfirmed) {
      this.clienteSincronizadoDelServidor = session.cliente_id
        ? (this.clientes().find(c => c.id === session.cliente_id) || null)
        : null;
      this.mobileClientConfirmed = false;
    } else if (this.isMobileView && esCargaInicial && tieneItems && this.mobileClientConfirmed) {
      this.clienteSeleccionado = session.cliente_id ? (this.clientes().find(c => c.id === session.cliente_id) || null) : null;
    } else if (this.isMobileView && esCargaInicial && !tieneItems) {
      this.clienteSincronizadoDelServidor = null;
      this.mobileClientConfirmed = false;
      this.clienteSeleccionado = null;
    } else {
      this.clienteSeleccionado = session.cliente_id ? (this.clientes().find(c => c.id === session.cliente_id) || null) : null;
    }

    const prods = this.productos();
    this.carrito = this.ensureLineIds((session.items || []).map(item => {
      const p = prods.find(pr => pr.id === item.producto_id);
      const prod = p || {
        id: item.producto_id,
        codigo: item.codigo_manual || '',
        nombre: item.codigo_manual || item.producto_id.slice(0, 8),
        color: '#E8000E',
        precio: item.precio_unitario,
        stock: -1,
        categoria: '',
        unidad: 'unidad',
        controlar_stock: false,
      } as Producto;
      return {
        posItemId: item.id,
        lineId: item.line_id || this.makeLineId(),
        producto: prod,
        cantidad: Number(item.cantidad) || 0,
        precioUnitario: Number(item.precio_unitario) || 0,
        subtotal: Number(item.subtotal) || 0,
        costoUnitario: Number(item.costo_unitario) || 0,
        nota_adicional: item.nota_adicional || '',
        codigo_manual: item.codigo_manual || '',
        cantidadLibreLitros: item.cantidad_libre_litros || false,
      } as CarritoItem;
    }));
    this.posSessionSyncing = false;
    this.guardarEstadoCarrito();
  }

  private posItemPayload(item: CarritoItem) {
    return {
      producto_id: item.producto.id,
      cantidad: item.cantidad,
      costo_unitario: item.costoUnitario || 0,
      precio_unitario: item.precioUnitario,
      subtotal: item.subtotal,
      nota_adicional: item.nota_adicional || undefined,
      codigo_manual: item.codigo_manual || undefined,
      cantidad_libre_litros: item.cantidadLibreLitros || false,
      line_id: item.lineId,
    };
  }

  private crearPosItem(item: CarritoItem) {
    if (!this.posSession || this.posSessionSyncing) return;
    this.posSessionService.addItem(this.posSession.id, this.posItemPayload(item)).subscribe({
      next: session => this.aplicarPosSession(session),
      error: err => this.mostrarToast(getErrorMessage(err, 'Error sincronizando carrito'), 'error'),
    });
  }

  actualizarPosItem(item: CarritoItem) {
    if (!this.posSession || !item.posItemId || this.posSessionSyncing) return;
    this.posSessionService.updateItem(this.posSession.id, item.posItemId, {
      ...this.posItemPayload(item),
      version: this.posSession.version,
    }).subscribe({
      next: session => this.aplicarPosSession(session),
      error: err => {
        if (err?.status === 409) this.recargarPosSession();
        this.mostrarToast(getErrorMessage(err, 'Error sincronizando carrito'), 'error');
      },
    });
  }

  private eliminarPosItem(item: CarritoItem) {
    if (!this.posSession || !item.posItemId || this.posSessionSyncing) return;
    this.posSessionService.deleteItem(this.posSession.id, item.posItemId, this.posSession.version).subscribe({
      next: session => this.aplicarPosSession(session),
      error: err => {
        if (err?.status === 409) this.recargarPosSession();
        this.mostrarToast(getErrorMessage(err, 'Error sincronizando carrito'), 'error');
      },
    });
  }

  private actualizarMetaPosSession() {
    if (!this.posSession || this.posSessionSyncing) return;
    this.posSessionService.updateSession(this.posSession.id, {
      cliente_id: this.clienteSeleccionado?.id || null,
      metodo_pago: this.metodoPago,
      descuento: this.descuento,
      descuento_tipo: this.descuentoTipo,
      version: this.posSession.version,
    } as any).subscribe({
      next: session => this.aplicarPosSession(session),
      error: err => {
        if (err?.status === 409) this.recargarPosSession();
      },
    });
  }

  private reemplazarPosSessionConCarritoActual(successMessage?: string) {
    if (!this.posSession) return;
    const sessionId = this.posSession.id;
    const version = this.posSession.version;
    this.syncingCart = true;
    this.posSessionService.replace(sessionId, {
      cliente_id: this.clienteSeleccionado?.id || null,
      metodo_pago: this.metodoPago,
      descuento: this.descuento,
      descuento_tipo: this.descuentoTipo,
      version,
      items: this.carrito.map(item => this.posItemPayload(item)),
    } as any).subscribe({
      next: session => {
        this.syncingCart = false;
        this.aplicarPosSession(session);
        if (successMessage) this.mostrarToast(successMessage, 'sync');
      },
      error: err => {
        this.syncingCart = false;
        if (err?.status === 409) this.recargarPosSession();
        this.mostrarToast(getErrorMessage(err, 'Error sincronizando carrito'), 'error');
      },
    });
  }

  abrirSyncModal() {
    this.showSyncModal = true;
    if (!this.posSession) this.recargarPosSession();
  }

  traerCarritoCompartido() {
    this.showSyncModal = false;
    this.recargarPosSession();
    this.mostrarToast('Carrito compartido actualizado', 'sync');
  }

  enviarCarritoActual() {
    this.showSyncModal = false;
    if (!this.posSession) {
      const sucursalId = this.sucursalContext.id;
      if (!sucursalId || !this.selectedAlmacen) return;
      this.syncingCart = true;
      this.posSessionService.getActive(sucursalId, this.selectedAlmacen).subscribe({
        next: session => {
          this.syncingCart = false;
          this.posSession = session;
          this.reemplazarPosSessionConCarritoActual('Carrito enviado a tus dispositivos');
        },
        error: err => {
          this.syncingCart = false;
          this.mostrarToast(getErrorMessage(err, 'No se pudo sincronizar carrito'), 'error');
        },
      });
      return;
    }
    this.reemplazarPosSessionConCarritoActual('Carrito enviado a tus dispositivos');
  }

  private cargarOrdenPreparadoDesdePOS() {
    const raw = sessionStorage.getItem('prepared_orders_to_pos') || sessionStorage.getItem('prepared_order_to_pos');
    if (!raw) return;
    sessionStorage.removeItem('prepared_orders_to_pos');
    sessionStorage.removeItem('prepared_order_to_pos');
    try {
      const parsed = JSON.parse(raw);
      const ordenes = Array.isArray(parsed) ? parsed : [parsed];
      this.cargarOrdenesPreparadoAlCarrito(ordenes);
      const first = ordenes[0];
      if (first?.cliente_id) {
        const found = this.clientes().find(c => c.id === first.cliente_id);
        if (found) this.clienteSeleccionado = found;
      }
    } catch (e) {
      console.error('Error cargando preparado al POS:', e);
      this.mostrarToast('Error cargando preparado al POS', 'error');
    }
  }

  private cargarOrdenesPreparadoAlCarrito(ordenes: OrdenPreparado[]) {
    const nuevas = ordenes.filter(o => !this.ordenesPreparadoEnCobro.some(x => x.id === o.id));
    if (nuevas.length === 0) return;
    const fallbackPreparado = this.productos().find(p => p.controlar_stock === false || p.esPreparado);
    const sinProducto = nuevas.find(orden => !this.productos().some(p => p.id === orden.producto_id));
    if (sinProducto && !fallbackPreparado) {
      this.mostrarToast('No existe producto libre/preparado para cargar al POS', 'error');
      return;
    }
    this.ordenesPreparadoEnCobro = [...this.ordenesPreparadoEnCobro, ...nuevas];
    const nuevosItems = nuevas.map(orden => {
      const productoPreparado = this.productos().find(p => p.id === orden.producto_id) || fallbackPreparado!;
      const totalOrden = Math.max(0, Number(orden.total) || 0);
      const litros = Math.max(0.001, Number(orden.cantidad) || 0.001);
      const precioPorLitro = Number((totalOrden / litros).toFixed(2));
      return {
        producto: productoPreparado,
        cantidad: litros,
        precioUnitario: precioPorLitro,
        subtotal: totalOrden,
        costoUnitario: productoPreparado.costo || 0,
        nota_adicional: `Preparado #${orden.numero_preparado}: ${orden.descripcion_preparado} (${litros.toFixed(3)} L, total Bs ${totalOrden.toFixed(2)})`,
        codigo_manual: orden.codigo_color || `PREP-${orden.numero_preparado}`,
        cantidadLibreLitros: true,
      } as CarritoItem;
    });
    this.carrito = this.ensureLineIds([...this.carrito, ...nuevosItems]);
    nuevosItems.forEach(item => this.crearPosItem(item));
    this.mostrarToast(`${nuevas.length} preparado(s) cargado(s) al POS`, 'palette');
    this.openMobileCart();
    this.guardarEstadoCarrito();
  }

  /** Bug 4: Actualiza el conteo de productos por categoría */
  actualizarConteoCategorias(prods: any[]) {
    const cats = this.categorias().map(c => ({ ...c, cantidad: 0 }));
    for (const p of prods) {
      const idx = cats.findIndex(c => c.id === p.categoria_id);
      if (idx >= 0) cats[idx].cantidad++;
    }
    // Actualizar también la categoría "Todos"
    const todosIdx = cats.findIndex(c => c.id === 'todos');
    if (todosIdx >= 0) cats[todosIdx].cantidad = prods.length;
    this.categorias.set(cats);
  }

  get productosFiltrados() {
    let lista = this.productos();
    if (this.categoriaSeleccionada !== 'todos')
      // Bug 2 fix: comparar categoria_id (UUID) en vez de categoria (nombre)
      lista = lista.filter(p => p.categoria_id && p.categoria_id.toLowerCase() === this.categoriaSeleccionada.toLowerCase());
    if (this.busqueda.trim()) {
      const b = this.busqueda.toLowerCase();
      lista = lista.filter(p =>
        p.nombre.toLowerCase().includes(b) ||
        p.codigo.toLowerCase().includes(b) ||
        (p.codigo_barras || '').toLowerCase().includes(b)
      );
    }
    return lista;
  }

  get categoriaActualNombre(): string {
    const cat = this.categorias().find(c => c.id === this.categoriaSeleccionada);
    return cat?.nombre || 'Todos';
  }

  selectCategoria(id: string) {
    this.categoriaSeleccionada = this.categoriaSeleccionada === id ? 'todos' : id;
  }

  getCantidadEnCarrito(p: Producto): number {
    return this.carrito
      .filter(c => c.producto.id === p.id)
      .reduce((sum, c) => sum + c.cantidad, 0);
  }

  agregarAlCarrito(p: Producto) {
    const delta = this.getPasoCantidad(p);
    const esLineaNueva = !!p.esPreparado || p.controlar_stock === false;
    const item = esLineaNueva ? null : this.carrito.find(c => c.producto.id === p.id);
    if (item) {
      const nuevaCant = p.esPreparado
        ? Number((item.cantidad + delta).toFixed(3))
        : item.cantidad + delta;
      if (p.controlar_stock !== false && nuevaCant > p.stock) {
        this.mostrarToast('Stock máximo alcanzado', 'warning');
        return;
      }
      item.cantidad = nuevaCant;
      item.subtotal = this.calcularSubtotalProducto(item.producto, nuevaCant, item.precioUnitario);
      if (this.esProductoLiquido(p) && !this.usaConversionUnidad(p)) this.focusLiquidEditor(p.id);
      this.actualizarPosItem(item);
    } else {
      const cantidadInicial = this.getPasoCantidad(p);
      if (p.controlar_stock !== false && cantidadInicial > p.stock) {
        this.mostrarToast('Stock máximo alcanzado', 'warning');
        return;
      }
      const precioUnitario = this.usaConversionUnidad(p) ? (p.precio / (p.factor_conversion || 1)) : p.precio;
      const nuevoItem = {
        lineId: this.makeLineId(),
        producto: p, cantidad: cantidadInicial,
        subtotal: this.calcularSubtotalProducto(p, cantidadInicial, precioUnitario), precioUnitario: precioUnitario, costoUnitario: p.costo || 0
      } as CarritoItem;
      this.carrito = [...this.carrito, nuevoItem];
      if (this.esProductoLiquido(p) && !this.usaConversionUnidad(p)) this.focusLiquidEditor(p.id);
      this.crearPosItem(nuevoItem);
    }
    this.guardarEstadoCarrito();
  }

  cambiarCantidad(item: CarritoItem, delta: number) {
    const nueva = Number((item.cantidad + delta).toFixed(3));
    if (nueva <= 0) {
      this.eliminarItem(this.carrito.indexOf(item));
    } else if (item.producto.controlar_stock === false || nueva <= item.producto.stock) {
      item.cantidad = nueva;
      item.subtotal = this.calcularSubtotalProducto(item.producto, nueva, item.precioUnitario);
      this.actualizarPosItem(item);
    }
    this.guardarEstadoCarrito();
  }

  setCantidad(item: CarritoItem, cantidad: number) {
    if (item.producto.controlar_stock === false || cantidad <= item.producto.stock) {
      item.cantidad = cantidad;
      item.subtotal = this.calcularSubtotalProducto(item.producto, cantidad, item.precioUnitario);
      this.actualizarPosItem(item);
    } else {
      this.mostrarToast('Stock máximo alcanzado', 'warning');
    }
    this.guardarEstadoCarrito();
  }

  cambiarCantidadInput(item: CarritoItem, event: Event) {
    const input = event.target as HTMLInputElement;
    const nueva = Number(Number(input.value).toFixed(3));
    if (isNaN(nueva) || nueva <= 0) {
      input.value = String(item.cantidad);
      return;
    }
    if (item.producto.controlar_stock === false || nueva <= item.producto.stock) {
      item.cantidad = nueva;
      item.subtotal = this.calcularSubtotalProducto(item.producto, nueva, item.precioUnitario);
      this.actualizarPosItem(item);
    } else {
      input.value = String(item.cantidad);
      this.mostrarToast('Stock máximo alcanzado', 'warning');
    }
  }

  cambiarCantidadCarrito(p: Producto, delta: number) {
    const item = this.carrito.find(c => c.producto.id === p.id);
    if (item) this.cambiarCantidad(item, delta);
    else if (delta > 0) this.agregarAlCarrito(p);
  }

  actualizarPrecio(item: CarritoItem, precio: number) {
    item.precioUnitario = precio;
    item.subtotal = this.calcularSubtotalProducto(item.producto, item.cantidad, precio);
    this.actualizarPosItem(item);
  }

  eliminarItem(idx: number) {
    const item = this.carrito[idx];
    if (idx >= 0) this.carrito = this.carrito.filter((_, i) => i !== idx);
    if (item) this.eliminarPosItem(item);
    this.guardarEstadoCarrito();
  }

  calcularCambio() {
    // montoRecibido changed, cambio will auto-update via cambioCalc() getter
  }

  get numericPadTitle(): string {
    switch (this.numericPadTarget?.type) {
      case 'price': return 'Precio';
      case 'qty': return 'Cantidad';
      case 'gallon': return 'Galones';
      case 'received': return 'Monto recibido';
      default: return 'Teclado';
    }
  }

  get numericPadSubtitle(): string {
    if (this.numericPadTarget?.type === 'received') return 'Cobro en efectivo';
    return this.numericPadTarget?.item?.producto?.nombre || 'Ingrese un valor';
  }

  openNumericPad(type: NumericPadTargetType, item?: CarritoItem) {
    if (!this.isMobileView) return;
    this.numericPadTarget = { type, item };
    if (type === 'received') this.numericPadValue = this.montoRecibido != null ? String(this.montoRecibido) : '';
    if (type === 'price' && item) this.numericPadValue = String(item.precioUnitario ?? '');
    if (type === 'qty' && item) this.numericPadValue = String(item.cantidad ?? '');
    if (type === 'gallon' && item) this.numericPadValue = String(this.getGalonesEnteros(item.cantidad));
    this.showNumericPad = true;
  }

  closeNumericPad() {
    this.showNumericPad = false;
    this.numericPadTarget = null;
    this.numericPadValue = '';
  }

  appendNumericPad(value: string) {
    if (value === '.' && this.numericPadValue.includes('.')) return;
    this.numericPadValue = `${this.numericPadValue}${value}`;
  }

  backspaceNumericPad() {
    this.numericPadValue = this.numericPadValue.slice(0, -1);
  }

  clearNumericPad() {
    this.numericPadValue = '';
  }

  applyNumericPad() {
    const parsed = Number(this.numericPadValue || '0');
    if (!this.numericPadTarget || Number.isNaN(parsed)) {
      this.closeNumericPad();
      return;
    }

    if (this.numericPadTarget.type === 'received') {
      this.montoRecibido = parsed;
      this.calcularCambio();
      this.closeNumericPad();
      return;
    }

    const item = this.numericPadTarget.item;
    if (!item) {
      this.closeNumericPad();
      return;
    }

    if (this.numericPadTarget.type === 'price') {
      this.actualizarPrecio(item, parsed);
    }

    if (this.numericPadTarget.type === 'qty') {
      if (parsed > 0) this.setCantidad(item, Number(parsed.toFixed(3)));
    }

    if (this.numericPadTarget.type === 'gallon') {
      this.setCantidadLiquida(item, Math.max(0, Math.floor(parsed)), this.getFraccionCantidad(item.cantidad));
    }

    this.closeNumericPad();
  }

  openMobileCart() {
    if (!this.isMobileView) return;
    this.mobileCartOpen = true;
  }

  closeMobileCart() {
    if (!this.isMobileView) return;
    this.mobileCartOpen = false;
  }

  toggleMobileCart() {
    if (!this.isMobileView) return;
    this.mobileCartOpen = !this.mobileCartOpen;
  }

  seleccionarMetodoPago(metodo: string) {
    this.metodoPago = metodo;
    if (metodo !== 'efectivo') {
      this.montoRecibido = null;
      this.guardarEstadoCarrito();
      this.actualizarMetaPosSession();
      return;
    }
    if ((this.montoRecibido ?? 0) < this.total) {
      this.montoRecibido = this.total;
    }
    this.guardarEstadoCarrito();
    this.actualizarMetaPosSession();
  }

  setMontoRecibido(monto: number) {
    this.montoRecibido = Number(monto.toFixed(2));
  }

  getMontosRapidos(): number[] {
    const total = this.total;
    if (!total) return [];

    const next5 = Math.ceil(total / 5) * 5;
    const next10 = Math.ceil(total / 10) * 10;
    const plus20 = total + 20;
    const plus50 = total + 50;

    return Array.from(new Set([
      Number(total.toFixed(2)),
      Number(next5.toFixed(2)),
      Number(next10.toFixed(2)),
      Number(plus20.toFixed(2)),
      Number(plus50.toFixed(2)),
    ])).sort((a, b) => a - b);
  }

  onClienteChange(cliente: any) {
    this.clienteSeleccionado = cliente;
    this.actualizarMetaPosSession();
    this.cargarPreparadosDelCliente(cliente?.id);
  }

  private cargarPreparadosDelCliente(clienteId?: string) {
    this.preparadosCliente.set([]);
    this.anticipoPreparadosDisponible.set(0);
    this.clientePreparadosPanelVisible = false;
    if (!clienteId) return;
    this.preparadosService.listarPorCliente(clienteId, this.sucursalContext.id || undefined).subscribe({
      next: res => {
        this.preparadosCliente.set(res.ordenes || []);
        this.anticipoPreparadosDisponible.set(Number(res.anticipo_disponible) || 0);
        this.clientePreparadosPanelVisible = (res.ordenes || []).length > 0;
      },
      error: () => {}
    });
  }

  isPreparadoCargado(o: OrdenPreparado): boolean {
    return this.ordenesPreparadoEnCobro.some(x => x.id === o.id);
  }

  togglePreparadoCliente(o: OrdenPreparado) {
    if (this.isPreparadoCargado(o)) return;
    this.cargarOrdenesPreparadoAlCarrito([o]);
  }

  cargarPreparadosListosCliente() {
    const ordenes = this.preparadosCliente().filter(o => o.estado === 'listo' && !this.isPreparadoCargado(o));
    if (ordenes.length === 0) {
      this.mostrarToast('No hay preparados listos por cargar', 'warning');
      return;
    }
    this.cargarOrdenesPreparadoAlCarrito(ordenes);
  }

  estadoPreparadoLabel(estado: string): string {
    const map: Record<string, string> = { pendiente: 'Pendiente', en_preparacion: 'En prep.', listo: 'Listo', recogido: 'Recogido', anulado: 'Anulado' };
    return map[estado] || estado;
  }

  onBuscarInput() {
    // El search ya filtra productosFiltrados computed
  }

  private _scannerBuf = '';
  private _scannerLast = 0;
  private _onScannerKey = (e: KeyboardEvent) => this._handleScannerKey(e);

  private isSecureCameraContext(): boolean {
    if (typeof window === 'undefined') return false;
    const host = window.location.hostname;
    return window.isSecureContext || host === 'localhost' || host === '127.0.0.1';
  }

  private async waitForMobileScannerVideo(): Promise<HTMLVideoElement | null> {
    for (let i = 0; i < 8; i++) {
      const video = this.mobileScannerVideo?.nativeElement;
      if (video) return video;
      await new Promise(resolve => setTimeout(resolve, 50));
    }
    return null;
  }

  private handleScannedCode(raw: string, source = 'camera') {
    const barcode = (raw || '').trim();
    if (!barcode || barcode.length < 3) return;

    const now = Date.now();
    if (barcode === this.mobileScannerLastCode && now - this.mobileScannerLastAt < 1500) return;

    this.mobileScannerLastCode = barcode;
    this.mobileScannerLastAt = now;
    this.mobileScannerError = false;
    this.mobileScannerMessage = `Escaneado: ${barcode}`;
    console.log(`[POS] ${source} detectado:`, barcode);
    this._buscarPorBarcodeScanner(barcode);

    setTimeout(() => {
      if (this.mobileScannerMessage === `Escaneado: ${barcode}`) {
        this.mobileScannerMessage = 'Apunta al código de barras';
      }
    }, 1200);
  }

  private startNativeBarcodeDetector(videoEl: HTMLVideoElement) {
    this.stopNativeBarcodeDetector();
    const BarcodeDetectorCtor = (window as any).BarcodeDetector;
    if (!BarcodeDetectorCtor) return;

    let detector: any;
    try {
      detector = new BarcodeDetectorCtor({
        formats: ['qr_code', 'ean_13', 'ean_8', 'upc_a', 'upc_e', 'code_128', 'code_39', 'code_93', 'itf', 'codabar', 'data_matrix', 'pdf417'],
      });
    } catch {
      detector = new BarcodeDetectorCtor();
    }

    this.mobileBarcodeDetectorTimer = setInterval(async () => {
      if (!this.mobileScannerEnabled || !this.mobileScannerRunning || videoEl.readyState < 2) return;
      try {
        const results = await detector.detect(videoEl);
        const value = results?.[0]?.rawValue || results?.[0]?.rawValueText;
        if (value) this.handleScannedCode(value, 'BarcodeDetector');
      } catch {
        // BarcodeDetector falla mientras el video aún no tiene frame usable.
      }
    }, 250);
  }

  private stopNativeBarcodeDetector() {
    if (this.mobileBarcodeDetectorTimer) clearInterval(this.mobileBarcodeDetectorTimer);
    this.mobileBarcodeDetectorTimer = null;
  }

  private _handleScannerKey(event: KeyboardEvent) {
    if (event.key === 'Shift' || event.key === 'Control' || event.key === 'Alt') return;

    const now = Date.now();
    const elapsed = now - this._scannerLast;

    if (event.key === 'Enter') {
      if (this._scannerBuf.length >= 3 && elapsed < 80) {
        event.preventDefault();
        event.stopImmediatePropagation();
        this._buscarPorBarcodeScanner(this._scannerBuf.trim());
        this._scannerBuf = '';
        this._scannerLast = 0;
      } else {
        this._scannerBuf = '';
        this._scannerLast = 0;
      }
      return;
    }

    if (event.key && event.key.length === 1) {
      if (elapsed < 60 || this._scannerBuf.length === 0) {
        this._scannerBuf += event.key;
        this._scannerLast = now;
        if (this._scannerBuf.length > 1) {
          event.preventDefault();
          event.stopImmediatePropagation();
        }
      } else {
        if (this._scannerBuf.length > 0) {
          this._volcarScannerBuf();
        }
        this._scannerBuf = '';
        this._scannerLast = 0;
      }
    }
  }

  private _volcarScannerBuf() {
    const chars = this._scannerBuf;
    this._scannerBuf = '';
    this.busqueda += chars;
    this.onBuscarInput();
  }

  private _buscarPorBarcodeScanner(barcode: string) {
    barcode = (barcode || '').trim();
    if (!barcode || barcode.length < 3) return;

    const prods = this.productos();
    let found = prods.find(p => p.codigo_barras && p.codigo_barras.trim() === barcode);
    if (!found) {
      found = prods.find(p => p.codigo && p.codigo.trim().toLowerCase() === barcode.toLowerCase());
    }
    if (!found) {
      found = prods.find(p => p.id === barcode);
    }

    if (found) {
      this.agregarAlCarrito(found);
      this.busqueda = '';
      this.mostrarToast(`Escaneado: ${found.nombre}`, 'check_circle');
    } else {
      this.busqueda = barcode;
      this.onBuscarInput();
      this.mostrarToast(`No encontrado: ${barcode}`, 'error');
      setTimeout(() => {
        if (this.busqueda === barcode) this.busqueda = '';
      }, 2500);
    }
  }

  private async iniciarScannerMovil() {
    if (!this.isMobileView || this.mobileScannerRunning) return;
    if (!this.mobileScannerEnabled) return;

    this.mobileScannerError = false;
    this.mobileScannerMessage = 'Solicitando permiso de cámara...';
    this.mobileScannerRunning = true;

    try {
      if (!this.isSecureCameraContext()) {
        this.mobileScannerError = true;
        this.mobileScannerMessage = 'La cámara requiere HTTPS o localhost';
        this.mobileScannerRunning = false;
        return;
      }

      const videoEl = await this.waitForMobileScannerVideo();
      if (!videoEl) {
        this.mobileScannerError = true;
        this.mobileScannerMessage = 'Cámara no disponible. Reintente.';
        this.mobileScannerRunning = false;
        return;
      }

      this.mobileScannerMessage = 'Apunta al código de barras';
      this.mobileScannerError = false;
      this.startNativeBarcodeDetector(videoEl);

      this.mobileScannerControls = await (this.codeReader as any).decodeFromConstraints({
        video: {
          facingMode: { ideal: 'environment' },
          width: { ideal: 1280 },
          height: { ideal: 720 },
        },
      }, videoEl, (result: any, err: any) => {
        if (err) {
          const name = err?.name || '';
          if (name && name !== 'NotFoundException' && name !== 'ChecksumException' && name !== 'FormatException') {
            console.warn('[POS] Scanner error callback:', err?.message || err);
          }
          return;
        }
        if (!result || !this.isMobileView || !this.canVender() || !this.mobileScannerEnabled) return;

        this.handleScannedCode(result.getText(), 'ZXing');
      });
    } catch (e: any) {
      console.error('[POS] Error iniciarScannerMovil:', e?.name, e?.message, e);
      this.mobileScannerRunning = false;
      this.mobileScannerError = true;
      if (e.name === 'NotAllowedError' || e.name === 'PermissionDeniedError') {
        this.mobileScannerMessage = 'Permiso denegado. ¿Aceptaste el permiso de cámara?';
      } else if (e.name === 'NotFoundError' || e.name === 'DevicesNotFoundError') {
        this.mobileScannerMessage = 'No se encontró cámara en el dispositivo';
      } else if (e.name === 'NotReadableError' || e.name === 'TrackStartError') {
        this.mobileScannerMessage = 'Cámara en uso por otra app';
      } else {
        this.mobileScannerMessage = 'Error: ' + (e?.message || 'al iniciar cámara');
      }
    }
  }

  private detenerScannerMovil() {
    this.mobileScannerRunning = false;
    this.stopNativeBarcodeDetector();
    try { this.mobileScannerControls?.stop?.(); } catch { /* ignore */ }
    this.mobileScannerControls = null;
    this.detenerVideo(this.mobileScannerVideo?.nativeElement);
  }

  abrirScanner() {
    this.showScannerModal = true;
    setTimeout(() => this.iniciarCamara(), 300);
  }

  cerrarScanner() {
    this.detenerCamara();
    this.showScannerModal = false;
  }

  private async iniciarCamara() {
    if (this.scannerRunning) return;

    try {
      if (!this.isSecureCameraContext()) {
        this.mostrarToast('La cámara requiere HTTPS o localhost', 'error');
        this.showScannerModal = false;
        return;
      }

      const devices = await BrowserMultiFormatReader.listVideoInputDevices();
      const back = devices.find((d: any) => d.label.toLowerCase().includes('back') || d.label.toLowerCase().includes('trasera') || d.label.toLowerCase().includes('environment'));
      const deviceId = back?.deviceId || devices[0]?.deviceId;

      if (!deviceId) {
        this.mostrarToast('No se encontró cámara', 'error');
        this.showScannerModal = false;
        return;
      }

      const videoEl = this.scannerVideo?.nativeElement;
      if (!videoEl) return;
      this.scannerRunning = true;

      this.scannerControls = await (this.codeReader as any).decodeFromVideoDevice(deviceId, videoEl, (result: any, err: any) => {
        if (result) {
          const barcode = result.getText();
          if (barcode) {
            this.cerrarScanner();
            this._buscarPorBarcodeScanner(barcode);
          }
        }
      });
    } catch (e: any) {
      this.scannerRunning = false;
      if (e.name === 'NotAllowedError' || e.name === 'PermissionDeniedError') {
        this.mostrarToast('Permiso de cámara denegado', 'error');
      } else {
        this.mostrarToast('Error al iniciar cámara', 'error');
      }
      this.showScannerModal = false;
    }
  }

  private detenerCamara() {
    this.scannerRunning = false;
    try { this.scannerControls?.stop?.(); } catch { /* ignore */ }
    this.scannerControls = null;
    this.detenerVideo(this.scannerVideo?.nativeElement);
  }

  private detenerVideo(videoEl?: HTMLVideoElement) {
    try {
      if (videoEl?.srcObject) {
        const stream = videoEl.srcObject as MediaStream;
        stream.getTracks().forEach(track => track.stop());
        videoEl.srcObject = null;
      }
    } catch (e) { /* ignore */ }
  }

  agregarCliente() {
    if (!this.nuevoCliente.nombre_completo.trim()) return;
    this.ventasService.crearCliente(this.nuevoCliente).subscribe({
      next: (nuevo) => {
        this.clientes.update(c => [...c, nuevo]);
        this.clienteSeleccionado = nuevo;
        this.actualizarMetaPosSession();
        this.showClienteModal = false;
        this.mobileClientConfirmed = true;
        this.clienteSincronizadoDelServidor = null;
        this.nuevoCliente = { nombre_completo: '', nit: '', telefono: '' };
        this.mostrarToast('Cliente agregado', 'check_circle');
        this.guardarEstadoCarrito();
        if (this.mobileScannerEnabled) {
          setTimeout(() => this.iniciarScannerMovil(), 300);
        }
        this.openMobileCart();
      },
      error: (err) => this.mostrarToast(getErrorMessage(err, 'Error al crear cliente'), 'error')
    });
  }

  cobrar() {
    if (this.carrito.length === 0) return;
    const clienteNombre = this.getClienteNombre();
    const total = this.total;
    const recibido = this.montoRecibido ?? 0;
    const cambioValue = this.cambioCalc();

    if (this.metodoPago === 'efectivo' && recibido < total) {
      this.mostrarToast('Monto insuficiente', 'error');
      return;
    }

    try {
      this.dialog.open(ConfirmDialog, {
        width: '460px',
        data: {
          title: 'Confirmar venta',
          message: `Cliente: ${clienteNombre}\nTotal: Bs ${total.toFixed(2)}\nRecibido: Bs ${recibido.toFixed(2)}\nCambio: Bs ${cambioValue.toFixed(2)}\nMétodo: ${this.metodoPago.toUpperCase()}`,
          confirmText: 'Cobrar',
          icon: 'point_of_sale'
        }
      }).afterClosed().subscribe(confirmed => {
        if (confirmed) this.guardarVenta();
      });
    } catch (err) {
      console.error('[POS] Error abriendo confirm dialog', err);
      this.mostrarToast('No se pudo abrir la confirmación. Intentando cobrar...', 'warning');
      this.guardarVenta();
    }
  }

  abrirCobrarModal() {
    if (this.carrito.length === 0) return;
    if (this.metodoPago === 'efectivo' && (this.montoRecibido ?? 0) < this.total) {
      this.montoRecibido = this.total;
      this.calcularCambio();
    }
    this.showCobrarModal = true;
  }

  confirmarCobro() {
    if (this.carrito.length === 0) return;
    if (this.metodoPago === 'efectivo' && (this.montoRecibido ?? 0) < this.total) {
      this.mostrarToast('Monto insuficiente', 'error');
      return;
    }
    this.showCobrarModal = false;
    this.guardarVenta();
  }

  guardarOrden() {
    if (this.carrito.length === 0) {
      this.mostrarToast('Carrito vacío', 'warning');
      return;
    }
    const orden = {
      sucursal_id: this.sucursalContext.id || undefined,
      cliente: this.clienteSeleccionado ? {
        id: this.clienteSeleccionado.id,
        nombre_completo: this.clienteSeleccionado.nombre_completo,
        nit: this.clienteSeleccionado.nit
      } : null,
      items: this.carrito.map(i => ({
        producto: i.producto,
        cantidad: i.cantidad,
        subtotal: i.subtotal,
        precioUnitario: i.precioUnitario,
        costoUnitario: i.costoUnitario,
        nota_adicional: this.getNotaVentaItem(i),
        codigo_manual: i.codigo_manual,
        cantidadLibreLitros: i.cantidadLibreLitros,
      })),
      total: this.total,
      descuento: this.descuento,
      descuentoTipo: this.descuentoTipo,
      metodoPago: this.metodoPago
    };
    this.ventasService.createOrdenEnEspera({
      sucursal_id: orden.sucursal_id,
      cliente: orden.cliente,
      items: orden.items,
      total: orden.total,
      descuento: orden.descuento,
      descuento_tipo: orden.descuentoTipo,
      metodo_pago: orden.metodoPago,
    }).subscribe({
      next: (saved) => {
        this.ordenesEnEspera.update(list => [this.mapOrdenEnEspera(saved), ...list]);
        this.resetVenta();
        this.mostrarToast('Proforma guardada', 'bookmark');
      },
      error: (err) => this.mostrarToast(getErrorMessage(err, 'Error al guardar proforma'), 'error')
    });
  }

  abrirOrdenesModal() {
    this.cargarOrdenesEnEspera(true);
  }

  cerrarOrdenesModal() {
    this.showOrdenesModal = false;
  }

  recuperarOrden(orden: OrdenEnEspera) {
    this.carrito = this.ensureLineIds(orden.items.map(i => ({ ...i })));
    if (orden.cliente) {
      const found = this.clientes().find(c => c.id === orden.cliente!.id);
      this.clienteSeleccionado = found || orden.cliente;
    } else {
      this.clienteSeleccionado = null;
    }
    if (orden.descuento !== null) {
      this.descuento = orden.descuento;
      this.descuentoTipo = orden.descuentoTipo;
    }
    this.metodoPago = orden.metodoPago;
    this.showOrdenesModal = false;
    this.mostrarToast('Proforma cargada', 'check_circle');
    this.openMobileCart();
    this.guardarEstadoCarrito();
    this.reemplazarPosSessionConCarritoActual();
  }

  eliminarOrden(orden: OrdenEnEspera) {
    this.ventasService.deleteOrdenEnEspera(orden.id).subscribe({
      next: () => this.ordenesEnEspera.update(list => list.filter(o => o.id !== orden.id)),
      error: (err) => this.mostrarToast(getErrorMessage(err, 'Error al eliminar proforma'), 'error')
    });
  }

  get ordenesCount(): number {
    return this.ordenesEnEspera().length;
  }

  private mapOrdenEnEspera(orden: OrdenEnEsperaResponse): OrdenEnEspera {
    return {
      id: orden.id,
      fecha: orden.fecha,
      cliente: orden.cliente,
      items: orden.items,
      total: orden.total,
      descuento: orden.descuento,
      descuentoTipo: orden.descuento_tipo,
      metodoPago: orden.metodo_pago,
    };
  }

  private cargarOrdenesEnEspera(abrir = false) {
    this.ventasService.getOrdenesEnEspera().subscribe({
      next: (ordenes) => {
        this.ordenesEnEspera.set(ordenes.map(o => this.mapOrdenEnEspera(o)));
        if (abrir) this.showOrdenesModal = true;
      },
      error: (err) => this.mostrarToast(getErrorMessage(err, 'Error al cargar órdenes en espera'), 'error')
    });
  }

  resetVenta(cancelRemote = true) {
    const sessionToCancel = cancelRemote ? this.posSession : null;
    this.carrito = [];
    this.descuento = null;
    this.descuentoTipo = 'bs';
    this.montoRecibido = null;
    this.clienteSeleccionado = null;
    this.numeroOrden = '';
    this.ordenesPreparadoEnCobro = [];
    this.preparadosCliente.set([]);
    this.anticipoPreparadosDisponible.set(0);
    this.clientePreparadosPanelVisible = false;
    this.mobileClientConfirmed = false;
    this.clienteSincronizadoDelServidor = null;
    if (sessionToCancel?.id) {
      this.posSessionService.cancel(sessionToCancel.id).subscribe({
        next: () => this.recargarPosSession(),
        error: () => this.recargarPosSession(),
      });
    }
  }

  nuevaVenta() {
    this.resetVenta();
    this.filterPersistence.clear('pos_carrito');
    setTimeout(() => this.searchInput?.nativeElement.focus(), 150);
  }

  confirmarCliente(cliente: Cliente | null) {
    this.clienteSeleccionado = cliente;
    this.clienteSincronizadoDelServidor = null;
    this.mobileClientConfirmed = true;
    this.actualizarMetaPosSession();
    this.cargarPreparadosDelCliente(cliente?.id);
    this.guardarEstadoCarrito();
    if (this.mobileScannerEnabled) {
      setTimeout(() => this.iniciarScannerMovil(), 300);
    }
  }

  cambiarClienteMobile() {
    this.mobileClientConfirmed = false;
    this.clienteSincronizadoDelServidor = this.clienteSeleccionado;
    this.detenerScannerMovil();
  }

  toggleMobileScanner() {
    this.mobileScannerEnabled = !this.mobileScannerEnabled;
    if (this.mobileScannerEnabled) {
      setTimeout(() => this.iniciarScannerMovil(), 350);
    } else {
      this.detenerScannerMovil();
    }
    this.guardarEstadoCarrito();
  }

  filtrarClientes() {
  }

  clientesFiltrados(): Cliente[] {
    if (!this.clienteBusqueda || this.clienteBusqueda.length < 2) return [];
    const q = this.clienteBusqueda.toLowerCase();
    return this.clientes().filter(c =>
      c.nombre_completo.toLowerCase().includes(q) ||
      (c.nit && c.nit.toLowerCase().includes(q))
    );
  }

  mostrarToast(msg: string, icon = 'check_circle') {
    if (this.toastTimer) clearTimeout(this.toastTimer);
    if (this.toastShowTimer) clearTimeout(this.toastShowTimer);
    this.toastShowTimer = setTimeout(() => {
      this.toastMsg = msg;
      this.toastIcon = icon;
      this.toastVisible.set(true);
      this.toastTimer = setTimeout(() => this.toastVisible.set(false), 2800);
    });
  }

  formatCantidad(qty: number): string {
    return Number.isInteger(qty) ? String(qty) : qty.toFixed(3).replace(/\.?0+$/, '');
  }

  imprimirRecibo() {
    const clienteNombre = this.getClienteNombre();
    const filas = this.carrito.map(i => {
      const nota = this.getNotaVentaItem(i);
      const notaLine = nota ? `<div class="row nota-row"><span>Nota: ${nota}</span></div>` : '';
      return `<div class="row"><span>${i.cantidad}x ${i.producto.nombre}</span><span>Bs ${Number(i.subtotal).toFixed(2)}</span></div>${notaLine}`;
    }).join('');

    const html = `
<html><head><style>
  body { font-family: 'Courier New', monospace; font-size: 12px; width: 280px; margin: 0 auto; padding: 10px; }
  .center { text-align: center; } .title { font-size: 16px; font-weight: bold; }
  .line { border-top: 1px dashed #000; margin: 8px 0; }
  .row { display: flex; justify-content: space-between; margin: 3px 0; }
  .total { font-weight: bold; font-size: 14px; }
  .nota-row { font-size: 10px; color: #666; margin: 1px 0; }
</style></head><body>
  <div class="center"><div class="title">SAAVEDRA COLORS</div>
  <div>Matizado de Pinturas Automotivas</div></div>
  <div class="line"></div>
  <div>N° Orden: ${this.numeroOrden}</div>
  <div>Fecha: ${new Date().toLocaleString()}</div>
  <div>Cliente: ${clienteNombre}</div>
  <div class="line"></div>
  ${filas}
  <div class="line"></div>
  <div class="row"><span>Subtotal:</span><span>Bs ${this.subtotal.toFixed(2)}</span></div>
  ${this.descuento ? `<div class="row"><span>Descuento${this.descuentoTipo === '%' ? ' (' + this.descuento + '%)' : ''}:</span><span>Bs ${this.descuentoBs.toFixed(2)}</span></div>` : ''}
  ${this.acuentaAplicado > 0 ? `<div class="row"><span>A cuenta aplicado:</span><span>-Bs ${this.acuentaAplicado.toFixed(2)}</span></div>` : ''}
  <div class="line"></div>
  <div class="row total"><span>TOTAL A COBRAR:</span><span>Bs ${this.total.toFixed(2)}</span></div>
  <div class="line"></div>
  <div class="row"><span>Método:</span><span>${this.metodoPago.toUpperCase()}</span></div>
  <div class="row"><span>Recibido:</span><span>Bs ${Number(this.montoRecibido ?? 0).toFixed(2)}</span></div>
  <div class="row"><span>Cambio:</span><span>Bs ${this.cambioCalc().toFixed(2)}</span></div>
  <div class="line"></div>
  <div class="center">¡Gracias por su compra!</div>
</body></html>`;

    const w = window.open('', '_blank');
    if (w) { w.document.write(html); w.document.close(); w.print(); }
  }

  // === BÚSQUEDA DE CLIENTES ===
  buscarClientes(texto: string) {
    if (texto.length < 2) {
      this.sugerenciasClientes.set([]);
      this.mostrarSugerenciasCliente.set(false);
      return;
    }
    this.ventasService.buscarClientes(texto).subscribe({
      next: (data) => {
        this.sugerenciasClientes.set(data.slice(0, 8));
        this.mostrarSugerenciasCliente.set(data.length > 0);
      },
      error: () => {}
    });
  }

  seleccionarClienteCliente(cliente: ClienteBusqueda) {
    this.clienteSeleccionado = {
      id: cliente.id,
      nombre_completo: cliente.nombre_completo,
      nit: cliente.nit
    };
    this.cargarPreparadosDelCliente(cliente.id);
    this.actualizarMetaPosSession();
    this.mostrarSugerenciasCliente.set(false);
    this.busqueda = '';
  }

  cerrarSugerenciasCliente() {
    setTimeout(() => this.mostrarSugerenciasCliente.set(false), 150);
  }

  // === VENTA AL BACKEND ===
  async guardarVenta() {
    if (this.carrito.length === 0) {
      this.mostrarToast('Carrito vacío', 'error');
      return;
    }

    // Pre-venta: verificar stock suficiente para cada producto
    const productosSinStock: string[] = [];
    const productosStockBajo: { nombre: string; disponible: number; solicitado: number }[] = [];
    for (const item of this.carrito) {
      if (item.producto.controlar_stock === false) continue;
      const prodActual = this.productos().find(p => p.id === item.producto.id);
      const disponible = prodActual?.stock ?? 0;
      const ident = `${item.producto.codigo} - ${item.producto.nombre}`;
      if (disponible < item.cantidad) {
        productosSinStock.push(ident);
      } else if (disponible > 0 && disponible <= 3) {
        productosStockBajo.push({ nombre: ident, disponible, solicitado: item.cantidad });
      }
    }

    if (productosSinStock.length > 0) {
      this.loading.set(false);
      this.mostrarToast(`Stock insuficiente: ${productosSinStock.join(', ')}`, 'error');
      return;
    }

    if (productosStockBajo.length > 0) {
      this.dialog.open(ConfirmDialog, {
        width: '420px',
        data: {
          title: 'Stock bajo',
          message: `Los siguientes productos tienen poco stock:\n${productosStockBajo.map(p => `• ${p.nombre}: disponible ${p.disponible}, solicitado ${p.solicitado}`).join('\n')}\n\n¿Desea continuar con la venta?`,
          confirmText: 'Continuar',
          cancelText: 'Revisar',
          icon: 'warning'
        }
      }).afterClosed().subscribe(confirmed => {
        if (confirmed) this._ejecutarGuardarVenta();
      });
      return;
    }

    this._ejecutarGuardarVenta();
  }

  private _ejecutarGuardarVenta() {

    const sucursalId = this.sucursalContext.id || this.almacenes.find(a => a.id === this.selectedAlmacen)?.sucursal_id || '';
    if (!sucursalId) {
      this.mostrarToast('No hay sucursal asignada. Haga login nuevamente.', 'error');
      return;
    }

    this.loading.set(true);

    const ventaData = {
      sucursal_id: sucursalId,
      // almacen_id se deriva automáticamente del lado del servidor desde la sesión de caja
      cliente_id: this.clienteSeleccionado?.id || undefined,
      orden_preparado_id: this.ordenesPreparadoEnCobro[0]?.id || undefined,
      orden_preparado_ids: this.ordenesPreparadoEnCobro.map(o => o.id),
      total_bruto: this.totalBruto,
      acuenta_aplicado: this.acuentaAplicado,
      total: this.total,
      descuento: this.descuento,
      descuento_tipo: this.descuentoTipo,
      metodo_pago: this.metodoPago,
        detalles: this.carrito.map(item => ({
          producto_id: item.producto.id,
          cantidad: item.cantidad,
          costo_unitario: item.costoUnitario,
          precio_unitario: item.precioUnitario,
          subtotal: item.subtotal,
          nota_adicional: this.getNotaVentaItem(item),
          codigo_manual: item.codigo_manual || undefined
        }))
    };

    const activePosSession = this.posSession;
    const usarCheckoutCompartido = !!activePosSession && this.ordenesPreparadoEnCobro.length === 0 && !(this.acuentaAplicado > 0);
    const ventaRequest$ = usarCheckoutCompartido
      ? this.posSessionService.checkout(activePosSession!.id, activePosSession!.version)
      : this.ventasService.createVenta(ventaData as any);

    ventaRequest$.subscribe({
      next: (res) => {
        this.loading.set(false);
        const numeroReal = String(res.numero_nota);
        const itemsAVendidos = [...this.carrito];

        this.productos.update(products =>
          products.map(p => {
            const vendido = itemsAVendidos.find(i => i.producto.id === p.id);
            if (vendido && p.controlar_stock !== false) {
              return { ...p, stock: p.stock - vendido.cantidad };
            }
            return p;
          })
        );

        this.mostrarToast(`Venta #${numeroReal} registrada`, 'check_circle');
        this.numeroOrden = numeroReal;

        // ===== HOOK POST-VENTA =====
        this.lastVentaResultado = { ...res };
        const impresion = this.reportingService.getImpresionAlCobrar();
        const debeLimpiar = this.reportingService.debeLimpiarAutomaticamente();

        this.ventasService.getVentaCompleta(res.id).subscribe({
          next: (detalle) => {
            this.lastVentaResultado = detalle;
            if (impresion === 'auto_ticket') {
              this.imprimirTicketVenta(detalle);
            } else if (impresion === 'auto_nota') {
              this.imprimirNotaVenta(detalle);
            } else if (impresion === 'preguntar') {
              this.showPostVentaModal.set(true);
            }
            this.filterPersistence.clear('pos_carrito');
            this.resetVenta(!usarCheckoutCompartido && !!this.posSession);
            if (usarCheckoutCompartido) this.recargarPosSession();
            setTimeout(() => this.searchInput?.nativeElement.focus(), 150);
          },
          error: () => {
            this.filterPersistence.clear('pos_carrito');
            this.resetVenta(!usarCheckoutCompartido && !!this.posSession);
            if (usarCheckoutCompartido) this.recargarPosSession();
            setTimeout(() => this.searchInput?.nativeElement.focus(), 150);
          }
        });
      },
      error: (err) => {
        this.loading.set(false);
        this.mostrarToast(getErrorMessage(err, 'Error al registrar venta'), 'error');
      }
    });
  }

  postVentaImprimir(formato: 'ticket' | 'nota') {
    const detalle = this.lastVentaResultado;
    if (!detalle) return;
    if (formato === 'ticket') {
      this.imprimirTicketVenta(detalle);
    } else {
      this.imprimirNotaVenta(detalle);
    }
    this.showPostVentaModal.set(false);
    this.limpiarCaja();
  }

  postVentaCerrarSinImprimir() {
    this.showPostVentaModal.set(false);
    this.limpiarCaja();
  }

  private limpiarCaja() {
    this.carrito = [];
    this.descuento = null;
    this.descuentoTipo = 'bs';
    this.montoRecibido = null;
    this.clienteSeleccionado = null;
    this.metodoPago = 'efectivo';
    this.numeroOrden = '';
    this.lastVentaResultado = null;
    this.ordenesPreparadoEnCobro = [];
  }

imprimirTicketVenta(detalle: any) {
    const items = detalle.detalles || [];
    const subtotal = Number(detalle.subtotal || (detalle.total + (detalle.descuento || 0)));
    const descuentoVal = detalle.descuento_tipo === '%'
      ? subtotal * Number(detalle.descuento) / 100
      : Number(detalle.descuento || 0);
    const html = `<!DOCTYPE html><html><head>
<title>Ticket ${detalle.numero_nota}</title>
<style>
  * { margin: 0; padding: 0; box-sizing: border-box; }
  @media print {
    @page { margin: 0; }
    body { -webkit-print-color-adjust: exact; print-color-adjust: exact; }
    body { margin: 0; }
  }
  body { font-family: 'Courier New', Courier, monospace; width: 280px; margin: 0 auto; padding: 8px 6px; font-size: 12px; background: #fff; color: #000; }
  .header { text-align: center; border-bottom: 2px solid #000; padding-bottom: 6px; margin-bottom: 8px; }
  .header h2 { color: #000; font-size: 16px; margin-bottom: 2px; }
  .header p { font-size: 10px; color: #000; margin: 0; }
  .info-row { display: flex; justify-content: space-between; font-size: 11px; margin: 2px 0; color: #000; }
  .info-row strong { color: #000; }
  .divider { border-top: 1px dashed #000; margin: 5px 0; }
  .item-row { display: flex; justify-content: space-between; font-size: 11px; margin: 2px 0; color: #000; }
  .item-name { flex: 1; max-width: 160px; word-break: break-word; }
  .item-price { text-align: right; min-width: 70px; }
  .total-section { border-top: 2px solid #000; margin-top: 5px; padding-top: 5px; }
  .total-row { display: flex; justify-content: space-between; font-size: 12px; margin: 2px 0; color: #000; }
  .grand-total { font-size: 15px; font-weight: bold; color: #000; }
  .footer { text-align: center; font-size: 10px; color: #000; margin-top: 10px; padding-top: 5px; border-top: 1px dashed #000; }
  .footer p { margin: 2px 0; }
  .nota-label { font-size: 9px; color: #000; text-align: center; margin: 2px 0; }
  .fiscal-label { font-size: 10px; font-weight: bold; text-align: center; margin: 4px 0; text-transform: uppercase; }
</style>
</head><body>
<div class="header">
  <h2>SAAVEDRA COLORS</h2>
  <p>Matizado de Pinturas Automotrices</p>
</div>
<div class="fiscal-label">Recibo sin valor fiscal</div>
<div class="nota-label">— ${detalle.numero_nota} —</div>
<div class="info-row"><strong>Fecha:</strong><span>${new Date(detalle.creado_en).toLocaleString('es-BO', { timeZone: 'America/La_Paz' })}</span></div>
<div class="info-row"><strong>Atendido:</strong><span>${detalle.usuario_nombre_completo || detalle.usuario_nombre || '-'}</span></div>
${detalle.cliente_nombre ? `<div class="info-row"><strong>Cliente:</strong><span>${detalle.cliente_nombre}</span></div>` : ''}
${detalle.cliente_nit ? `<div class="info-row"><strong>NIT:</strong><span>${detalle.cliente_nit}</span></div>` : ''}
<div class="divider"></div>
<div class="item-row"><strong>DESCRIPCION</strong><strong class="item-price">IMPORTE</strong></div>
${items.map((i: any) => `
<div class="item-row">
  <span class="item-name">${i.cantidad} x ${(i.producto_nombre || i.producto_id).substring(0, 22)}</span>
  <span class="item-price">Bs ${Number(i.subtotal).toFixed(2)}</span>
</div>`).join('')}
<div class="divider"></div>
<div class="total-section">
  <div class="total-row"><span>Subtotal:</span><span>Bs ${subtotal.toFixed(2)}</span></div>
  ${descuentoVal > 0 ? `<div class="total-row"><span>Descuento:</span><span>-Bs ${descuentoVal.toFixed(2)}</span></div>` : ''}
  <div class="total-row grand-total"><span>TOTAL:</span><span>Bs ${Number(detalle.total).toFixed(2)}</span></div>
</div>
<div class="divider"></div>
<div class="info-row"><strong>Metodo:</strong><span>${(detalle.metodo_pago || 'efectivo').toUpperCase()}</span></div>
<div class="footer">
  <p>Gracias por su compra!</p>
  <p><strong>Recibo sin valor fiscal</strong></p>
  <p>conserva su ticket como comprobante</p>
</div>
</body></html>`;
    const w = window.open('', '_blank');
    if (w) {
      w.document.write(html);
      w.document.close();
      w.onload = () => {
        w.print();
        w.onafterprint = () => w.close();
      };
    }
  }

  imprimirNotaVenta(detalle: any) {
    const items = detalle.detalles || [];
    const subtotal = Number(detalle.subtotal || (detalle.total + (detalle.descuento || 0)));
    const descuentoVal = detalle.descuento_tipo === '%'
      ? subtotal * Number(detalle.descuento) / 100
      : Number(detalle.descuento || 0);
const html = `<!DOCTYPE html><html><head>
<title>Nota de Venta ${detalle.numero_nota}</title>
<style>
  * { margin: 0; padding: 0; box-sizing: border-box; }
  @media print {
    @page { size: letter; margin: 15mm; }
    body { -webkit-print-color-adjust: exact; print-color-adjust: exact; }
  }
  body { font-family: Arial, sans-serif; max-width: 210mm; width: 100%; margin: 0 auto; padding: 20px 40px; box-sizing: border-box; font-size: 11px; color: #000; }
  .brand-bar { background: #fff; padding: 14px 16px; border-bottom: 2px solid #E8000E; display: flex; align-items: center; justify-content: space-between; }
  .brand-bar .brand-left { font-size: 18px; font-weight: 800; color: #000; letter-spacing: 0.5px; }
  .brand-bar .brand-right { font-size: 10px; color: #444; text-align: right; }
  .doc-title { text-align: center; font-size: 18px; font-weight: 800; color: #000; margin: 18px 0 4px; letter-spacing: 1px; }
  .doc-subtitle { text-align: center; font-size: 10px; color: #555; margin-bottom: 14px; }
  .meta-grid { display: grid; grid-template-columns: 1fr 1fr 1fr; gap: 8px; margin-bottom: 12px; }
  .meta-box { background: #fff; border: 1px solid #ccc; border-radius: 2px; padding: 8px 10px; }
  .meta-box label { font-size: 9px; text-transform: uppercase; color: #888; letter-spacing: .05em; display: block; margin-bottom: 2px; }
  .meta-box span { font-size: 12px; font-weight: 600; color: #000; }
  table { width: 100%; border-collapse: collapse; margin-bottom: 16px; max-width: 100%; }
  thead th { background: #f0f0f0; color: #000; padding: 7px 10px; text-align: left; font-size: 10px; font-weight: 700; text-transform: uppercase; letter-spacing: .05em; border-bottom: 1px solid #ccc; }
  tbody td { padding: 6px 10px; border-bottom: 1px solid #e0e0e0; font-size: 11px; color: #000; }
  tbody tr:nth-child(even) td { background: #fafafa; }
  .text-right { text-align: right; }
  .totals-section { display: flex; justify-content: flex-end; margin-bottom: 20px; }
  .totals-box { min-width: 260px; border: 1px solid #ccc; border-radius: 2px; overflow: hidden; }
  .totals-box .row { display: flex; justify-content: space-between; padding: 6px 12px; font-size: 11px; color: #000; }
  .totals-box .row:nth-child(even) { background: #f8f8f8; }
  .totals-box .grand-total { background: #fff; color: #000; font-size: 14px; font-weight: 800; border-top: 2px solid #000; }
  .footer-section { margin-top: 30px; padding-top: 14px; border-top: 1px solid #ccc; }
  .signatures { display: grid; grid-template-columns: 1fr 1fr; gap: 40px; margin-top: 40px; }
  .signature-box { border-top: 1px solid #000; padding-top: 6px; text-align: center; font-size: 10px; color: #555; }
  .signature-box strong { display: block; font-size: 11px; color: #000; margin-bottom: 2px; }
  .doc-footer { text-align: center; font-size: 9px; color: #888; margin-top: 16px; padding-top: 8px; border-top: 1px dashed #ccc; }
</style>
</head><body>
<div class="brand-bar">
  <div class="brand-left">SAAVEDRA COLORS</div>
  <div class="brand-right">
    <div>Matizado de Pinturas Automotrices</div>
    <div>${new Date().toLocaleString('es-BO', { timeZone: 'America/La_Paz' })}</div>
  </div>
</div>
<div class="doc-title">NOTA DE VENTA</div>
<div class="doc-subtitle">N. ${detalle.numero_nota}${detalle.anulada ? ' — ANULADA' : ''}</div>
<div class="meta-grid">
  <div class="meta-box"><label>Fecha y Hora</label><span>${new Date(detalle.creado_en).toLocaleString('es-BO', { timeZone: 'America/La_Paz' })}</span></div>
  <div class="meta-box"><label>Atendido por</label><span>${detalle.usuario_nombre_completo || detalle.usuario_nombre || 'Sistema'}</span></div>
  <div class="meta-box"><label>Metodo de Pago</label><span>${(detalle.metodo_pago || 'efectivo').toUpperCase()}</span></div>
</div>
${detalle.cliente_nombre ? `
<div class="meta-grid">
  <div class="meta-box"><label>Cliente</label><span>${detalle.cliente_nombre}</span></div>
  ${detalle.cliente_nit ? `<div class="meta-box"><label>NIT / C.I.</label><span>${detalle.cliente_nit}</span></div>` : '<div class="meta-box"></div>'}
  <div class="meta-box"><label>Cant. Items</label><span>${items.length}</span></div>
</div>` : ''}
<table>
  <thead><tr>
    <th>#</th><th>Producto</th><th>Cant.</th><th>P. Unit.</th><th class="text-right">Subtotal</th>
  </tr></thead>
  <tbody>
    ${items.map((i: any, idx: number) => `<tr>
      <td>${idx + 1}</td>
      <td>${i.producto_nombre || i.producto_id}${i.nota_adicional ? `<br><small style="color:#555">${i.nota_adicional}</small>` : ''}</td>
      <td>${i.cantidad}</td>
      <td>Bs ${Number(i.precio_unitario).toFixed(2)}</td>
      <td class="text-right">Bs ${Number(i.subtotal).toFixed(2)}</td>
    </tr>`).join('')}
  </tbody>
</table>
<div class="totals-section">
  <div class="totals-box">
    <div class="row"><span>Subtotal:</span><span>Bs ${subtotal.toFixed(2)}</span></div>
    ${descuentoVal > 0 ? `<div class="row"><span>Descuento${detalle.descuento_tipo === '%' ? ' (' + detalle.descuento + '%)' : ''}:</span><span>-Bs ${descuentoVal.toFixed(2)}</span></div>` : ''}
    <div class="row grand-total"><span>TOTAL Bs:</span><span>Bs ${Number(detalle.total).toFixed(2)}</span></div>
  </div>
</div>
<div class="footer-section">
  <div class="signatures">
    <div class="signature-box"><strong>Entregado por</strong>Firma y Nombre</div>
    <div class="signature-box"><strong>Recibido por</strong>Firma y Nombre / NIT</div>
  </div>
  <div class="doc-footer">SAAVEDRA COLORS — Matizado de Pinturas Automotrices · Documento generado el ${new Date().toLocaleString('es-BO', { timeZone: 'America/La_Paz' })}</div>
</div>
</body></html>`;
    const w = window.open('', '_blank');
    if (w) { w.document.write(html); w.document.close(); w.focus(); setTimeout(() => w.print(), 300); }
  }

  get subtotal()    { return this.carrito.reduce((s: number, i: CarritoItem) => s + i.subtotal, 0); }
  get total() {
    return Math.max(0, this.totalBruto - this.acuentaAplicado);
  }

  get totalBruto() {
    const desc = this.descuento ?? 0;
    const descBs = this.descuentoTipo === '%'
      ? this.subtotal * desc / 100
      : desc;
    return Math.max(0, this.subtotal - descBs);
  }

  get acuentaAplicado(): number {
    const anticipo = this.ordenesPreparadoEnCobro.reduce((s, o) => s + (Number(o.monto_a_cuenta) || 0), 0);
    const totalPreparados = this.ordenesPreparadoEnCobro.reduce((s, o) => s + (Number(o.total) || 0), 0);
    return Number(Math.min(anticipo, totalPreparados, this.totalBruto).toFixed(2));
  }

  get descuentoBs(): number {
    const d = this.descuento ?? 0;
    return this.descuentoTipo === '%' ? this.subtotal * d / 100 : d;
  }

  cambioCalc(): number {
    return Number(Math.max(0, (this.montoRecibido ?? 0) - this.total).toFixed(2));
  }

  getClienteNombre(): string {
    if (!this.clienteSeleccionado) return 'Consumidor Final';
    const clienteId = this.clienteSeleccionado.id;
    if (!clienteId) return 'Consumidor Final';
    const found = this.clientes().find((c: Cliente) => c.id === clienteId);
    return found?.nombre_completo || 'Consumidor Final';
  }
}
