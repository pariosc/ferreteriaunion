import { Injectable } from '@angular/core';
import { HttpClient, HttpParams } from '@angular/common/http';
import { Observable, tap, BehaviorSubject } from 'rxjs';
import { switchMap } from 'rxjs/operators';
import { CacheInvalidationService } from './cache-invalidation.service';
import { SucursalContextService } from './sucursal-context.service';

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
  private readonly adminDefaultRoutes = [
    { permission: 'dashboard', route: '/admin/dashboard' },
    { permission: 'ventas', route: '/admin/ventas' },
    { permission: 'caja', route: '/admin/caja' },
    { permission: 'ventas_historial', route: '/admin/historial-ventas' },
    { permission: 'solicitudes', route: '/admin/solicitudes' },
    { permission: 'operaciones', route: '/admin/operaciones' },
    { permission: 'inventario', route: '/admin/inventario' },
    { permission: 'personas', route: '/admin/administracion' },
    { permission: 'clientes', route: '/admin/administracion' },
    { permission: 'sucursales', route: '/admin/administracion?tab=sucursales' },
    { permission: 'reportes', route: '/admin/reportes' },
    { permission: 'preparados', route: '/admin/preparados' },
    { permission: 'calculadora', route: '/admin/calculadora' },
  ];
  private readonly vendedorDefaultRoutes = [
    { permission: 'dashboard', route: '/vendedor/dashboard' },
    { permission: 'ventas', route: '/vendedor/ventas' },
    { permission: 'caja', route: '/vendedor/caja' },
    { permission: 'ventas_historial', route: '/vendedor/historial-ventas' },
    { permission: 'solicitudes', route: '/vendedor/solicitudes' },
    { permission: 'inventario', route: '/vendedor/stock' },
    { permission: 'operaciones', route: '/vendedor/ordenes-inventario' },
    { permission: 'preparados', route: '/vendedor/preparados' },
    { permission: 'calculadora', route: '/vendedor/calculadora' },
  ];
  private readonly deliveryDefaultRoutes = [
    { permission: 'delivery', route: '/delivery/pos' },
    { permission: 'delivery_proformas', route: '/delivery/pos' },
  ];

  constructor(
    private http: HttpClient,
    private cacheInvalidation: CacheInvalidationService,
    private sucursalContext: SucursalContextService,
  ) {
    this.loadUserFromToken();
  }

  private loadUserFromToken() {
    const token = this.getToken();
    if (token) {
      try {
        const payload = JSON.parse(atob(token.split('.')[1]));
        this.refreshContext();
      } catch {
        this.logout();
      }
    }
  }

  refreshContext() {
    this.http.get<any>(`${this.apiUrl}/me/context`).subscribe({
      next: (user) => {
        const previousSucursalId = localStorage.getItem('sucursal_id') || '';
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
          this.sucursalContext.syncAssignedSucursal({ id: user.sucursal_id, nombre: user.sucursal_nombre || 'Sucursal' });
        } else if (rolNombre !== 'admin') {
          localStorage.removeItem('sucursal_id');
          localStorage.removeItem('sucursal_nombre');
          this.sucursalContext.syncAssignedSucursal(null);
        }
        const nextSucursalId = user.sucursal_id || '';
        if (previousSucursalId !== nextSucursalId) {
          this.cacheInvalidation.invalidateMany(['almacenes', 'stock', 'ventas']);
          sessionStorage.removeItem('pos_filtros_pos_carrito');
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
        const previousSucursalId = localStorage.getItem('sucursal_id') || '';
        sessionStorage.setItem('access_token', res.access_token);
        if (res.refresh_token) {
          sessionStorage.setItem('refresh_token', res.refresh_token);
        }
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
          this.sucursalContext.syncAssignedSucursal({ id: res.sucursal_id, nombre: res.sucursal_nombre || 'Sucursal' });
        } else if ((res.userRole || '').toLowerCase() !== 'admin') {
          localStorage.removeItem('sucursal_id');
          localStorage.removeItem('sucursal_nombre');
          this.sucursalContext.syncAssignedSucursal(null);
        }
        const nextSucursalId = res.sucursal_id || '';
        if (previousSucursalId !== nextSucursalId) {
          this.cacheInvalidation.invalidateMany(['almacenes', 'stock', 'ventas']);
          sessionStorage.removeItem('pos_filtros_pos_carrito');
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
    const role = (localStorage.getItem('user_role') || '').toLowerCase();
    const routes = this.isAdmin() ? this.adminDefaultRoutes : (role === 'delivery' ? this.deliveryDefaultRoutes : this.vendedorDefaultRoutes);
    const match = routes.find(item => this.hasPermission(item.permission));
    return match?.route || '/acceso-denegado';
  }

  getActiveUsers(): Observable<any> {
    return this.http.get(`${this.apiUrl}/usuarios-activos`);
  }

  logout() {
    sessionStorage.removeItem('access_token');
    sessionStorage.removeItem('refresh_token');
    sessionStorage.removeItem('token_type');
    localStorage.removeItem('access_token');
    localStorage.removeItem('refresh_token');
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

  getRefreshToken(): string | null {
    return sessionStorage.getItem('refresh_token') || localStorage.getItem('refresh_token');
  }

  refreshAccessToken(): Observable<any> {
    const refreshToken = this.getRefreshToken();
    if (!refreshToken) {
      throw new Error('No hay refresh token');
    }
    return this.http.post(`${this.apiUrl}/refresh`, { refresh_token: refreshToken }).pipe(
      tap((res: any) => {
        sessionStorage.setItem('access_token', res.access_token);
        sessionStorage.setItem('token_type', res.token_type || 'bearer');
      })
    );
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
