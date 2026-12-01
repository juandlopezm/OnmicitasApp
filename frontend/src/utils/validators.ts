import { fechaEnColombia } from './dateUtils';

export function validarEmail(email: string): boolean {
  return /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email);
}

export function validarCampoRequerido(valor: string): string | null {
  if (!valor.trim()) return 'Este campo es requerido';
  return null;
}

// fecha: 'YYYY-MM-DD'; "hoy" en hora de Colombia, como el backend
export function validarFechaNacimiento(fecha: string): string | null {
  if (fecha && fecha > fechaEnColombia(new Date())) return 'La fecha de nacimiento no puede ser futura';
  return null;
}
