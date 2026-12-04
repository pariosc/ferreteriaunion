import { Injectable } from '@angular/core';
import { HttpClient, HttpParams } from '@angular/common/http';
import { Observable, of } from 'rxjs';
import { map, tap } from 'rxjs/operators';

export interface CuentaAdminResumen {
  id: string;
  nombre: string;
  codigo: string;
  esta_activo: boolean;
  creado_en?: string;
  usuarios: number;
  sucursales: number;
  almacenes: number;
  dueno?: DuenoCuenta | null;
}

export interface DuenoCuenta {
  id: string;
  nombre_usuario: string;
  nombre_completo?: string | null;
  correo: string;
  telefono?: string | null;
  esta_activo: boolean;
  debe_cambiar_password: boolean;
}

export interface DuenoCuentaCreate {
  nombre_usuario: string;
  nombre_completo: string;
  correo: string;
  telefono?: string;
}

export interface CuentaAdminConDuenoCreate {
  nombre: string;
  codigo: string;
  esta_activo: boolean;
  dueno: DuenoCuentaCreate;
  clave_propietario?: string;
}

export interface EstadoLicencia {
  max_cuentas: number;
  cuentas_registradas: number;
  requiere_clave: boolean;
  clave_configurada: boolean;
}

export interface CuentaAdminConDuenoResponse {
  cuenta: CuentaAdminResumen;
  dueno: DuenoCuenta;
  temp_password: string;
}

export interface SesionUsuario {
  id: string;
  usuario_id: string;
  nombre_usuario: string;
  ip_origen: string;
  agente_usuario: string;
  ultima_actividad: string;
  is_active: boolean;
}

export interface Dispositivo {
  id: string;
  nombre: string;
  tipo: 'desktop' | 'mobile' | 'tablet' | 'unknown';
  ultima_actividad: string;
  ip: string;
  usuario: string;
}

export interface ConfiguracionSeguridad {
  whitelist_habilitada: boolean;
  whitelist_ips: string[];
  ip_detectada?: string;
  '2fa_requerido': boolean;
  politica_password: {
    min_longitud: number;
    requerir_mayusculas: boolean;
    requerir_numeros: boolean;
    requerir_especiales: boolean;
  };
  sesion_max_duracion: number;
}

export interface CatalogoProductoGlobal {
  id: string;
  codigo?: string | null;
  nombre: string;
  marca?: string | null;
  proveedor_global_id?: string | null;
  proveedor_global_nombre?: string | null;
  descripcion?: string | null;
  codigo_barras_global?: string | null;
  imagen_url?: string | null;
  estado: 'pendiente' | 'verificado' | 'inactivo';
  esta_activo: boolean;
  total_vinculos: number;
  fusionado_en_id?: string | null;
  categoria_global_id?: string | null;
  categoria_global_nombre?: string | null;
  categoria_global_padre_id?: string | null;
  categoria_global_padre_nombre?: string | null;
}

export interface CategoriaGlobal {
  id: string;
  codigo: string;
  nombre: string;
  padre_id?: string | null;
  nivel: number;
  esta_activa: boolean;
  orden_visual: number;
  color_pastel?: string | null;
}

export interface ProveedorGlobal {
  id: string;
  codigo: string;
  nombre: string;
  esta_activo: boolean;
}

@Injectable({ providedIn: 'root' })
export class SuperadminService {
  private apiUrl = '/superadmin';
  private inicioCache: any | null = null;
  private cuentasCache: CuentaAdminResumen[] | null = null;
  private asignacionesCache: any[] | null = null;

  constructor(private http: HttpClient) {}

  getInicio(): Observable<any> {
    if (this.inicioCache) return of(this.inicioCache);
    return this.http.get<any>(`${this.apiUrl}/inicio`).pipe(
      map(response => response?.data || response),
      tap(response => this.inicioCache = response)
    );
  }

