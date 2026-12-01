/**
 * Sesiones del frontend (afiliado y admin) guardadas en localStorage.
 *
 * - tokenDe(): token de cada tipo de sesión.
 * - tokenVencido(): lee el claim "exp" del JWT (sin verificar la firma: eso lo
 *   hace el backend) para no restaurar sesiones ya expiradas al recargar.
 * - expirarSesion(): borra la sesión, deja un aviso para la pantalla de login y
 *   avisa a los contextos (evento) para que la app redirija al login.
 */

export type TipoSesion = 'afiliado' | 'admin';

export const EVENTO_SESION_EXPIRADA = 'omnicitas:sesion-expirada';

const CLAVES: Record<TipoSesion, { token: string; usuario: string }> = {
  afiliado: { token: 'token', usuario: 'usuario' },
  admin: { token: 'adminToken', usuario: 'adminUsuario' },
};

const CLAVE_AVISO = 'omnicitas:aviso-sesion';

export function tokenDe(tipo: TipoSesion): string | null {
  return localStorage.getItem(CLAVES[tipo].token);
}

export function limpiarSesion(tipo: TipoSesion): void {
  localStorage.removeItem(CLAVES[tipo].token);
  localStorage.removeItem(CLAVES[tipo].usuario);
}

/** true si el token no existe, está mal formado o su "exp" ya pasó. */
export function tokenVencido(token: string | null): boolean {
  if (!token) return true;
  try {
    const payload = token.split('.')[1];
    const json = atob(payload.replace(/-/g, '+').replace(/_/g, '/'));
    const exp = (JSON.parse(json) as { exp?: number }).exp;
    return typeof exp !== 'number' || exp * 1000 <= Date.now();
  } catch {
    return true;
  }
}

/**
 * Usuario de una sesión guardada y todavía vigente, o null. Es síncrono
 * (localStorage), así que los contextos lo usan como estado inicial: la sesión
 * existe desde el primer render, sin efecto ni pantalla de "cargando".
 * Un dato corrupto en localStorage cuenta como "sin sesión", no rompe la app.
 */
export function usuarioGuardado<T>(tipo: TipoSesion): T | null {
  const guardado = localStorage.getItem(CLAVES[tipo].usuario);
  if (!guardado || tokenVencido(tokenDe(tipo))) return null;
  try {
    return JSON.parse(guardado) as T;
  } catch {
    return null;
  }
}

/** Cierra la sesión porque el backend rechazó el token (401: vencido o revocado). */
export function expirarSesion(tipo: TipoSesion): void {
  limpiarSesion(tipo);
  sessionStorage.setItem(CLAVE_AVISO, tipo);
  window.dispatchEvent(new CustomEvent<TipoSesion>(EVENTO_SESION_EXPIRADA, { detail: tipo }));
}

/** Aviso para la pantalla de login de ese tipo de sesión ('' si no hay). Solo lee. */
export function leerAvisoSesion(tipo: TipoSesion): string {
  return sessionStorage.getItem(CLAVE_AVISO) === tipo
    ? 'Tu sesión expiró. Inicia sesión de nuevo.'
    : '';
}

/** Borra el aviso tras mostrarlo (separado de la lectura: StrictMode inicializa dos veces). */
export function borrarAvisoSesion(): void {
  sessionStorage.removeItem(CLAVE_AVISO);
}
