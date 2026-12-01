import { createContext } from 'react';
import type { AdminLoginCredentials, AuthResult } from '../types';
import type { AdminAuth } from '../features/auth/services/adminAuthService';

/**
 * Contexto de la sesión del administrador. Va en su propio archivo (sin
 * componentes) para que la recarga en caliente de Vite funcione en AdminAuthContext.tsx.
 */
export interface AdminAuthContextType {
  adminUsuario: AdminAuth | null;
  login: (credentials: AdminLoginCredentials) => Promise<AuthResult<AdminAuth>>;
  logout: () => void;
}

export const AdminAuthContext = createContext<AdminAuthContextType | null>(null);
