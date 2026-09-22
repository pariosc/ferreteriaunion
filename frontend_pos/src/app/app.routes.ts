import { Routes } from '@angular/router';
import { AdminLayout } from './components/layout/admin-layout/admin-layout';
import { VendedorLayout } from './components/layout/vendedor-layout/vendedor-layout';
import { SuperadminLayout } from './components/layout/superadmin-layout/superadmin-layout';
import { authGuard, adminGuard, vendedorGuard, permissionGuard, defaultRouteGuard, superadminGuard } from './services/auth.guard';
import { InicioSuperadmin } from './pages/superadmin/inicio-superadmin';
import { AdministradoresSuperadmin } from './pages/superadmin/administradores-superadmin';
import { AsignacionesSuperadmin } from './pages/superadmin/asignaciones-superadmin';

export const routes: Routes = [
  { path: '', pathMatch: 'full', canActivate: [defaultRouteGuard], loadComponent: () => import('./pages/acceso-denegado/acceso-denegado').then(m => m.AccesoDenegado) },
  { path: 'login', loadComponent: () => import('./pages/login/login').then(m => m.Login) },
  { path: 'sistema-cerrado', loadComponent: () => import('./pages/sistema-cerrado/sistema-cerrado').then(m => m.SistemaCerrado) },
  { path: 'escanner', loadComponent: () => import('./pages/escanner/escanner.component').then(m => m.EscannerComponent), canActivate: [authGuard] },
  { path: 'cambiar-password', loadComponent: () => import('./pages/cambiar-password/cambiar-password').then(m => m.CambiarPassword), canActivate: [authGuard] },
  { path: 'acceso-denegado', loadComponent: () => import('./pages/acceso-denegado/acceso-denegado').then(m => m.AccesoDenegado) },
  {
    // OJO: el prefijo de ruta del frontend NO puede ser 'superadmin' — el proxy de
    // dev (proxy.conf.json) y nginx.conf ya redirigen todo lo que empieza con
    // /superadmin al backend (API real en /superadmin/*). Si coinciden, recargar
    // la página en cualquier ruta de este layout devuelve un 404 del backend en
    // vez de servir la SPA. Se usa un prefijo distinto a propósito.
    path: 'panel-superadmin',
    component: SuperadminLayout,
    canActivate: [superadminGuard],
    children: [
      { path: 'inicio', component: InicioSuperadmin },
      { path: 'administradores', component: AdministradoresSuperadmin },
      { path: 'catalogo', loadComponent: () => import('./pages/superadmin/catalogo-superadmin').then(m => m.CatalogoSuperadmin) },
      { path: 'asignaciones', component: AsignacionesSuperadmin },
      { path: 'transferencias', loadComponent: () => import('./pages/superadmin/transferencias-superadmin').then(m => m.TransferenciasSuperadmin) },
      { path: 'seguridad', loadComponent: () => import('./pages/superadmin/seguridad-superadmin').then(m => m.SeguridadSuperadmin) },
      { path: 'backups', loadComponent: () => import('./pages/superadmin/backups-superadmin').then(m => m.BackupsSuperadmin) },
      { path: 'auditoria', loadComponent: () => import('./pages/superadmin/auditoria-superadmin').then(m => m.AuditoriaSuperadmin) },
      { path: '', pathMatch: 'full', redirectTo: 'inicio' },
    ]
  },
  
  // Admin routes with full navigation
   {
     path: 'admin',
     component: AdminLayout,
     canActivate: [adminGuard],
      children: [
        { path: 'dashboard', loadComponent: () => import('./pages/dashboard/dashboard.component').then(m => m.DashboardComponent), canActivate: [permissionGuard], data: { requiredPermissions: ['dashboard'] } },
        { path: 'ventas', loadComponent: () => import('./pages/venta-rapida/venta-rapida').then(m => m.VentaRapida), canActivate: [permissionGuard], data: { requiredPermissions: ['ventas'] } },
        { path: 'cobros', loadComponent: () => import('./pages/cobros/cobros').then(m => m.Cobros), canActivate: [permissionGuard], data: { requiredPermissions: ['cajero'] } },
        { path: 'historial-ventas', loadComponent: () => import('./pages/historial-ventas/historial-ventas').then(m => m.HistorialVentas), canActivate: [permissionGuard], data: { requiredPermissions: ['ventas_historial'] } },
        { path: 'solicitudes', loadComponent: () => import('./pages/solicitudes/solicitudes').then(m => m.SolicitudesPage), canActivate: [permissionGuard], data: { requiredPermissions: ['solicitudes'] } },
         { path: 'operaciones', loadComponent: () => import('./pages/operaciones/operaciones.component').then(m => m.Operaciones), canActivate: [permissionGuard], data: { requiredPermissions: ['operaciones'] } },
          { path: 'interadmin', loadComponent: () => import('./pages/interadmin-transferencias/interadmin-transferencias').then(m => m.InteradminTransferencias), canActivate: [permissionGuard], data: { requiredPermissions: ['operaciones'] } },
        { path: 'inventario', loadComponent: () => import('./pages/inventario/inventario.component').then(m => m.InventarioComponent), canActivate: [permissionGuard], data: { requiredPermissions: ['inventario'] } },
        { path: 'notas', loadComponent: () => import('./pages/notas/notas.component').then(m => m.NotasComponent), canActivate: [permissionGuard], data: { requiredPermissions: ['notas'] } },
        { path: 'administracion', loadComponent: () => import('./pages/administracion/administracion').then(m => m.AdministracionPage), canActivate: [permissionGuard], data: { requiredPermissions: ['personas', 'clientes', 'sucursales'] } },
        { path: 'personas', loadComponent: () => import('./pages/administracion/administracion').then(m => m.AdministracionPage), canActivate: [permissionGuard], data: { requiredPermissions: ['personas', 'clientes'], tab: 'personas' } },
        { path: 'sucursales', loadComponent: () => import('./pages/administracion/administracion').then(m => m.AdministracionPage), canActivate: [permissionGuard], data: { requiredPermissions: ['sucursales'], tab: 'sucursales' } },
         { path: 'caja', loadComponent: () => import('./pages/caja/caja').then(m => m.Caja), canActivate: [permissionGuard], data: { requiredPermissions: ['caja'] } },
        { path: 'reportes', loadComponent: () => import('./pages/reportes/reportes').then(m => m.Reportes), canActivate: [permissionGuard], data: { requiredPermissions: ['reportes'] } },
         { path: 'actualizar-precios', redirectTo: 'inventario?tab=precios', pathMatch: 'full' },
           { path: '', pathMatch: 'full', canActivate: [defaultRouteGuard], loadComponent: () => import('./pages/acceso-denegado/acceso-denegado').then(m => m.AccesoDenegado) }
      ]
   },
  
  // Vendedor routes with limited navigation
  {
    path: 'vendedor',
    component: VendedorLayout,
    canActivate: [vendedorGuard],
      children: [
        { path: 'dashboard', loadComponent: () => import('./pages/dashboard-vendedor/dashboard-vendedor').then(m => m.DashboardVendedor), canActivate: [permissionGuard], data: { requiredPermissions: ['dashboard'] } },
        { path: 'ventas', loadComponent: () => import('./pages/venta-rapida/venta-rapida').then(m => m.VentaRapida), canActivate: [permissionGuard], data: { requiredPermissions: ['ventas'] } },
        { path: 'cobros', loadComponent: () => import('./pages/cobros/cobros').then(m => m.Cobros), canActivate: [permissionGuard], data: { requiredPermissions: ['cajero'] } },
        { path: 'caja', loadComponent: () => import('./pages/caja/caja').then(m => m.Caja), canActivate: [permissionGuard], data: { requiredPermissions: ['caja'] } },
        { path: 'ordenes-inventario', loadComponent: () => import('./pages/operaciones/operaciones.component').then(m => m.Operaciones), canActivate: [permissionGuard], data: { requiredPermissions: ['operaciones'] } },
        { path: 'inventario', redirectTo: 'stock', pathMatch: 'full' },
        { path: 'stock', loadComponent: () => import('./pages/vendedor-stock/vendedor-stock').then(m => m.VendedorStock), canActivate: [permissionGuard], data: { requiredPermissions: ['inventario'] } },
        { path: 'historial-ventas', loadComponent: () => import('./pages/historial-ventas/historial-ventas').then(m => m.HistorialVentas), canActivate: [permissionGuard], data: { requiredPermissions: ['ventas_historial'] } },
        { path: 'solicitudes', loadComponent: () => import('./pages/solicitudes/solicitudes').then(m => m.SolicitudesPage), canActivate: [permissionGuard], data: { requiredPermissions: ['solicitudes'] } },
        { path: 'notas', loadComponent: () => import('./pages/notas/notas.component').then(m => m.NotasComponent), canActivate: [permissionGuard], data: { requiredPermissions: ['notas'] } },
        { path: '', pathMatch: 'full', canActivate: [defaultRouteGuard], loadComponent: () => import('./pages/acceso-denegado/acceso-denegado').then(m => m.AccesoDenegado) }
      ]
  },
];
