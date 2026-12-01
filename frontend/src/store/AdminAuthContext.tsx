import { useEffect, useState, type ReactNode } from 'react';
import type { AdminLoginCredentials, AuthResult } from '../types';
import type { AdminAuth } from '../features/auth/services/adminAuthService';
import * as adminAuthService from '../features/auth/services/adminAuthService';
import {
  EVENTO_SESION_EXPIRADA, limpiarSesion, usuarioGuardado, type TipoSesion,
} from '../api/session';
import { AdminAuthContext } from './adminAuthContexto';

export function AdminAuthProvider({ children }: { children: ReactNode }) {
  // Sesión restaurada en el primer render (localStorage es síncrono): sin efecto
  // ni pantalla de "cargando". Un token vencido no se restaura.
  const [adminUsuario, setAdminUsuario] = useState<AdminAuth | null>(() => usuarioGuardado<AdminAuth>('admin'));

  useEffect(() => {
    // Restos de una sesión vencida: se borran del almacenamiento (sistema externo)
    if (!usuarioGuardado('admin')) limpiarSesion('admin');

    // El apiClient avisa cuando el backend responde 401 (token vencido o revocado)
    function alExpirar(e: Event) {
      if ((e as CustomEvent<TipoSesion>).detail === 'admin') setAdminUsuario(null);
    }
    window.addEventListener(EVENTO_SESION_EXPIRADA, alExpirar);
    return () => window.removeEventListener(EVENTO_SESION_EXPIRADA, alExpirar);
  }, []);

  async function login(credentials: AdminLoginCredentials): Promise<AuthResult<AdminAuth>> {
    const resultado = await adminAuthService.adminLogin(credentials);
    if (resultado.ok) {
      setAdminUsuario(resultado.data);
      localStorage.setItem('adminUsuario', JSON.stringify(resultado.data));
    }
    return resultado;
  }

  function logout(): void {
    // La sesión local se borra en el acto; la revocación en el backend sigue en segundo plano
    void adminAuthService.adminLogout();
    setAdminUsuario(null);
  }

  return (
    <AdminAuthContext.Provider value={{ adminUsuario, login, logout }}>
      {children}
    </AdminAuthContext.Provider>
  );
}
