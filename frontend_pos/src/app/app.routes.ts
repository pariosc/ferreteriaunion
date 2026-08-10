import { Routes } from '@angular/router';
import { AdminLayout } from './components/layout/admin-layout/admin-layout';
import { VendedorLayout } from './components/layout/vendedor-layout/vendedor-layout';
import { DeliveryLayout } from './components/layout/delivery-layout/delivery-layout';
import { authGuard, adminGuard, vendedorGuard, permissionGuard, defaultRouteGuard } from './services/auth.guard';

export const routes: Routes = [
  { path: '', pathMatch: 'full', canActivate: [defaultRouteGuard], loadComponent: () => import('./pages/acceso-denegado/acceso-denegado').then(m => m.AccesoDenegado) },
  { path: 'login', loadComponent: () => import('./pages/login/login').then(m => m.Login) },
  { path: 'escanner', loadComponent: () => import('./pages/escanner/escanner.component').then(m => m.EscannerComponent), canActivate: [authGuard] },
  { path: 'cambiar-password', loadComponent: () => import('./pages/cambiar-password/cambiar-password').then(m => m.CambiarPassword), canActivate: [authGuard] },
  { path: 'acceso-denegado', loadComponent: () => import('./pages/acceso-denegado/acceso-denegado').then(m => m.AccesoDenegado) },
  
  // Admin routes with full navigation
   {
     path: 'admin',
     component: AdminLayout,
     canActivate: [adminGuard],
      children: [
        { path: 'dashboard', loadComponent: () => import('./pages/dashboard/dashboard.component').then(m => m.DashboardComponent), canActivate: [permissionGuard], data: { requiredPermissions: ['dashboard'] } },
        { path: 'ventas', loadComponent: () => import('./pages/venta-rapida/venta-rapida').then(m => m.VentaRapida), canActivate: [permissionGuard], data: { requiredPermissions: ['ventas'] } },
        { path: 'historial-ventas', loadComponent: () => import('./pages/historial-ventas/historial-ventas').then(m => m.HistorialVentas), canActivate: [permissionGuard], data: { requiredPermissions: ['ventas_historial'] } },
        { path: 'delivery', loadComponent: () => import('./pages/delivery-admin/delivery-admin').then(m => m.DeliveryAdminPage), canActivate: [permissionGuard], data: { requiredPermissions: ['ventas', 'delivery_proformas'] } },
        { path: 'delivery-proformas', loadComponent: () => import('./pages/delivery-admin/delivery-admin').then(m => m.DeliveryAdminPage), canActivate: [permissionGuard], data: { requiredPermissions: ['ventas', 'delivery_proformas'], tab: 'asignar' } },
        { path: 'delivery-mapa', loadComponent: () => import('./pages/delivery-admin/delivery-admin').then(m => m.DeliveryAdminPage), canActivate: [permissionGuard], data: { requiredPermissions: ['ventas', 'delivery_proformas'], tab: 'mapa' } },
        { path: 'solicitudes', loadComponent: () => import('./pages/solicitudes/solicitudes').then(m => m.SolicitudesPage), canActivate: [permissionGuard], data: { requiredPermissions: ['solicitudes'] } },
        { path: 'preparados', loadComponent: () => import('./pages/preparados/preparados').then(m => m.PreparadosPage), canActivate: [permissionGuard], data: { requiredPermissions: ['preparados'] } },
         { path: 'operaciones', loadComponent: () => import('./pages/operaciones/operaciones.component').then(m => m.Operaciones), canActivate: [permissionGuard], data: { requiredPermissions: ['operaciones'] } },
         { path: 'inventario', loadComponent: () => import('./pages/inventario/inventario.component').then(m => m.InventarioComponent), canActivate: [permissionGuard], data: { requiredPermissions: ['inventario'] } },
        { path: 'administracion', loadComponent: () => import('./pages/administracion/administracion').then(m => m.AdministracionPage), canActivate: [permissionGuard], data: { requiredPermissions: ['personas', 'clientes', 'sucursales'] } },
        { path: 'personas', loadComponent: () => import('./pages/administracion/administracion').then(m => m.AdministracionPage), canActivate: [permissionGuard], data: { requiredPermissions: ['personas', 'clientes'], tab: 'personas' } },
        { path: 'sucursales', loadComponent: () => import('./pages/administracion/administracion').then(m => m.AdministracionPage), canActivate: [permissionGuard], data: { requiredPermissions: ['sucursales'], tab: 'sucursales' } },
         { path: 'caja', loadComponent: () => import('./pages/caja/caja').then(m => m.Caja), canActivate: [permissionGuard], data: { requiredPermissions: ['caja'] } },
        { path: 'reportes', loadComponent: () => import('./pages/reportes/reportes').then(m => m.Reportes), canActivate: [permissionGuard], data: { requiredPermissions: ['reportes'] } },
         { path: 'calculadora', loadComponent: () => import('./pages/calculadora/calculadora.component').then(m => m.CalculadoraComponent), canActivate: [permissionGuard], data: { requiredPermissions: ['calculadora', 'operaciones', 'inventario'] } },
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
        { path: 'caja', loadComponent: () => import('./pages/caja/caja').then(m => m.Caja), canActivate: [permissionGuard], data: { requiredPermissions: ['caja'] } },
        { path: 'ordenes-inventario', loadComponent: () => import('./pages/operaciones/operaciones.component').then(m => m.Operaciones), canActivate: [permissionGuard], data: { requiredPermissions: ['operaciones'] } },
        { path: 'inventario', redirectTo: 'stock', pathMatch: 'full' },
        { path: 'stock', loadComponent: () => import('./pages/vendedor-stock/vendedor-stock').then(m => m.VendedorStock), canActivate: [permissionGuard], data: { requiredPermissions: ['inventario'] } },
        { path: 'historial-ventas', loadComponent: () => import('./pages/historial-ventas/historial-ventas').then(m => m.HistorialVentas), canActivate: [permissionGuard], data: { requiredPermissions: ['ventas_historial'] } },
        { path: 'solicitudes', loadComponent: () => import('./pages/solicitudes/solicitudes').then(m => m.SolicitudesPage), canActivate: [permissionGuard], data: { requiredPermissions: ['solicitudes'] } },
        { path: 'preparados', loadComponent: () => import('./pages/preparados/preparados').then(m => m.PreparadosPage), canActivate: [permissionGuard], data: { requiredPermissions: ['preparados'] } },

        { path: '', pathMatch: 'full', canActivate: [defaultRouteGuard], loadComponent: () => import('./pages/acceso-denegado/acceso-denegado').then(m => m.AccesoDenegado) }
      ]
  },
  {
    path: 'delivery',
    component: DeliveryLayout,
    canActivate: [authGuard],
    children: [
      { path: 'pos', loadComponent: () => import('./pages/venta-rapida/venta-rapida').then(m => m.VentaRapida), canActivate: [permissionGuard], data: { requiredPermissions: ['delivery', 'delivery_proformas'] } },
      { path: 'mis-entregas', loadComponent: () => import('./pages/delivery-mis-entregas/delivery-mis-entregas').then(m => m.DeliveryMisEntregasPage), canActivate: [permissionGuard], data: { requiredPermissions: ['delivery', 'delivery_proformas'] } },
      { path: 'inventario', redirectTo: 'pos', pathMatch: 'full' },
      { path: 'pendientes', redirectTo: 'pos', pathMatch: 'full' },
      { path: 'registrar-visita', loadComponent: () => import('./pages/delivery-ubicaciones/delivery-ubicaciones').then(m => m.DeliveryUbicacionesPage), canActivate: [permissionGuard], data: { requiredPermissions: ['delivery', 'delivery_proformas'] } },
      { path: '', pathMatch: 'full', redirectTo: 'mis-entregas' }
    ]
  },
];
