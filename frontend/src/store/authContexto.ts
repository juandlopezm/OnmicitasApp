import { createContext } from 'react';
import type { LoginCredentials, AuthResult } from '../types';
import type { AfiliadoAuth } from '../features/auth/services/authService';

/**
 * Contexto de la sesión del afiliado. Va en su propio archivo (sin componentes)
 * para que la recarga en caliente de Vite funcione en AuthContext.tsx.
 */
export interface AuthContextType {
  usuario: AfiliadoAuth | null;
  login: (credentials: LoginCredentials) => Promise<AuthResult<AfiliadoAuth>>;
  logout: () => void;
}

export const AuthContext = createContext<AuthContextType | null>(null);
