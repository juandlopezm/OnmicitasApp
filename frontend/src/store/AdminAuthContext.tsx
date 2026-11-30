import { createContext, useState, useEffect, type ReactNode } from 'react';
import type { AdminLoginCredentials, AuthResult } from '../types';
import type { AdminAuth } from '../features/auth/services/adminAuthService';
import * as adminAuthService from '../features/auth/services/adminAuthService';
import {
  EVENTO_SESION_EXPIRADA, limpiarSesion, tokenDe, tokenVencido, type TipoSesion,
} from '../api/session';

interface AdminAuthContextType {
  adminUsuario: AdminAuth | null;
  loading: boolean;
  login: (credentials: AdminLoginCredentials) => Promise<AuthResult<AdminAuth>>;
  logout: () => void;
}

export const AdminAuthContext = createContext<AdminAuthContextType | null>(null);

export function AdminAuthProvider({ children }: { children: ReactNode }) {
  const [adminUsuario, setAdminUsuario] = useState<AdminAuth | null>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    const guardado = localStorage.getItem('adminUsuario');
    // No restaurar una sesión cuyo token ya expiró (la interfaz parecería con sesión)
    if (guardado && !tokenVencido(tokenDe('admin'))) {
      setAdminUsuario(JSON.parse(guardado));
    } else {
      limpiarSesion('admin');
    }
    setLoading(false);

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
    <AdminAuthContext.Provider value={{ adminUsuario, loading, login, logout }}>
      {children}
    </AdminAuthContext.Provider>
  );
}
