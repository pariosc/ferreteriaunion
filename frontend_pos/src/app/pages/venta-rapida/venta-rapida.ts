import { Component, ViewChild, ElementRef, AfterViewInit, OnDestroy, HostListener, signal, computed, inject } from '@angular/core';
import { CommonModule } from '@angular/common';
import { FormsModule, ReactiveFormsModule, FormControl } from '@angular/forms';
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
import { MatAutocompleteModule, MatAutocompleteSelectedEvent } from '@angular/material/autocomplete';
import { EnviarOrdenRequest, OrdenDestinatario, VentasService, ClienteBusqueda, OrdenEnEsperaResponse, PosPresentacionCatalogo } from '../../services/ventas.service';
import { InventarioService, Ubicacion } from '../../services/inventario.service';
import { ReportingService } from '../../services/reporting.service';
import { AuthService } from '../../services/auth.service';
import { FilterPersistenceService } from '../../services/filter-persistence.service';
import { SucursalContextService } from '../../services/sucursal-context.service';
import { PosSession, PosSessionService } from '../../services/pos-session.service';
import { CajeroService, OrdenCobro } from '../../services/cajero.service';
import { SyncStatusService } from '../../services/sync-status.service';
import { WebSocketService } from '../../services/websocket.service';
import { BarcodeScannerSession, listScannerCameras, refocusScannerCamera, startBarcodeScanner } from '../../utils/barcode-camera';
import { ScannerWedgeService } from '../../services/scanner-wedge.service';
import { getErrorMessage } from '../../utils/http-error';
import { coincideTodosLosTerminos, normalizarTexto, puntajeRelevanciaBusqueda } from '../../utils/normalizar-texto';
import { AutoSelectDirective } from '../../directives/auto-select.directive';
import { ConfirmDialog } from '../../components/shared/confirm-dialog/confirm-dialog';
import { PosCategorySelectorComponent } from './pos-category-selector.component';
import {
  POS_ALL_CATEGORIES,
  POS_UNCATEGORIZED,
  PosCategoryOption,
  countPosCategories,
  posCategoryIdsForSelection,
  posCategoryPath,
  sortPosProductsByAvailability,
} from './pos-category.utils';
import { forkJoin, Subscription, of } from 'rxjs';
import { catchError, debounceTime, switchMap, map } from 'rxjs/operators';

interface Producto {
  id: string;
  codigo: string;
  nombre: string;
  marca?: string | null;
  color: string;
  precio: number;
  stock: number;
  categoria: string;
  categoria_id?: string;
  categoria_tipo_uso?: 'catalizador' | null;
  color_pastel?: string;
  unidad: string;
  costo?: number;
  precio_compra?: number;
  precio_venta_minimo?: number;
  margen_minimo_porcentaje?: number;
  controlar_stock?: boolean;
  equivalencia_litros?: number;
  usa_conversion?: boolean;
  unidad_venta?: string;
  factor_conversion?: number;
  codigo_barras?: string;
  imagen_url?: string;
  componentes_venta?: ProductoComponenteVenta[];
  presentaciones?: PosPresentacionCatalogo[];
  presentacionSeleccionadaId?: string | null;
  unidad_base?: string;
  ubicacion?: string | null;
}

interface RemoteScannerEvent {
  id: string;
  session_id: string;
  barcode: string;
  formato?: string | null;
}

interface ProductoComponenteVenta {
  producto_componente_id: string;
  producto_componente_nombre?: string;
  producto_componente_codigo?: string;
  cantidad_por_unidad: number;
  esta_activo?: boolean;
}

interface CarritoItem {
  posItemId?: string;
  lineId?: string;
  producto: Producto;
  presentacion?: PosPresentacionCatalogo | null;
  cantidad: number;
  cantidadBase?: number;
  subtotal: number;
  precioUnitario: number;
  costoUnitario: number;
  nota_adicional?: string;
  codigo_manual?: string;
  cantidadLibreLitros?: boolean;
  esComponenteAuto?: boolean;
  productoPrincipalId?: string | null;
  componenteDesemparejado?: boolean;
  ubicacionId?: string | null;
}

interface Categoria extends PosCategoryOption {
  id: string;
  nombre: string;
  padre_id?: string | null;
  es_raiz?: boolean;
  nivel?: number;
  color: string;
  cantidad: number;
}

interface Cliente {
  id: string;
  nombre_completo: string;
  nit?: string;
  telefono?: string;
}

type NumericPadTargetType = 'price' | 'qty' | 'gallon' | 'received';

interface NumericPadTarget {
  type: NumericPadTargetType;
  item?: CarritoItem;
}

export interface OrdenEnEspera {
  id: string;
  fecha: string;
  sucursal_id?: string;
  cliente: { id: string; nombre_completo: string; nit?: string; telefono?: string } | null;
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
  imports: [CommonModule, FormsModule, ReactiveFormsModule, MatIconModule, MatButtonModule, MatDividerModule, MatTooltipModule, MatBadgeModule, MatFormFieldModule, MatInputModule, MatDialogModule, MatAutocompleteModule, AutoSelectDirective, PosCategorySelectorComponent],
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
      <div class="mobile-scanner-view" (click)="reenfocarScannerMovil()" title="Toca para reenfocar">
        <video #mobileScannerVideo autoplay playsinline muted></video>
        <div class="scanner-frame" [class.refocusing]="scannerRefocusing"><span></span></div>
        <div class="scanner-focus-tip"><mat-icon>center_focus_strong</mat-icon>Toca para reenfocar</div>
      </div>
      <div class="mobile-scanner-status" [class.error]="mobileScannerError">
        <mat-icon>{{ mobileScannerError ? 'error_outline' : 'qr_code_scanner' }}</mat-icon>
        <span>{{ mobileScannerMessage }}</span>
        <input *ngIf="mobileScannerControls?.zoomSupported" class="mobile-scanner-zoom" type="range" [min]="mobileScannerControls?.zoomMin || 1" [max]="mobileScannerControls?.zoomMax || 1" step="0.1" [value]="mobileZoomValue" (input)="ajustarZoomMovil($event)" aria-label="Zoom de cámara">
        <button *ngIf="mobileScannerCameras.length > 1" class="scanner-collapse-btn" (click)="cambiarCamaraMovil()" matTooltip="Cambiar cámara">
          <mat-icon>cameraswitch</mat-icon>
        </button>
        <button *ngIf="mobileScannerControls?.torchSupported" class="scanner-collapse-btn" (click)="alternarLinternaMovil()" [matTooltip]="mobileTorchOn ? 'Apagar linterna' : 'Encender linterna'">
          <mat-icon>{{ mobileTorchOn ? 'flashlight_off' : 'flashlight_on' }}</mat-icon>
        </button>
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
          placeholder="Buscar producto por nombre, código o categoría..."
          [(ngModel)]="busqueda"
          (input)="onBuscarInput()"
          (focus)="searchFocused = true"
          (blur)="searchFocused = false"
          (keydown.enter)="agregarPrimerResultado()"
          (keydown.escape)="busqueda = ''">
        <button *ngIf="busqueda" class="search-clear" (click)="busqueda = ''; !isMobileView && searchInput.focus()">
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

    <!-- Selector híbrido de categorías -->
    <app-pos-category-selector *ngIf="!isMobileView || !mobileScannerEnabled"
      [categories]="categoriasSelector"
      [selectedId]="categoriaSeleccionada"
      [uncategorizedCount]="productosSinCategoria"
      [storageKey]="categoriaStorageKey"
      (selectedIdChange)="selectCategoria($event)">
    </app-pos-category-selector>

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

          <!-- Header: código -->
          <div class="product-header">
            <span class="product-code">{{ p.codigo }}</span>
            <span class="product-ubicacion" *ngIf="p.ubicacion" matTooltip="Ubicación en almacén">
              <mat-icon>place</mat-icon>{{ p.ubicacion }}
            </span>
          </div>

          <!-- Imagen banner -->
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

          <!-- Nombre -->
          <span class="product-name">{{ p.nombre }}</span>
          <span class="product-brand" *ngIf="p.marca">Marca: {{ p.marca }}</span>
          <span class="product-cat">{{ p.categoria }}</span>
          <select class="presentation-select" *ngIf="(p.presentaciones?.length || 0) > 1"
            [ngModel]="p.presentacionSeleccionadaId"
            (click)="$event.stopPropagation()"
            (ngModelChange)="onPresentacionProductoChange(p, $event)">
            <option *ngFor="let pres of p.presentaciones" [value]="pres.id">
              {{ pres.nombre }} · x{{ pres.factor_unidad_base | number:'1.0-6' }} · Bs {{ pres.precio_venta | number:'1.2-2' }}
            </option>
          </select>
          <span class="product-cat" *ngIf="(p.presentaciones?.length || 0) === 1">{{ descripcionPresentacion(p) }}</span>

          <!-- Pie: precio + badges derecha -->
          <div class="product-footer">
            <span class="product-price" [class.precio-variable]="p.precio === 0">
              {{ p.precio > 0 ? 'Bs ' + (p.precio | number:'1.2-2') : 'Precio Variable' }}<span class="price-unit" *ngIf="p.precio > 0">/{{ presentacionSeleccionada(p)?.nombre || p.unidad }}</span>
            </span>
            <span class="stock-badge servicio-badge" *ngIf="p.controlar_stock === false">∞ LIBRE</span>
            <span class="stock-badge"
              *ngIf="p.controlar_stock !== false"
              [class.agotado-badge]="stockParaMostrar(p) <= 0"
              [class.warn-badge]="stockParaMostrar(p) > 0 && stockParaMostrar(p) <= 3"
              [class.stock-ok-badge]="stockParaMostrar(p) > 3">
              {{ stockTexto(p) }}
            </span>

            <!-- Controles cantidad -->
            <div class="qty-controls" *ngIf="getCantidadEnCarrito(p) > 0" (click)="$event.stopPropagation()">
              <button class="qty-btn minus"
                (click)="cambiarCantidadCarrito(p, -getPasoCantidad(p))" [disabled]="!canVender()">−</button>
              <span class="qty-num">{{ formatCantidadDisplay(p) }}</span>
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

    <div class="cart-sheet-handle" *ngIf="isMobileView" aria-hidden="true"></div>

    <!-- Header del carrito -->
    <div class="cart-header">
      <div class="cart-title">
        <mat-icon>shopping_cart</mat-icon>
        <span *ngIf="!isMobileView">{{ carrito.length }} Producto{{ carrito.length !== 1 ? 's' : '' }}</span>
        <span *ngIf="isMobileView">Carrito</span>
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
      <div class="intercambio-chip" *ngIf="intercambioVentaId"
        style="display:flex;align-items:center;gap:6px;padding:4px 10px;margin:0 0 8px;background:var(--fu-primary-soft-bg,rgba(253,123,65,0.12));border:1px solid rgba(253,123,65,0.28);border-radius:16px;font-size:12.5px;color:var(--fu-text-primary,#F7F7F6);">
        <mat-icon style="font-size:16px;width:16px;height:16px;color:var(--fu-primary,#FD7B41);">swap_horiz</mat-icon>
        <span>Intercambio · Crédito Bs {{ intercambioCreditoTotal | number:'1.2-2' }}</span>
        <button type="button" (click)="resetVenta()" matTooltip="Cancelar intercambio" style="margin-left:auto;line-height:0;color:inherit;">
          <mat-icon style="font-size:16px;width:16px;height:16px;">close</mat-icon>
        </button>
      </div>
      <div class="correction-chip" *ngIf="correccionVentaId"
        style="display:flex;align-items:center;gap:6px;padding:6px 10px;margin:0 0 8px;background:rgba(59,130,246,0.12);border:1px solid rgba(59,130,246,0.32);border-radius:12px;font-size:12.5px;color:var(--fu-text-primary,#F7F7F6);">
        <mat-icon style="font-size:17px;width:17px;height:17px;color:#60a5fa;">edit_note</mat-icon>
        <span><strong>Corrección de nota</strong> · la original sigue intacta hasta cobrar</span>
        <button type="button" (click)="resetVenta()" matTooltip="Cancelar corrección"
          style="margin-left:auto;line-height:0;color:inherit;">
          <mat-icon style="font-size:16px;width:16px;height:16px;">close</mat-icon>
        </button>
      </div>
      <div class="cliente-controls" *ngIf="!isMobileView">
        <mat-form-field appearance="outline" class="cliente-autocomplete">
          <mat-label>Cliente</mat-label>
          <input matInput [formControl]="clienteSearch" [matAutocomplete]="autoCliente" placeholder="Buscar/seleccionar cliente">
          <button *ngIf="clienteSeleccionado" matSuffix mat-icon-button type="button" (click)="clearClienteSelection()" aria-label="Limpiar cliente"><mat-icon>close</mat-icon></button>
          <mat-autocomplete #autoCliente="matAutocomplete" (opened)="onClienteAutocompleteOpened()" (optionSelected)="onClienteAutocompleteSelected($event)">
            <mat-option *ngFor="let c of clientesFiltradosAutocomplete()" [value]="c">
              <span>{{ c.nombre_completo }}</span>
              <small class="client-nit" *ngIf="c.nit"> · {{ c.nit }}</small>
            </mat-option>
          </mat-autocomplete>
        </mat-form-field>
         <button class="btn-nuevo-cliente" (click)="showClienteModal = true"
           matTooltip="Agregar nuevo cliente"
           >
           + Cliente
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
              <select class="presentation-select" *ngIf="!item.esComponenteAuto && (item.producto.presentaciones?.length || 0) > 1"
                [ngModel]="item.presentacion?.id"
                (ngModelChange)="cambiarPresentacionCarrito(item, $event)">
                <option *ngFor="let pres of item.producto.presentaciones" [value]="pres.id">
                  {{ pres.nombre }} · x{{ pres.factor_unidad_base | number:'1.0-6' }} · Bs {{ pres.precio_venta | number:'1.2-2' }}
                </option>
              </select>
              <span class="item-code" *ngIf="item.presentacion && (item.producto.presentaciones?.length || 0) <= 1">{{ item.presentacion.nombre }} x{{ item.presentacion.factor_unidad_base | number:'1.0-6' }}</span>
              <span class="item-code" *ngIf="item.esComponenteAuto">Incluido</span>
              <!-- Nota inline para productos de venta libre -->
              <div class="nota-wrap" *ngIf="item.producto.controlar_stock === false">
                <div class="nota-fields">
                  <input class="nota-inline color-inline"
                    [ngModel]="item.nota_adicional"
                    (ngModelChange)="item.nota_adicional = $event"
                  (focus)="abrirColoresSugeridos(item.lineId || item.producto.id)"
                  (blur)="cerrarColoresSugeridos(item.lineId || item.producto.id); actualizarPosItem(item)"
                    placeholder="Nota"
                    matTooltip="Nota de venta">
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
            <ng-container *ngIf="ubicacionesAlmacen.length > 1 && item.producto.controlar_stock !== false && !item.esComponenteAuto">
              <button type="button" class="ubicacion-link" (click)="toggleUbicacionPicker(item)">
                <mat-icon>place</mat-icon>{{ nombreUbicacionElegida(item) }}
              </button>
              <select class="ubicacion-picker-select" *ngIf="ubicacionPickerAbiertoPara(item)"
                [ngModel]="item.ubicacionId || ''"
                (ngModelChange)="elegirUbicacionCarrito(item, $event)">
                <option value="">Automático (mayor prioridad)</option>
                <option *ngFor="let u of ubicacionesAlmacen" [value]="u.id">{{ u.nombre }}</option>
              </select>
            </ng-container>
            <button class="btn-outline-xs" *ngIf="tieneComponentesVenta(item) && !item.componenteDesemparejado" (click)="desemparejarComponentes(item)">
              Desemparejar catalizador
            </button>
            <span class="item-code" *ngIf="tieneComponentesVenta(item) && item.componenteDesemparejado">Catalizador desemparejado</span>
          </div>
          <button class="item-delete" (click)="eliminarItem(i)" matTooltip="Eliminar" [disabled]="!canVender() || !!item.esComponenteAuto">×</button>
        </div>

        <div class="item-bottom">
          <!-- Precio editable -->
          <div class="price-edit">
            <span class="price-label">Bs</span>
            <input type="number"
              class="price-input"
              [value]="item.precioUnitario"
              (change)="actualizarPrecioDesdeInput(item, $event)"
              [min]="precioMinimoPermitidoItem(item)"
              step="0.01"
              placeholder="0"
              [readonly]="isMobileView"
              (click)="openNumericPad('price', item)"
              matTooltip="Precio negociado"
              [disabled]="!canVender() || !!item.esComponenteAuto">
          </div>

          <!-- Cantidad editable -->
          <ng-container *ngIf="usaConversionUnidad(item.producto); else liquidBlock">
            <div class="qty-row">
              <button class="qty-sm minus" (click)="cambiarCantidad(item, -getPasoCantidad(item.producto))" [disabled]="!canVender() || !!item.esComponenteAuto">−</button>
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
                [disabled]="!canVender() || !!item.esComponenteAuto">
              <span class="qty-suffix">{{ item.producto.unidad_venta || 'u' }}</span>
              <button class="qty-sm plus" (click)="cambiarCantidad(item, getPasoCantidad(item.producto))" [disabled]="!canVender() || !!item.esComponenteAuto">+</button>
            </div>
          </ng-container>
          <ng-template #liquidBlock>
            <ng-container *ngIf="esProductoLiquido(item.producto); else cantidadNormal">
              <div class="liquid-block" [attr.data-liquid-product-id]="item.producto.id">
                <div class="qty-row qty-row-liquid">
                  <button class="qty-sm minus" (click)="cambiarCantidad(item, -getPasoCantidad(item.producto))" [disabled]="!canVender() || !!item.esComponenteAuto">−</button>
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
                    [disabled]="!canVender() || !!item.esComponenteAuto">
                  <span class="qty-suffix">g</span>
                  <select class="qty-frac-select"
                    [ngModel]="getSelectorFraccionCantidad(item)"
                    (ngModelChange)="onFraccionLiquidaChange(item, $event)"
                    matTooltip="Fracción"
                    [disabled]="!canVender() || !!item.esComponenteAuto">
                    <option *ngFor="let f of fraccionesGalon" [ngValue]="f.value">{{ f.label }}</option>
                  </select>
                  <button class="qty-sm plus" (click)="cambiarCantidad(item, getPasoCantidad(item.producto))" [disabled]="!canVender() || !!item.esComponenteAuto">+</button>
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
                    [disabled]="!canVender() || !!item.esComponenteAuto">
                  <strong>L</strong>
                </div>
              </div>
            </ng-container>
          </ng-template>

          <ng-template #cantidadNormal>
            <div class="qty-row">
              <button class="qty-sm minus" (click)="cambiarCantidad(item, -getPasoCantidad(item.producto))" [disabled]="!canVender() || !!item.esComponenteAuto">−</button>
              <input type="number"
                class="qty-decimal-input"
                [value]="item.cantidad"
                (change)="cambiarCantidadInput(item, $event)"
                step="0.001"
                min="0.001"
                placeholder="0"
                [readonly]="isMobileView"
                (click)="openNumericPad('qty', item)">
              <span *ngIf="normalizarUnidad(item.producto.unidad) === 'litro'" class="qty-suffix">L</span>
              <button class="qty-sm plus" (click)="cambiarCantidad(item, getPasoCantidad(item.producto))" [disabled]="!canVender() || !!item.esComponenteAuto">+</button>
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

      <button class="cotizacion-btn"
        [disabled]="!canVender() || carrito.length === 0"
        (click)="imprimirCotizacionCarrito()">
        <mat-icon>print</mat-icon>
        Imprimir cotización
      </button>

      <!-- Cobro directo: solo administradores y vendedores-cajeros -->
      <button class="cobrar-btn" *ngIf="canCobrarDirecto()"
        [disabled]="!canVender() || carrito.length === 0"
        (click)="abrirCobrarModal()">
        <mat-icon>point_of_sale</mat-icon>
        COBRAR Bs {{ total | number:'1.2-2' }}
      </button>

      <!-- El vendedor normal prepara la nota; el dinero lo recibe Caja. -->
      <button class="cobrar-btn enviar-caja-btn" *ngIf="canEnviarCaja()"
        [disabled]="!canVender() || carrito.length === 0 || syncingCart || !!correccionVentaId || !!intercambioVentaId"
        (click)="enviarACaja()">
        <mat-icon>send</mat-icon>
        ENVIAR A CAJA · Bs {{ total | number:'1.2-2' }}
      </button>

