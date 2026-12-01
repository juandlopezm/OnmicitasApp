"""
Gestión de citas en casos de uso (uno por archivo, una responsabilidad cada uno):

  reglas.py          reloj, zona horaria y reglas de tiempo (puras)
  entrada.py         lectura de ids del cuerpo de la petición
  puertos.py         contratos de los servicios externos (inversión de dependencias)
  pacientes.py       validación del titular y del beneficiario
  base.py            dependencias inyectadas y operaciones compartidas
  agendar.py         AgendarCita       — Saga de creación
  cancelar.py        CancelarCita
  reagendar.py       ReagendarCita     — Saga de cambio de horario
  cambiar_estado.py  CambiarEstadoCita

SchedulingService (services/scheduling_service.py) es la fachada que usan los
routers y los demás módulos; delega aquí.
"""
