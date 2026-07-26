import { Component, OnInit, HostListener } from '@angular/core';
import { CommonModule } from '@angular/common';
import { FormsModule, ReactiveFormsModule, FormControl } from '@angular/forms';
import { MatCardModule } from '@angular/material/card';
import { MatIconModule } from '@angular/material/icon';
import { MatButtonModule } from '@angular/material/button';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatInputModule } from '@angular/material/input';
import { MatAutocompleteModule } from '@angular/material/autocomplete';
import { MatTableModule } from '@angular/material/table';
import { MatSelectModule } from '@angular/material/select';
import { MatDividerModule } from '@angular/material/divider';
import { MatListModule } from '@angular/material/list';
import { MatSnackBar, MatSnackBarModule } from '@angular/material/snack-bar';
import { forkJoin } from 'rxjs';
import { InventarioService, Producto } from '../../services/inventario.service';
import { VentasService, ItemVenta } from '../../services/ventas.service';
import { getErrorMessage } from '../../utils/http-error';

@Component({
  selector: 'app-ventas',
  standalone: true,
  imports: [
    CommonModule, FormsModule, ReactiveFormsModule, MatCardModule, MatIconModule,
    MatButtonModule, MatFormFieldModule, MatInputModule, MatAutocompleteModule,
    MatTableModule, MatSelectModule, MatDividerModule, MatListModule, MatSnackBarModule
  ],
  templateUrl: './ventas.html',
  styleUrl: './ventas.scss'
})
export class Ventas implements OnInit {
  searchControl = new FormControl('');
  filteredProducts: Producto[] = [];
  mobileTab: 'search' | 'cart' = 'search';
  favorites: Producto[] = [];
  cart: ItemVenta[] = [];
  metodoPago = 'efectivo';
  selectedAlmacen = '';
  selectedCliente: any = null;
  totalVenta = 0;

  displayedColumns = ['producto', 'cantidad', 'precio', 'subtotal', 'acciones'];

  private favoriteCategories = ['Lija', 'Masilla', 'Diluyente'];

  constructor(
    private inventarioService: InventarioService,
    private ventasService: VentasService,
    private snackBar: MatSnackBar
  ) {}

  ngOnInit() {
    this.loadProducts();

    this.searchControl.valueChanges.subscribe(value => {
      if (value && value.length >= 2) {
        const q = value.toLowerCase();
        this.filteredProducts = this.productos.filter(p =>
          (p.nombre || '').toLowerCase().includes(q) ||
          (p.codigo || '').toLowerCase().includes(q) ||
          (p.codigo_barras || '').toLowerCase().includes(q) ||
          (p.marca || '').toLowerCase().includes(q)
        ).slice(0, 10);
      } else {
        this.filteredProducts = [];
      }
    });
  }

  @HostListener('window:keydown', ['$event'])
  handleKeyboard(event: KeyboardEvent) {
    if (event.ctrlKey && event.key === 'Enter') {
      this.finalizarVenta();
    }
    if (event.key === 'F2') {
      event.preventDefault();
      document.getElementById('search-input')?.focus();
    }
    if (event.key === 'Escape') {
      this.searchControl.setValue('');
      this.filteredProducts = [];
    }
  }

  private loadProducts() {
    this.inventarioService.getProductos().subscribe({
      next: (data) => {
        this.productos = data;
        this.favorites = data.filter(p => {
          const cat = p.categoria || p.categoria_id || '';
          return this.favoriteCategories.includes(cat) && (p.stock || 0) > 0;
        }).slice(0, 8);
      },
      error: () => this.productos = []
    });
  }

  addToCart(producto: Producto) {
    const productoId = producto.id as string;
    const existing = this.cart.find(item => item.producto_id === productoId);
    const stock = producto.stock || 999;
    if (existing) {
      if (existing.cantidad < stock) {
        existing.cantidad++;
        existing.subtotal = existing.cantidad * existing.precio_unitario;
      }
    } else {
      this.cart.push({
        producto_id: productoId,
        nombre: producto.nombre,
        cantidad: 1,
        precio_unitario: producto.precio_venta || producto.precio || 0,
        subtotal: producto.precio_venta || producto.precio || 0
      });
    }
    this.searchControl.setValue('');
    this.filteredProducts = [];
  }

  updateQuantity(item: ItemVenta, delta: number) {
    const productoId = item.producto_id as string;
    const product = this.productos.find(p => p.id === productoId);
    if (product) {
      const newQty = item.cantidad + delta;
      const stock = product.stock || 999;
      if (newQty > 0 && newQty <= stock) {
        item.cantidad = newQty;
        item.subtotal = newQty * item.precio_unitario;
      }
    }
  }

  removeFromCart(item: ItemVenta) {
    this.cart = this.cart.filter(i => i !== item);
  }

  get subtotal() {
    return this.cart.reduce((sum, item) => sum + item.subtotal, 0);
  }

  get iva() {
    return this.subtotal * 0.13;
  }

  get total() {
    return this.subtotal + this.iva;
  }

  finalizarVenta() {
    if (this.cart.length === 0) {
      this.snackBar.open('Carrito vacío', 'Cerrar', { duration: 2000 });
      return;
    }

    const venta = {
      almacen_id: this.selectedAlmacen,
      cliente_id: this.selectedCliente?.id || undefined,
      total: this.totalVenta,
      metodo_pago: this.metodoPago,
      detalles: this.cart
    };

    this.ventasService.createVenta(venta as any).subscribe({
      next: () => {
        this.snackBar.open('Venta registrada con éxito', 'Cerrar', { duration: 3000 });
        this.cart = [];
      },
      error: (err) => {
        this.snackBar.open(getErrorMessage(err, 'Error al registrar venta'), 'Cerrar', { duration: 3000 });
      }
    });
  }

  private productos: Producto[] = [];
}
