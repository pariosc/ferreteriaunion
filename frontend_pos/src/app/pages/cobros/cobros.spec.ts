import { ComponentFixture, TestBed } from '@angular/core/testing';
import { MatSnackBar } from '@angular/material/snack-bar';
import { provideRouter } from '@angular/router';
import { EMPTY, of } from 'rxjs';

import { Cobros } from './cobros';
import { CajeroService, CobroHistorico, OrdenCobro } from '../../services/cajero.service';
import { AuthService } from '../../services/auth.service';
import { SucursalContextService } from '../../services/sucursal-context.service';
import { WebSocketService } from '../../services/websocket.service';

const venta: CobroHistorico = {
  id: 'venta-1', numero_nota: 123, codigo_cobro: '100001',
  creado_en: '2026-09-21T12:00:00-04:00', vendedor_nombre: 'Ana',
  cajero_nombre: 'Luis', cliente_nombre: 'Cliente', metodo_pago: 'qr',
  total: 20, anulada: true, pagos: [{ metodo_pago: 'qr', monto: 20 }],
};

describe('Cobros: historial', () => {
  let fixture: ComponentFixture<Cobros>;
  let service: {
    pendientes: ReturnType<typeof vi.fn>;
    cobradas: ReturnType<typeof vi.fn>;
    historial: ReturnType<typeof vi.fn>;
    tomar: ReturnType<typeof vi.fn>;
    liberar: ReturnType<typeof vi.fn>;
    cobrar: ReturnType<typeof vi.fn>;
    rechazar: ReturnType<typeof vi.fn>;
  };

  beforeEach(() => {
    service = {
      pendientes: vi.fn(() => of([])),
      cobradas: vi.fn(() => of([])),
      historial: vi.fn(() => of({ total: 25, items: [venta] })),
      tomar: vi.fn((orden: OrdenCobro) => of({ ...orden, estado: 'en_cobro' })),
      liberar: vi.fn(() => of({})),
      cobrar: vi.fn(() => of({ numero_nota: 456 })),
      rechazar: vi.fn(() => of({})),
    };
    TestBed.configureTestingModule({
      imports: [Cobros],
      providers: [
        provideRouter([]),
        { provide: CajeroService, useValue: service },
        { provide: SucursalContextService, useValue: {
          id: 'sucursal-1', nombre: 'Central', sucursal$: EMPTY,
        } },
        { provide: AuthService, useValue: {
          isAdmin: () => true, isSuperadmin: () => false,
        } },
        { provide: WebSocketService, useValue: {
          connect: vi.fn(), on: () => EMPTY,
        } },
        { provide: MatSnackBar, useValue: { open: vi.fn() } },
      ],
    });
    fixture = TestBed.createComponent(Cobros);
    fixture.detectChanges();
  });

  afterEach(() => fixture.destroy());

  it('permite consultar el histórico aunque la caja esté cerrada', () => {
    fixture.componentInstance.cajaRequerida.set(true);
    fixture.componentInstance.cambiarVista('historial');
    fixture.detectChanges();

    expect(service.historial).toHaveBeenCalledWith(expect.objectContaining({
      sucursal_id: 'sucursal-1', skip: 0, limit: 20,
    }));
    expect(fixture.nativeElement.textContent).toContain('Historial por fecha');
    expect(fixture.nativeElement.textContent).not.toContain('Debe abrir su caja');
  });

  it('envía filtros y paginación al backend', () => {
    const component = fixture.componentInstance;
    component.cambiarVista('historial');
    component.fechaInicio = '2026-09-01';
    component.fechaFin = '2026-09-21';
    component.metodoHistorico = 'qr';
    component.busquedaHistorico = '100001';
    component.consultarHistorial();
    expect(service.historial).toHaveBeenLastCalledWith(expect.objectContaining({
      fecha_inicio: '2026-09-01', fecha_fin: '2026-09-21',
      metodo_pago: 'qr', search: '100001', skip: 0,
    }));

    component.moverPaginaHistorico(1);
    expect(service.historial).toHaveBeenLastCalledWith(expect.objectContaining({ skip: 20 }));
  });

  it('muestra número corto, código, cajero y estado anulado', () => {
    fixture.componentInstance.cambiarVista('historial');
    fixture.detectChanges();
    const contenido = fixture.nativeElement.textContent;
    expect(contenido).toContain('NV 123');
    expect(contenido).toContain('Caja 100001');
    expect(contenido).toContain('Luis');
    expect(contenido).toContain('Anulada');
  });

  it('inicia con un medio que cubre el total y requiere referencia en pagos digitales', () => {
    const component = fixture.componentInstance;
    const orden = crearOrdenCobro();
    component.seleccionada.set(orden);
    component.pagos = [{ id: 1, metodo_pago: 'efectivo', monto: orden.total }];
    component.montoRecibidoEfectivo = orden.total;

    component.seleccionarMetodoPago('qr');
    expect(component.pagos).toHaveLength(1);
    expect(component.pagos[0]).toMatchObject({ metodo_pago: 'qr', monto: orden.total });
    expect(component.puedeConfirmarCobro()).toBe(false);
    component.pagos[0].referencia = '  TX-123  ';
    expect(component.puedeConfirmarCobro()).toBe(true);
  });

  it('agrega al pago mixto el saldo pendiente y registra cambio de efectivo', () => {
    const component = fixture.componentInstance;
    const orden = crearOrdenCobro(100);
    component.seleccionada.set(orden);
    component.pagos = [{ id: 1, metodo_pago: 'efectivo', monto: 100 }];
    component.montoRecibidoEfectivo = 100;

    component.activarModoDividido();
    component.actualizarMontoPago(1, 65);
    component.seleccionarMetodoPago('qr');
    component.pagos[1].referencia = ' QR-REF ';
    component.actualizarRecibidoEfectivo(70);
    expect(component.pagos[1].monto).toBe(35);
    expect(component.cambio()).toBe(5);
    expect(component.puedeConfirmarCobro()).toBe(true);

    component.cobrar();
    expect(service.cobrar).toHaveBeenCalledWith(orden, [
      { metodo_pago: 'efectivo', monto: 65, monto_recibido: 70, referencia: undefined },
      { metodo_pago: 'qr', monto: 35, referencia: 'QR-REF' },
    ]);
  });
});

function crearOrdenCobro(total = 80): OrdenCobro {
  return {
    id: 'orden-1', codigo_cobro: '100001', estado: 'en_cobro', version: 1,
    sucursal_id: 'sucursal-1', almacen_id: 'almacen-1', vendedor_id: 'vendedor-1',
    total_bruto: total, descuento: 0, descuento_tipo: 'monto', total, items: [],
  };
}
