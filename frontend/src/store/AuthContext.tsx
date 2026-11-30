import { createContext, useState, useEffect, type ReactNode } from 'react';
import type { LoginCredentials, AuthResult } from '../types';
import type { AfiliadoAuth } from '../features/auth/services/authService';
import * as authService from '../features/auth/services/authService';
import {
  EVENTO_SESION_EXPIRADA, limpiarSesion, tokenDe, tokenVencido, type TipoSesion,
} from '../api/session';

interface AuthContextType {
  usuario: AfiliadoAuth | null;
  loading: boolean;
  login: (credentials: LoginCredentials) => Promise<AuthResult<AfiliadoAuth>>;
  logout: () => void;
}

export const AuthContext = createContext<AuthContextType | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [usuario, setUsuario] = useState<AfiliadoAuth | null>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    const guardado = localStorage.getItem('usuario');
    // No restaurar una sesión cuyo token ya expiró (la interfaz parecería con sesión)
    if (guardado && !tokenVencido(tokenDe('afiliado'))) {
      setUsuario(JSON.parse(guardado));
    } else {
      limpiarSesion('afiliado');
    }
    setLoading(false);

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
    <AuthContext.Provider value={{ usuario, loading, login, logout }}>
      {children}
    </AuthContext.Provider>
  );
}