      <!-- Guardar/cargar proformas permanentes -->
      <div class="ordenes-row">
        <button class="cargar-btn" *ngIf="canEnviarCaja()" (click)="abrirMisNotasCaja()">
          <mat-icon>receipt_long</mat-icon> Mis notas en caja
        </button>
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
  <ng-container *ngIf="mobileCartFeedback; else mobileCartSummary">
    <span class="mobile-cart-bar__left mobile-cart-bar__feedback">
      <mat-icon>check_circle</mat-icon>
      <span>{{ mobileCartFeedback }}</span>
    </span>
  </ng-container>
  <ng-template #mobileCartSummary>
    <span class="mobile-cart-bar__left">
      <mat-icon>shopping_cart</mat-icon>
      <span>{{ carrito.length }} producto{{ carrito.length !== 1 ? 's' : '' }}</span>
    </span>
    <span class="mobile-cart-bar__right">Bs {{ total | number:'1.2-2' }}</span>
    <mat-icon class="mobile-cart-bar__chevron">keyboard_arrow_up</mat-icon>
  </ng-template>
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
    <div class="scanner-view" (click)="reenfocarScannerModal()" title="Toca para reenfocar">
      <video #scannerVideo autoplay playsinline muted></video>
      <div class="scanner-frame" [class.refocusing]="scannerRefocusing"><span></span></div>
      <div class="scanner-focus-tip"><mat-icon>center_focus_strong</mat-icon>Toca para reenfocar</div>
    </div>
    <p class="scanner-hint">
      {{ scannerFocusMessage }}
      <button *ngIf="scannerControls?.torchSupported" class="scanner-collapse-btn" (click)="alternarLinternaModal()" [matTooltip]="modalTorchOn ? 'Apagar linterna' : 'Encender linterna'">
        <mat-icon>{{ modalTorchOn ? 'flashlight_off' : 'flashlight_on' }}</mat-icon>
      </button>
      <button *ngIf="modalScannerCameras.length > 1" class="scanner-collapse-btn" (click)="cambiarCamaraModal()" matTooltip="Cambiar cámara">
        <mat-icon>cameraswitch</mat-icon>
      </button>
    </p>
    <label class="scanner-zoom" *ngIf="scannerControls?.zoomSupported">Zoom
      <input type="range" [min]="scannerControls?.zoomMin || 1" [max]="scannerControls?.zoomMax || 1" step="0.1" [value]="modalZoomValue" (input)="ajustarZoomModal($event)">
    </label>
    <div class="remote-scanner-pair" *ngIf="remoteScannerPairingCode">
      <mat-icon>smartphone</mat-icon>
      <span>Para usar otro celular abre <strong>/escanner</strong> e ingresa:</span>
      <strong class="pairing-code">{{ remoteScannerPairingCode }}</strong>
      <small>{{ remoteScannerPaired ? 'Celular vinculado' : 'Esperando vinculación' }}</small>
    </div>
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

<!-- ═══ SEGUIMIENTO DE NOTAS EN CAJA ═══ -->
<div class="modal-overlay" *ngIf="showMisNotasCaja" (click)="showMisNotasCaja = false">
  <div class="mis-notas-modal" (click)="$event.stopPropagation()">
    <header>
      <div><h3>Mis notas en caja</h3><p>Entrega el producto solo cuando figure como cobrada.</p></div>
      <button type="button" (click)="showMisNotasCaja = false" aria-label="Cerrar"><mat-icon>close</mat-icon></button>
    </header>
    <div class="mis-notas-toolbar">
      <span>{{ misNotasCaja.length }} notas recientes</span>
      <button type="button" (click)="cargarMisNotasCaja()" [disabled]="cargandoMisNotasCaja"><mat-icon>refresh</mat-icon> Actualizar</button>
    </div>
    <div class="mis-notas-lista">
      <p *ngIf="!cargandoMisNotasCaja && misNotasCaja.length === 0">Aún no enviaste notas a caja.</p>
      <article *ngFor="let orden of misNotasCaja" class="mis-notas-fila">
        <div>
          <strong>Caja {{ orden.codigo_cobro }}</strong>
          <span [class.orden-cobrada]="orden.estado === 'cobrada'">{{ etiquetaEstadoCaja(orden.estado) }}</span>
          <small>{{ orden.enviado_caja_en | date:'short' }} · {{ orden.cliente_nombre || 'Consumidor final' }}</small>
          <small *ngIf="orden.motivo_rechazo">Motivo: {{ orden.motivo_rechazo }}</small>
        </div>
        <div class="mis-notas-acciones">
          <strong>Bs {{ orden.total | number:'1.2-2' }}</strong>
          <button type="button" *ngIf="orden.estado === 'pendiente_cobro'" [disabled]="cancelandoNotaCaja === orden.id" (click)="cancelarMiNotaCaja(orden)">Cancelar</button>
          <button type="button" *ngIf="orden.estado === 'rechazada'" (click)="recuperarNotaRechazada(orden)"><mat-icon>restore</mat-icon> Cargar al carrito</button>
        </div>
      </article>
    </div>
  </div>
</div>

<!-- ═══ MODAL ÓRDENES EN ESPERA ═══ -->
<div class="modal-overlay" *ngIf="showOrdenesModal" (click)="cerrarOrdenesModal()">
  <div class="load-proformas-modal" (click)="$event.stopPropagation()">
    <header class="load-proformas-hero">
      <div class="hero-copy">
        <span>PROFORMAS EN ESPERA</span>
        <h3>Cargar o enviar notas guardadas</h3>
        <p>Recupera una venta pendiente o mándala directo a otro vendedor.</p>
      </div>
      <button class="load-close" type="button" (click)="cerrarOrdenesModal()"><mat-icon>close</mat-icon></button>
    </header>

    <section class="load-proformas-stats">
      <div><span>Guardadas</span><strong>{{ ordenesEnEspera().length }}</strong></div>
      <div><span>Filtradas</span><strong>{{ ordenesFiltradas().length }}</strong></div>
      <div><span>Total</span><strong>Bs {{ totalOrdenesEnEspera() | number:'1.2-2' }}</strong></div>
    </section>

    <div class="load-toolbar">
      <div class="load-search">
        <mat-icon>search</mat-icon>
        <input [(ngModel)]="proformaBusqueda" placeholder="Buscar por cliente, producto o monto">
        <button *ngIf="proformaBusqueda" type="button" (click)="proformaBusqueda = ''"><mat-icon>close</mat-icon></button>
      </div>
      <button class="load-refresh" type="button" (click)="refrescarOrdenesGuardadas()"><mat-icon>refresh</mat-icon>Actualizar</button>
    </div>

    <main class="load-proformas-content">
      <div class="empty-ordenes redesigned" *ngIf="ordenesEnEspera().length === 0">
        <mat-icon>inventory_2</mat-icon>
        <strong>No hay proformas guardadas</strong>
        <p>Arma un carrito y usa “Guardar proforma”. Luego aparecerá aquí para cargarla o enviarla.</p>
      </div>

      <div class="empty-ordenes redesigned" *ngIf="ordenesEnEspera().length > 0 && ordenesFiltradas().length === 0">
        <mat-icon>search_off</mat-icon>
        <strong>Sin resultados</strong>
        <p>No encontramos proformas con “{{ proformaBusqueda }}”.</p>
      </div>

      <div class="load-card-list" *ngIf="ordenesFiltradas().length > 0">
        <article class="load-card" *ngFor="let o of ordenesFiltradas()">
          <div class="load-card-accent"></div>
          <div class="load-card-main">
            <div class="load-card-top">
              <div class="load-client">
                <div class="load-client-avatar">{{ getInitials(o.cliente?.nombre_completo || 'CF') }}</div>
                <div>
                  <strong>{{ o.cliente?.nombre_completo || 'Consumidor Final' }}</strong>
                  <span>{{ o.fecha }} · {{ o.items.length }} item{{ o.items.length !== 1 ? 's' : '' }}</span>
                </div>
              </div>
              <div class="load-total">
                <span>Total</span>
                <strong>Bs {{ ordenTotal(o) | number:'1.2-2' }}</strong>
              </div>
            </div>

            <div class="load-products">
              <span *ngFor="let item of previewItems(o)">{{ item.producto.nombre || 'Producto' }} x {{ item.cantidad | number:'1.0-3' }}</span>
              <span class="more" *ngIf="o.items.length > 3">+ {{ o.items.length - 3 }} más</span>
            </div>

            <div class="load-actions">
              <button class="load-action-primary" type="button" (click)="recuperarOrden(o)"><mat-icon>restore</mat-icon>Cargar al POS</button>
              <button class="load-action-print" type="button" (click)="imprimirProforma(o)"><mat-icon>print</mat-icon>Imprimir</button>
              <button class="load-action-send" type="button" (click)="abrirEnviarOrden(o)"><mat-icon>send</mat-icon>Enviar a vendedor</button>
              <button class="load-action-danger" type="button" (click)="eliminarOrden(o)" matTooltip="Eliminar proforma"><mat-icon>delete_outline</mat-icon></button>
            </div>
          </div>
        </article>
      </div>
    </main>
  </div>
</div>

<!-- ═══ MODAL ENVIAR PROFORMA ═══ -->
<div class="modal-overlay" *ngIf="showEnviarOrdenModal" (click)="cerrarEnviarOrden()">
  <div class="modal-box" style="width: 460px" (click)="$event.stopPropagation()">
    <div class="modal-header">
      <h3>Enviar proforma</h3>
      <button class="modal-close" (click)="cerrarEnviarOrden()">×</button>
    </div>
    <div class="modal-body enviar-body">
      <p *ngIf="ordenParaEnviar" class="send-summary">
        {{ ordenParaEnviar.cliente?.nombre_completo || 'Consumidor Final' }} · {{ ordenParaEnviar.items.length }} item(s) · Bs {{ ordenParaEnviar.total | number:'1.2-2' }}
      </p>
      <div class="form-group">
        <label>Destino</label>
        <select class="form-input" [(ngModel)]="enviarUsuarioId">
          <option value="">Seleccionar vendedor</option>
          <option *ngFor="let u of destinatariosFiltrados()" [value]="u.id">
            {{ destinatarioLabel(u) }}
          </option>
        </select>
        <span class="field-hint" *ngIf="destinatariosFiltrados().length === 0">
          No hay vendedores/admins activos disponibles.
        </span>
      </div>
    </div>
    <div class="modal-footer">
      <button class="btn-cancel" (click)="cerrarEnviarOrden()">Cancelar</button>
      <button class="btn-save" [disabled]="enviandoOrden || !enviarUsuarioId" (click)="enviarOrden()">
        {{ enviandoOrden ? 'Enviando...' : 'Enviar' }}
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
<div class="modal-overlay" *ngIf="showCobrarModal" (click)="cerrarCobrarModal()">
  <div class="modal-box cobrar-modal" (click)="$event.stopPropagation()">
    <div class="modal-header">
      <h3>Cobrar Venta</h3>
      <button class="modal-close" (click)="cerrarCobrarModal()">×</button>
    </div>

    <div class="cobrar-body">

      <div class="cobrar-items">
        <div *ngFor="let item of carrito" class="cobrar-item">
          <span class="cobrar-item-info">
            <span class="cobrar-item-qty">{{ usaConversionUnidad(item.producto) ? (item.cantidad | number:'1.0-3') + ' ' + (item.producto.unidad_venta || 'u') : (esProductoLiquido(item.producto) ? formatCantidadComercial(item.cantidad) : formatCantidad(item.cantidad) + (normalizarUnidad(item.producto.unidad) === 'litro' ? ' L' : '')) }}</span>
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
            <input type="text" inputmode="decimal" [ngModel]="descuentoInput"
              (ngModelChange)="onDescuentoChange($event)"
              (focus)="descuentoInputFocused = true"
              (blur)="onDescuentoBlur()"
              class="desc-input" placeholder="0" min="0" [disabled]="!canVender()"
              [max]="descuentoTipo === '%' ? (descuentoMaximoPorcentaje > 0 ? descuentoMaximoPorcentaje : 100) : (descuentoMaximoPorcentaje > 0 ? subtotal * descuentoMaximoPorcentaje / 100 : subtotal)">
            <span class="desc-preview" *ngIf="descuento && descuentoTipo === '%'">
              = Bs {{ (subtotal * descuento / 100).toFixed(2) }}
            </span>
            <span class="desc-preview" *ngIf="descuento && descuentoTipo === 'bs'">
              = {{ (descuento / subtotal * 100).toFixed(1) }}%
            </span>
          </div>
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
          <button class="pago-icon-btn" [class.active]="!!getLineaPago('efectivo')" (click)="seleccionarMetodoPago('efectivo')" title="Efectivo" [disabled]="!canVender()">
            <mat-icon>payments</mat-icon>
          </button>
          <button class="pago-icon-btn" [class.active]="!!getLineaPago('tarjeta')" (click)="seleccionarMetodoPago('tarjeta')" title="Tarjeta" [disabled]="!canVender()">
            <mat-icon>credit_card</mat-icon>
          </button>
          <button class="pago-icon-btn" [class.active]="!!getLineaPago('qr')" (click)="seleccionarMetodoPago('qr')" title="QR" [disabled]="!canVender()">
            <mat-icon>qr_code</mat-icon>
          </button>
          <button class="pago-icon-btn" [class.active]="!!getLineaPago('transferencia')" (click)="seleccionarMetodoPago('transferencia')" title="Transferencia" [disabled]="!canVender()">
            <mat-icon>account_balance</mat-icon>
          </button>
        </div>
        <p class="pago-hint" *ngIf="pagos.length === 0">Elige un método de pago.</p>
      </div>

      <!-- Modo simple (un solo método, cubre el total completo): sin editor de
           montos — nada que dividir todavía. Referencia opcional solo para
           métodos digitales (efectivo no la necesita). -->
      <div class="pago-referencia-simple" *ngIf="!modoDividido && pagos.length === 1 && pagos[0].metodo !== 'efectivo'">
        <input type="text" class="pago-linea-referencia" placeholder="Referencia / N° de operación (opcional)"
          [ngModel]="pagos[0].referencia"
          (ngModelChange)="actualizarReferenciaLineaPago(pagos[0].id, $event)"
          [disabled]="!canVender()">
      </div>

      <button type="button" class="split-toggle-link" *ngIf="!modoDividido && pagos.length >= 1" (click)="activarModoDividido()">
        <mat-icon>call_split</mat-icon> Dividir en más de un método de pago
      </button>

      <!-- Modo dividido: el cajero pidió explícitamente separar el cobro en
           varias líneas — recién ahí tiene sentido mostrar montos editables. -->
      <div class="pagos-lineas" *ngIf="modoDividido">
        <div class="pago-linea" *ngFor="let p of pagos">
          <span class="pago-linea-metodo">{{ p.metodo | uppercase }}</span>
          <input type="number" class="pago-linea-monto" min="0" step="0.01"
            [ngModel]="p.monto"
            (ngModelChange)="actualizarMontoLineaPago(p.id, $event)"
            [disabled]="!canVender()">
          <input type="text" class="pago-linea-referencia" placeholder="Referencia (opcional)"
            [ngModel]="p.referencia"
            (ngModelChange)="actualizarReferenciaLineaPago(p.id, $event)"
            [disabled]="!canVender()">
          <button type="button" class="pago-linea-quitar" (click)="quitarLineaPago(p.id)" [disabled]="!canVender()">
            <mat-icon>close</mat-icon>
          </button>
        </div>
        <div class="pago-saldo" [class.completo]="saldoPendiente() === 0 && !pagosExcedenTotal()" [class.excedido]="pagosExcedenTotal()">
          <span *ngIf="saldoPendiente() > 0">Falta cubrir: Bs {{ saldoPendiente() | number:'1.2-2' }}</span>
          <span *ngIf="saldoPendiente() === 0 && !pagosExcedenTotal()">Total cubierto</span>
          <span *ngIf="pagosExcedenTotal()">Los pagos superan el total por Bs {{ (totalPagado() - total) | number:'1.2-2' }}</span>
        </div>
        <button type="button" class="split-toggle-link" (click)="desactivarModoDividido()">
          <mat-icon>call_merge</mat-icon> Volver a un solo método
        </button>
      </div>

      <!-- Recibido/cambio: siempre visible cuando hay una línea en efectivo,
           en cualquiera de los dos modos — es el único campo numérico propio
           de efectivo, sin un "monto" redundante compitiendo al lado. -->
      <div class="cobrar-recibido" *ngIf="lineaEfectivo()">
        <div class="recibido-row">
          <label>Recibido (efectivo)</label>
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
        <div class="cambio-row">
          <span class="cambio-label">Cambio</span>
          <span class="cambio-valor" [class.negativo]="(montoRecibido ?? 0) < montoEfectivoTotal()">
            Bs {{ (montoRecibido ?? 0) < montoEfectivoTotal() ? '— Monto insuficiente' : (cambioCalc() | number:'1.2-2') }}
          </span>
        </div>
      </div>

    </div>

