import { Link } from 'react-router-dom'
import { useAdminAuth } from '../auth/hooks/useAdminAuth'
import { AdminNavbar } from '../../layout/AdminNavbar'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Users, CalendarDays, CalendarClock, UserPlus, Stethoscope, BarChart3, Hourglass } from 'lucide-react'

export function AdminDashboardPage() {
  const { adminUsuario } = useAdminAuth()

  const accesos = [
    {
      icon: <Users className="size-6 text-primary" />,
      titulo: 'Gestión de Afiliados',
      descripcion: 'Ver, crear y actualizar afiliados (cotizantes y beneficiarios)',
      href: '/admin/afiliados',
      accion: 'Ir a Afiliados',
    },
    {
      icon: <UserPlus className="size-6 text-primary" />,
      titulo: 'Nuevo Afiliado',
      descripcion: 'Registrar un nuevo afiliado en el sistema',
      href: '/admin/afiliados/nuevo',
      accion: 'Crear Afiliado',
    },
    {
      icon: <CalendarDays className="size-6 text-primary" />,
      titulo: 'Gestión de Citas',
      descripcion: 'Ver y actualizar el estado de todas las citas médicas',
      href: '/admin/citas',
      accion: 'Ver Citas',
    },
    {
      icon: <Stethoscope className="size-6 text-primary" />,
      titulo: 'Gestión Médica',
      descripcion: 'Médicos, sedes, especialidades y agenda con calendario',
      href: '/admin/medicos',
      accion: 'Gestionar',
    },
    {
      icon: <CalendarClock className="size-6 text-primary" />,
      titulo: 'Gestión de Horarios',
      descripcion: 'Generar horarios desde las jornadas y registrar días no hábiles',
      href: '/admin/horarios',
      accion: 'Ir a Horarios',
    },
    {
      icon: <Hourglass className="size-6 text-primary" />,
      titulo: 'Lista de espera',
      descripcion: 'Pacientes esperando cupo: prioridad, ofertas enviadas y resultado',
      href: '/admin/lista-espera',
      accion: 'Ver lista',
    },
    {
      icon: <BarChart3 className="size-6 text-primary" />,
      titulo: 'Indicadores',
      descripcion: 'Citas, inasistencia, ocupación y pacientes, en tiempo real',
      href: '/admin/indicadores',
      accion: 'Ver indicadores',
    },
  ]

  return (
    <div className="min-h-screen bg-muted/30">
      <AdminNavbar />
      <main className="max-w-4xl mx-auto px-4 py-8">
        <div className="mb-8">
          <h1 className="text-2xl font-bold">Bienvenido, {adminUsuario?.nombre}</h1>
          <p className="text-muted-foreground text-sm mt-0.5">
            Panel de administración del sistema OmniCitas
          </p>
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4">
          {accesos.map(item => (
            <Card key={item.titulo} className="hover:shadow-md transition-shadow">
              <CardHeader className="pb-3">
                <div className="mb-2">{item.icon}</div>
                <CardTitle className="text-base">{item.titulo}</CardTitle>
                <CardDescription className="text-xs">{item.descripcion}</CardDescription>
              </CardHeader>
              <CardContent>
                <Button asChild size="sm" className="w-full">
                  <Link to={item.href}>{item.accion}</Link>
                </Button>
              </CardContent>
            </Card>
          ))}
        </div>
      </main>
    </div>
  )
}
