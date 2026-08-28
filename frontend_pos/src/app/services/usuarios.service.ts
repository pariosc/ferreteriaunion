import { Injectable } from '@angular/core';
import { HttpClient } from '@angular/common/http';
import { Observable } from 'rxjs';
import { map } from 'rxjs/operators';

export interface Permiso {
  id: string;
  codigo: string;
  nombre: string;
  descripcion?: string;
}

export interface Rol {
  id: string;
  nombre: string;
  descripcion?: string;
  creado_en?: string;
  permisos: Permiso[];
}

export interface Usuario {
  id: string;
  nombre_usuario: string;
  nombre_completo?: string;
  correo: string;
  telefono?: string;
  direccion?: string;
  rol_id: string;
  rol?: Rol;
  sucursal_id?: string;
  sucursal?: { id: string; nombre: string };
  esta_activo: boolean;
  es_dueno?: boolean;
  creado_en: string;
  actualizado_en: string;
  temp_password?: string;
}

export interface UsuarioCreateResponse extends Usuario {
  temp_password: string;
}

export interface UsuarioCreate {
  nombre_usuario: string;
  nombre_completo?: string;
  correo: string;
  telefono?: string;
  direccion?: string;
  rol_id: string;
  sucursal_id?: string;
}

export interface UsuarioUpdate {
  nombre_usuario?: string;
  nombre_completo?: string;
  correo?: string;
  telefono?: string;
  direccion?: string;
  rol_id?: string;
  sucursal_id?: string;
}

export interface Sucursal {
  id: string;
  nombre: string;
  direccion?: string;
}

@Injectable({
  providedIn: 'root'
})
export class UsuariosService {
  private apiUrl = '/auth';

  constructor(private http: HttpClient) {}

  getUsuarios(): Observable<Usuario[]> {
    return this.http.get<Usuario[]>(`${this.apiUrl}/usuarios/con-rol`);
  }

  getUsuario(id: string): Observable<Usuario> {
    return this.http.get<Usuario>(`${this.apiUrl}/usuarios/${id}`);
  }

  createUsuario(usuario: UsuarioCreate): Observable<UsuarioCreateResponse> {
    return this.http.post<UsuarioCreateResponse>(`${this.apiUrl}/usuarios`, usuario);
  }

  updateUsuario(id: string, usuario: UsuarioUpdate): Observable<Usuario> {
    return this.http.put<Usuario>(`${this.apiUrl}/usuarios/${id}`, usuario);
  }

  deleteUsuario(id: string): Observable<void> {
    return this.http.delete<void>(`${this.apiUrl}/usuarios/${id}`);
  }

  toggleActivo(id: string): Observable<Usuario> {
    return this.http.patch<Usuario>(`${this.apiUrl}/usuarios/${id}/toggle-activo`, {});
  }

  resetPassword(id: string): Observable<{ temp_password: string; mensaje: string }> {
    return this.http.post<{ temp_password: string; mensaje: string }>(`${this.apiUrl}/usuarios/${id}/reset-password`, {});
  }

  getRoles(): Observable<Rol[]> {
    return this.http.get<Rol[]>(`${this.apiUrl}/roles`).pipe(
      map(roles => (roles || []).filter(rol => (rol.nombre || '').toLowerCase() !== 'almacenista'))
    );
  }

  createRol(rol: { nombre: string; descripcion?: string; permisos: string[] }): Observable<Rol> {
    return this.http.post<Rol>(`${this.apiUrl}/roles`, rol);
  }

  deleteRol(id: string): Observable<void> {
    return this.http.delete<void>(`${this.apiUrl}/roles/${id}`);
  }

  updateRol(id: string, rol: { nombre?: string; descripcion?: string; permisos?: string[] }): Observable<Rol> {
    return this.http.put<Rol>(`${this.apiUrl}/roles/${id}`, rol);
  }

  getPermisos(): Observable<Permiso[]> {
    return this.http.get<Permiso[]>(`${this.apiUrl}/permisos`);
  }

  getSucursales(): Observable<Sucursal[]> {
    return this.http.get<Sucursal[]>(`${this.apiUrl}/sucursales`);
  }
}