  getCuentasAdmin(): Observable<CuentaAdminResumen[]> {
    if (this.cuentasCache) return of(this.cuentasCache);
    return this.http.get<CuentaAdminResumen[] | { cuentas?: CuentaAdminResumen[]; items?: CuentaAdminResumen[] }>(`${this.apiUrl}/cuentas-admin`).pipe(
      map(response => Array.isArray(response) ? response : response.cuentas || response.items || []),
      tap(response => this.cuentasCache = response)
    );
  }

  getLicencia(): Observable<EstadoLicencia> {
    return this.http.get<EstadoLicencia>(`${this.apiUrl}/licencia`);
  }

  createCuentaAdmin(data: { nombre: string; codigo: string; esta_activo: boolean; clave_propietario?: string }): Observable<CuentaAdminResumen> {
    return this.http.post<CuentaAdminResumen>(`${this.apiUrl}/cuentas-admin`, data).pipe(tap(() => this.clearOverviewCache()));
  }

  createCuentaAdminConDueno(data: CuentaAdminConDuenoCreate): Observable<CuentaAdminConDuenoResponse> {
    return this.http.post<CuentaAdminConDuenoResponse>(`${this.apiUrl}/cuentas-admin/con-dueno`, data).pipe(
      tap(() => this.clearOverviewCache())
    );
  }

  createDuenoCuenta(cuentaId: string, data: DuenoCuentaCreate): Observable<{ cuenta_id: string; dueno: DuenoCuenta; temp_password: string }> {
    return this.http.post<{ cuenta_id: string; dueno: DuenoCuenta; temp_password: string }>(`${this.apiUrl}/cuentas-admin/${cuentaId}/dueno`, data).pipe(
      tap(() => this.clearOverviewCache())
    );
  }

  updateDuenoCuenta(cuentaId: string, data: Partial<DuenoCuentaCreate>): Observable<DuenoCuenta> {
    return this.http.put<DuenoCuenta>(`${this.apiUrl}/cuentas-admin/${cuentaId}/dueno`, data).pipe(
      tap(() => this.clearOverviewCache())
    );
  }

  updateCuentaAdmin(id: string, data: Partial<{ nombre: string; codigo: string; esta_activo: boolean }>): Observable<CuentaAdminResumen> {
    return this.http.put<CuentaAdminResumen>(`${this.apiUrl}/cuentas-admin/${id}`, data).pipe(tap(() => this.clearOverviewCache()));
  }

  getCatalogoProductos(opts: {
    skip?: number;
    limit?: number;
    q?: string;
    categoriaGlobalId?: string | null;
    proveedorGlobalId?: string | null;
    incluirInactivos?: boolean;
  } = {}): Observable<{ items: CatalogoProductoGlobal[]; total: number }> {
    let params = new HttpParams()
      .set('skip', String(opts.skip ?? 0))
      .set('limit', String(opts.limit ?? 100))
      .set('incluir_inactivos', String(opts.incluirInactivos ?? true));
    if (opts.q?.trim()) params = params.set('q', opts.q.trim());
    if (opts.categoriaGlobalId) params = params.set('categoria_global_id', opts.categoriaGlobalId);
    if (opts.proveedorGlobalId) params = params.set('proveedor_global_id', opts.proveedorGlobalId);
    return this.http.get<{ items: CatalogoProductoGlobal[]; total: number }>('/catalog/productos', { params });
  }

  createCatalogoProducto(data: Partial<CatalogoProductoGlobal>): Observable<CatalogoProductoGlobal> {
    return this.http.post<CatalogoProductoGlobal>('/catalog/productos', data);
  }

  updateCatalogoProducto(id: string, data: Partial<CatalogoProductoGlobal>): Observable<CatalogoProductoGlobal> {
    return this.http.put<CatalogoProductoGlobal>(`/catalog/productos/${id}`, data);
  }
  uploadCatalogoImagen(id: string, file: File): Observable<{ imagen_url: string }> {
    const form = new FormData(); form.append('file', file);
    return this.http.post<{ imagen_url: string }>(`/catalog/productos/${id}/imagen`, form);
  }
  descargarPlantillaCatalogo(): Observable<Blob> {
    return this.http.get('/catalog/productos/plantilla', { responseType: 'blob' });
  }
  importarCatalogo(file: File): Observable<{ creados: number; actualizados: number; total_errores: number; errores: string[] }> {
    const form = new FormData(); form.append('file', file);
    return this.http.post<any>('/catalog/productos/importar', form);
  }

