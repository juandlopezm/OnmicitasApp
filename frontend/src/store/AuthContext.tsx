import { useEffect, useState, type ReactNode } from 'react';
import type { LoginCredentials, AuthResult } from '../types';
import type { AfiliadoAuth } from '../features/auth/services/authService';
import * as authService from '../features/auth/services/authService';
import {
  EVENTO_SESION_EXPIRADA, limpiarSesion, usuarioGuardado, type TipoSesion,
} from '../api/session';
import { AuthContext } from './authContexto';

export function AuthProvider({ children }: { children: ReactNode }) {
  // Sesión restaurada en el primer render (localStorage es síncrono): sin efecto
  // ni pantalla de "cargando". Un token vencido no se restaura.
  const [usuario, setUsuario] = useState<AfiliadoAuth | null>(() => usuarioGuardado<AfiliadoAuth>('afiliado'));

  useEffect(() => {
    // Restos de una sesión vencida: se borran del almacenamiento (sistema externo)
    if (!usuarioGuardado('afiliado')) limpiarSesion('afiliado');

    // El apiClient avisa cuando el backend responde 401 (token vencido o revocado)
    function alExpirar(e: Event) {
      if ((e as CustomEvent<TipoSesion>).detail === 'afiliado') setUsuario(null);
    }
    window.addEventListener(EVENTO_SESION_EXPIRADA, alExpirar);
    return () => window.removeEventListener(EVENTO_SESION_EXPIRADA, alExpirar);
  }, []);

  async function login(credentials: LoginCredentials): Promise<AuthResult<AfiliadoAuth>> {
    const resultado = await authService.login(credentials);
    if (resultado.ok) {
      setUsuario(resultado.data);
      localStorage.setItem('usuario', JSON.stringify(resultado.data));
    }
    return resultado;
  }

  function logout(): void {
    // La sesión local se borra en el acto; la revocación en el backend sigue en segundo plano
    void authService.logout();
    setUsuario(null);
  }

  return (
    <AuthContext.Provider value={{ usuario, login, logout }}>
      {children}
    </AuthContext.Provider>
  );
}
