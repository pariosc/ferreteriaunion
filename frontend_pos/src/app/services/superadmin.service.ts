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
  whitelist_ips: string[];
  '2fa_requerido': boolean;
  politica_password: {
    min_longitud: number;
    requerir_mayusculas: boolean;
    requerir_numeros: boolean;
    requerir_especiales: boolean;
  };
  sesion_max_duracion: number;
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

  createCuentaAdmin(data: { nombre: string; codigo: string; esta_activo: boolean }): Observable<CuentaAdminResumen> {
    return this.http.post<CuentaAdminResumen>(`${this.apiUrl}/cuentas-admin`, data).pipe(tap(() => this.clearOverviewCache()));
  }

  updateCuentaAdmin(id: string, data: Partial<{ nombre: string; codigo: string; esta_activo: boolean }>): Observable<CuentaAdminResumen> {
    return this.http.put<CuentaAdminResumen>(`${this.apiUrl}/cuentas-admin/${id}`, data).pipe(tap(() => this.clearOverviewCache()));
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

  recuperarAcceso(username: string): Observable<{ username: string; temp_password: string; mensaje: string }> {
    return this.http.post<{ username: string; temp_password: string; mensaje: string }>(`${this.apiUrl}/seguridad/recovery`, { username });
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
