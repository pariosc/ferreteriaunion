import { Injectable } from '@angular/core';
import { HttpClient, HttpParams } from '@angular/common/http';
import { Observable, tap, BehaviorSubject } from 'rxjs';
import { switchMap } from 'rxjs/operators';

export interface User {
  id: string;
  username: string;
  email: string;
  rol: string;
  nombreCompleto?: string;
}

@Injectable({
  providedIn: 'root'
})
export class AuthService {
  private apiUrl = '/auth';
  private userSubject = new BehaviorSubject<User | null>(null);
  user$ = this.userSubject.asObservable();
  private readonly defaultRoutes = [
    { permission: 'dashboard', route: '/admin/dashboard' },
    { permission: 'ventas', route: '/admin/ventas' },
    { permission: 'caja', route: '/admin/caja' },
    { permission: 'ventas_historial', route: '/admin/historial-ventas' },
    { permission: 'operaciones', route: '/admin/operaciones' },
    { permission: 'inventario', route: '/admin/inventario' },
    { permission: 'personas', route: '/admin/personas' },
    { permission: 'clientes', route: '/admin/personas' },
    { permission: 'sucursales', route: '/admin/sucursales' },
    { permission: 'reportes', route: '/admin/reportes' },
    { permission: 'configuracion', route: '/admin/configuracion' },
  ];

  constructor(private http: HttpClient) {
    this.loadUserFromToken();
  }

  private loadUserFromToken() {
    const token = this.getToken();
    if (token) {
      try {
        const payload = JSON.parse(atob(token.split('.')[1]));
        this.fetchUserData(payload.sub);
      } catch {
        this.logout();
      }
    }
  }

  private fetchUserData(userId: string) {
    this.http.get<any>(`${this.apiUrl}/me/context`).subscribe({
      next: (user) => {
        const rolNombre = (user.rol || 'vendedor').toLowerCase();
        const permisos = Array.isArray(user.permisos) ? user.permisos : [];
        this.userSubject.next({
          id: user.id,
          username: user.username,
          email: user.email,
          rol: rolNombre,
          nombreCompleto: user.nombre_completo || user.username
        });
        localStorage.setItem('user_role', rolNombre);
        localStorage.setItem('user_permissions', JSON.stringify(permisos));
        localStorage.setItem('debe_cambiar_password', user.debe_cambiar_password ? 'true' : 'false');
        if (user.sucursal_id) {
          localStorage.setItem('sucursal_id', user.sucursal_id);
          localStorage.setItem('sucursal_nombre', user.sucursal_nombre || '');
        } else {
          localStorage.removeItem('sucursal_id');
          localStorage.removeItem('sucursal_nombre');
        }
      },
      error: () => {
        // Mantener token y permisos del login/localStorage si el refresco de contexto falla.
      }
    });
  }

  login(username: string, password: string): Observable<any> {
    const body = new HttpParams()
      .set('username', username)
      .set('password', password);

    return this.http.post(`${this.apiUrl}/login`, body.toString(), {
      headers: { 'Content-Type': 'application/x-www-form-urlencoded' }
    }).pipe(
      tap((res: any) => {
        sessionStorage.setItem('access_token', res.access_token);
        sessionStorage.setItem('token_type', res.token_type);
        localStorage.setItem('debe_cambiar_password', res.debe_cambiar_password ? 'true' : 'false');
        if (res.userRole) {
          localStorage.setItem('user_role', res.userRole.toLowerCase());
        }
        if (res.userPermissions) {
          localStorage.setItem('user_permissions', JSON.stringify(res.userPermissions));
        }
        if (res.sucursal_id) {
          localStorage.setItem('sucursal_id', res.sucursal_id);
          localStorage.setItem('sucursal_nombre', res.sucursal_nombre || '');
        }
        this.loadUserFromToken();
      })
    );
  }

  getUserPermissions(): string[] {
    const perms = localStorage.getItem('user_permissions');
    if (!perms) return [];
    try {
      const parsed = JSON.parse(perms);
      return Array.isArray(parsed) ? parsed : [];
    } catch {
      return [];
    }
  }

  isAdmin(): boolean {
    const role = (localStorage.getItem('user_role') || this.getUserRole() || '').toLowerCase();
    return role === 'admin';
  }

  hasPermission(permission: string): boolean {
    if (this.isAdmin()) return true;
    const permissions = this.getUserPermissions();
    return permissions.includes(permission);
  }

  hasAnyPermission(permissions: string[]): boolean {
    if (this.isAdmin()) return true;
    const userPermissions = this.getUserPermissions();
    return permissions.some(p => userPermissions.includes(p));
  }

  canPage(code: string): boolean {
    return this.hasPermission(code);
  }

  canAction(code: string): boolean {
    return this.hasPermission(code);
  }

  canModuleAction(moduleCode: string | string[], actionCode: string): boolean {
    if (this.isAdmin()) return true;
    const modules = Array.isArray(moduleCode) ? moduleCode : [moduleCode];
    return this.hasAnyPermission(modules) && this.hasPermission(actionCode);
  }

  // UI helper: admin sees everything; others need at least one permission.
  canAccess(requiredPermissions: string[] | undefined | null): boolean {
    if (this.isAdmin()) return true;
    if (!requiredPermissions || requiredPermissions.length === 0) return true;
    return this.hasAnyPermission(requiredPermissions);
  }

  getDefaultRoute(): string {
    if (this.isAdmin()) return '/admin/dashboard';
    const match = this.defaultRoutes.find(item => this.hasPermission(item.permission));
    return match?.route || '/acceso-denegado';
  }

  logout() {
    sessionStorage.removeItem('access_token');
    sessionStorage.removeItem('token_type');
    localStorage.removeItem('access_token');
    localStorage.removeItem('token_type');
    localStorage.removeItem('user_role');
    localStorage.removeItem('debe_cambiar_password');
    localStorage.removeItem('username');
    localStorage.removeItem('user_permissions');
    localStorage.removeItem('sucursal_id');
    localStorage.removeItem('sucursal_nombre');
    this.userSubject.next(null);
  }

  getToken(): string | null {
    return sessionStorage.getItem('access_token') || localStorage.getItem('access_token');
  }

  isLoggedIn(): boolean {
    return !!this.getToken();
  }

  getUser(): User | null {
    return this.userSubject.value;
  }

  getUserRole(): string {
    return localStorage.getItem('user_role') || 'vendedor';
  }

  debeCambiarPassword(): boolean {
    return localStorage.getItem('debe_cambiar_password') === 'true';
  }

  changePassword(newPassword: string): Observable<any> {
    const userId = this.getUser()?.id || (() => {
      const token = this.getToken();
      if (!token) return null;
      try {
        return JSON.parse(atob(token.split('.')[1]))?.sub || null;
      } catch {
        return null;
      }
    })();
    if (!userId) {
      throw new Error('No se pudo determinar el usuario actual');
    }
    return this.http.post(`${this.apiUrl}/usuarios/${userId}/cambiar-password`, { new_password: newPassword });
  }
}
