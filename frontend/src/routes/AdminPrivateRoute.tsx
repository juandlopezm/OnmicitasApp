import { Navigate, Outlet } from 'react-router-dom';
import { useAdminAuth } from '../features/auth/hooks/useAdminAuth';

export function AdminPrivateRoute() {
  // La sesión ya está restaurada desde el primer render (AdminAuthProvider)
  const { adminUsuario } = useAdminAuth();
  if (!adminUsuario) return <Navigate to="/admin" replace />;
  return <Outlet />;
}
