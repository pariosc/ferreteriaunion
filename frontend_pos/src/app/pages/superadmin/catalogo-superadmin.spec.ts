// @vitest-environment jsdom
import { of, Subject } from 'rxjs';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import '@angular/compiler';

import { CatalogoSuperadmin } from './catalogo-superadmin';
import { CategoriaGlobal, CatalogoProductoGlobal, ProveedorGlobal } from '../../services/superadmin.service';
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

function category(over: Partial<CategoriaGlobal> = {}): CategoriaGlobal {
  return {
    id: over.id || 'cat-1', codigo: over.codigo || 'HERRAMIENTAS', nombre: over.nombre || 'Herramientas',
    padre_id: over.padre_id ?? null, nivel: over.nivel ?? 0, esta_activa: over.esta_activa ?? true,
    orden_visual: over.orden_visual ?? 0, color_pastel: over.color_pastel ?? null,
  };
}

function supplier(over: Partial<ProveedorGlobal> = {}): ProveedorGlobal {
  return { id: over.id || 'prov-1', codigo: over.codigo || 'PROV-001', nombre: over.nombre || 'Distribuidora', esta_activo: over.esta_activo ?? true };
}

describe('CatalogoSuperadmin', () => {
  /* eslint-disable @typescript-eslint/no-explicit-any */
  let service: any;
  let snack: { open: ReturnType<typeof vi.fn> };
  let dialog: { open: ReturnType<typeof vi.fn> };
  let component: CatalogoSuperadmin;

  function build() {
    component = new CatalogoSuperadmin(
      service,
      snack as unknown as MatSnackBar,
      dialog as unknown as MatDialog,
    );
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
      createCategoriaGlobal: vi.fn(() => of(category())),
      updateCategoriaGlobal: vi.fn((_id: string, data: Partial<CategoriaGlobal>) => of(category(data))),
      deleteCategoriaGlobal: vi.fn(() => of(undefined)),
      getProveedoresGlobales: vi.fn(() => of([])),
      createProveedorGlobal: vi.fn((data: Partial<ProveedorGlobal>) => of(supplier(data))),
      updateProveedorGlobal: vi.fn((id: string, data: Partial<ProveedorGlobal>) => of(supplier({ ...data, id }))),
      deleteProveedorGlobal: vi.fn(() => of(undefined)),
    };
    snack = { open: vi.fn() };
    dialog = { open: vi.fn() };
    build();
  });

  afterEach(() => vi.unstubAllGlobals());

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

  it('permite editar nombre y categoría padre conservando referencias y código interno', () => {
    const root = category({ id: 'root', nombre: 'Ferretería' });
    const child = category({ id: 'child', nombre: 'Herramientas', padre_id: 'root', nivel: 1 });
    component.categoriasGlobales = [root];

    component.editarCategoriaGlobal(child);

    expect(component.categoriaEnEdicionId).toBe('child');
    expect(component.categoriaForm).toEqual({
      nombre: 'Herramientas', padre_id: 'root', orden_visual: 0, color_pastel: null,
    });
    expect(component.categoriasGlobalesRaiz.map(cat => cat.id)).toEqual(['root']);

    component.categoriaForm.nombre = 'Herramientas manuales';
    component.guardarCategoriaGlobal();

    expect(service.updateCategoriaGlobal).toHaveBeenCalledWith('child', expect.objectContaining({
      nombre: 'Herramientas manuales', padre_id: 'root',
    }));
    expect(service.createCategoriaGlobal).not.toHaveBeenCalled();
    expect(component.categoriaEnEdicionId).toBeNull();
  });

  it('elimina una categoría solo después de confirmar y refresca las listas', () => {
    vi.stubGlobal('window', { confirm: vi.fn(() => true) });
    const cat = category({ id: 'cat-unused', nombre: 'Categoría equivocada' });

    component.eliminarCategoriaGlobal(cat);

    expect(service.deleteCategoriaGlobal).toHaveBeenCalledWith('cat-unused');
    expect(service.getCategoriasGlobales).toHaveBeenCalled();
    expect(service.getTodasCategoriasGlobales).toHaveBeenCalledWith(true);
  });

  it('no elimina una categoría si se cancela la confirmación', () => {
    vi.stubGlobal('window', { confirm: vi.fn(() => false) });

    component.eliminarCategoriaGlobal(category());

    expect(service.deleteCategoriaGlobal).not.toHaveBeenCalled();
  });

  it('permite editar el nombre del proveedor referencial y conserva su código', () => {
    const original = supplier({ id: 'prov-edit', nombre: 'Nombre incorrecto', codigo: 'DIST-01' });
    component.proveedoresGlobales = [original];
    component.editarProveedorGlobal(original);
    component.proveedorGlobalForm.nombre = 'Nombre corregido';

    component.guardarProveedorGlobal();

    expect(service.updateProveedorGlobal).toHaveBeenCalledWith('prov-edit', { nombre: 'Nombre corregido' });
    expect(service.createProveedorGlobal).not.toHaveBeenCalled();
    expect(component.proveedoresGlobales).toEqual([expect.objectContaining({ id: 'prov-edit', nombre: 'Nombre corregido', codigo: 'PROV-001' })]);
    expect(component.proveedorGlobalEnEdicionId).toBeNull();
    expect(snack.open).toHaveBeenCalledWith('Proveedor referencial actualizado', 'Cerrar', expect.any(Object));
  });

  it('elimina proveedor referencial solo tras confirmar', () => {
    vi.stubGlobal('window', { confirm: vi.fn(() => true) });
    component.proveedoresGlobales = [supplier({ id: 'prov-delete' }), supplier({ id: 'prov-keep', nombre: 'Otro' })];

    component.eliminarProveedorGlobal(component.proveedoresGlobales[0]);

    expect(service.deleteProveedorGlobal).toHaveBeenCalledWith('prov-delete');
    expect(component.proveedoresGlobales.map(prov => prov.id)).toEqual(['prov-keep']);
  });

  it('no elimina proveedor referencial si se cancela la confirmación', () => {
    vi.stubGlobal('window', { confirm: vi.fn(() => false) });

    component.eliminarProveedorGlobal(supplier());

    expect(service.deleteProveedorGlobal).not.toHaveBeenCalled();
  });
});
