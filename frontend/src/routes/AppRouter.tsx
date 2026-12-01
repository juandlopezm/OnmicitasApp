import { lazy, Suspense } from 'react';
import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom';
import { PrivateRoute } from './PrivateRoute';
import { AdminPrivateRoute } from './AdminPrivateRoute';
// auth feature
import { LoginPage } from '../features/auth/LoginPage';
import { RegisterPage } from '../features/auth/RegisterPage';
import { AdminLoginPage } from '../features/auth/AdminLoginPage';
// gestion-citas feature
import { DashboardPage } from '../features/gestion-citas/DashboardPage';
import { CitasPage } from '../features/gestion-citas/CitasPage';
import { CrearCitaPage } from '../features/gestion-citas/CrearCitaPage';
import { ConfirmacionPage } from '../features/gestion-citas/ConfirmacionPage';
import { AdminDashboardPage } from '../features/gestion-citas/AdminDashboardPage';
import { AdminCitasPage } from '../features/gestion-citas/AdminCitasPage';
import { AdminCrearCitaPage } from '../features/gestion-citas/AdminCrearCitaPage';
import { AdminHorariosPage } from '../features/gestion-citas/AdminHorariosPage';
import { AdminMedicosPage } from '../features/gestion-medicos/AdminMedicosPage';
import { AdminMedicoDetallePage } from '../features/gestion-medicos/AdminMedicoDetallePage';
// gestion-afiliados feature
import { AfiliadosListPage } from '../features/gestion-afiliados/AfiliadosListPage';
import { CrearAfiliadoPage } from '../features/gestion-afiliados/CrearAfiliadoPage';
import { EditarAfiliadoPage } from '../features/gestion-afiliados/EditarAfiliadoPage';
import { PerfilPage } from '../features/gestion-afiliados/PerfilPage';
// lista de espera (ADR-0002)
import { OfertaPage } from '../features/lista-espera/OfertaPage';
import { AdminListaEsperaPage } from '../features/lista-espera/AdminListaEsperaPage';

// Indicadores: carga bajo demanda. Recharts (~100 KB gzip) solo lo descarga
// quien abre el dashboard, no los pacientes.
const IndicadoresPage = lazy(() =>
  import('../features/indicadores/IndicadoresPage').then(m => ({ default: m.IndicadoresPage })),
);

function Cargando() {
  return <p className="p-8 text-sm text-muted-foreground">Cargando…</p>;
}

export function AppRouter() {
  return (
    <BrowserRouter>
      <Routes>
        {/* Rutas públicas de pacientes */}
        <Route path="/login" element={<LoginPage />} />
        <Route path="/register" element={<RegisterPage />} />
        {/* Oferta de la lista de espera: se abre desde el enlace del mensaje, sin sesión */}
        <Route path="/oferta/:token" element={<OfertaPage />} />

        {/* Rutas protegidas de pacientes */}
        <Route element={<PrivateRoute />}>
          <Route path="/dashboard" element={<DashboardPage />} />
          <Route path="/citas" element={<CitasPage />} />
          <Route path="/citas/nueva" element={<CrearCitaPage />} />
          <Route path="/citas/confirmacion" element={<ConfirmacionPage />} />
          <Route path="/perfil" element={<PerfilPage />} />
        </Route>

        {/* Login de administrador (público) */}
        <Route path="/admin" element={<AdminLoginPage />} />

        {/* Rutas protegidas de administrador */}
        <Route element={<AdminPrivateRoute />}>
          <Route path="/admin/dashboard" element={<AdminDashboardPage />} />
          <Route path="/admin/afiliados" element={<AfiliadosListPage />} />
          <Route path="/admin/afiliados/nuevo" element={<CrearAfiliadoPage />} />
          <Route path="/admin/afiliados/:id/editar" element={<EditarAfiliadoPage />} />
          <Route path="/admin/citas" element={<AdminCitasPage />} />
          <Route path="/admin/citas/nueva" element={<AdminCrearCitaPage />} />
          <Route path="/admin/medicos" element={<AdminMedicosPage />} />
          <Route path="/admin/medicos/:id" element={<AdminMedicoDetallePage />} />
          <Route path="/admin/horarios" element={<AdminHorariosPage />} />
          <Route path="/admin/lista-espera" element={<AdminListaEsperaPage />} />
          <Route
            path="/admin/indicadores"
            element={<Suspense fallback={<Cargando />}><IndicadoresPage /></Suspense>}
          />
        </Route>

        {/* Fallback */}
        <Route path="*" element={<Navigate to="/dashboard" replace />} />
      </Routes>
    </BrowserRouter>
  );
}