  getCategoriasGlobales(opts: { skip?: number; limit?: number; q?: string; incluirInactivas?: boolean } = {}): Observable<{ items: CategoriaGlobal[]; total: number }> {
    let params = new HttpParams()
      .set('skip', String(opts.skip ?? 0))
      .set('limit', String(opts.limit ?? 100))
      .set('incluir_inactivas', String(opts.incluirInactivas ?? false));
    if (opts.q?.trim()) params = params.set('q', opts.q.trim());
    return this.http.get<{ items: CategoriaGlobal[]; total: number }>('/catalog/categorias-globales', { params });
  }

  getTodasCategoriasGlobales(incluirInactivas = false): Observable<CategoriaGlobal[]> {
    return this.getCategoriasGlobales({ limit: 500, incluirInactivas }).pipe(map(r => r.items));
  }

  createCategoriaGlobal(data: Partial<CategoriaGlobal>): Observable<CategoriaGlobal> {
    return this.http.post<CategoriaGlobal>('/catalog/categorias-globales', data);
  }

  updateCategoriaGlobal(id: string, data: Partial<CategoriaGlobal>): Observable<CategoriaGlobal> {
    return this.http.put<CategoriaGlobal>(`/catalog/categorias-globales/${id}`, data);
  }

  deleteCategoriaGlobal(id: string): Observable<void> {
    return this.http.delete<void>(`/catalog/categorias-globales/${id}`);
  }

  descargarPlantillaCategoriasGlobales(): Observable<Blob> {
    return this.http.get('/catalog/categorias-globales/plantilla', { responseType: 'blob' });
  }

  exportarCategoriasGlobales(): Observable<Blob> {
    return this.http.get('/catalog/categorias-globales/exportar', { responseType: 'blob' });
  }

  exportarCatalogoProductos(): Observable<Blob> {
    return this.http.get('/catalog/productos/exportar', { responseType: 'blob' });
  }

  importarCategoriasGlobales(file: File): Observable<{ creadas: number; actualizadas: number; total_errores: number; errores: string[] }> {
    const form = new FormData(); form.append('file', file);
    return this.http.post<any>('/catalog/categorias-globales/importar', form);
  }

  sincronizarCategoriasGlobales(data: { cuenta_admin_id?: string | null; solo_sin_clasificar?: boolean; aplicar?: boolean } = {}): Observable<{ revisados: number; asignados: number; categorias_locales_creadas: number; excepciones: number; sin_clasificacion: number; conflictos: string[] }> {
    return this.http.post<any>('/catalog/categorias-globales/sincronizar', { solo_sin_clasificar: true, aplicar: true, ...data });
  }

  getProveedoresGlobales(incluirInactivos = false): Observable<ProveedorGlobal[]> {
    return this.http.get<ProveedorGlobal[]>('/catalog/proveedores-globales', { params: { incluir_inactivos: incluirInactivos } });
  }

  createProveedorGlobal(data: Partial<ProveedorGlobal>): Observable<ProveedorGlobal> {
    return this.http.post<ProveedorGlobal>('/catalog/proveedores-globales', data);
  }

  updateProveedorGlobal(id: string, data: Partial<ProveedorGlobal>): Observable<ProveedorGlobal> {
    return this.http.put<ProveedorGlobal>(`/catalog/proveedores-globales/${id}`, data);
  }

  deleteProveedorGlobal(id: string): Observable<void> {
    return this.http.delete<void>(`/catalog/proveedores-globales/${id}`);
  }

  descargarPlantillaProveedoresGlobales(): Observable<Blob> {
    return this.http.get('/catalog/proveedores-globales/plantilla', { responseType: 'blob' });
  }

  exportarProveedoresGlobales(): Observable<Blob> {
    return this.http.get('/catalog/proveedores-globales/exportar', { responseType: 'blob' });
  }

