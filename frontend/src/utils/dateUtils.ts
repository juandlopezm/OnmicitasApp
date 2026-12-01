const DIAS = ['Domingo', 'Lunes', 'Martes', 'Miércoles', 'Jueves', 'Viernes', 'Sábado'];
const MESES = [
  'Enero', 'Febrero', 'Marzo', 'Abril', 'Mayo', 'Junio',
  'Julio', 'Agosto', 'Septiembre', 'Octubre', 'Noviembre', 'Diciembre',
];

export function formatearFecha(fecha: string): string {
  // fecha: 'YYYY-MM-DD' → 'Martes, 08 de Abril 2026'
  const [anio, mes, dia] = fecha.split('-').map(Number);
  const date = new Date(anio, mes - 1, dia);
  const nombreDia = DIAS[date.getDay()];
  const nombreMes = MESES[mes - 1];
  return `${nombreDia}, ${String(dia).padStart(2, '0')} de ${nombreMes} ${anio}`;
}

export function formatearHora(hora: string): string {
  // hora: 'HH:mm' → '08:00 AM' / '02:00 PM'
  const [h, m] = hora.split(':').map(Number);
  const periodo = h < 12 ? 'AM' : 'PM';
  const hora12 = h === 0 ? 12 : h > 12 ? h - 12 : h;
  return `${String(hora12).padStart(2, '0')}:${String(m).padStart(2, '0')} ${periodo}`;
}

// Zona horaria de negocio: el backend calcula "hoy" y la anticipación en hora de Colombia
const ZONA_NEGOCIO = 'America/Bogota'
const FORMATO_ISO = new Intl.DateTimeFormat('en-CA', {
  timeZone: ZONA_NEGOCIO, year: 'numeric', month: '2-digit', day: '2-digit',
})

/** Fecha 'YYYY-MM-DD' de un instante, en hora de Colombia. */
export function fechaEnColombia(instante: Date): string {
  return FORMATO_ISO.format(instante)
}

/** Hoy + n días ('YYYY-MM-DD'), contando los días en hora de Colombia como el backend. */
export function fechaEnDiasColombia(n: number): string {
  const [anio, mes, dia] = fechaEnColombia(new Date()).split('-').map(Number)
  const d = new Date(Date.UTC(anio, mes - 1, dia + n))
  return d.toISOString().slice(0, 10)
}

/**
 * Primer día que puede tener horarios reservables: el de (ahora + anticipación)
 * en hora de Colombia. Con 24 h es mañana; con 2 h, hoy; con 48 h, pasado mañana.
 */
export function fechaMinimaReservable(horasAnticipacion: number): string {
  return fechaEnColombia(new Date(Date.now() + horasAnticipacion * 60 * 60 * 1000))
}

/**
 * Primer y último día de un mes ('YYYY-MM-DD'), con `mes` de 0 a 11 como en Date.
 * Se arma el texto directamente: convertir una medianoche local con toISOString()
 * pasa a UTC y, en zonas horarias positivas, devuelve el día anterior.
 */
export function rangoDelMes(anio: number, mes: number): [string, string] {
  const mm = String(mes + 1).padStart(2, '0')
  const ultimo = new Date(anio, mes + 1, 0).getDate()  // día 0 del mes siguiente = último de este
  return [`${anio}-${mm}-01`, `${anio}-${mm}-${String(ultimo).padStart(2, '0')}`]
}

export function obtenerFechaEnDias(n: number): string {
  const d = new Date()
  d.setDate(d.getDate() + n)
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`
}

export function obtenerProximos7Dias(): string[] {
  // Retorna array de fechas YYYY-MM-DD desde mañana
  const dias: string[] = [];
  for (let i = 1; i <= 7; i++) {
    const fecha = new Date();
    fecha.setDate(fecha.getDate() + i);
    const anio = fecha.getFullYear();
    const mes = String(fecha.getMonth() + 1).padStart(2, '0');
    const dia = String(fecha.getDate()).padStart(2, '0');
    dias.push(`${anio}-${mes}-${dia}`);
  }
  return dias;
}
