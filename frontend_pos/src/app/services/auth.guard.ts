import { inject } from '@angular/core';
import { CanActivateFn, Router, ActivatedRouteSnapshot } from '@angular/router';
import { AuthService } from './auth.service';

function requirePasswordChange(authService: AuthService, router: Router, stateUrl: string) {
  if (authService.debeCambiarPassword() && !stateUrl.startsWith('/cambiar-password')) {
    return router.parseUrl('/cambiar-password');
  }
  return null;
}

export const authGuard: CanActivateFn = (route, state) => {
  const authService = inject(AuthService);
  const router = inject(Router);

  if (authService.isLoggedIn()) {
    const passwordRedirect = requirePasswordChange(authService, router, state.url);
    if (passwordRedirect) return passwordRedirect;
    return true;
  }

  router.navigate(['/login'], { queryParams: { returnUrl: state.url } });
  return false;
};

export const adminGuard: CanActivateFn = (route, state) => {
  return authGuard(route, state);
};

export const superadminGuard: CanActivateFn = (route, state) => {
  const authService = inject(AuthService);
  const router = inject(Router);

  if (!authService.isLoggedIn()) {
    router.navigate(['/login'], { queryParams: { returnUrl: state.url } });
    return false;
  }

  const passwordRedirect = requirePasswordChange(authService, router, state.url);
  if (passwordRedirect) return passwordRedirect;

  if (authService.isSuperadmin()) {
    return true;
  }

  return router.parseUrl(authService.getDefaultRoute());
};

export const vendedorGuard: CanActivateFn = (route, state) => {
  return authGuard(route, state);
};

export const defaultRouteGuard: CanActivateFn = (route, state) => {
  const authService = inject(AuthService);
  const router = inject(Router);

  if (!authService.isLoggedIn()) {
    router.navigate(['/login'], { queryParams: { returnUrl: state.url } });
    return false;
  }

  const passwordRedirect = requirePasswordChange(authService, router, state.url);
  if (passwordRedirect) return passwordRedirect;

  return router.parseUrl(authService.getDefaultRoute());
};

export const permissionGuard: CanActivateFn = (route: ActivatedRouteSnapshot, state) => {
  const authService = inject(AuthService);
  const router = inject(Router);

  if (!authService.isLoggedIn()) {
    router.navigate(['/login'], { queryParams: { returnUrl: state.url } });
    return false;
  }

  const passwordRedirect = requirePasswordChange(authService, router, state.url);
  if (passwordRedirect) return passwordRedirect;

  if (authService.isAdmin() || authService.isSuperadmin()) {
    return true;
  }

  const requiredPermissions = route.data['requiredPermissions'] as string[];  
  if (!requiredPermissions || requiredPermissions.length === 0) {
    return true;
  }

  const hasPermission = authService.hasAnyPermission(requiredPermissions);  
  if (hasPermission) {
    return true;
  }

  return router.parseUrl(authService.getDefaultRoute());
};