  importarProveedoresGlobales(file: File): Observable<{ creados: number; actualizados: number; total_errores: number; errores: string[] }> {
    const form = new FormData(); form.append('file', file);
    return this.http.post<any>('/catalog/proveedores-globales/importar', form);
  }

  fusionarCatalogoProductos(origenId: string, destinoId: string): Observable<{ fusionados: number }> {
    return this.http.post<{ fusionados: number }>('/catalog/productos/fusionar', { origen_id: origenId, destino_id: destinoId });
  }

  getAsignaciones(): Observable<any[]> {
    if (this.asignacionesCache) return of(this.asignacionesCache);
    return this.http.get<any[] | { asignaciones?: any[]; items?: any[] }>(`${this.apiUrl}/asignaciones`).pipe(
      map(response => Array.isArray(response) ? response : response.asignaciones || response.items || []),
      tap(response => this.asignacionesCache = response)
    );
  }

  private clearOverviewCache() {
    this.inicioCache = null;
    this.cuentasCache = null;
    this.asignacionesCache = null;
  }

  getAuditoria(filters: any = {}): Observable<any> {
    let params = new HttpParams().set('limit', filters.limit || 100).set('skip', filters.skip || 0);
    ['fecha_inicio', 'fecha_fin', 'usuario_id', 'tabla', 'accion'].forEach(key => {
      if (filters[key]) params = params.set(key, filters[key]);
    });
    return this.http.get(`${this.apiUrl}/auditoria`, { params });
  }

  getSesionesActivas(): Observable<SesionUsuario[]> {
    return this.http.get<{ sesiones?: SesionUsuario[] } | SesionUsuario[]>(`${this.apiUrl}/seguridad/sesiones`).pipe(
      map(response => Array.isArray(response) ? response : response.sesiones || [])
    );
  }

  cerrarSesion(id: string): Observable<any> {
    return this.http.delete(`${this.apiUrl}/seguridad/sesiones/${id}`);
  }

  getDispositivos(): Observable<Dispositivo[]> {
    return this.http.get<{ dispositivos?: Dispositivo[] } | Dispositivo[]>(`${this.apiUrl}/seguridad/dispositivos`).pipe(
      map(response => Array.isArray(response) ? response : response.dispositivos || [])
    );
  }

  desvincularDispositivo(id: string): Observable<any> {
    return this.http.delete(`${this.apiUrl}/seguridad/dispositivos/${id}`);
  }

  getConfiguracionSeguridad(): Observable<ConfiguracionSeguridad> {
    return this.http.get<ConfiguracionSeguridad>(`${this.apiUrl}/seguridad/config`);
  }

  updateConfiguracionSeguridad(data: ConfiguracionSeguridad): Observable<ConfiguracionSeguridad> {
    return this.http.put<ConfiguracionSeguridad>(`${this.apiUrl}/seguridad/config`, data);
  }

  recuperarAcceso(username: string, confirmarDueno = false): Observable<{ username: string; temp_password: string; mensaje: string }> {
    return this.http.post<{ username: string; temp_password: string; mensaje: string }>(`${this.apiUrl}/seguridad/recovery`, {
      username,
      confirmar_dueno: confirmarDueno,
    });
  }

  obtenerEstado2FA(): Observable<{ habilitado: boolean }> {
    return this.http.get<{ habilitado: boolean }>(`${this.apiUrl}/seguridad/2fa/estado`);
  }

  iniciar2FA(): Observable<{ secret: string; otpauth_uri: string; qr_svg: string }> {
    return this.http.post<{ secret: string; otpauth_uri: string; qr_svg: string }>(`${this.apiUrl}/seguridad/2fa/iniciar`, {});
  }

  activar2FA(codigo: string): Observable<{ mensaje: string; codigos_respaldo: string[] }> {
    return this.http.post<{ mensaje: string; codigos_respaldo: string[] }>(`${this.apiUrl}/seguridad/2fa/activar`, { codigo });
  }

  desactivar2FA(codigo: string): Observable<{ mensaje: string }> {
    return this.http.post<{ mensaje: string }>(`${this.apiUrl}/seguridad/2fa/desactivar`, { codigo });
  }
}
