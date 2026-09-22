import { TestBed } from '@angular/core/testing';
import { of, Subject } from 'rxjs';

import { CatalogoSuperadmin } from './catalogo-superadmin';
import { CatalogoProductoGlobal, SuperadminService } from '../../services/superadmin.service';
import { MatSnackBar } from '@angular/material/snack-bar';
import { MatDialog } from '@angular/material/dialog';

function row(over: Partial<CatalogoProductoGlobal> = {}): CatalogoProductoGlobal {
  return {
    id: over.id || 'c1', codigo: over.codigo ?? 'TAL-001', nombre: over.nombre || 'Taladro', marca: over.marca ?? 'Bosch',
    descripcion: over.descripcion ?? null, codigo_barras_global: over.codigo_barras_global ?? '779',
    imagen_url: over.imagen_url ?? null, estado: over.estado || 'pendiente',
    esta_activo: over.esta_activo ?? true, total_vinculos: over.total_vinculos ?? 0,
    fusionado_en_id: over.fusionado_en_id ?? null,
    proveedor_global_id: over.proveedor_global_id ?? null,
    proveedor_global_nombre: over.proveedor_global_nombre ?? null,
  };
}

describe('CatalogoSuperadmin', () => {
  /* eslint-disable @typescript-eslint/no-explicit-any */
  let service: any;
  let snack: { open: ReturnType<typeof vi.fn> };
  let dialog: { open: ReturnType<typeof vi.fn> };
  let component: CatalogoSuperadmin;

  function build() {
    TestBed.configureTestingModule({
      imports: [CatalogoSuperadmin],
      providers: [
        { provide: SuperadminService, useValue: service },
        { provide: MatSnackBar, useValue: snack },
        { provide: MatDialog, useValue: dialog },
      ],
    });
    component = TestBed.createComponent(CatalogoSuperadmin).componentInstance;
  }

  beforeEach(() => {
    service = {
      getCatalogoProductos: vi.fn(() => of({ items: [row({ id: 'c1' }), row({ id: 'c2', nombre: 'Sierra' })], total: 2 })),
      createCatalogoProducto: vi.fn(() => of(row({ id: 'nuevo' }))),
      updateCatalogoProducto: vi.fn(() => of(row({ id: 'c1' }))),
      uploadCatalogoImagen: vi.fn(() => of({ imagen_url: '/static/productos/x.webp' })),
      descargarPlantillaCatalogo: vi.fn(() => of(new Blob())),
      importarCatalogo: vi.fn(() => of({ creados: 2, actualizados: 1, total_errores: 0, errores: [] })),
      fusionarCatalogoProductos: vi.fn(() => of({ fusionados: 3 })),
      getCategoriasGlobales: vi.fn(() => of({ items: [], total: 0 })),
      getTodasCategoriasGlobales: vi.fn(() => of([])),
      getProveedoresGlobales: vi.fn(() => of([])),
    };
    snack = { open: vi.fn() };
    dialog = { open: vi.fn() };
    build();
  });

  it('carga la página de productos (incluirInactivos=true) y la lista para fusión (incluirInactivos=false) en ngOnInit', () => {
    component.ngOnInit();
    // Dos llamadas: la tabla paginada y la lista aparte para "Conciliar duplicados".
    expect(service.getCatalogoProductos).toHaveBeenCalledTimes(2);
    expect(service.getCatalogoProductos).toHaveBeenCalledWith(expect.objectContaining({ skip: 0, limit: 100, incluirInactivos: true }));
    expect(service.getCatalogoProductos).toHaveBeenCalledWith(expect.objectContaining({ limit: 500, incluirInactivos: false }));
    expect(component.catalogo.length).toBe(2);
    expect(component.catalogoTotal).toBe(2);
    expect(component.loading).toBe(false);
  });

  it('guardar() en alta llama createCatalogoProducto y refresca', () => {
    component.ngOnInit();
    service.getCatalogoProductos.mockClear();

    component.form = { codigo: '  cep-001  ', nombre: '  Cepillo  ', marca: 'M', estado: 'pendiente', imagen_url: '' };
    component.guardar();

    expect(service.createCatalogoProducto).toHaveBeenCalled();
    expect(service.createCatalogoProducto.mock.calls[0][0].codigo).toBe('CEP-001');
    expect(service.createCatalogoProducto.mock.calls[0][0].nombre).toBe('Cepillo');
    expect(service.updateCatalogoProducto).not.toHaveBeenCalled();
    expect(service.getCatalogoProductos).toHaveBeenCalledTimes(2);
    expect(component.editando).toBeNull();
  });

  it('guardar() en edición llama updateCatalogoProducto con el id', () => {
    component.editar(row({ id: 'c1', nombre: 'Taladro' }));
    component.form.nombre = 'Taladro percutor';
    component.guardar();

    expect(service.updateCatalogoProducto).toHaveBeenCalledWith('c1', expect.objectContaining({ nombre: 'Taladro percutor' }));
    expect(service.createCatalogoProducto).not.toHaveBeenCalled();
  });

  it('guardar() sin código o sin nombre no llama al backend', () => {
    component.form = { codigo: '', nombre: 'Cepillo', estado: 'pendiente' };
    component.guardar();
    component.form = { codigo: 'CEP-001', nombre: '   ', estado: 'pendiente' };
    component.guardar();
    expect(service.createCatalogoProducto).not.toHaveBeenCalled();
    expect(service.updateCatalogoProducto).not.toHaveBeenCalled();
    expect(component.busy).toBe(false);
  });

  it('guardar() convierte imagen data: en null antes de enviar', () => {
    component.form = { codigo: 'X-001', nombre: 'X', estado: 'pendiente', imagen_url: 'data:image/png;base64,AAAA' };
    component.guardar();
    expect(service.createCatalogoProducto.mock.calls[0][0].imagen_url).toBeNull();
  });

  it('fusionar() no hace nada si origen y destino coinciden o faltan', () => {
    component.fusion = { origen: 'c1', destino: 'c1' };
    component.fusionar();
    expect(service.fusionarCatalogoProductos).not.toHaveBeenCalled();

    component.fusion = { origen: '', destino: 'c2' };
    component.fusionar();
    expect(service.fusionarCatalogoProductos).not.toHaveBeenCalled();
  });

  it('fusionar() válido llama al servicio y limpia la selección', () => {
    component.ngOnInit();
    service.getCatalogoProductos.mockClear();

    component.fusion = { origen: 'c1', destino: 'c2' };
    component.fusionar();

    expect(service.fusionarCatalogoProductos).toHaveBeenCalledWith('c1', 'c2');
    expect(component.fusion).toEqual({ origen: '', destino: '' });
    expect(service.getCatalogoProductos).toHaveBeenCalledTimes(2);
  });

  it('importar() sube el archivo elegido y refresca', () => {
    component.ngOnInit();
    service.getCatalogoProductos.mockClear();

    const file = new File(['x'], 'catalogo.xlsx');
    const event = { target: { files: [file], value: 'catalogo.xlsx' } } as unknown as Event;
    component.importar(event);

    expect(service.importarCatalogo).toHaveBeenCalledWith(file);
    expect(service.getCatalogoProductos).toHaveBeenCalledTimes(2);
  });

  it('escanearCodigo() vuelca el código escaneado al formulario', () => {
    const closed = new Subject<string>();
    dialog.open.mockReturnValue({ afterClosed: () => closed.asObservable() } as any);
    component.escanearCodigo();
    closed.next('  7501234567890  ');
    expect(component.form.codigo_barras_global).toBe('7501234567890');
  });

  it('selecciona una imagen existente desde la biblioteca sin preparar otra carga', () => {
    dialog.open.mockReturnValue({ afterClosed: () => of('/static/productos/img-compartida.webp') } as any);
    component.imagenPendiente = new File(['x'], 'nueva.png', { type: 'image/png' });

    component.abrirBibliotecaImagenes();

    expect(component.form.imagen_url).toBe('/static/productos/img-compartida.webp');
    expect(component.imagenPendiente).toBeNull();
  });

  it('activos refleja la lista cargada aparte para el selector de fusión', () => {
    component.activosParaFusion = [row({ id: 'a', estado: 'verificado' })];
    expect(component.activos.map(x => x.id)).toEqual(['a']);
  });
});
