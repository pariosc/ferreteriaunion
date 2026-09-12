import { HttpInterceptorFn, HttpErrorResponse } from '@angular/common/http';
import { inject } from '@angular/core';
import { Router } from '@angular/router';
import { catchError, switchMap, throwError } from 'rxjs';
import { AuthService } from './auth.service';

export const authInterceptor: HttpInterceptorFn = (req, next) => {
  const authService = inject(AuthService);
  const router = inject(Router);
  
  if (req.url.startsWith('/static')) {
    return next(req);
  }

  const token = authService.getToken();
  
  if (token) {
    req = req.clone({
      setHeaders: {
        Authorization: `Bearer ${token}`
      }
    });
  }

  return next(req).pipe(
    catchError((error: HttpErrorResponse) => {
      const detail = error.error?.detail;
      if (error.status === 423 && detail?.code === 'SYSTEM_SHUTDOWN') {
        sessionStorage.setItem('system_shutdown_info', JSON.stringify(detail));
        authService.logout();
        router.navigate(['/sistema-cerrado']);
        return throwError(() => error);
      }
      // Solo hacer logout y redirigir si es 401 Y no es la página de login
      if (error.status === 401 && !req.url.includes('/auth/login') && !req.url.includes('/auth/refresh') && authService.getRefreshToken()) {
        return authService.refreshAccessToken().pipe(
          switchMap(() => {
            const newToken = authService.getToken();
            const retryReq = newToken ? req.clone({ setHeaders: { Authorization: `Bearer ${newToken}` } }) : req;
            return next(retryReq);
          }),
          catchError(refreshError => {
            authService.logout();
            router.navigate(['/login']);
            return throwError(() => refreshError);
          })
        );
      }
      if (error.status === 401 && !req.url.includes('/auth/login')) {
        authService.logout();
        router.navigate(['/login']);
      }
      return throwError(() => error);
    })
  );
};
