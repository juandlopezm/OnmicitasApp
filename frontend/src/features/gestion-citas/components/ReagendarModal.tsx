import { useState, useEffect } from 'react';
import { Dialog } from '@/components/ui/dialog';
import { Button } from '@/components/ui/button';
import { Select, SelectItem } from '@/components/ui/select';
import { DatePicker } from '@/components/ui/date-picker';
import type { Cita, HorarioDisponible, Sede } from '../../../types';
import { getHorariosDisponibles, getSedes, reagendarCita } from '../services/citasService';
import { fechaEnDiasColombia, fechaMinimaReservable, formatearHora } from '../../../utils/dateUtils';
import { useReglasCitas } from '../../../hooks/useReglasCitas';
import { cn } from '@/lib/utils';
import { CheckCircle2 } from 'lucide-react';

interface ReagendarModalProps {
  cita: Cita | null;
  onClose: () => void;
  onSuccess: () => void;
}

export function ReagendarModal({ cita, onClose, onSuccess }: ReagendarModalProps) {
  const [exito, setExito] = useState<string | null>(null);  // id de la cita reagendada
  const mostrarExito = cita !== null && exito === cita.id;
  return (
    <Dialog
      open={cita !== null}
      onClose={onClose}
      title="Reagendar Cita"
      description={mostrarExito ? undefined : cita ? `${cita.especialidadNombre} — ${cita.medicoNombre}` : undefined}
    >
      {mostrarExito ? (
        <div className="flex flex-col items-center gap-4 py-4 text-center">
          <div className="size-14 rounded-full bg-primary/10 text-primary flex items-center justify-center">
            <CheckCircle2 className="size-7" />
          </div>
          <div>
            <p className="font-semibold text-base">¡Cita reagendada correctamente!</p>
            <p className="text-sm text-muted-foreground mt-1">
              Tu cita ha sido actualizada con la nueva fecha y hora.
            </p>
          </div>
          <Button className="w-full" onClick={onClose}>
            Aceptar
          </Button>
        </div>
      ) : (
        // key: cada cita abre un formulario nuevo (sin reiniciar campo por campo en un efecto)
        cita && (
          <FormularioReagendar
            key={cita.id}
            cita={cita}
            onClose={onClose}
            onReagendada={() => { setExito(cita.id); onSuccess(); }}
          />
        )
      )}
    </Dialog>
  );
}

interface FormularioProps {
  cita: Cita;
  onClose: () => void;
  onReagendada: () => void;
}

function FormularioReagendar({ cita, onClose, onReagendada }: FormularioProps) {
  // Mismas reglas que el backend (.env): primer día según la anticipación, último según el horizonte
  const { anticipacionMinimaHoras, diasMaximosReagendar } = useReglasCitas();
  const minFecha = fechaMinimaReservable(anticipacionMinimaHoras);
  const maxFecha = fechaEnDiasColombia(diasMaximosReagendar);

  const [fecha, setFecha] = useState('');
  const [hora, setHora] = useState('');
  const [horarioId, setHorarioId] = useState('');
  const [sedeId, setSedeId] = useState(cita.sedeId ?? '');
  const [sedes, setSedes] = useState<Sede[]>([]);
  const [cargando, setCargando] = useState(false);
  const [error, setError] = useState('');

  useEffect(() => {
    let vigente = true;
    getSedes().then(s => { if (vigente) setSedes(s); }).catch(() => {});
    return () => { vigente = false; };
  }, []);

  // Horarios de la fecha elegida: la respuesta se guarda con su fecha y solo se
  // muestra si coincide con la actual (una respuesta tardía no se mezcla)
  const [resultado, setResultado] = useState<{ fecha: string; horarios: HorarioDisponible[] } | null>(null);
  useEffect(() => {
    if (!fecha) return;
    let vigente = true;
    getHorariosDisponibles(cita.medicoId, fecha)
      .then(horarios => { if (vigente) setResultado({ fecha, horarios }); })
      .catch(() => { if (vigente) setResultado({ fecha, horarios: [] }); });
    return () => { vigente = false; };
  }, [cita.medicoId, fecha]);
  const horarios = resultado?.fecha === fecha ? resultado.horarios : [];
  const cargandoHorarios = !!fecha && resultado?.fecha !== fecha;

  function elegirFecha(valor: string) {
    setFecha(valor);
    setHora('');        // la hora elegida era de la fecha anterior
    setHorarioId('');
  }

  async function handleConfirmar() {
    if (!fecha || !hora || !horarioId || !sedeId) {
      setError('Selecciona fecha, hora y sede.');
      return;
    }
    setCargando(true);
    setError('');
    const respuesta = await reagendarCita(cita.id, sedeId, horarioId);
    setCargando(false);
    if (respuesta.ok) onReagendada();
    else setError(respuesta.error ?? 'Error al reagendar.');
  }

  return (
    <div className="space-y-4">
      {/* Fecha */}
      <div className="flex flex-col gap-1.5">
        <label className="text-sm font-medium">Nueva fecha</label>
        <DatePicker
          value={fecha}
          onChange={elegirFecha}
          minDate={minFecha}
          maxDate={maxFecha}
        />
      </div>

      {/* Horarios */}
      {fecha && (
        <div className="flex flex-col gap-2">
          <label className="text-sm font-medium">Horarios disponibles</label>
          {cargandoHorarios ? (
            <p className="text-sm text-muted-foreground">Cargando horarios…</p>
          ) : horarios.length === 0 ? (
            <p className="text-sm text-muted-foreground">No hay horarios disponibles para esta fecha.</p>
          ) : (
            <div className="horario-grid">
              {horarios.map(h => (
                <button
                  key={h.id}
                  onClick={() => { setHora(h.hora); setHorarioId(h.id); }}
                  className={cn(
                    'px-3 py-2 rounded-lg border-2 text-sm font-medium transition-all',
                    hora === h.hora
                      ? 'border-primary bg-primary text-primary-foreground'
                      : 'border-border hover:border-primary hover:bg-primary/5'
                  )}
                >
                  {formatearHora(h.hora)}
                </button>
              ))}
            </div>
          )}
        </div>
      )}

      {/* Sede */}
      <div className="flex flex-col gap-1.5">
        <label className="text-sm font-medium">Sede</label>
        <Select
          value={sedeId}
          onChange={e => setSedeId(e.target.value)}
          placeholder="-- Selecciona una sede --"
        >
          {sedes.map(s => (
            <SelectItem key={s.id} value={s.id}>{s.nombre} — {s.direccion}</SelectItem>
          ))}
        </Select>
      </div>

      {error && (
        <p className="text-sm text-destructive bg-destructive/10 rounded-lg px-3 py-2">{error}</p>
      )}

      <div className="flex gap-3 pt-2">
        <Button variant="outline" onClick={onClose} disabled={cargando} className="flex-1">
          Cancelar
        </Button>
        <Button
          onClick={handleConfirmar}
          disabled={cargando || !fecha || !hora || !horarioId || !sedeId}
          className="flex-1"
        >
          {cargando ? 'Reagendando...' : 'Confirmar'}
        </Button>
      </div>
    </div>
  );
}
