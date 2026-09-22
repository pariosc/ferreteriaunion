import { ComponentFixture, TestBed } from '@angular/core/testing';
import { HttpClient } from '@angular/common/http';
import { MatDialog } from '@angular/material/dialog';
import { MatSnackBar } from '@angular/material/snack-bar';
import { EMPTY, of, Subject } from 'rxjs';

import { InteradminTransferencias } from './interadmin-transferencias';
import { InteradminService, StockAjenoItem } from '../../services/interadmin.service';
import { InventarioService } from '../../services/inventario.service';
import { WebSocketService } from '../../services/websocket.service';

function stock(overrides: Partial<StockAjenoItem> = {}): StockAjenoItem {
  return {
    producto_id: 'p1', producto_nombre: 'Válvula de agua', producto_codigo: 'VAL-01',
    categoria_nombre: 'Plomería', unidad: 'unidad', almacen_id: 'a1',
    almacen_nombre: 'Central', sucursal_nombre: 'La Paz',
    stock_fisico: 10, reservado: 2, disponible: 8,
    ...overrides,
  };
}

describe('Interadmins: ver stock de otra cuenta', () => {
  let fixture: ComponentFixture<InteradminTransferencias>;
  let component: InteradminTransferencias;
  let interadmin: { getStockCuenta: ReturnType<typeof vi.fn>; getCuentasDisponibles: ReturnType<typeof vi.fn>; getTransferencias: ReturnType<typeof vi.fn> };

  beforeEach(() => {
    interadmin = {
      getStockCuenta: vi.fn(() => of([])),
      getCuentasDisponibles: vi.fn(() => of([{ id: 'cuenta-1', nombre: 'Otra cuenta' }])),
      getTransferencias: vi.fn(() => of([])),
    };
    TestBed.configureTestingModule({
      imports: [InteradminTransferencias],
      providers: [
        { provide: InteradminService, useValue: interadmin },
        { provide: InventarioService, useValue: { getAlmacenes: () => of([]) } },
        { provide: HttpClient, useValue: {} },
        { provide: MatSnackBar, useValue: { open: vi.fn() } },
        { provide: MatDialog, useValue: { open: vi.fn() } },
        { provide: WebSocketService, useValue: { on: () => EMPTY } },
      ],
    });
    fixture = TestBed.createComponent(InteradminTransferencias);
    component = fixture.componentInstance;
  });

  afterEach(() => fixture.destroy());

  it('combina búsqueda sin acentos, categoría, almacén y disponibilidad', () => {
    component.stockAjeno = [
      stock(),
      stock({ producto_id: 'p2', producto_nombre: 'Martillo', producto_codigo: 'MAR-01',
        categoria_nombre: 'Herramientas', almacen_id: 'a2', reservado: 10, disponible: 0 }),
      stock({ producto_id: 'p3', producto_nombre: 'Válvula pequeña', producto_codigo: 'VAL-02',
        almacen_id: 'a3', almacen_nombre: 'Norte', reservado: 0, disponible: 5 }),
    ];
    component.stockBusqueda = 'valvula';
    component.stockCategoriaFiltro = 'Plomería';
    component.stockAlmacenFiltro = 'a1';
    component.stockDisponibilidadFiltro = 'reservado';
    component.aplicarFiltrosStockAjeno();
    expect(component.stockAjenoFiltrado.map(row => row.producto_codigo)).toEqual(['VAL-01']);

    component.stockBusqueda = '';
    component.stockCategoriaFiltro = '';
    component.stockAlmacenFiltro = '';
    component.stockDisponibilidadFiltro = 'sin-disponible';
    component.aplicarFiltrosStockAjeno();
    expect(component.stockAjenoFiltrado.map(row => row.producto_codigo)).toEqual(['MAR-01']);
  });

  it('pagina resultados y vuelve a la primera página al filtrar', () => {
    component.stockAjeno = Array.from({ length: 30 }, (_, i) => stock({
      producto_id: `p${i}`, producto_codigo: `P-${i}`,
      producto_nombre: `Producto ${String(i).padStart(2, '0')}`,
    }));
    component.aplicarFiltrosStockAjeno();
    expect(component.stockAjenoPagina.length).toBe(25);
    component.moverPaginaStockAjeno(1);
    expect(component.stockAjenoPagina.length).toBe(5);

    component.stockBusqueda = 'Producto 29';
    component.aplicarFiltrosStockAjeno();
    expect(component.stockPagina).toBe(0);
    expect(component.stockAjenoPagina.map(row => row.producto_codigo)).toEqual(['P-29']);
  });

  it('ignora una respuesta anterior al cambiar rápidamente de cuenta', () => {
    const primera = new Subject<StockAjenoItem[]>();
    const segunda = new Subject<StockAjenoItem[]>();
    interadmin.getStockCuenta.mockReturnValueOnce(primera).mockReturnValueOnce(segunda);

    component.stockAjenoCuentaId = 'cuenta-1';
    component.cargarStockAjenoCuenta(true);
    component.stockAjenoCuentaId = 'cuenta-2';
    component.cargarStockAjenoCuenta(true);
    primera.next([stock({ producto_codigo: 'ANTIGUO' })]);
    segunda.next([stock({ producto_codigo: 'ACTUAL' })]);

    expect(component.stockAjenoFiltrado.map(row => row.producto_codigo)).toEqual(['ACTUAL']);
    expect(component.loadingStockAjeno).toBe(false);
  });

  it('muestra los controles y el estado filtrado en la vista', () => {
    component.view = 'stock-ajeno';
    component.stockAjenoCuentaId = 'cuenta-1';
    interadmin.getStockCuenta.mockReturnValue(of([stock()]));
    fixture.detectChanges();
    component.cargarStockAjenoCuenta();
    fixture.detectChanges();

    const contenido = fixture.nativeElement.textContent;
    expect(contenido).toContain('Explorar inventario');
    expect(contenido).toContain('Válvula de agua');
    expect(contenido).toContain('Disponibilidad');
    expect(contenido).toContain('8');
  });
});