    <div class="modal-footer cobrar-footer">
      <button class="btn-cancel" (click)="cerrarCobrarModal()">Cancelar</button>
      <button class="btn-confirmar-cobro"
        [disabled]="!canVender() || carrito.length === 0 || saldoPendiente() > 0 || pagosExcedenTotal() || (montoEfectivoTotal() > 0 && (montoRecibido ?? 0) < montoEfectivoTotal())"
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

`
})
export class VentaRapida implements AfterViewInit, OnDestroy {
  private ventasService = inject(VentasService);
  private posSessionService = inject(PosSessionService);
  private cajeroService = inject(CajeroService);
  private inventarioService = inject(InventarioService);
  private syncStatus = inject(SyncStatusService);
  private dialog = inject(MatDialog);
  private reportingService = inject(ReportingService);
  public authService = inject(AuthService);
  private route = inject(ActivatedRoute);
  private router = inject(Router);
  private filterPersistence = inject(FilterPersistenceService);
  private sucursalContext = inject(SucursalContextService);
  private ws = inject(WebSocketService);
  private scannerWedge = inject(ScannerWedgeService);
  private scannerWedgeSub?: Subscription;
  private posSession: PosSession | null = null;
  private posSessionSyncing = false;
  private restoredLocalCartWithItems = false;
  private correccionPrecargada = false;
  correccionVentaId: string | null = null;
  private correccionMotivo: string | null = null;
  private correccionSolicitudId: string | null = null;
  intercambioVentaId: string | null = null;
  private intercambioMotivo: string | null = null;
  private intercambioSolicitudId: string | null = null;
  private intercambioSucursalId: string | null = null;
  intercambioCreditoTotal = 0;
  private intercambioDevolucionDetalles: any[] = [];
  private posSessionSubs: Subscription[] = [];
  private syncRefreshSub: Subscription | null = null;
  private wsSubs: Subscription[] = [];
  showMisNotasCaja = false;
  cargandoMisNotasCaja = false;
  cancelandoNotaCaja: string | null = null;
  misNotasCaja: OrdenCobro[] = [];
  private clienteSearchSub: Subscription | null = null;
  private liveRefreshTimer: ReturnType<typeof setTimeout> | null = null;
  canVender(): boolean { return true; }

  canCobrarDirecto(): boolean {
    return this.authService.canModuleAction(['cajero', 'caja'], 'caja_cobrar');
  }

  canEnviarCaja(): boolean {
    return this.authService.canModuleAction('ventas', 'ventas_enviar_caja');
  }

  private carritoStorageKey(): string { return 'pos_carrito'; }

  canCrearCliente(): boolean { return this.authService.canPage('ventas') || this.authService.canModuleAction('clientes', 'editar'); }

  backendUrl = '';
  coloresPredeterminados = ['Beige', 'Perlado', 'Aluminio', 'Gris', 'Plateado', 'Bronce', 'Blanco', 'Negro', 'Rojo', 'Azul', 'Amarillo', 'Verde'];
  isMobileView = typeof window !== 'undefined' ? window.innerWidth <= 767 : false;
  mobileCartOpen = false;
  mobileCartFeedback: string | null = null;
  private mobileCartFeedbackTimer: ReturnType<typeof setTimeout> | null = null;
  showNumericPad = false;
  numericPadValue = '';
  numericPadTarget: NumericPadTarget | null = null;
  fraccionesGalon = [
    { label: 'Sin fracción', value: 0 },
    { label: 'Botella 0.240 L', value: 0.240 },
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
    this.isMobileView = typeof window !== 'undefined' ? window.innerWidth <= 767 : false;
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
    return 'rgba(253, 123, 65, 0.12)';
  }

  getCategoriaTextColor(categoria: string): string {
    return '#EDBF9B';
  }

  usaConversionUnidad(p: Producto): boolean {
    return p.usa_conversion === true && (p.factor_conversion || 1) > 1;
  }

  presentacionSeleccionada(p: Producto): PosPresentacionCatalogo | null {
    const presentaciones = p.presentaciones || [];
    return presentaciones.find(x => x.id === p.presentacionSeleccionadaId) || presentaciones.find(x => x.es_base) || presentaciones[0] || null;
  }

  onPresentacionProductoChange(p: Producto, presentacionId: string, event?: Event) {
    event?.stopPropagation();
    p.presentacionSeleccionadaId = presentacionId;
    const pres = this.presentacionSeleccionada(p);
    p.precio = Number(pres?.precio_venta) || 0;
  }

  cambiarPresentacionCarrito(item: CarritoItem, presentacionId: string) {
    const presentacion = (item.producto.presentaciones || []).find(p => p.id === presentacionId);
    if (!presentacion || presentacion.id === item.presentacion?.id) return;
    if (this.carrito.some(otra => otra !== item && otra.producto.id === item.producto.id && otra.presentacion?.id === presentacion.id)) {
      this.mostrarToast('Esa presentación ya está en el carrito', 'warning');
      return;
    }
    const cantidadBase = Number((item.cantidad * Number(presentacion.factor_unidad_base || 1)).toFixed(6));
    const solicitadoOtrasLineas = this.carrito
      .filter(otra => otra !== item && otra.producto.id === item.producto.id)
      .reduce((total, otra) => total + this.cantidadBaseItem(otra), 0);
    if (item.producto.controlar_stock !== false && solicitadoOtrasLineas + cantidadBase > item.producto.stock) {
      this.mostrarToast('Stock insuficiente para esa presentación', 'warning');
      return;
    }
    item.presentacion = presentacion;
    item.producto.presentacionSeleccionadaId = presentacion.id;
    item.cantidadBase = cantidadBase;
    item.precioUnitario = Number(presentacion.precio_venta || 0);
    item.subtotal = Number((item.cantidad * item.precioUnitario).toFixed(2));
    this.actualizarPosItem(item);
    this.guardarEstadoCarrito();
  }

  private cantidadBaseItem(item: CarritoItem): number {
    const factor = Number(item.presentacion?.factor_unidad_base || 1);
    return Number((Number(item.cantidad || 0) * factor).toFixed(6));
  }

  descripcionPresentacion(p: Producto): string {
    const pres = this.presentacionSeleccionada(p);
    if (!pres) return p.unidad || 'unidad';
    return `${pres.nombre}${pres.factor_unidad_base !== 1 ? ' x' + this.formatCantidad(pres.factor_unidad_base) : ''}`;
  }

  normalizarUnidad(unidad?: string): string {
    const value = (unidad || '').trim().toLowerCase();
    if (value === 'u' || value === 'unidades' || value === 'envase' || value === 'envases' || value === 'galon' || value === 'galón' || value === 'galones' || value === 'caja' || value === 'cajas' || value === 'rollo' || value === 'rollos') return 'unidad';
    if (value === 'l' || value === 'litros') return 'litro';
    if (value === 'kg' || value === 'kilogramos') return 'kilogramo';
    if (value === 'm' || value === 'mt' || value === 'mts' || value === 'mtr' || value === 'mtrs' || value === 'metros') return 'metro';
    return value || 'unidad';
  }

  cantidadStockRequerida(p: Producto, cantidadVenta: number): number {
    const pres = this.presentacionSeleccionada(p);
    if (pres) return Number((cantidadVenta * Number(pres.factor_unidad_base || 1)).toFixed(6));
    if (this.usaConversionUnidad(p) && p.factor_conversion) {
      return Number((cantidadVenta / p.factor_conversion).toFixed(4));
    }
    if (this.normalizarUnidad(p.unidad) === 'unidad' && this.esProductoLiquido(p) && (p.equivalencia_litros || 1) !== 1) {
      return Number((cantidadVenta / (p.equivalencia_litros || 1)).toFixed(4));
    }
    return cantidadVenta;
  }

  tieneStockDisponible(p: Producto, cantidadVenta: number): boolean {
    return p.controlar_stock === false || this.cantidadStockRequerida(p, cantidadVenta) <= p.stock;
  }

  stockParaMostrar(p: Producto): number {
    if (this.usaConversionUnidad(p) && p.factor_conversion) {
      return Number((Number(p.stock || 0) * Number(p.factor_conversion)).toFixed(3));
    }
    return Number(p.stock || 0);
  }

  stockTexto(p: Producto): string {
    const pres = this.presentacionSeleccionada(p);
    const baseStock = Number(p.stock || 0);
    if (pres) {
      const completos = Math.floor(baseStock / Number(pres.factor_unidad_base || 1));
      return `${this.formatCantidad(baseStock)} ${p.unidad_base || p.unidad || 'base'}${pres.factor_unidad_base !== 1 ? ` · ${completos} ${pres.nombre}` : ''}`;
    }
    const n = this.stockParaMostrar(p);
    if (n <= 0) return 'AGOTADO';
    const base = this.formatCantidad(n);
    if (this.usaConversionUnidad(p)) {
      const u = p.unidad_venta || 'u';
      return n <= 3 ? `${base} ${u} restantes` : `Stock: ${base} ${u}`;
    }
    return n <= 3 ? `${base} restantes` : `Stock: ${base}`;
  }

  esProductoLiquido(p: Producto): boolean {
    return this.normalizarUnidad(p.unidad) === 'litro';
  }

  getPasoCantidad(p: Producto): number {
    if (this.usaConversionUnidad(p)) return 1;
    return this.esProductoLiquido(p) ? 0.9 : 1;
  }

  getPrecioBasePorUnidad(p: Producto): number {
    if (this.usaConversionUnidad(p) && p.factor_conversion) return p.factor_conversion;
    return this.esProductoLiquido(p) ? (p.equivalencia_litros || 0.9) : 1;
  }

  calcularSubtotalProducto(p: Producto, cantidad: number, precioUnitario: number): number {
    if (this.presentacionSeleccionada(p)) {
      return Number((precioUnitario * cantidad).toFixed(2));
    }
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

  formatCantidadDisplay(p: Producto): string {
    const cantidad = this.getCantidadEnCarrito(p);
    if (this.usaConversionUnidad(p)) return `${Number(cantidad).toFixed(3)} ${p.unidad_venta || 'u'}`;
    if (this.esProductoLiquido(p)) return this.formatCantidadComercial(cantidad);
    const formatted = this.formatCantidad(cantidad);
    return this.normalizarUnidad(p.unidad) === 'litro' ? `${formatted} L` : formatted;
  }

  formatCantidadComercial(qty: number): string {
    const galones = this.getGalonesEnteros(qty);
    const fraccion = this.getFraccionCantidad(qty);
    const label = this.fraccionesGalon.find(f => f.value === fraccion)?.label || '';
    if (galones === 0) return label || '0';
    if (!fraccion) return `${galones} g`;
    return `${galones} g + ${label}`;
  }

  /**
   * Enfoca el buscador de forma programática SOLO en escritorio.
   * En móvil eso reabriría el teclado virtual tapando la pantalla; ahí el
   * teclado debe abrirse únicamente cuando el usuario toca el campo.
   */
  private focusSearchInput(delay = 100) {
    if (this.isMobileView) return;
    setTimeout(() => this.searchInput?.nativeElement.focus(), delay);
  }

  focusLiquidEditor(productId: string) {
    if (this.isMobileView) return;
    if (this.liquidFocusTimer) clearTimeout(this.liquidFocusTimer);
    this.liquidFocusTimer = setTimeout(() => {
      const selector = `[data-liquid-product-id="${productId}"] .qty-gallon-input`;
      const input = document.querySelector(selector) as HTMLInputElement | null;
      input?.focus();
      input?.select();
    }, 0);
  }

  toggleDescuentoTipo() {
    const totalAnterior = this.total;
    if (this.descuentoTipo === 'bs') {
      this.descuentoTipo = '%';
      if (this.descuento && this.descuento > 100) this.descuento = 100;
      if (this.descuentoMaximoPorcentaje > 0 && this.descuento && this.descuento > this.descuentoMaximoPorcentaje) this.descuento = this.descuentoMaximoPorcentaje;
    } else {
      this.descuentoTipo = 'bs';
      if (this.descuentoMaximoPorcentaje > 0 && this.descuento && this.descuento > (this.subtotal * this.descuentoMaximoPorcentaje / 100)) {
        this.descuento = +(this.subtotal * this.descuentoMaximoPorcentaje / 100).toFixed(2);
      }
    }
    this.sincronizarDescuentoInput();
    this.sincronizarPagoSimpleTrasCambioTotal(totalAnterior);
    this.guardarEstadoCarrito();
    this.actualizarMetaPosSession();
  }

  setDescuentoTipo(tipo: 'bs' | '%') {
    const totalAnterior = this.total;
    this.descuentoTipo = tipo;
    if (tipo === '%' && this.descuento && this.descuento > 100) this.descuento = 100;
    if (tipo === '%' && this.descuentoMaximoPorcentaje > 0 && this.descuento && this.descuento > this.descuentoMaximoPorcentaje) this.descuento = this.descuentoMaximoPorcentaje;
    if (tipo === 'bs' && this.descuentoMaximoPorcentaje > 0 && this.descuento && this.descuento > (this.subtotal * this.descuentoMaximoPorcentaje / 100)) {
      this.descuento = +(this.subtotal * this.descuentoMaximoPorcentaje / 100).toFixed(2);
    }
    this.sincronizarDescuentoInput();
    this.sincronizarPagoSimpleTrasCambioTotal(totalAnterior);
    this.guardarEstadoCarrito();
    this.actualizarMetaPosSession();
  }

  onDescuentoChange(value: any) {
    const totalAnterior = this.total;
    const raw = String(value ?? '');
    this.descuentoInput = raw;
    const normalized = raw.replace(',', '.').trim();
    const num = normalized === '' ? null : Number(normalized);
    if (num !== null && !Number.isFinite(num)) return;
    if (num !== null && this.descuentoMaximoPorcentaje > 0 && !this.authService.isAdmin()) {
      if (this.descuentoTipo === '%') {
        this.descuento = Math.min(num, this.descuentoMaximoPorcentaje);
      } else {
        const maxBs = this.subtotal * this.descuentoMaximoPorcentaje / 100;
        this.descuento = Math.min(num, maxBs);
      }
    } else {
      this.descuento = num;
    }
    this.sincronizarPagoSimpleTrasCambioTotal(totalAnterior);
    this.guardarEstadoCarrito();
    this.programarActualizarMetaPosSession();
  }

  /** En modo simple el método cubre el total, así que debe acompañar cualquier cambio del descuento. */
  private sincronizarPagoSimpleTrasCambioTotal(totalAnterior: number) {
    if (this.modoDividido || this.pagos.length !== 1) return;
    const pago = this.pagos[0];
    const totalActual = Number(this.total.toFixed(2));
    pago.monto = totalActual;

    // Si el efectivo estaba precargado exactamente por el total anterior, también era un valor sugerido.
    // Si se ingresó un monto mayor, se conserva como efectivo realmente recibido para calcular el vuelto.
    if (pago.metodo === 'efectivo' && (
      this.montoRecibido == null || Math.abs(this.montoRecibido - totalAnterior) <= 0.01
    )) {
      this.montoRecibido = totalActual;
    }
  }

  onDescuentoBlur() {
    this.descuentoInputFocused = false;
    this.sincronizarDescuentoInput();
    this.actualizarMetaPosSession();
  }

  private sincronizarDescuentoInput() {
    this.descuentoInput = this.descuento == null ? '' : String(Number(this.descuento));
  }

  private programarActualizarMetaPosSession() {
    if (this.descuentoMetaTimer) clearTimeout(this.descuentoMetaTimer);
    this.descuentoMetaTimer = setTimeout(() => {
      this.descuentoMetaTimer = null;
      this.actualizarMetaPosSession();
    }, 350);
  }

  @ViewChild('searchInput') searchInput!: ElementRef<HTMLInputElement>;
  @ViewChild('scannerVideo') scannerVideo!: ElementRef<HTMLVideoElement>;
  @ViewChild('mobileScannerVideo') mobileScannerVideo?: ElementRef<HTMLVideoElement>;

  busqueda = '';
  searchFocused = false;
  categoriaSeleccionada = 'todos';
  metodoPago = 'efectivo';
  pagos: { id: number; metodo: string; monto: number; referencia?: string }[] = [];
  private pagoLineaSeq = 0;
  /** true solo cuando el cajero pidió explícitamente dividir el cobro en
   * más de un método — recién ahí tiene sentido mostrar montos editables
   * por línea. En modo simple, un método cubre el total sin más fricción. */
  modoDividido = false;
 descuento: number | null = null;
  descuentoInput = '';
  descuentoInputFocused = false;
  private descuentoMetaTimer: ReturnType<typeof setTimeout> | null = null;
  descuentoTipo: 'bs' | '%' = 'bs';
  descuentoMaximoPorcentaje = 0;
  margenMinimoGlobalPorcentaje = 0;
  clienteSeleccionado: Cliente | null = null;
  clienteSearch = new FormControl('');
  clientesFiltradosAutocomplete = signal<Cliente[]>([]);
  montoRecibido: number | null = null;
cambio = 0;  // solo para el recibo impreso que se genera en string template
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
  proformaBusqueda = '';
  showEnviarOrdenModal = false;
  ordenParaEnviar: OrdenEnEspera | null = null;
  destinatariosOrden = signal<OrdenDestinatario[]>([]);
  enviarTipo: 'vendedor' = 'vendedor';
  enviarUsuarioId = '';
  enviarFecha = '';
  enviarPrioridad = 'normal';
  enviarDireccion = '';
  enviandoOrden = false;
  
  showPostVentaModal = signal(false);
  showCobrarModal = false;
  showScannerModal = false;
  showSyncModal = false;
  syncingCart = false;
  lastVentaResultado: any = null;
  mobileScannerMessage = 'Iniciando cámara...';
  mobileScannerError = false;
  scannerRefocusing = false;
  scannerFocusMessage = 'Apunta al QR o código de barras';
  mobileScannerEnabled = false;
  mobileClientConfirmed = false;
  clienteBusqueda = '';
  clienteSincronizadoDelServidor: Cliente | null = null;

  private scannerRunning = false;
  private mobileScannerRunning = false;
  scannerControls: BarcodeScannerSession | null = null;
  mobileScannerControls: BarcodeScannerSession | null = null;
  mobileTorchOn = false;
  modalTorchOn = false;
  mobileZoomValue = 1;
  modalZoomValue = 1;
  mobileScannerCameras: MediaDeviceInfo[] = [];
  modalScannerCameras: MediaDeviceInfo[] = [];
  private mobileScannerDeviceId: string | undefined;
  private modalScannerDeviceId: string | undefined;
  private mobileScannerLastCode = '';
  private mobileScannerLastAt = 0;

  private http = inject(HttpClient);
  remoteScannerPairingCode = '';
  remoteScannerPaired = false;
  private remoteScannerSessionId = '';
  private remoteScannerSeen = new Set<string>();
  private _scannerRemoteTimer: ReturnType<typeof setInterval> | null = null;

  selectedAlmacen = '';
  ubicacionesAlmacen: Ubicacion[] = [];
  ubicacionPickerAbiertoId: string | null = null;
  almacenes: any[] = [];
  loading = signal(false);

  sugerenciasClientes = signal<ClienteBusqueda[]>([]);
  mostrarSugerenciasCliente = signal(false);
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
    this.syncViewport();
    this.sucursalSub = this.sucursalContext.sucursal$.subscribe(sucursal => {
      const nextId = sucursal?.id || '';
      if (!nextId || nextId === this.sucursalActivaId) return;
      this.sucursalActivaId = nextId;
      this.resetVenta();
      this.filterPersistence.clear(this.carritoStorageKey());
      this.loadData();
      if (this._scannerRemoteTimer) clearInterval(this._scannerRemoteTimer);
      this.remoteScannerSessionId = '';
      this.remoteScannerPairingCode = '';
      this.remoteScannerPaired = false;
      this.remoteScannerSeen.clear();
      this._crearSesionScannerRemoto();
      this.mostrarToast('Sucursal cambiada. Venta reiniciada', 'store');
    });
    this.loadData();
    this.cargarOrdenesEnEspera();
    this.resetVenta();
    this.focusSearchInput(150);
    this.syncRefreshSub = this.syncStatus.refreshRequested$.subscribe(() => this.refrescarDesdeNavbar());
    this.clienteSearchSub = this.clienteSearch.valueChanges.pipe(
      debounceTime(300),
      switchMap((texto: string | null) => {
        const q = (texto || '').trim();
        if (!q) return of(this.clientes().slice(0, 50));
        return this.ventasService.buscarClientes(q);
      })
    ).subscribe(clientes => this.clientesFiltradosAutocomplete.set(clientes || []));
    this.wsSubs = [
      this.ws.on('orden_espera_creada').subscribe(() => this.refreshOrdenesLive()),
      this.ws.on('orden_espera_enviada').subscribe(() => this.refreshOrdenesLive()),
      this.ws.on('orden_espera_eliminada').subscribe(() => this.refreshOrdenesLive()),
      this.ws.on('orden_cobro_cobrada').subscribe(message => this.onOrdenCobroActualizada(message.data, 'cobrada')),
      this.ws.on('orden_cobro_rechazada').subscribe(message => this.onOrdenCobroActualizada(message.data, 'rechazada')),
      this.ws.on('orden_cobro_cancelada').subscribe(message => this.onOrdenCobroActualizada(message.data, 'cancelada')),
      this.ws.on('orden_cobro_vencida').subscribe(message => this.onOrdenCobroActualizada(message.data, 'vencida')),
      this.ws.on('venta_creada').subscribe(() => this.refreshCatalogoLive()),
      this.ws.on('venta_anulada').subscribe(() => this.refreshCatalogoLive()),
      this.ws.on('stock_actualizado').subscribe(() => this.refreshCatalogoLive()),
      this.ws.on('producto_creado').subscribe(() => this.refreshCatalogoLive()),
      this.ws.on('producto_actualizado').subscribe(() => this.refreshCatalogoLive()),
      this.ws.on('producto_eliminado').subscribe(() => this.refreshCatalogoLive()),
      this.ws.on('productos_importados').subscribe(() => this.refreshCatalogoLive()),
      this.ws.on('productos_estado_actualizado').subscribe(message => this.onProductosEstadoActualizado(message)),
      this.ws.on('categoria_creada').subscribe(() => this.refreshCatalogoLive()),
      this.ws.on('categoria_actualizada').subscribe(() => this.refreshCatalogoLive()),
      this.ws.on('categoria_eliminada').subscribe(() => this.refreshCatalogoLive()),
      this.ws.on('precios_actualizados').subscribe(() => this.refreshCatalogoLive()),
      this.ws.on('precio_actualizado').subscribe(() => this.refreshCatalogoLive()),
      this.ws.on('catalogo_actualizado').subscribe(() => this.refreshCatalogoLive()),
      this.ws.on('scanner_codigo').subscribe(message => this.onRemoteScannerEvent(message.data)),
      this.ws.on('scanner_vinculado').subscribe(message => {
        if (message.data?.session_id === this.remoteScannerSessionId) this.remoteScannerPaired = true;
      }),
    ];
    this.scannerWedgeSub = this.scannerWedge.register({
      enabled: () => this.canVender(),
      onScan: code => this._buscarPorBarcodeScanner(code),
    });
    this._crearSesionScannerRemoto();
  }

  private onOrdenCobroActualizada(data: any, estado: string) {
    const usuarioId = this.authService.getUser()?.id;
    if (!usuarioId || data?.vendedor_id !== usuarioId) return;
    const codigo = data?.codigo_cobro ? ` #${data.codigo_cobro}` : '';
    const mensajes: Record<string, string> = {
      cobrada: `Nota${codigo} cobrada. Ya puede entregar el producto`,
      rechazada: `Nota${codigo} devuelta por Caja`,
      cancelada: `Nota${codigo} cancelada`,
      vencida: `La reserva de la nota${codigo} venció`,
    };
    this.mostrarToast(mensajes[estado] || `Nota${codigo} actualizada`, estado === 'cobrada' ? 'check_circle' : 'warning');
    if (this.showMisNotasCaja) this.cargarMisNotasCaja();
    this.refreshCatalogoLive();
  }

  abrirMisNotasCaja() {
    this.showMisNotasCaja = true;
    this.cargarMisNotasCaja();
  }

  cargarMisNotasCaja() {
    if (this.cargandoMisNotasCaja) return;
    this.cargandoMisNotasCaja = true;
    this.cajeroService.mias().subscribe({
      next: notas => {
        this.misNotasCaja = notas;
        this.cargandoMisNotasCaja = false;
      },
      error: err => {
        this.cargandoMisNotasCaja = false;
        this.mostrarToast(getErrorMessage(err, 'No se pudieron consultar las notas'), 'error');
      },
    });
  }

  etiquetaEstadoCaja(estado: OrdenCobro['estado']): string {
    return ({
      pendiente_cobro: 'Pendiente de cobro', en_cobro: 'En atención',
      cobrada: 'Cobrada · se puede entregar', rechazada: 'Devuelta por Caja',
      cancelada: 'Cancelada', vencida: 'Reserva vencida',
    })[estado];
  }

  recuperarNotaRechazada(orden: OrdenCobro) {
    if (orden.estado !== 'rechazada') return;

    let omitidos = 0;
    const items: CarritoItem[] = [];
    for (const item of orden.items) {
      const producto = this.productos().find(p => p.id === item.producto_id);
      if (!producto) { omitidos++; continue; }
      items.push({
        producto,
        cantidad: item.cantidad,
        subtotal: item.subtotal,
        precioUnitario: item.precio_unitario,
        costoUnitario: producto.costo || 0,
        nota_adicional: item.nota_adicional,
      });
    }

    this.carrito = this.ensureLineIds(items);

    if (orden.cliente_id) {
      const found = this.clientes().find(c => c.id === orden.cliente_id);
      this.clienteSeleccionado = found || { id: orden.cliente_id, nombre_completo: orden.cliente_nombre || '' };
    } else {
      this.clienteSeleccionado = null;
    }

    this.descuento = orden.descuento;
    this.descuentoTipo = orden.descuento_tipo as 'bs' | '%';
    this.sincronizarDescuentoInput();

    this.showMisNotasCaja = false;
    this.mostrarToast(
      omitidos > 0 ? `Nota cargada, ${omitidos} producto(s) ya no disponibles fueron omitidos` : 'Nota cargada al carrito',
      omitidos > 0 ? 'warning' : 'check_circle'
    );
    this.openMobileCart();
    this.guardarEstadoCarrito();
    this.reemplazarPosSessionConCarritoActual('Nota rechazada recuperada');
  }

  cancelarMiNotaCaja(orden: OrdenCobro) {
    if (orden.estado !== 'pendiente_cobro' || this.cancelandoNotaCaja) return;
    this.dialog.open(ConfirmDialog, {
      width: '420px',
      data: { title: 'Cancelar nota en caja', message: `¿Cancelar la nota #${orden.codigo_cobro} y liberar sus productos?`, confirmText: 'Cancelar nota', icon: 'warning' },
    }).afterClosed().subscribe(confirmed => {
      if (!confirmed) return;
      this.cancelandoNotaCaja = orden.id;
      this.cajeroService.cancelar(orden).subscribe({
        next: () => {
          this.cancelandoNotaCaja = null;
          this.cargarMisNotasCaja();
          this.refreshCatalogoLive();
        },
        error: err => {
          this.cancelandoNotaCaja = null;
          this.mostrarToast(getErrorMessage(err, 'No se pudo cancelar la nota'), 'error');
          this.cargarMisNotasCaja();
        },
      });
    });
  }

  ngOnDestroy() {
    this.scannerWedgeSub?.unsubscribe();
    this.sucursalSub?.unsubscribe();
    this.posSessionSubs.forEach(s => s.unsubscribe());
    this.syncRefreshSub?.unsubscribe();
    this.wsSubs.forEach(s => s.unsubscribe());
    this.clienteSearchSub?.unsubscribe();
    if (this.liquidFocusTimer) clearTimeout(this.liquidFocusTimer);
    if (this.liveRefreshTimer) clearTimeout(this.liveRefreshTimer);
    if (this.descuentoMetaTimer) clearTimeout(this.descuentoMetaTimer);
    if (this._scannerRemoteTimer) clearInterval(this._scannerRemoteTimer);
    if (this.toastTimer) clearTimeout(this.toastTimer);
    if (this.toastShowTimer) clearTimeout(this.toastShowTimer);
    if (this.mobileCartFeedbackTimer) clearTimeout(this.mobileCartFeedbackTimer);
    this.detenerScannerMovil();
    this.detenerCamara();
  }

  private refreshOrdenesLive() {
    if (this.liveRefreshTimer) clearTimeout(this.liveRefreshTimer);
    this.liveRefreshTimer = setTimeout(() => this.cargarOrdenesEnEspera(), 350);
  }

  private refreshCatalogoLive() {
    if (this.liveRefreshTimer) clearTimeout(this.liveRefreshTimer);
    this.liveRefreshTimer = setTimeout(() => this.loadData(), 500);
  }

  private onProductosEstadoActualizado(message: { data?: any }) {
    const data = message?.data || {};
    const ids = new Set<string>(Array.isArray(data.producto_ids) ? data.producto_ids : []);
    if (data.esta_activo === false && ids.size > 0) {
      const cantidadAnterior = this.carrito.length;
      this.carrito = this.carrito.filter(item =>
        !ids.has(item.producto.id) && !ids.has(item.productoPrincipalId || '')
      );
      const retirados = cantidadAnterior - this.carrito.length;
      if (retirados > 0) {
        this.guardarEstadoCarrito();
        this.mostrarToast(
          `${retirados} ítem(s) fueron retirados porque el producto se desactivó`,
          'warning',
        );
      }
    }
    this.refreshCatalogoLive();
  }

  private _iniciarPollingRemoto() {
    if (this._scannerRemoteTimer) clearInterval(this._scannerRemoteTimer);
    this.consultarScannerRemoto();
    this._scannerRemoteTimer = setInterval(() => {
      this.consultarScannerRemoto();
    }, 2500);
  }

  private _crearSesionScannerRemoto() {
    const sucursalId = this.sucursalContext.id;
    if (!sucursalId || !this.canVender()) return;
    this.http.post<any>('/scanner/sesiones', { sucursal_id: sucursalId }).subscribe({
      next: session => {
        this.remoteScannerSessionId = String(session.id || '');
        this.remoteScannerPairingCode = String(session.pairing_code || '');
        this.remoteScannerPaired = Boolean(session.paired);
        if (this.remoteScannerSessionId) this._iniciarPollingRemoto();
      },
      error: () => {
        this.remoteScannerSessionId = '';
        this.remoteScannerPairingCode = '';
      },
    });
  }

  private consultarScannerRemoto() {
    if (!this.remoteScannerSessionId) return;
    this.http.get<RemoteScannerEvent[]>(`/scanner/sesiones/${this.remoteScannerSessionId}/eventos`).subscribe({
      next: events => events.forEach(event => this.onRemoteScannerEvent(event)),
      error: () => {},
    });
  }

  private onRemoteScannerEvent(event: RemoteScannerEvent | null | undefined) {
    if (!event?.id || event.session_id !== this.remoteScannerSessionId) return;
    this.remoteScannerPaired = true;
    if (this.remoteScannerSeen.has(event.id)) {
      this.confirmarRemoteScannerEvent(event.id);
      return;
    }
    this.remoteScannerSeen.add(event.id);
    if (this.remoteScannerSeen.size > 500) {
      const first = this.remoteScannerSeen.values().next().value;
      if (first) this.remoteScannerSeen.delete(first);
    }
    this._buscarPorBarcodeScanner(event.barcode);
    this.confirmarRemoteScannerEvent(event.id);
  }

  private confirmarRemoteScannerEvent(eventId: string) {
    this.http.post(`/scanner/eventos/${eventId}/confirmar`, {}).subscribe({ error: () => {} });
  }

  async loadData() {
    this.loading.set(true);
    const sucursalId = this.sucursalContext.id;
    this.sucursalActivaId = sucursalId;
    this.cargarPoliticaPrecios();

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
        this.cargarUbicacionesAlmacen();
        forkJoin({
          categorias: this.ventasService.getCategorias(),
          categoriaVentas: this.ventasService.getPosCategoriaVentas(this.sucursalContext.id).pipe(
            catchError(() => of({ periodo_dias: 90, fuente: '', categorias: [] })),
          ),
          catalogo: this.ventasService.getPosCatalogo(this.sucursalContext.id),
          clientes: this.ventasService.getClientes(),
        }).subscribe({
          next: ({ categorias, categoriaVentas, catalogo, clientes }) => {
            const ventasCategoria = new Map((categoriaVentas?.categorias || []).map(row => [row.categoria_id, Number(row.ventas_90d) || 0]));
            const cats = (categorias || []).map((c: any) => ({
              id: c.id,
              nombre: c.nombre,
              padre_id: c.padre_id || null,
              es_raiz: c.es_raiz !== false && !c.padre_id,
              nivel: c.nivel ?? (c.padre_id ? 1 : 0),
              color: c.color_pastel || c.color || '#FD7B41',
              cantidad: 0,
              ventas_90d: ventasCategoria.get(c.id) || 0,
            }));
            this.categorias.set([{ id: 'todos', nombre: 'Todos', color: '#E5E7EB', cantidad: 0 }, ...cats]);

            const prods = (catalogo || []).map((comercial: any) => {
              const p = comercial;
              const presentaciones = (comercial.presentaciones || []) as PosPresentacionCatalogo[];
              const seleccionada = presentaciones.find(x => x.id === p.presentacionSeleccionadaId) || presentaciones.find(x => x.es_base) || presentaciones[0] || null;
              return ({
              id: p.id,
              codigo: p.codigo,
              nombre: p.nombre,
              marca: p.marca || null,
              color: p.color || '#888888',
              precio: Number(seleccionada?.precio_venta) || 0,
              costo: 0,
              stock: Number(comercial.stock_disponible_base ?? comercial.stock_base) || 0,
              categoria: p.categoria || 'Sin categoría',
              color_pastel: p.color_pastel || null,
              categoria_id: p.categoria_id,
              categoria_tipo_uso: p.categoria_tipo_uso || null,
              unidad: this.normalizarUnidad(p.unidad_base || 'unidad'),
              equivalencia_litros: Number(p.equivalencia_litros) || 1,
              usa_conversion: p.usa_conversion === true,
              unidad_venta: this.normalizarUnidad(p.unidad_venta || p.unidad || 'unidad'),
              factor_conversion: Number(p.factor_conversion) || 1,
              controlar_stock: p.controlar_stock,
              codigo_barras: p.codigo_barras,
              imagen_url: p.imagen_url,
              componentes_venta: p.componentes_venta || [],
              presentaciones,
              presentacionSeleccionadaId: seleccionada?.id || null,
              unidad_base: comercial.unidad_base || 'unidad',
              ubicacion: comercial.ubicacion || null,
            });
            });
            this.productos.set(prods);
            this.actualizarConteoCategorias(prods);
            this.clientes.set(clientes || []);
            this.corregirPrecarga();
            this.intercambioPrecarga();
            this.restaurarEstadoCarrito();
            this.iniciarPosSessionCompartida();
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

      this.correccionVentaId = data.venta_id || null;
      this.correccionMotivo = data.motivo || null;
      this.correccionSolicitudId = data.solicitud_id || null;

      if (data.almacen_id && this.almacenes.some((almacen: any) => almacen.id === data.almacen_id)) {
        this.selectedAlmacen = data.almacen_id;
        this.cargarUbicacionesAlmacen();
      }

      if (data.cliente) {
        this.clienteSeleccionado = data.cliente;
      }
      if (data.descuento !== null && data.descuento !== undefined) {
        this.descuento = data.descuento;
        this.descuentoTipo = data.descuentoTipo || 'bs';
        this.sincronizarDescuentoInput();
      }
      this.metodoPago = data.metodoPago || 'efectivo';

      const prods = this.productos();
      this.carrito = this.ensureLineIds((data.detalles || []).map((d: any) => {
        const p = prods.find(pr => pr.id === d.producto_id);
        const prod = p || {
          id: d.producto_id,
          codigo: d.codigo_manual || '',
          nombre: d.producto_nombre || d.codigo_manual || d.producto_id.slice(0, 8),
          color: '#FD7B41',
          precio: d.precioUnitario,
          stock: -1,
          categoria: '',
          unidad: 'L',
          controlar_stock: false,
        } as Producto;
        const presentacion = prod.presentaciones?.find(x => x.id === d.presentacion_id)
          || (d.presentacion_id && d.presentacion_nombre_snapshot ? {
            id: d.presentacion_id,
            nombre: d.presentacion_nombre_snapshot,
            factor_unidad_base: Number(d.factor_unidad_base_snapshot) || 1,
            precio_venta: Number(d.precioUnitario) || 0,
            precio_minimo: null,
          } as PosPresentacionCatalogo : null);
        return {
          producto: prod,
          presentacion,
          cantidad: Number(d.cantidad_presentacion ?? d.cantidad),
          cantidadBase: Number(d.cantidad_base) || undefined,
          precioUnitario: d.precioUnitario,
          subtotal: d.subtotal,
          costoUnitario: 0,
          nota_adicional: d.nota_adicional || '',
          codigo_manual: d.codigo_manual || '',
          esComponenteAuto: d.es_componente_auto || d.esComponenteAuto || false,
          productoPrincipalId: d.producto_principal_id || d.productoPrincipalId || null,
          componenteDesemparejado: d.componente_desemparejado || d.componenteDesemparejado || false,
          ubicacionId: d.ubicacion_id || null,
        };
      }));
    } catch (e) {
      console.error('Error precargando corrección:', e);
    }
    this.correccionPrecargada = this.carrito.length > 0;
    if (!this.correccionPrecargada) {
      this.correccionVentaId = null;
      this.correccionMotivo = null;
      this.correccionSolicitudId = null;
    }
    this.restoredLocalCartWithItems = this.carrito.length > 0;
    this.guardarEstadoCarrito();
  }

  private intercambioPrecarga() {
    const raw = sessionStorage.getItem('intercambio_venta');
    if (!raw) return;
    sessionStorage.removeItem('intercambio_venta');
    try {
      const data = JSON.parse(raw);
      this.intercambioVentaId = data.venta_id || null;
      this.intercambioMotivo = data.motivo || null;
      this.intercambioSolicitudId = data.solicitud_id || null;
      this.intercambioSucursalId = data.sucursal_id || null;
      this.intercambioCreditoTotal = Number(data.credito_total || 0);
      this.intercambioDevolucionDetalles = data.devolucion_detalles || [];
    } catch (e) {
      console.error('Error precargando intercambio:', e);
    }
  }

  private guardarEstadoCarrito() {
    const data = {
      carrito: this.carrito.map(item => ({
        producto_id: item.producto.id,
        presentacion_id: item.presentacion?.id || null,
        cantidad: item.cantidad,
        precioUnitario: item.precioUnitario,
        subtotal: item.subtotal,
        costoUnitario: item.costoUnitario,
        nota_adicional: item.nota_adicional || '',
        codigo_manual: item.codigo_manual || '',
        cantidadLibreLitros: item.cantidadLibreLitros || false,
        esComponenteAuto: item.esComponenteAuto || false,
        productoPrincipalId: item.productoPrincipalId || null,
        componenteDesemparejado: item.componenteDesemparejado || false,
      })),
      cliente: this.clienteSeleccionado,
      descuento: this.descuento,
      descuentoTipo: this.descuentoTipo,
      metodoPago: this.metodoPago,
      sucursal_id: this.sucursalContext.id || undefined,
      selectedAlmacen: this.selectedAlmacen,
      sucursalId: this.sucursalContext.id,
      mobileClientConfirmed: this.mobileClientConfirmed,
      mobileScannerEnabled: this.mobileScannerEnabled,
    };
    this.filterPersistence.save(this.carritoStorageKey(), data);
  }

  private restaurarEstadoCarrito() {
    if (this.correccionPrecargada) return;
    this.restoredLocalCartWithItems = false;
    const saved = this.filterPersistence.restore(this.carritoStorageKey()) as {
      carrito?: any[];
      cliente?: any;
      descuento?: number | null;
      descuentoTipo?: string;
      metodoPago?: string;
      selectedAlmacen?: string;
      sucursalId?: string;
      mobileClientConfirmed?: boolean;
      mobileScannerEnabled?: boolean;
    } | null;
    if (!saved?.carrito?.length) return;
    if (saved.sucursalId && saved.sucursalId !== this.sucursalContext.id) return;

    if (saved.descuento !== null && saved.descuento !== undefined) {
      this.descuento = saved.descuento;
      this.descuentoTipo = (saved.descuentoTipo || 'bs') as 'bs' | '%';
      this.sincronizarDescuentoInput();
    }
    this.metodoPago = saved.metodoPago || 'efectivo';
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
        color: '#FD7B41',
        precio: d.precioUnitario,
        stock: -1,
        categoria: '',
        unidad: 'L',
        controlar_stock: false,
      } as Producto;
return {
        producto: prod,
        presentacion: prod.presentaciones?.find(x => x.id === d.presentacion_id) || null,
        cantidad: d.cantidad,
        precioUnitario: d.precioUnitario,
        subtotal: d.subtotal,
        costoUnitario: d.costoUnitario || 0,
        nota_adicional: d.nota_adicional || '',
        codigo_manual: d.codigo_manual || '',
        cantidadLibreLitros: d.cantidadLibreLitros || false,
        productoPrincipalId: d.productoPrincipalId || d.producto_principal_id || null,
        componenteDesemparejado: d.componenteDesemparejado || d.componente_desemparejado || false,
        esComponenteAuto: d.esComponenteAuto === true
          || (!!(d.productoPrincipalId || d.producto_principal_id) && d.esComponenteAuto !== false),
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
        if (this.correccionPrecargada && this.carrito.length > 0) {
          this.posSession = session;
          this.correccionPrecargada = false;
          this.restoredLocalCartWithItems = false;
          this.reemplazarPosSessionConCarritoActual('Venta cargada para corrección');
          this.syncStatus.markSynced();
          return;
        }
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
    if (this.syncingCart) return;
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
    const totalAnterior = this.total;
    this.posSession = session;
    this.metodoPago = session.metodo_pago || 'efectivo';
    this.descuento = session.descuento ?? null;
    if (!this.descuentoInputFocused) this.sincronizarDescuentoInput();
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
        color: '#FD7B41',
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
        presentacion: prod.presentaciones?.find(x => x.id === item.presentacion_id) || (item.presentacion_nombre_snapshot ? {
          id: item.presentacion_id || '',
          nombre: item.presentacion_nombre_snapshot,
          factor_unidad_base: Number(item.factor_unidad_base_snapshot) || 1,
          precio_venta: Number(item.precio_unitario) || 0,
          precio_minimo: null,
        } as PosPresentacionCatalogo : null),
        cantidad: Number(item.cantidad) || 0,
        cantidadBase: Number(item.cantidad_base) || undefined,
        precioUnitario: Number(item.precio_unitario) || 0,
        subtotal: Number(item.subtotal) || 0,
        costoUnitario: Number(item.costo_unitario) || 0,
        nota_adicional: item.nota_adicional || '',
        codigo_manual: item.codigo_manual || '',
        cantidadLibreLitros: item.cantidad_libre_litros || false,
        esComponenteAuto: item.es_componente_auto || false,
        productoPrincipalId: item.producto_principal_id || null,
        componenteDesemparejado: item.componente_desemparejado || false,
        ubicacionId: item.ubicacion_id || null,
      } as CarritoItem;
    }));
    this.posSessionSyncing = false;
    this.sincronizarPagoSimpleTrasCambioTotal(totalAnterior);
    this.guardarEstadoCarrito();
  }

  private posItemPayload(item: CarritoItem) {
    return {
      producto_id: item.producto.id,
      presentacion_id: item.presentacion?.id || item.producto.presentacionSeleccionadaId || null,
      cantidad: item.cantidad,
      cantidad_presentacion: item.cantidad,
      costo_unitario: item.costoUnitario || 0,
      precio_unitario: item.precioUnitario,
      subtotal: item.subtotal,
      nota_adicional: item.nota_adicional || undefined,
      codigo_manual: item.codigo_manual || undefined,
      cantidad_libre_litros: item.cantidadLibreLitros || false,
      es_componente_auto: item.esComponenteAuto || false,
      producto_principal_id: item.productoPrincipalId || null,
      componente_desemparejado: item.componenteDesemparejado || false,
      line_id: item.lineId,
      ubicacion_id: item.ubicacionId || undefined,
    };
  }

  cargarUbicacionesAlmacen() {
    if (!this.selectedAlmacen) { this.ubicacionesAlmacen = []; return; }
    this.inventarioService.getUbicaciones(this.selectedAlmacen).subscribe({
      next: lista => this.ubicacionesAlmacen = lista,
      error: () => this.ubicacionesAlmacen = [],
    });
  }

  toggleUbicacionPicker(item: CarritoItem) {
    const id = item.lineId || item.producto.id;
    this.ubicacionPickerAbiertoId = this.ubicacionPickerAbiertoId === id ? null : id;
  }

  ubicacionPickerAbiertoPara(item: CarritoItem): boolean {
    return this.ubicacionPickerAbiertoId === (item.lineId || item.producto.id);
  }

  elegirUbicacionCarrito(item: CarritoItem, ubicacionId: string) {
    item.ubicacionId = ubicacionId || null;
    this.ubicacionPickerAbiertoId = null;
    this.actualizarPosItem(item);
  }

  nombreUbicacionElegida(item: CarritoItem): string {
    if (!item.ubicacionId) return 'Automático';
    return this.ubicacionesAlmacen.find(u => u.id === item.ubicacionId)?.nombre || 'Automático';
  }

  private ventaDetallePayload(item: CarritoItem) {
    return {
      producto_id: item.producto.id,
      presentacion_id: item.presentacion?.id || item.producto.presentacionSeleccionadaId || null,
      cantidad: item.cantidad,
      cantidad_presentacion: item.cantidad,
      costo_unitario: item.costoUnitario,
      precio_unitario: item.precioUnitario,
      subtotal: item.subtotal,
      nota_adicional: this.getNotaVentaItem(item),
      codigo_manual: item.codigo_manual || undefined,
      es_componente_auto: item.esComponenteAuto || false,
      producto_principal_id: item.productoPrincipalId || undefined,
      componente_desemparejado: item.componenteDesemparejado || false,
      ubicacion_id: item.ubicacionId || undefined,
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
    const expectedItems = this.carrito.length;
    const sucursalId = this.sucursalContext.id;
    const almacenId = this.selectedAlmacen;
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
        if (expectedItems > 0 && (session.items || []).length !== expectedItems && sucursalId && almacenId) {
          this.posSessionService.getActive(sucursalId, almacenId).subscribe({
            next: refreshed => {
              this.syncingCart = false;
              if ((refreshed.items || []).length !== expectedItems) {
                this.posSession = refreshed;
                if (successMessage) this.mostrarToast(successMessage, 'sync');
                return;
              }
              this.aplicarPosSession(refreshed);
              if (successMessage) this.mostrarToast(successMessage, 'sync');
            },
            error: err => {
              this.syncingCart = false;
              this.mostrarToast(getErrorMessage(err, 'Carrito sincronizado, pero no se pudo refrescar'), 'warning');
            }
          });
          return;
        }
        this.syncingCart = false;
        if (expectedItems > 0 && (session.items || []).length !== expectedItems) {
          this.posSession = session;
          if (successMessage) this.mostrarToast(successMessage, 'sync');
          return;
        }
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

  get categoriasSelector(): PosCategoryOption[] {
    return this.categorias().filter(category => category.id !== POS_ALL_CATEGORIES);
  }

  get productosSinCategoria(): number {
    return this.productos().filter(product => !product.categoria_id).length;
  }

  get categoriaStorageKey(): string {
    return `${this.authService.getUser()?.id || 'usuario'}_${this.sucursalContext.id || 'sin-sucursal'}`;
  }

  /** Recalcula los conteos usando solamente el catálogo disponible en la sucursal activa. */
  actualizarConteoCategorias(prods: any[]) {
    const current = this.categorias();
    const selectable = current.filter(category => category.id !== POS_ALL_CATEGORIES);
    const { counts } = countPosCategories(selectable, prods.map(product => product.categoria_id));
    this.categorias.set(current.map(category => ({
      ...category,
      cantidad: category.id === POS_ALL_CATEGORIES ? prods.length : counts.get(category.id) || 0,
    })));
    this.restaurarCategoriaSeleccionada();
  }

  get productosFiltrados() {
    let lista = this.productos();
    if (this.categoriaSeleccionada === POS_UNCATEGORIZED) {
      lista = lista.filter(product => !product.categoria_id);
    } else if (this.categoriaSeleccionada !== POS_ALL_CATEGORIES) {
      const ids = posCategoryIdsForSelection(this.categoriasSelector, this.categoriaSeleccionada);
      lista = lista.filter(product => !!product.categoria_id && !!ids?.has(product.categoria_id));
    }
    const b = normalizarTexto(this.busqueda.trim());
    if (b) {
      lista = lista.filter(p => coincideTodosLosTerminos(b, [
        p.nombre, p.codigo, p.codigo_barras, p.marca,
        posCategoryPath(this.categoriasSelector, p.categoria_id),
        ...(p.presentaciones || []).flatMap(presentacion => [presentacion.nombre, presentacion.codigo_barras]),
      ]));
    }
    // Primero disponibles; dentro de cada grupo se mantiene la relevancia
    // (código exacto/prefijo y después coincidencias en nombre/categoría).
    return sortPosProductsByAvailability(lista, b ? p => this.puntajeRelevancia(p, b) : undefined);
  }

  private puntajeRelevancia(p: Producto, b: string): number {
    const codigo = [p.codigo, p.codigo_barras, ...(p.presentaciones || []).map(pres => pres.codigo_barras)];
    const nombre = [p.nombre, ...(p.presentaciones || []).map(pres => pres.nombre)];
    const categoriaMarca = [p.marca, posCategoryPath(this.categoriasSelector, p.categoria_id)];
    return puntajeRelevanciaBusqueda(b, [codigo, nombre, categoriaMarca]);
  }

  selectCategoria(id: string) {
    this.categoriaSeleccionada = id || POS_ALL_CATEGORIES;
    try {
      sessionStorage.setItem(`pos_category_selection_${this.categoriaStorageKey}`, this.categoriaSeleccionada);
    } catch { /* almacenamiento no disponible */ }
  }

  private restaurarCategoriaSeleccionada() {
    let saved = this.categoriaSeleccionada;
    try {
      saved = sessionStorage.getItem(`pos_category_selection_${this.categoriaStorageKey}`) || saved;
    } catch { /* almacenamiento no disponible */ }
    const valid = saved === POS_ALL_CATEGORIES
      || (saved === POS_UNCATEGORIZED && this.productosSinCategoria > 0)
      || this.categoriasSelector.some(category => category.id === saved && category.cantidad > 0);
    this.categoriaSeleccionada = valid ? saved : POS_ALL_CATEGORIES;
  }

  getCantidadEnCarrito(p: Producto): number {
    const presId = this.presentacionSeleccionada(p)?.id || null;
    return this.carrito
      .filter(c => c.producto.id === p.id && ((c.presentacion?.id || null) === presId))
      .reduce((sum, c) => sum + c.cantidad, 0);
  }

  tieneComponentesVenta(item: CarritoItem): boolean {
    return !item.esComponenteAuto && (item.producto.componentes_venta || []).some(c => c.esta_activo !== false);
  }

  private sincronizarComponentesVenta(item: CarritoItem) {
    if (item.esComponenteAuto) return;
    const reglas = (item.producto.componentes_venta || []).filter(c => c.esta_activo !== false);
    const componentesActuales = this.carrito.filter(c => c.esComponenteAuto && c.productoPrincipalId === item.producto.id);

    if (item.componenteDesemparejado || reglas.length === 0) {
      for (const comp of componentesActuales) this.eliminarPosItem(comp);
      this.carrito = this.carrito.filter(c => !(c.esComponenteAuto && c.productoPrincipalId === item.producto.id));
      return;
    }

    for (const comp of componentesActuales) {
      if (!reglas.some(r => r.producto_componente_id === comp.producto.id)) {
        this.eliminarPosItem(comp);
        this.carrito = this.carrito.filter(c => c !== comp);
      }
    }

    for (const regla of reglas) {
      const productoComponente = this.productos().find(p => p.id === regla.producto_componente_id);
      if (!productoComponente) continue;
      const cantidad = Number((item.cantidad * Number(regla.cantidad_por_unidad || 1)).toFixed(3));
      const existente = this.carrito.find(c => c.esComponenteAuto && c.productoPrincipalId === item.producto.id && c.producto.id === productoComponente.id);
      if (existente) {
        existente.cantidad = cantidad;
        existente.precioUnitario = 0;
        existente.subtotal = 0;
        existente.costoUnitario = productoComponente.costo || 0;
        this.actualizarPosItem(existente);
      } else {
        const nuevoItem: CarritoItem = {
          lineId: this.makeLineId(),
          producto: productoComponente,
          cantidad,
          precioUnitario: 0,
          subtotal: 0,
          costoUnitario: productoComponente.costo || 0,
          nota_adicional: 'Componente incluido',
          esComponenteAuto: true,
          productoPrincipalId: item.producto.id,
        };
        this.carrito = [...this.carrito, nuevoItem];
        this.crearPosItem(nuevoItem);
      }
    }
  }

  desemparejarComponentes(item: CarritoItem) {
    if (!this.tieneComponentesVenta(item)) return;
    this.dialog.open(ConfirmDialog, {
      width: '520px',
      data: {
        title: 'Quitar catalizador',
        message: 'Se quitará el catalizador asociado de esta venta. ¿Deseas continuar?',
        confirmText: 'Quitar',
        icon: 'link_off',
      }
    }).afterClosed().subscribe(ok => {
      if (!ok) return;
      item.componenteDesemparejado = true;
      item.nota_adicional = item.nota_adicional
        ? `${item.nota_adicional} | Catalizador desemparejado`
        : 'Catalizador desemparejado';
      this.actualizarPosItem(item);
      this.sincronizarComponentesVenta(item);
      this.guardarEstadoCarrito();
    });
  }

  agregarAlCarrito(p: Producto) {
    const presentacion = this.presentacionSeleccionada(p);
    const delta = this.getPasoCantidad(p);
    const esLineaNueva = p.controlar_stock === false;
    const item = esLineaNueva ? null : this.carrito.find(c => c.producto.id === p.id && ((c.presentacion?.id || null) === (presentacion?.id || null)));
    if (item) {
      const nuevaCant = item.cantidad + delta;
      if (!this.tieneStockDisponible(p, nuevaCant)) {
        this.mostrarToast('Stock máximo alcanzado', 'warning');
        return;
      }
      item.cantidad = nuevaCant;
      item.subtotal = this.calcularSubtotalProducto(item.producto, nuevaCant, item.precioUnitario);
      if (this.esProductoLiquido(p) && !this.usaConversionUnidad(p)) this.focusLiquidEditor(p.id);
      this.actualizarPosItem(item);
      this.sincronizarComponentesVenta(item);
      this.showMobileCartAddedFeedback(item);
      this.focusSearchInput(50);
    } else {
      const cantidadInicial = this.getPasoCantidad(p);
      if (!this.tieneStockDisponible(p, cantidadInicial)) {
        this.mostrarToast('Stock máximo alcanzado', 'warning');
        return;
      }
      const precioUnitario = Number(presentacion?.precio_venta ?? p.precio ?? 0);
      const nuevoItem = {
        lineId: this.makeLineId(),
        producto: p,
        presentacion,
        cantidad: cantidadInicial,
        cantidadBase: this.cantidadStockRequerida(p, cantidadInicial),
        subtotal: this.calcularSubtotalProducto(p, cantidadInicial, precioUnitario), precioUnitario: precioUnitario, costoUnitario: p.costo || 0
      } as CarritoItem;
      this.carrito = [...this.carrito, nuevoItem];
      if (this.esProductoLiquido(p) && !this.usaConversionUnidad(p)) this.focusLiquidEditor(p.id);
      this.crearPosItem(nuevoItem);
      this.sincronizarComponentesVenta(nuevoItem);
      this.showMobileCartAddedFeedback(nuevoItem);
      this.focusSearchInput(50);
    }
    this.guardarEstadoCarrito();
  }

  private showMobileCartAddedFeedback(item: CarritoItem) {
    if (!this.isMobileView) return;
    const nombre = item.producto.nombre || item.producto.codigo || 'Producto';
    const cantidad = this.formatCantidadCorta(item.cantidad);
    this.mobileCartFeedback = `${nombre} añadido · ${cantidad} x Bs ${Number(item.precioUnitario || 0).toFixed(2)}`;
    if (this.mobileCartFeedbackTimer) clearTimeout(this.mobileCartFeedbackTimer);
    this.mobileCartFeedbackTimer = setTimeout(() => {
      this.mobileCartFeedback = null;
      this.mobileCartFeedbackTimer = null;
    }, 1800);
  }

  private formatCantidadCorta(cantidad: number): string {
    return Number.isInteger(cantidad) ? String(cantidad) : Number(cantidad.toFixed(3)).toString();
  }

  private vibrateScanSuccess() {
    if (typeof navigator === 'undefined' || typeof navigator.vibrate !== 'function') return;
    navigator.vibrate(35);
  }

  cambiarCantidad(item: CarritoItem, delta: number) {
    const nueva = Number((item.cantidad + delta).toFixed(3));
    if (nueva <= 0) {
      this.eliminarItem(this.carrito.indexOf(item));
    } else if (this.tieneStockDisponible(item.producto, nueva)) {
      item.cantidad = nueva;
      item.cantidadBase = this.cantidadStockRequerida(item.producto, nueva);
      item.subtotal = this.calcularSubtotalProducto(item.producto, nueva, item.precioUnitario);
      this.actualizarPosItem(item);
      this.sincronizarComponentesVenta(item);
    }
    this.guardarEstadoCarrito();
  }

  setCantidad(item: CarritoItem, cantidad: number) {
    if (this.tieneStockDisponible(item.producto, cantidad)) {
      item.cantidad = cantidad;
      item.cantidadBase = this.cantidadStockRequerida(item.producto, cantidad);
      item.subtotal = this.calcularSubtotalProducto(item.producto, cantidad, item.precioUnitario);
      this.actualizarPosItem(item);
      this.sincronizarComponentesVenta(item);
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
    if (this.tieneStockDisponible(item.producto, nueva)) {
      item.cantidad = nueva;
      item.cantidadBase = this.cantidadStockRequerida(item.producto, nueva);
      item.subtotal = this.calcularSubtotalProducto(item.producto, nueva, item.precioUnitario);
      this.actualizarPosItem(item);
      this.sincronizarComponentesVenta(item);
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

  actualizarPrecioDesdeInput(item: CarritoItem, event: Event) {
    const input = event.target as HTMLInputElement;
    this.actualizarPrecio(item, Number(input.value));
    input.value = item.precioUnitario.toFixed(2);
  }

  actualizarPrecio(item: CarritoItem, precio: number): boolean {
    const minimo = this.precioMinimoItem(item);
    if (!Number.isFinite(Number(precio)) || precio < 0) {
      this.mostrarToast(`Ingrese un precio válido para "${item.producto.nombre}"`, 'error');
      return false;
    }
    if (minimo > 0 && precio < minimo && !this.authService.isAdmin()) {
      this.mostrarToast(`Precio mínimo para "${item.producto.nombre}" es Bs ${minimo.toFixed(2)}`, 'error');
      return false;
    }
    item.precioUnitario = Number(Number(precio).toFixed(2));
    item.subtotal = this.calcularSubtotalProducto(item.producto, item.cantidad, item.precioUnitario);
    this.actualizarPosItem(item);
    this.guardarEstadoCarrito();
    return true;
  }

  precioMinimoItem(item: CarritoItem): number {
    return Number(item.presentacion?.precio_minimo ?? 0);
  }

  precioMinimoPermitidoItem(item: CarritoItem): number {
    return this.authService.isAdmin() ? 0 : this.precioMinimoItem(item);
  }

  cargarPoliticaPrecios() {
    this.http.get<any>('/config/precios').subscribe({
      next: (cfg) => {
        this.descuentoMaximoPorcentaje = cfg.descuento_maximo_porcentaje || 0;
        this.margenMinimoGlobalPorcentaje = cfg.margen_minimo_global_porcentaje || 0;
      },
      error: () => {}
    });
  }

  eliminarItem(idx: number) {
    const item = this.carrito[idx];
    if (item?.esComponenteAuto) return;
    if (idx >= 0) this.carrito = this.carrito.filter((_, i) => i !== idx);
    if (item) this.eliminarPosItem(item);
    const componentes = item ? this.carrito.filter(c => c.esComponenteAuto && c.productoPrincipalId === item.producto.id) : [];
    for (const comp of componentes) this.eliminarPosItem(comp);
    if (item) this.carrito = this.carrito.filter(c => !(c.esComponenteAuto && c.productoPrincipalId === item.producto.id));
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

  // ── Líneas de pago (pago dividido) ──
  totalPagado(): number {
    return Number(this.pagos.reduce((s, p) => s + (p.monto || 0), 0).toFixed(2));
  }

  pagosExcedenTotal(): boolean {
    return this.totalPagado() > this.total + 0.01;
  }

  saldoPendiente(): number {
    return Number(Math.max(0, this.total - this.totalPagado()).toFixed(2));
  }

  lineaEfectivo(): { id: number; metodo: string; monto: number; referencia?: string } | undefined {
    return this.pagos.find(p => p.metodo === 'efectivo');
  }

  /** Suma de todas las líneas en efectivo — puede haber más de una si el
   * cajero divide manualmente (poco común, pero soportado igual que QR). */
  montoEfectivoTotal(): number {
    return Number(this.pagos.filter(p => p.metodo === 'efectivo').reduce((s, p) => s + (p.monto || 0), 0).toFixed(2));
  }

  getLineaPago(metodo: string): { id: number; metodo: string; monto: number; referencia?: string } | undefined {
    return this.pagos.find(p => p.metodo === metodo);
  }

  /** Modo simple (default): el método elegido reemplaza cualquier otro y
   * cubre el total completo — un clic, igual que antes de soportar pagos
   * mixtos. Modo dividido (activado explícitamente): cada clic agrega una
   * línea nueva del método con el saldo restante, permitiendo varias líneas
   * del mismo método (ej. 2-3 QR de cuentas distintas). Para quitar una
   * línea en modo dividido se usa su botón de basurero individual. */
  seleccionarMetodoPago(metodo: string) {
    if (!this.modoDividido) {
      const referenciaPrevia = this.pagos.length === 1 && this.pagos[0].metodo === metodo ? this.pagos[0].referencia : undefined;
      this.pagos = [{ id: ++this.pagoLineaSeq, metodo, monto: this.total, referencia: referenciaPrevia }];
      this.metodoPago = metodo;
      this.montoRecibido = metodo === 'efectivo' ? this.total : null;
      this.guardarEstadoCarrito();
      this.actualizarMetaPosSession();
      return;
    }
    const pendiente = this.saldoPendiente();
    if (pendiente <= 0) {
      this.mostrarToast('El total ya está cubierto. Quita o ajusta otra línea de pago primero.', 'error');
      return;
    }
    this.pagos.push({ id: ++this.pagoLineaSeq, metodo, monto: pendiente });
    this.metodoPago = 'mixto';
    if (metodo === 'efectivo') {
      this.montoRecibido = this.montoEfectivoTotal();
    }
    this.guardarEstadoCarrito();
    this.actualizarMetaPosSession();
  }

  activarModoDividido() {
    this.modoDividido = true;
  }

  /** Vuelve al modo simple: colapsa todas las líneas en una sola (el primer
   * método que estuviera activo, o efectivo) cubriendo el total completo. */
  desactivarModoDividido() {
    this.modoDividido = false;
    const metodo = this.pagos[0]?.metodo || 'efectivo';
    this.pagos = [{ id: ++this.pagoLineaSeq, metodo, monto: this.total }];
    this.metodoPago = metodo;
    this.montoRecibido = metodo === 'efectivo' ? this.total : null;
    this.guardarEstadoCarrito();
    this.actualizarMetaPosSession();
  }

  actualizarMontoLineaPago(id: number, valor: number) {
    const p = this.pagos.find(x => x.id === id);
    if (!p) return;
    p.monto = Math.max(0, Number(valor) || 0);
    // Al cambiar el monto de una línea en efectivo (subir o bajar), el
    // "recibido" vuelve a seguir la suma — evita un vuelto sin sentido si se
    // achica la porción en efectivo después de haber quedado precargada.
    if (p.metodo === 'efectivo') {
      this.montoRecibido = this.montoEfectivoTotal();
    }
  }

  actualizarReferenciaLineaPago(id: number, valor: string) {
    const p = this.pagos.find(x => x.id === id);
    if (!p) return;
    p.referencia = (valor || '').trim() || undefined;
  }

  quitarLineaPago(id: number) {
    const eraEfectivo = this.pagos.find(p => p.id === id)?.metodo === 'efectivo';
    this.pagos = this.pagos.filter(p => p.id !== id);
    if (eraEfectivo) this.montoRecibido = this.montoEfectivoTotal() || null;
    this.metodoPago = this.pagos.length === 1 ? this.pagos[0].metodo : (this.pagos.length > 1 ? 'mixto' : 'efectivo');
  }

  setMontoRecibido(monto: number) {
    this.montoRecibido = Number(monto.toFixed(2));
    const minimo = this.montoEfectivoTotal();
    if (this.montoRecibido < minimo) this.montoRecibido = minimo;
  }

  getMontosRapidos(): number[] {
    const base = this.montoEfectivoTotal();
    if (!base) return [];

    const next5 = Math.ceil(base / 5) * 5;
    const next10 = Math.ceil(base / 10) * 10;
    const plus20 = base + 20;
    const plus50 = base + 50;

    return Array.from(new Set([
      Number(base.toFixed(2)),
      Number(next5.toFixed(2)),
      Number(next10.toFixed(2)),
      Number(plus20.toFixed(2)),
      Number(plus50.toFixed(2)),
    ])).sort((a, b) => a - b);
  }

  onClienteChange(cliente: any) {
    this.clienteSeleccionado = cliente;
    if (cliente) {
      this.clienteSearch.setValue(cliente.nombre_completo || '', { emitEvent: false });
    }
    this.actualizarMetaPosSession();
  }

  onClienteAutocompleteOpened() {
    const texto = (this.clienteSearch.value || '').trim();
    if (!texto) this.clientesFiltradosAutocomplete.set(this.clientes().slice(0, 50));
  }

  onClienteAutocompleteSelected(event: MatAutocompleteSelectedEvent) {
    const cliente: Cliente = event.option.value;
    this.clienteSearch.setValue(cliente.nombre_completo, { emitEvent: false });
    this.onClienteChange(cliente);
  }

  clearClienteSelection() {
    this.clienteSeleccionado = null;
    this.clienteSearch.setValue('', { emitEvent: false });
    this.actualizarMetaPosSession();
    this.guardarEstadoCarrito();
  }

  onBuscarInput() {
    // El search ya filtra productosFiltrados computed
  }

  /**
   * Enter en el buscador: agrega el producto de mayor coincidencia
   * (productosFiltrados ya viene ordenado por relevancia) y limpia el campo.
   */
  agregarPrimerResultado() {
    const q = this.busqueda.trim();
    if (!q) return;
    const lista = this.productosFiltrados;
    if (lista.length === 0) {
      this.mostrarToast(`Sin resultados para "${q}"`, 'error');
      return;
    }
    const p = lista[0];
    const unidadesAntes = this.carrito.reduce((n, c) => n + (c.cantidad || 0), 0);
    this.agregarAlCarrito(p);
    // Solo limpiar el buscador si realmente se agregó algo (p. ej. no si estaba
    // sin stock: en ese caso agregarAlCarrito ya mostró el motivo y conviene
    // dejar el término para reintentar/editar).
    const unidadesDespues = this.carrito.reduce((n, c) => n + (c.cantidad || 0), 0);
    if (unidadesDespues > unidadesAntes) this.busqueda = '';
  }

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

  private handleScannedCode(raw: string, format = '') {
    const barcode = (raw || '').trim();
    if (!barcode || barcode.length < 3) return;

    const now = Date.now();
    if (barcode === this.mobileScannerLastCode && now - this.mobileScannerLastAt < 1500) return;

    this.mobileScannerLastCode = barcode;
    this.mobileScannerLastAt = now;
    this.mobileScannerError = false;
    this.mobileScannerMessage = `${format || 'Código'}: ${barcode}`;
    this._buscarPorBarcodeScanner(barcode);

    setTimeout(() => {
      if (this.mobileScannerMessage.endsWith(`: ${barcode}`)) {
        this.mobileScannerMessage = 'Apunta al QR o código de barras';
      }
    }, 1200);
  }

  private _buscarPorBarcodeScanner(barcode: string) {
    barcode = (barcode || '').trim();
    if (!barcode || barcode.length < 3) return;

    const sucursalId = this.sucursalContext.id;
    if (sucursalId) {
      this.ventasService.resolverPosBarcode(sucursalId, barcode).subscribe({
        next: comercial => {
          const found = this.productos().find(p => p.id === comercial.id);
          if (!found) return;
          const pres = comercial.presentaciones?.[0];
          if (pres) {
            found.presentaciones = comercial.presentaciones;
            found.presentacionSeleccionadaId = pres.id;
            found.precio = Number(pres.precio_venta) || 0;
            found.stock = Number(comercial.stock_disponible_base ?? comercial.stock_base) || found.stock || 0;
          }
          this.agregarAlCarrito(found);
          this.vibrateScanSuccess();
          this.busqueda = '';
          this.mostrarToast(`Escaneado: ${found.nombre}${pres ? ' · ' + pres.nombre : ''}`, 'check_circle');
        },
        error: (error) => {
          if (error?.status === 409) {
            this.mostrarToast('Código ambiguo: está asignado a más de un producto o presentación', 'error');
            return;
          }
          if (error?.status === 422) {
            this.mostrarToast(getErrorMessage(error, 'Código inválido'), 'error');
            return;
          }
          this._buscarPorBarcodeLocal(barcode);
        },
      });
      return;
    }

    this._buscarPorBarcodeLocal(barcode);
  }

  private _buscarPorBarcodeLocal(barcode: string) {
    const prods = this.productos();
    const matches: Array<{ product: Producto; presentation?: PosPresentacionCatalogo }> = [];
    for (const product of prods) {
      const presentations = (product.presentaciones || []).filter(pr => pr.codigo_barras?.trim() === barcode);
      if (presentations.length) {
        presentations.forEach(presentation => matches.push({ product, presentation }));
      } else if (
        product.codigo_barras?.trim() === barcode ||
        product.codigo?.trim().toLowerCase() === barcode.toLowerCase() ||
        product.id === barcode
      ) {
        matches.push({ product });
      }
    }

    if (matches.length > 1) {
      this.mostrarToast('Código ambiguo: corrige las asignaciones en Inventario', 'error');
      return;
    }

    const match = matches[0];
    const found = match?.product;
    if (found && match.presentation) {
      found.presentacionSeleccionadaId = match.presentation.id;
      found.precio = Number(match.presentation.precio_venta) || found.precio;
    }

    if (found) {
      this.agregarAlCarrito(found);
      this.vibrateScanSuccess();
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

      this.mobileScannerMessage = 'Apunta al QR o código de barras';
      this.mobileScannerError = false;
      const session = await startBarcodeScanner(videoEl, {
        deviceId: this.mobileScannerDeviceId,
        onResult: result => {
          if (!this.isMobileView || !this.canVender() || !this.mobileScannerEnabled) return;
          this.handleScannedCode(result.text, result.format);
        },
        onError: error => console.warn('[POS] Scanner error callback:', error),
      });
      if (!this.mobileScannerRunning || !this.mobileScannerEnabled) {
        session.stop();
        return;
      }
      this.mobileScannerControls = session;
      this.mobileScannerDeviceId = this.mobileScannerControls.deviceId || this.mobileScannerDeviceId;
      this.mobileZoomValue = this.mobileScannerControls.zoomCurrent || this.mobileScannerControls.zoomMin || 1;
      this.mobileScannerCameras = await listScannerCameras();
      if (this.mobileScannerEnabled) this.mobileScannerMessage = this.mobileScannerControls.focusSupported
        ? `Listo (${this.mobileScannerControls.engine}). Toca si se ve borroso`
        : `Listo (${this.mobileScannerControls.engine}). Apunta al QR o código de barras`;
    } catch (e: any) {
      console.error('[POS] Error iniciarScannerMovil:', e?.name, e?.message, e);
      this.detenerScannerMovil();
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
    try { this.mobileScannerControls?.stop(); } catch { /* ignore */ }
    this.mobileScannerControls = null;
    this.mobileTorchOn = false;
    this.detenerVideo(this.mobileScannerVideo?.nativeElement);
  }

  async alternarLinternaMovil() {
    if (!this.mobileScannerControls?.torchSupported) return;
    const next = !this.mobileTorchOn;
    if (await this.mobileScannerControls.setTorch(next)) this.mobileTorchOn = next;
  }

  async cambiarCamaraMovil() {
    if (this.mobileScannerCameras.length < 2) return;
    const index = this.mobileScannerCameras.findIndex(camera => camera.deviceId === this.mobileScannerDeviceId);
    this.mobileScannerDeviceId = this.mobileScannerCameras[(index + 1 + this.mobileScannerCameras.length) % this.mobileScannerCameras.length].deviceId;
    this.detenerScannerMovil();
    await this.iniciarScannerMovil();
  }

  async ajustarZoomMovil(event: Event) {
    const value = Number((event.target as HTMLInputElement).value);
    if (await this.mobileScannerControls?.setZoom(value)) this.mobileZoomValue = value;
  }

  abrirScanner() {
    this.showScannerModal = true;
    this.scannerFocusMessage = 'Iniciando cámara…';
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

      const videoEl = this.scannerVideo?.nativeElement;
      if (!videoEl) return;
      this.scannerRunning = true;

      const session = await startBarcodeScanner(videoEl, {
        deviceId: this.modalScannerDeviceId,
        onResult: result => {
          if (result.text) {
            this.cerrarScanner();
            this._buscarPorBarcodeScanner(result.text);
          }
        },
        onError: error => console.warn('[POS] Scanner modal:', error),
      });
      if (!this.scannerRunning || !this.showScannerModal) {
        session.stop();
        return;
      }
      this.scannerControls = session;
      this.modalScannerDeviceId = this.scannerControls.deviceId || this.modalScannerDeviceId;
      this.modalZoomValue = this.scannerControls.zoomCurrent || this.scannerControls.zoomMin || 1;
      this.modalScannerCameras = await listScannerCameras();
      this.scannerFocusMessage = this.scannerControls.focusSupported
        ? `Listo (${this.scannerControls.engine}) · toca la imagen si está borrosa`
        : `Listo (${this.scannerControls.engine}) · apunta al QR o código de barras`;
    } catch (e: any) {
      this.detenerCamara();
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
    try { this.scannerControls?.stop(); } catch { /* ignore */ }
    this.scannerControls = null;
    this.modalTorchOn = false;
    this.detenerVideo(this.scannerVideo?.nativeElement);
  }

  async alternarLinternaModal() {
    if (!this.scannerControls?.torchSupported) return;
    const next = !this.modalTorchOn;
    if (await this.scannerControls.setTorch(next)) this.modalTorchOn = next;
  }

  async cambiarCamaraModal() {
    if (this.modalScannerCameras.length < 2) return;
    const index = this.modalScannerCameras.findIndex(camera => camera.deviceId === this.modalScannerDeviceId);
    this.modalScannerDeviceId = this.modalScannerCameras[(index + 1 + this.modalScannerCameras.length) % this.modalScannerCameras.length].deviceId;
    this.detenerCamara();
    await this.iniciarCamara();
  }

  async ajustarZoomModal(event: Event) {
    const value = Number((event.target as HTMLInputElement).value);
    if (await this.scannerControls?.setZoom(value)) this.modalZoomValue = value;
  }

  async reenfocarScannerMovil() {
    if (this.scannerRefocusing || !this.mobileScannerRunning) return;
    const video = this.mobileScannerVideo?.nativeElement;
    if (!video) return;
    this.scannerRefocusing = true;
    this.mobileScannerMessage = 'Reenfocando cámara…';
    const focused = await refocusScannerCamera(video);
    this.mobileScannerMessage = focused ? 'Enfoque ajustado' : 'Mantén el código estable dentro del marco';
    setTimeout(() => this.scannerRefocusing = false, 420);
  }

  async reenfocarScannerModal() {
    if (this.scannerRefocusing || !this.scannerRunning) return;
    const video = this.scannerVideo?.nativeElement;
    if (!video) return;
    this.scannerRefocusing = true;
    this.scannerFocusMessage = 'Reenfocando cámara…';
    const focused = await refocusScannerCamera(video);
    this.scannerFocusMessage = focused ? 'Enfoque ajustado · mantén el código dentro del marco' : 'Mantén el código estable dentro del marco';
    setTimeout(() => this.scannerRefocusing = false, 420);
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

  /** Valida que los pagos cubran el total exacto y que, si hay línea en
   * efectivo, lo recibido alcance esa línea. Devuelve un mensaje de error o
   * null si está todo bien. */
  private validarPagos(): string | null {
    if (this.pagos.length === 0) return 'Selecciona al menos un método de pago';
    const pendiente = this.saldoPendiente();
    if (pendiente > 0) return `Falta cubrir Bs ${pendiente.toFixed(2)}`;
    if (this.pagosExcedenTotal()) return 'Los pagos superan el total a cobrar';
    const montoEfectivo = this.montoEfectivoTotal();
    if (montoEfectivo > 0 && (this.montoRecibido ?? 0) < montoEfectivo) return 'Monto recibido insuficiente';
    return null;
  }

  private resumenPagosTexto(): string {
    if (this.pagos.length <= 1) return this.metodoPago.toUpperCase();
    return this.pagos.map(p => `${p.metodo.toUpperCase()} Bs ${p.monto.toFixed(2)}`).join(' + ');
  }

  /** Igual que resumenPagosTexto() pero a partir de una venta ya guardada
   * (respuesta del backend), para tickets/recibos post-venta. */
  private formatMetodoPagoVenta(detalle: any): string {
    const pagos: { metodo_pago: string; monto: number; referencia?: string }[] = detalle?.pagos || [];
    if (pagos.length === 0) return (detalle?.metodo_pago || 'efectivo').toUpperCase();
    const fmt = (p: { metodo_pago: string; monto: number; referencia?: string }) =>
      `${p.metodo_pago.toUpperCase()}${p.referencia ? ' (Ref: ' + p.referencia + ')' : ''}`;
    if (pagos.length === 1) return fmt(pagos[0]);
    return pagos.map(p => `${fmt(p)} Bs ${Number(p.monto).toFixed(2)}`).join(' + ');
  }

  cobrar() {
    if (this.carrito.length === 0) return;
    const clienteNombre = this.getClienteNombre();
    const total = this.total;
    const recibido = this.montoRecibido ?? 0;
    const cambioValue = this.cambioCalc();

    const error = this.validarPagos();
    if (error) {
      this.mostrarToast(error, 'error');
      return;
    }

    try {
      this.dialog.open(ConfirmDialog, {
        width: '460px',
        data: {
          title: 'Confirmar venta',
          message: `Cliente: ${clienteNombre}\nTotal: Bs ${total.toFixed(2)}\nRecibido: Bs ${recibido.toFixed(2)}\nCambio: Bs ${cambioValue.toFixed(2)}\nMétodo: ${this.resumenPagosTexto()}`,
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
    if (!this.canCobrarDirecto()) {
      this.mostrarToast('Este usuario no está autorizado para manejar dinero', 'error');
      return;
    }
    if (this.carrito.length === 0) return;
    if (this.pagos.length === 0 && this.total > 0) {
      // Comodidad: precarga efectivo por el total completo, como antes —
      // el flujo de un solo método sigue siendo un solo click para confirmar.
      this.pagos = [{ id: ++this.pagoLineaSeq, metodo: 'efectivo', monto: this.total }];
      this.metodoPago = 'efectivo';
      this.montoRecibido = this.total;
    }
    this.showCobrarModal = true;
  }

  cerrarCobrarModal() {
    const totalAnterior = this.total;
    this.showCobrarModal = false;
    if (this.descuentoMetaTimer) {
      clearTimeout(this.descuentoMetaTimer);
      this.descuentoMetaTimer = null;
    }
    this.descuento = null;
    this.descuentoInput = '';
    this.descuentoInputFocused = false;
    this.descuentoTipo = 'bs';
    this.sincronizarPagoSimpleTrasCambioTotal(totalAnterior);
    this.guardarEstadoCarrito();
    this.sincronizarDescuentoReiniciado();
  }

  private sincronizarDescuentoReiniciado(reintentar = true) {
    const session = this.posSession;
    if (!session) return;
    this.posSessionService.updateSession(session.id, {
      cliente_id: this.clienteSeleccionado?.id || null,
      metodo_pago: this.metodoPago,
      descuento: null,
      descuento_tipo: 'bs',
      version: session.version,
    } as any).subscribe({
      next: actualizada => this.aplicarPosSession(actualizada),
      error: err => {
        if (err?.status !== 409 || !reintentar || !this.sucursalContext.id || !this.selectedAlmacen) return;
        this.posSessionService.getActive(this.sucursalContext.id, this.selectedAlmacen).subscribe({
          next: actualizada => {
            this.posSession = actualizada;
            this.descuento = null;
            this.descuentoInput = '';
            this.descuentoTipo = 'bs';
            this.sincronizarDescuentoReiniciado(false);
          },
        });
      },
    });
  }

  enviarACaja() {
    if (!this.canEnviarCaja() || !this.posSession || this.carrito.length === 0) return;
    if (this.correccionVentaId || this.intercambioVentaId) {
      this.mostrarToast('Las correcciones e intercambios no se envían a la cola de cobros', 'warning');
      return;
    }
    this.dialog.open(ConfirmDialog, {
      width: '460px',
      data: {
        title: 'Enviar nota a caja',
        message: `Se reservarán los productos durante 30 minutos.\nTotal: Bs ${this.total.toFixed(2)}\nEl cajero registrará el medio de pago.`,
        confirmText: 'Enviar a caja',
        icon: 'send'
      }
    }).afterClosed().subscribe(confirmed => {
      if (confirmed) this.ejecutarEnviarACaja();
    });
  }

  private ejecutarEnviarACaja() {
    if (!this.posSession) return;
    const session = this.posSession;
    this.syncingCart = true;
    this.posSessionService.replace(session.id, {
      cliente_id: this.clienteSeleccionado?.id || null,
      metodo_pago: 'efectivo',
      descuento: this.descuento,
      descuento_tipo: this.descuentoTipo,
      version: session.version,
      items: this.carrito.map(item => this.posItemPayload(item)),
    } as any).pipe(
      switchMap(actualizada => this.posSessionService.sendToCashier(actualizada.id, actualizada.version))
    ).subscribe({
      next: orden => {
        this.syncingCart = false;
        this.filterPersistence.clear(this.carritoStorageKey());
        this.posSession = null;
        this.resetVenta(false);
        this.numeroOrden = orden.codigo_cobro || '';
        this.mostrarToast(`Código de caja ${orden.codigo_cobro} · nota enviada`, 'check_circle');
        this.recargarPosSession();
        this.focusSearchInput(150);
      },
      error: err => {
        this.syncingCart = false;
        this.mostrarToast(getErrorMessage(err, 'No se pudo enviar la nota a caja'), 'error');
        if (err?.status === 409) this.recargarPosSession();
      },
    });
  }

  confirmarCobro() {
    if (this.carrito.length === 0) return;
    const error = this.validarPagos();
    if (error) {
      this.mostrarToast(error, 'error');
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
        nit: this.clienteSeleccionado.nit,
        telefono: this.clienteSeleccionado.telefono,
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

  refrescarOrdenesGuardadas() {
    this.cargarOrdenesEnEspera();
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
      this.sincronizarDescuentoInput();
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

  imprimirProforma(orden: OrdenEnEspera) {
    if (this.reportingService.getFormatoPreferido() === 'ticket') {
      this.imprimirProformaTicket(orden);
      return;
    }
    const items = orden.items || [];
    const subtotal = items.reduce((s: number, i: any) => s + Number(i.subtotal || 0), 0);
    const descuentoTipo = orden.descuentoTipo || 'bs';
    const descuento = Number(orden.descuento || 0);
    const descuentoVal = descuentoTipo === '%' ? subtotal * descuento / 100 : descuento;
    const total = Number(orden.total || 0) || Math.max(0, subtotal - descuentoVal);
    const cliente = orden.cliente;
    const atendido = (this.authService.getUser()?.nombreCompleto || this.authService.getUser()?.username || '').trim();

    const html = `<!DOCTYPE html><html><head>
<title>Proforma ${this.escapeHtml(cliente?.nombre_completo || 'Consumidor Final')}</title>
<style>
  * { margin: 0; padding: 0; box-sizing: border-box; }
  @media print {
    @page { size: letter; margin: 15mm; }
    body { -webkit-print-color-adjust: exact; print-color-adjust: exact; }
  }
  body { font-family: Arial, sans-serif; max-width: 210mm; width: 100%; margin: 0 auto; padding: 20px 40px; box-sizing: border-box; font-size: 11px; color: #000; }
  .brand-bar { background: #fff; padding: 14px 16px; border-bottom: 2px solid #FD7B41; display: flex; align-items: center; justify-content: space-between; }
  .brand-bar .brand-left { font-size: 18px; font-weight: 800; color: #000; letter-spacing: 0.5px; }
  .brand-bar .brand-right { font-size: 10px; color: #444; text-align: right; }
  .doc-title { text-align: center; font-size: 18px; font-weight: 800; color: #000; margin: 18px 0 4px; letter-spacing: 1px; }
  .doc-subtitle { text-align: center; font-size: 10px; color: #555; margin-bottom: 14px; }
  .sin-valor { text-align: center; font-size: 10px; font-weight: 700; color: #FD7B41; letter-spacing: .05em; margin-bottom: 14px; text-transform: uppercase; }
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
  .notice { border: 1px solid #FD7B41; border-left: 4px solid #FD7B41; background: #FFF5F5; padding: 10px 14px; font-size: 10px; color: #7F1D1D; margin-bottom: 20px; }
  .footer-section { margin-top: 20px; padding-top: 14px; border-top: 1px solid #ccc; }
  .signatures { display: grid; grid-template-columns: 1fr 1fr; gap: 40px; margin-top: 40px; }
  .signature-box { border-top: 1px solid #000; padding-top: 6px; text-align: center; font-size: 10px; color: #555; }
  .signature-box strong { display: block; font-size: 11px; color: #000; margin-bottom: 2px; }
  .doc-footer { text-align: center; font-size: 9px; color: #888; margin-top: 16px; padding-top: 8px; border-top: 1px dashed #ccc; }
</style>
</head><body>
<div class="brand-bar">
  <div class="brand-left">FERRETERÍA UNIÓN</div>
  <div class="brand-right">
    <div>Materiales y suministros de ferretería</div>
    <div>${new Date().toLocaleString('es-BO', { timeZone: 'America/La_Paz' })}</div>
  </div>
</div>
<div class="doc-title">PROFORMA / COTIZACIÓN</div>
<div class="doc-subtitle">Para ser realizada en fecha posterior</div>
<div class="sin-valor">Documento sin valor fiscal</div>
<div class="meta-grid">
  <div class="meta-box"><label>Fecha y Hora</label><span>${new Date(orden.fecha).toLocaleString('es-BO', { timeZone: 'America/La_Paz' })}</span></div>
  <div class="meta-box"><label>Atendido por</label><span>${this.escapeHtml(atendido || '—')}</span></div>
  <div class="meta-box"><label>Cant. Items</label><span>${items.length}</span></div>
</div>
${cliente ? `
<div class="meta-grid">
  <div class="meta-box"><label>Cliente</label><span>${this.escapeHtml(cliente.nombre_completo)}</span></div>
  ${cliente.nit ? `<div class="meta-box"><label>NIT / C.I.</label><span>${this.escapeHtml(cliente.nit)}</span></div>` : `<div class="meta-box"></div>`}
  ${cliente.telefono ? `<div class="meta-box"><label>Teléfono</label><span>${this.escapeHtml(cliente.telefono)}</span></div>` : `<div class="meta-box"></div>`}
</div>` : ''}
<table>
  <thead><tr>
    <th>#</th><th>Producto</th><th>Cant.</th><th>P. Unit.</th><th class="text-right">Subtotal</th>
  </tr></thead>
  <tbody>
    ${items.map((i: any, idx: number) => `<tr>
      <td>${idx + 1}</td>
      <td>${this.escapeHtml(i.producto?.nombre || 'Producto')}${i.nota_adicional ? `<br><small style="color:#555">${this.escapeHtml(i.nota_adicional)}</small>` : ''}</td>
      <td>${this.formatearCantidadTicket(i.producto || null, i.cantidad)}</td>
      <td>Bs ${Number(i.precioUnitario).toFixed(2)}</td>
      <td class="text-right">Bs ${Number(i.subtotal).toFixed(2)}</td>
    </tr>`).join('')}
  </tbody>
</table>
<div class="totals-section">
  <div class="totals-box">
    <div class="row"><span>Subtotal:</span><span>Bs ${subtotal.toFixed(2)}</span></div>
    ${descuentoVal > 0 ? `<div class="row"><span>Descuento${descuentoTipo === '%' ? ' (' + descuento + '%)' : ''}:</span><span>-Bs ${descuentoVal.toFixed(2)}</span></div>` : ''}
    <div class="row grand-total"><span>TOTAL Bs:</span><span>Bs ${total.toFixed(2)}</span></div>
  </div>
</div>
<div class="notice">
  <strong>Cotización sin compromiso:</strong> este documento no genera ningún tipo de obligación de compra.
  Los precios pueden variar según disponibilidad de stock y cambios en la lista de precios al momento de la realización de la venta.
</div>
<div class="footer-section">
  <div class="signatures">
    <div class="signature-box"><strong>Entregado / Cotizado por</strong>Firma y Nombre</div>
    <div class="signature-box"><strong>Recibido por</strong>Firma y Nombre</div>
  </div>
  <div class="doc-footer">FERRETERÍA UNIÓN — Proforma emitida el ${new Date().toLocaleString('es-BO', { timeZone: 'America/La_Paz' })}</div>
</div>
</body></html>`;
    this.abrirVentanaImpresionProforma(html);
  }

  imprimirProformaTicket(orden: OrdenEnEspera) {
    const items = orden.items || [];
    const subtotal = items.reduce((s: number, i: any) => s + Number(i.subtotal || 0), 0);
    const descuentoTipo = orden.descuentoTipo || 'bs';
    const descuento = Number(orden.descuento || 0);
    const descuentoVal = descuentoTipo === '%' ? subtotal * descuento / 100 : descuento;
    const total = Number(orden.total || 0) || Math.max(0, subtotal - descuentoVal);
    const cliente = orden.cliente;
    const atendido = (this.authService.getUser()?.nombreCompleto || this.authService.getUser()?.username || '').trim();

    const html = `<!DOCTYPE html><html><head>
<title>Proforma ${this.escapeHtml(cliente?.nombre_completo || 'Consumidor Final')}</title>
<style>
  @media print {
    @page { size: 80mm auto; margin: 3mm; }
    body { -webkit-print-color-adjust: exact; print-color-adjust: exact; }
  }
  * { box-sizing: border-box; }
  body { font-family: 'Courier New', monospace; font-size: 11px; width: 72mm; margin: 0 auto; padding: 6px; color: #000; }
  .center { text-align: center; }
  .brand { font-size: 15px; font-weight: 800; }
  .subtitle { font-size: 10px; margin-top: 2px; }
  .doc-title { font-size: 13px; font-weight: 800; margin-top: 8px; }
  .warning { font-size: 10px; font-weight: 800; margin-top: 3px; }
  .line { border-top: 1px dashed #000; margin: 7px 0; }
  .row { display: flex; justify-content: space-between; gap: 8px; margin: 3px 0; }
  .row span:first-child { flex: 1; }
  .right { text-align: right; white-space: nowrap; }
  .item { margin: 5px 0; }
  .item-name { font-weight: 700; }
  .item-note { font-size: 10px; color: #333; margin-left: 4px; }
  .total { font-size: 13px; font-weight: 800; }
  .notice { font-size: 10px; text-align: center; margin-top: 8px; }
</style>
</head><body>
  <div class="center">
    <div class="brand">FERRETERÍA UNIÓN</div>
    <div class="subtitle">Materiales y suministros de ferretería</div>
    <div class="doc-title">PROFORMA / COTIZACION</div>
    <div class="warning">DOCUMENTO SIN VALOR FISCAL</div>
  </div>
  <div class="line"></div>
  <div>Fecha: ${new Date(orden.fecha).toLocaleString('es-BO', { timeZone: 'America/La_Paz' })}</div>
  <div>Atendido: ${this.escapeHtml(atendido || '-')}</div>
  <div>Cliente: ${this.escapeHtml(cliente?.nombre_completo || 'Consumidor Final')}</div>
  ${cliente?.nit ? `<div>NIT/CI: ${this.escapeHtml(cliente.nit)}</div>` : ''}
  ${cliente?.telefono ? `<div>Tel: ${this.escapeHtml(cliente.telefono)}</div>` : ''}
  <div class="line"></div>
  ${items.map((i: any, idx: number) => `<div class="item">
    <div class="item-name">${idx + 1}. ${this.escapeHtml(i.producto?.nombre || 'Producto')}</div>
    <div class="row"><span>${this.formatearCantidadTicket(i.producto || null, i.cantidad)} x Bs ${Number(i.precioUnitario).toFixed(2)}</span><span class="right">Bs ${Number(i.subtotal).toFixed(2)}</span></div>
    ${i.nota_adicional ? `<div class="item-note">Nota: ${this.escapeHtml(i.nota_adicional)}</div>` : ''}
  </div>`).join('')}
  <div class="line"></div>
  <div class="row"><span>Subtotal:</span><span class="right">Bs ${subtotal.toFixed(2)}</span></div>
  ${descuentoVal > 0 ? `<div class="row"><span>Descuento${descuentoTipo === '%' ? ' (' + descuento + '%)' : ''}:</span><span class="right">-Bs ${descuentoVal.toFixed(2)}</span></div>` : ''}
  <div class="row total"><span>TOTAL:</span><span class="right">Bs ${total.toFixed(2)}</span></div>
  <div class="line"></div>
  <div class="notice">Cotizacion sin compromiso. Los precios pueden variar segun disponibilidad y lista vigente al momento de la venta.</div>
</body></html>`;

    this.abrirVentanaImpresionProforma(html);
  }

  private abrirVentanaImpresionProforma(html: string): boolean {
    const w = window.open('', '_blank');
    if (!w) {
      this.mostrarToast('El navegador bloqueó la ventana de impresión. Permite ventanas emergentes para imprimir la proforma.', 'warning');
      return false;
    }

    let impresionIniciada = false;
    let ventanaPerdioFoco = false;
    let impresionFinalizada = false;
    const devolverFocoAlPos = () => {
      if (impresionFinalizada) return;
      impresionFinalizada = true;
      try {
        w.close();
        window.focus();
        this.focusSearchInput(150);
      } catch {
        // El navegador puede impedir el cambio de foco entre ventanas.
      }
    };
    w.onafterprint = devolverFocoAlPos;
    w.onblur = () => { ventanaPerdioFoco = true; };
    w.onfocus = () => {
      if (impresionIniciada && ventanaPerdioFoco) setTimeout(devolverFocoAlPos, 250);
    };
    w.onload = () => {
      if (impresionIniciada || w.closed) return;
      impresionIniciada = true;
      w.focus();
      w.print();
    };
    w.document.open();
    w.document.write(html);
    w.document.close();
    return true;
  }

  imprimirCotizacionCarrito() {
    if (this.carrito.length === 0) {
      this.mostrarToast('Carrito vacío', 'warning');
      return;
    }

    const ordenTemporal: OrdenEnEspera = {
      id: `cot-${Date.now()}`,
      fecha: new Date().toISOString(),
      cliente: this.clienteSeleccionado ? {
        id: this.clienteSeleccionado.id,
        nombre_completo: this.clienteSeleccionado.nombre_completo,
        nit: this.clienteSeleccionado.nit,
        telefono: this.clienteSeleccionado.telefono,
      } : null,
      items: this.carrito.map(item => ({
        producto: item.producto,
        cantidad: item.cantidad,
        subtotal: item.subtotal,
        precioUnitario: item.precioUnitario,
        costoUnitario: item.costoUnitario,
        nota_adicional: this.getNotaVentaItem(item),
        codigo_manual: item.codigo_manual,
        cantidadLibreLitros: item.cantidadLibreLitros,
      })),
      total: this.total,
      descuento: this.descuento,
      descuentoTipo: this.descuentoTipo,
      metodoPago: this.metodoPago,
    };

    if (this.reportingService.getFormatoPreferido() === 'ticket') {
      this.imprimirProformaTicket(ordenTemporal);
    } else {
      this.imprimirProforma(ordenTemporal);
    }
  }

  ordenTotal(orden: OrdenEnEspera | null | undefined): number {
    return Number(orden?.total || 0) || 0;
  }

  totalOrdenesEnEspera(): number {
    return this.ordenesEnEspera().reduce((sum, orden) => sum + this.ordenTotal(orden), 0);
  }

  previewItems(orden: OrdenEnEspera) {
    return (orden.items || []).slice(0, 3);
  }

  ordenesFiltradas(): OrdenEnEspera[] {
    const q = normalizarTexto(this.proformaBusqueda.trim());
    if (!q) return this.ordenesEnEspera();
    return this.ordenesEnEspera().filter(orden => {
      const cliente = orden.cliente?.nombre_completo || 'Consumidor Final';
      const total = String(this.ordenTotal(orden));
      const productos = (orden.items || [])
        .map(item => `${item.producto?.nombre || ''} ${item.producto?.codigo || ''}`)
        .join(' ');
      return coincideTodosLosTerminos(q, [cliente, total, productos]);
    });
  }

  abrirEnviarOrden(orden: OrdenEnEspera) {
    if (!orden.sucursal_id) {
      this.mostrarToast('Esta proforma no tiene sucursal asignada y no se puede enviar', 'warning');
      return;
    }
    this.ordenParaEnviar = orden;
    this.enviarTipo = 'vendedor';
    this.enviarUsuarioId = '';
    this.enviarFecha = '';
    this.enviarPrioridad = 'normal';
    this.enviarDireccion = '';
    this.showEnviarOrdenModal = true;
    this.ventasService.getOrdenDestinatarios(orden.id).subscribe({
      next: data => this.destinatariosOrden.set(data || []),
      error: err => this.mostrarToast(getErrorMessage(err, 'Error al cargar destinatarios'), 'error')
    });
  }

  cerrarEnviarOrden() {
    if (this.enviandoOrden) return;
    this.showEnviarOrdenModal = false;
    this.ordenParaEnviar = null;
  }

  destinatariosFiltrados() {
    return this.destinatariosOrden().filter(u => u.tipo === this.enviarTipo);
  }

  destinatarioLabel(u: OrdenDestinatario): string {
    const nombre = u.nombre_completo || u.nombre_usuario;
    const rol = u.rol_nombre || 'Vendedor';
    const sucursal = u.sucursal_nombre ? ` · ${u.sucursal_nombre}` : '';
    return `${nombre} · ${rol}${sucursal}`;
  }

  enviarOrden() {
    if (!this.ordenParaEnviar || !this.enviarUsuarioId) return;
    const payload: EnviarOrdenRequest = {
      tipo_destino: this.enviarTipo,
      usuario_destino_id: this.enviarUsuarioId,
    };
    this.enviandoOrden = true;
    this.ventasService.enviarOrdenEnEspera(this.ordenParaEnviar.id, payload).subscribe({
      next: () => {
        const id = this.ordenParaEnviar?.id;
        this.enviandoOrden = false;
        this.showEnviarOrdenModal = false;
        this.ordenParaEnviar = null;
        if (id) this.ordenesEnEspera.update(list => list.filter(o => o.id !== id));
        this.mostrarToast('Proforma enviada a vendedor', 'send');
      },
      error: err => {
        this.enviandoOrden = false;
        this.mostrarToast(getErrorMessage(err, 'Error al enviar proforma'), 'error');
      }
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
      sucursal_id: orden.sucursal_id,
    };
  }

  private cargarOrdenesEnEspera(abrir = false) {
    this.ventasService.invalidateOrdenesEnEspera();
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
    this.descuentoInput = '';
    this.descuentoInputFocused = false;
    if (this.descuentoMetaTimer) {
      clearTimeout(this.descuentoMetaTimer);
      this.descuentoMetaTimer = null;
    }
    this.descuentoTipo = 'bs';
    this.montoRecibido = null;
    this.pagos = [];
    this.modoDividido = false;
    this.clienteSeleccionado = null;
    this.clienteSearch.setValue('', { emitEvent: false });
    this.numeroOrden = '';
    this.mobileClientConfirmed = false;
    this.clienteSincronizadoDelServidor = null;
    this.correccionPrecargada = false;
    this.correccionVentaId = null;
    this.correccionMotivo = null;
    this.correccionSolicitudId = null;
    this.intercambioVentaId = null;
    this.intercambioMotivo = null;
    this.intercambioSolicitudId = null;
    this.intercambioSucursalId = null;
    this.intercambioCreditoTotal = 0;
    this.intercambioDevolucionDetalles = [];
    if (sessionToCancel?.id) {
      this.posSessionService.cancel(sessionToCancel.id).subscribe({
        next: () => this.recargarPosSession(),
        error: () => this.recargarPosSession(),
      });
    }
  }

  nuevaVenta() {
    this.resetVenta();
    this.filterPersistence.clear(this.carritoStorageKey());
    this.focusSearchInput(150);
  }

  confirmarCliente(cliente: Cliente | null) {
    this.clienteSeleccionado = cliente;
    this.clienteSincronizadoDelServidor = null;
    this.mobileClientConfirmed = true;
    this.actualizarMetaPosSession();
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
    const q = normalizarTexto(this.clienteBusqueda);
    return this.clientes().filter(c => coincideTodosLosTerminos(q, [c.nombre_completo, c.nit, c.telefono]));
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

  formatCantidad(qty: number | string): string {
    const n = Number(qty);
    return Number.isInteger(n) ? String(n) : n.toFixed(3).replace(/\.?0+$/, '');
  }

  formatearCantidadTicket(p: Producto | null, cantidad: number | string): string {
    const qty = Number(cantidad);
    if (p) {
      if (this.esProductoLiquido(p)) return this.formatCantidadComercial(qty);
      if (this.usaConversionUnidad(p)) return `${this.formatCantidad(qty)} ${p.unidad_venta || 'u'}`;
      if (this.normalizarUnidad(p.unidad) === 'litro') return `${this.formatCantidad(qty)} L`;
    }
    return this.formatCantidad(qty);
  }

  private escapeHtml(value: unknown): string {
    return String(value ?? '')
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;')
      .replace(/'/g, '&#39;');
  }

  imprimirRecibo() {
    const clienteNombre = this.getClienteNombre();
    const filas = this.carrito.map(i => {
      const nota = this.getNotaVentaItem(i);
      const notaLine = nota ? `<div class="row nota-row"><span>Nota: ${this.escapeHtml(nota)}</span></div>` : '';
      return `<div class="row"><span>${this.formatearCantidadTicket(i.producto, i.cantidad)} ${this.escapeHtml(i.producto.nombre)}</span><span>Bs ${Number(i.subtotal).toFixed(2)}</span></div>${notaLine}`;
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
  <div class="center"><div class="title">FERRETERÍA UNIÓN</div>
  <div>Materiales y suministros de ferretería</div></div>
  <div class="line"></div>
  <div>N° Orden: ${this.numeroOrden}</div>
  <div>Fecha: ${new Date().toLocaleString('es-BO', { timeZone: 'America/La_Paz' })}</div>
  <div>Cliente: ${this.escapeHtml(clienteNombre)}</div>
  <div class="line"></div>
  ${filas}
  <div class="line"></div>
  <div class="row"><span>Subtotal:</span><span>Bs ${this.subtotal.toFixed(2)}</span></div>
  ${this.descuento ? `<div class="row"><span>Descuento${this.descuentoTipo === '%' ? ' (' + this.descuento + '%)' : ''}:</span><span>Bs ${this.descuentoBs.toFixed(2)}</span></div>` : ''}
  <div class="line"></div>
  <div class="row total"><span>TOTAL A COBRAR:</span><span>Bs ${this.total.toFixed(2)}</span></div>
  <div class="line"></div>
  <div class="row"><span>Método:</span><span>${this.escapeHtml(this.resumenPagosTexto())}</span></div>
  <div class="row"><span>Recibido:</span><span>Bs ${Number(this.montoRecibido ?? 0).toFixed(2)}</span></div>
  <div class="row"><span>Cambio:</span><span>Bs ${this.cambioCalc().toFixed(2)}</span></div>
  <div class="line"></div>
  <div class="center">¡Gracias por su compra!</div>
</body></html>`;

    const w = window.open('', '_blank');
    if (w) { w.document.write(html); w.document.close(); w.focus(); setTimeout(() => w.print(), 300); }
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
      nit: cliente.nit,
      telefono: cliente.telefono,
    };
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
    const solicitadoPorProducto = new Map<string, number>();
    for (const item of this.carrito) {
      if (item.producto.controlar_stock === false) continue;
      solicitadoPorProducto.set(item.producto.id, (solicitadoPorProducto.get(item.producto.id) || 0) + this.cantidadBaseItem(item));
    }
    for (const [productoId, solicitado] of solicitadoPorProducto) {
      const item = this.carrito.find(linea => linea.producto.id === productoId)!;
      const prodActual = this.productos().find(p => p.id === item.producto.id);
      const disponible = prodActual?.stock ?? 0;
      const ident = `${item.producto.codigo} - ${item.producto.nombre}`;
      if (disponible < solicitado) {
        productosSinStock.push(ident);
      } else if (disponible > 0 && disponible <= 3) {
        productosStockBajo.push({ nombre: ident, disponible, solicitado });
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

    const esCorreccion = !!this.correccionVentaId;
    const esIntercambio = !!this.intercambioVentaId;

    // El intercambio no pasa por el modal de cobro normal: la diferencia (si
    // la hay, tras aplicar el crédito de la devolución) se cobra en efectivo.
    // Una venta normal/corrección usa las líneas armadas en el modal de cobro.
    const pagosPayload = esIntercambio
      ? (() => {
          const diferencia = Number((this.totalBruto - this.intercambioCreditoTotal).toFixed(2));
          return diferencia > 0 ? [{ metodo_pago: 'efectivo', monto: diferencia, monto_recibido: diferencia }] : [];
        })()
      : this.pagos.map((p, idx) => ({
          metodo_pago: p.metodo,
          monto: p.monto,
          // Si hay más de una línea en efectivo (caso raro), el "recibido"
          // ingresado en el modal se atribuye solo a la primera; las demás
          // se asumen entregadas exactas (sin vuelto propio).
          monto_recibido: p.metodo === 'efectivo'
            ? (this.pagos.findIndex(x => x.metodo === 'efectivo') === idx ? (this.montoRecibido ?? p.monto) : p.monto)
            : undefined,
          referencia: p.referencia || undefined,
        }));

    const ventaData = {
      sucursal_id: sucursalId,
      // almacen_id se deriva automáticamente del lado del servidor desde la sesión de caja
      cliente_id: this.clienteSeleccionado?.id || undefined,
      total_bruto: this.totalBruto,
      total: this.total,
      descuento: this.descuento,
      descuento_tipo: this.descuentoTipo,
      metodo_pago: this.metodoPago,
      pagos: pagosPayload,
        detalles: this.carrito.map(item => this.ventaDetallePayload(item))
    };
    const activePosSession = this.posSession;
    const usarCheckoutCompartido = !esCorreccion && !esIntercambio && !!activePosSession;
    const ventaRequest$ = esCorreccion
      ? this.ventasService.corregirVenta(
          this.correccionVentaId!,
          this.correccionMotivo || 'Corrección de venta autorizada',
          ventaData,
          this.correccionSolicitudId || undefined
        ).pipe(map((response: any) => ({ ...response, id: response.venta_corregida_id, numero_nota: response.venta_corregida_numero_nota })))
      : esIntercambio
        ? this.ventasService.crearIntercambio(
            this.intercambioVentaId!,
            this.intercambioMotivo || 'Intercambio de venta',
            {
              venta_id: this.intercambioVentaId,
              sucursal_id: this.intercambioSucursalId,
              total: this.intercambioCreditoTotal,
              motivo: this.intercambioMotivo || 'Intercambio de venta',
              detalles: this.intercambioDevolucionDetalles,
            },
            ventaData,
            this.intercambioSolicitudId || undefined
          ).pipe(map((response: any) => ({ ...response, id: response.venta_intercambio_id, numero_nota: response.venta_intercambio_numero_nota })))
        : usarCheckoutCompartido
          ? this.posSessionService.checkout(activePosSession!.id, activePosSession!.version, pagosPayload)
          : this.ventasService.createVenta(ventaData as any);

    const ejecutarVenta = () => ventaRequest$.subscribe({
      next: (res) => {
        this.loading.set(false);
        if (esCorreccion) {
          this.correccionVentaId = null;
          this.correccionMotivo = null;
          this.correccionSolicitudId = null;
        }
        if (esIntercambio) {
          this.intercambioVentaId = null;
          this.intercambioMotivo = null;
          this.intercambioSolicitudId = null;
          this.intercambioSucursalId = null;
          this.intercambioCreditoTotal = 0;
          this.intercambioDevolucionDetalles = [];
        }
        const numeroReal = String(res.numero_nota);
        const itemsAVendidos = [...this.carrito];

        this.productos.update(products =>
          products.map(p => {
            const cantidadVendidaBase = itemsAVendidos
              .filter(i => i.producto.id === p.id)
              .reduce((total, item) => total + this.cantidadBaseItem(item), 0);
            if (cantidadVendidaBase > 0 && p.controlar_stock !== false) {
              return { ...p, stock: p.stock - cantidadVendidaBase };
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
            this.filterPersistence.clear(this.carritoStorageKey());
            this.resetVenta(!usarCheckoutCompartido && !!this.posSession);
            if (usarCheckoutCompartido) this.recargarPosSession();

            if (impresion === 'auto_ticket') {
              const ventanaAbierta = this.imprimirTicketVenta(detalle);
              if (!ventanaAbierta) this.focusSearchInput(150);
            } else if (impresion === 'auto_nota') {
              this.imprimirNotaVenta(detalle);
            } else if (impresion === 'preguntar') {
              this.showPostVentaModal.set(true);
            } else {
              this.focusSearchInput(150);
            }
          },
          error: () => {
            this.filterPersistence.clear(this.carritoStorageKey());
            this.resetVenta(!usarCheckoutCompartido && !!this.posSession);
            if (usarCheckoutCompartido) this.recargarPosSession();
            this.focusSearchInput(150);
          }
        });
      },
      error: (err) => {
        this.loading.set(false);
        const mensaje = getErrorMessage(err, 'Error al registrar venta');
        if (usarCheckoutCompartido && err?.status === 409 && /precio/i.test(mensaje)) {
          this.reemplazarPosSessionConCarritoActual(
            'Carrito actualizado con los precios vigentes. Revísalo y vuelve a cobrar'
          );
          return;
        }
        this.mostrarToast(mensaje, 'error');
      }
    });

    if (esIntercambio) {
      this.loading.set(false);
      const diferencia = this.totalBruto - this.intercambioCreditoTotal;
      const resumen = diferencia >= 0
        ? `Cobrar diferencia: Bs ${diferencia.toFixed(2)}`
        : `Devolver al cliente: Bs ${Math.abs(diferencia).toFixed(2)}`;
      this.dialog.open(ConfirmDialog, {
        width: '480px',
        data: {
          title: 'Confirmar intercambio',
          message: `Devuelve productos por Bs ${this.intercambioCreditoTotal.toFixed(2)}.\nLleva productos nuevos por Bs ${this.totalBruto.toFixed(2)}.\n\n${resumen}`,
          confirmText: 'Confirmar intercambio',
          cancelText: 'Revisar carrito',
          icon: 'swap_horiz',
        }
      }).afterClosed().subscribe(ok => {
        if (!ok) return;
        this.loading.set(true);
        ejecutarVenta();
      });
    } else {
      ejecutarVenta();
    }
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
    this.descuentoInput = '';
    this.descuentoInputFocused = false;
    if (this.descuentoMetaTimer) {
      clearTimeout(this.descuentoMetaTimer);
      this.descuentoMetaTimer = null;
    }
    this.descuentoTipo = 'bs';
    this.montoRecibido = null;
    this.pagos = [];
    this.modoDividido = false;
    this.clienteSeleccionado = null;
    this.metodoPago = 'efectivo';
    this.numeroOrden = '';
    this.lastVentaResultado = null;
  }

imprimirTicketVenta(detalle: any): boolean {
    const items = detalle.detalles || [];
    const subtotal = Number(detalle.subtotal || items.reduce((s: number, i: any) => s + Number(i.subtotal || 0), 0));
    const descuentoVal = detalle.descuento_tipo === '%'
      ? subtotal * Number(detalle.descuento) / 100
      : Number(detalle.descuento || 0);
    const totalVenta = Number(detalle.total_bruto ?? Math.max(0, subtotal - descuentoVal));
    const acuentaAplicado = Number(detalle.acuenta_aplicado || 0);
    const totalCobrado = Number(detalle.total || 0);
    const html = `<!DOCTYPE html><html><head>
<title>Ticket ${this.escapeHtml(detalle.numero_nota)}</title>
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
  <h2>FERRETERÍA UNIÓN</h2>
  <p>Materiales y suministros de ferretería</p>
</div>
<div class="fiscal-label">Recibo sin valor fiscal</div>
<div class="nota-label">— ${this.escapeHtml(detalle.numero_nota)} —</div>
<div class="info-row"><strong>Fecha:</strong><span>${new Date(detalle.creado_en).toLocaleString('es-BO', { timeZone: 'America/La_Paz' })}</span></div>
<div class="info-row"><strong>Atendido:</strong><span>${this.escapeHtml(detalle.usuario_nombre_completo || detalle.usuario_nombre || '-')}</span></div>
${detalle.cliente_nombre ? `<div class="info-row"><strong>Cliente:</strong><span>${this.escapeHtml(detalle.cliente_nombre)}</span></div>` : ''}
${detalle.cliente_nit ? `<div class="info-row"><strong>NIT:</strong><span>${this.escapeHtml(detalle.cliente_nit)}</span></div>` : ''}
<div class="divider"></div>
<div class="item-row"><strong>DESCRIPCION</strong><strong class="item-price">IMPORTE</strong></div>
${items.map((i: any) => `
<div class="item-row">
  <span class="item-name">${this.formatearCantidadTicket(this.productos().find(p => p.id === i.producto_id) || null, i.cantidad)} ${this.escapeHtml((i.producto_nombre || i.producto_id).substring(0, 22))}</span>
  <span class="item-price">Bs ${Number(i.subtotal).toFixed(2)}</span>
</div>`).join('')}
<div class="divider"></div>
<div class="total-section">
  <div class="total-row"><span>Subtotal:</span><span>Bs ${subtotal.toFixed(2)}</span></div>
  ${descuentoVal > 0 ? `<div class="total-row"><span>Descuento:</span><span>-Bs ${descuentoVal.toFixed(2)}</span></div>` : ''}
  <div class="total-row"><span>Total venta:</span><span>Bs ${totalVenta.toFixed(2)}</span></div>
  ${acuentaAplicado > 0 ? `<div class="total-row"><span>A cuenta aplicado:</span><span>-Bs ${acuentaAplicado.toFixed(2)}</span></div>` : ''}
  <div class="total-row grand-total"><span>TOTAL COBRADO:</span><span>Bs ${totalCobrado.toFixed(2)}</span></div>
</div>
<div class="divider"></div>
<div class="info-row"><strong>Metodo:</strong><span>${this.escapeHtml(this.formatMetodoPagoVenta(detalle))}</span></div>
<div class="footer">
  <p>Gracias por su compra!</p>
  <p><strong>Recibo sin valor fiscal</strong></p>
  <p>conserva su ticket como comprobante</p>
</div>
</body></html>`;
    const w = window.open('', '_blank');
    if (!w) {
      this.mostrarToast('El navegador bloqueó la ventana del ticket. Puedes reimprimirlo desde el historial.', 'warning');
      return false;
    }

    let impresionIniciada = false;
    let ventanaPerdioFoco = false;
    let impresionFinalizada = false;
    const devolverFocoAlPos = () => {
      if (impresionFinalizada) return;
      impresionFinalizada = true;
      try {
        w.close();
        window.focus();
        this.focusSearchInput(150);
      } catch {
        // El navegador puede impedir el cambio de foco entre ventanas.
      }
    };
    w.onafterprint = devolverFocoAlPos;
    w.onblur = () => { ventanaPerdioFoco = true; };
    w.onfocus = () => {
      // Respaldo para navegadores que no emiten afterprint al cerrar/cancelar el diálogo.
      if (impresionIniciada && ventanaPerdioFoco) setTimeout(devolverFocoAlPos, 250);
    };
    w.onload = () => {
      if (impresionIniciada || w.closed) return;
      impresionIniciada = true;
      w.focus();
      w.print();
    };
    w.document.open();
    w.document.write(html);
    w.document.close();
    return true;
  }

  imprimirNotaVenta(detalle: any) {
    const items = detalle.detalles || [];
    const subtotal = Number(detalle.subtotal || items.reduce((s: number, i: any) => s + Number(i.subtotal || 0), 0));
    const descuentoVal = detalle.descuento_tipo === '%'
      ? subtotal * Number(detalle.descuento) / 100
      : Number(detalle.descuento || 0);
    const totalVenta = Number(detalle.total_bruto ?? Math.max(0, subtotal - descuentoVal));
    const acuentaAplicado = Number(detalle.acuenta_aplicado || 0);
    const totalCobrado = Number(detalle.total || 0);
const html = `<!DOCTYPE html><html><head>
<title>Nota de Venta ${this.escapeHtml(detalle.numero_nota)}</title>
<style>
  * { margin: 0; padding: 0; box-sizing: border-box; }
  @media print {
    @page { size: letter; margin: 15mm; }
    body { -webkit-print-color-adjust: exact; print-color-adjust: exact; }
  }
  body { font-family: Arial, sans-serif; max-width: 210mm; width: 100%; margin: 0 auto; padding: 20px 40px; box-sizing: border-box; font-size: 11px; color: #000; }
  .brand-bar { background: #fff; padding: 14px 16px; border-bottom: 2px solid #FD7B41; display: flex; align-items: center; justify-content: space-between; }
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
  <div class="brand-left">FERRETERÍA UNIÓN</div>
  <div class="brand-right">
    <div>Materiales y suministros de ferretería</div>
    <div>${new Date().toLocaleString('es-BO', { timeZone: 'America/La_Paz' })}</div>
  </div>
</div>
<div class="doc-title">NOTA DE VENTA</div>
<div class="doc-subtitle">N. ${this.escapeHtml(detalle.numero_nota)}${detalle.anulada ? ' — ANULADA' : ''}</div>
<div class="meta-grid">
  <div class="meta-box"><label>Fecha y Hora</label><span>${new Date(detalle.creado_en).toLocaleString('es-BO', { timeZone: 'America/La_Paz' })}</span></div>
  <div class="meta-box"><label>Atendido por</label><span>${this.escapeHtml(detalle.usuario_nombre_completo || detalle.usuario_nombre || 'Sistema')}</span></div>
  <div class="meta-box"><label>Metodo de Pago</label><span>${this.escapeHtml(this.formatMetodoPagoVenta(detalle))}</span></div>
</div>
${detalle.cliente_nombre ? `
<div class="meta-grid">
  <div class="meta-box"><label>Cliente</label><span>${this.escapeHtml(detalle.cliente_nombre)}</span></div>
  ${detalle.cliente_nit ? `<div class="meta-box"><label>NIT / C.I.</label><span>${this.escapeHtml(detalle.cliente_nit)}</span></div>` : '<div class="meta-box"></div>'}
  <div class="meta-box"><label>Cant. Items</label><span>${items.length}</span></div>
</div>` : ''}
<table>
  <thead><tr>
    <th>#</th><th>Producto</th><th>Cant.</th><th>P. Unit.</th><th class="text-right">Subtotal</th>
  </tr></thead>
  <tbody>
    ${items.map((i: any, idx: number) => `<tr>
      <td>${idx + 1}</td>
      <td>${this.escapeHtml(i.producto_nombre || i.producto_id)}${i.nota_adicional ? `<br><small style="color:#555">${this.escapeHtml(i.nota_adicional)}</small>` : ''}</td>
      <td>${this.formatearCantidadTicket(this.productos().find(p => p.id === i.producto_id) || null, i.cantidad)}</td>
      <td>Bs ${Number(i.precio_unitario).toFixed(2)}</td>
      <td class="text-right">Bs ${Number(i.subtotal).toFixed(2)}</td>
    </tr>`).join('')}
  </tbody>
</table>
<div class="totals-section">
  <div class="totals-box">
    <div class="row"><span>Subtotal:</span><span>Bs ${subtotal.toFixed(2)}</span></div>
    ${descuentoVal > 0 ? `<div class="row"><span>Descuento${detalle.descuento_tipo === '%' ? ' (' + detalle.descuento + '%)' : ''}:</span><span>-Bs ${descuentoVal.toFixed(2)}</span></div>` : ''}
    <div class="row"><span>Total venta:</span><span>Bs ${totalVenta.toFixed(2)}</span></div>
    ${acuentaAplicado > 0 ? `<div class="row"><span>A cuenta aplicado:</span><span>-Bs ${acuentaAplicado.toFixed(2)}</span></div>` : ''}
    <div class="row grand-total"><span>TOTAL COBRADO Bs:</span><span>Bs ${totalCobrado.toFixed(2)}</span></div>
  </div>
</div>
<div class="footer-section">
  <div class="signatures">
    <div class="signature-box"><strong>Entregado por</strong>Firma y Nombre</div>
    <div class="signature-box"><strong>Recibido por</strong>Firma y Nombre / NIT</div>
  </div>
  <div class="doc-footer">FERRETERÍA UNIÓN — Documento generado el ${new Date().toLocaleString('es-BO', { timeZone: 'America/La_Paz' })}</div>
</div>
</body></html>`;
    const w = window.open('', '_blank');
    if (w) { w.document.write(html); w.document.close(); w.focus(); setTimeout(() => w.print(), 300); }
  }

  get subtotal()    { return this.carrito.reduce((s: number, i: CarritoItem) => s + i.subtotal, 0); }
  get total() {
    return this.totalBruto;
  }

  get totalBruto() {
    const desc = this.descuento ?? 0;
    const descBs = this.descuentoTipo === '%'
      ? this.subtotal * desc / 100
      : desc;
    return Math.max(0, this.subtotal - descBs);
  }

  get descuentoBs(): number {
    const d = this.descuento ?? 0;
    return this.descuentoTipo === '%' ? this.subtotal * d / 100 : d;
  }

  cambioCalc(): number {
    // El vuelto se calcula solo sobre la porción en efectivo, no sobre el
    // total de la venta (puede haber otras líneas de pago cubriendo el resto).
    const montoEfectivo = this.montoEfectivoTotal();
    return Number(Math.max(0, (this.montoRecibido ?? 0) - montoEfectivo).toFixed(2));
  }

  getClienteNombre(): string {
    if (!this.clienteSeleccionado) return 'Consumidor Final';
    const clienteId = this.clienteSeleccionado.id;
    if (!clienteId) return 'Consumidor Final';
    const found = this.clientes().find((c: Cliente) => c.id === clienteId);
    return found?.nombre_completo || 'Consumidor Final';
  }
}
