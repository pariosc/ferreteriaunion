export function getErrorMessage(error: any, fallback = 'Ocurrio un error'): string {
  const detail = error?.error?.detail;
  if (typeof detail === 'string' && detail.trim()) return detail.trim();
  if (detail && typeof detail.message === 'string' && detail.message.trim()) return detail.message.trim();
  if (Array.isArray(detail) && detail.length > 0) {
    const first = detail[0];
    if (typeof first === 'string' && first.trim()) return first.trim();
    if (first?.msg) return String(first.msg);
  }
  if (typeof error?.error?.message === 'string' && error.error.message.trim()) return error.error.message.trim();
  if (typeof error?.message === 'string' && error.message.trim() && !error.message.includes('Http failure response')) return error.message.trim();
  if (error?.status === 0) return 'No se pudo conectar con el servidor';
  if (error?.status === 401) return 'Sesion expirada o no autorizada';
  if (error?.status === 403) return 'No autorizado para realizar esta accion';
  if (error?.status === 404) return 'Recurso no encontrado';
  if (error?.status >= 500) return 'Error interno del servidor';
  return fallback;
}
