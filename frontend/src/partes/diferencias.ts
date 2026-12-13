/**
 * El resumen de diferencias de una parte (fase 4.1; D-659 §4): lo que dice el servidor, puesto en palabras. No decide nada: qué cambia y si se puede aceptar lo calcula el backend.
 */

import { fmtMXN } from '@/lib/formato';

export interface ResumenCorto {
  readonly n_suben: number;
  readonly n_bajan: number;
  readonly n_iguales: number;
  readonly n_sin_medir: number;
  readonly delta_importe: string;
}

/** «2 suben · 1 baja · +$1,250.00», o «Sin cambios» si lo medido coincide (o nada se ha medido). */
export function textoDelResumen(r: ResumenCorto): string {
  const partes: string[] = [];
  if (r.n_suben > 0) partes.push(`${r.n_suben} ${r.n_suben === 1 ? 'sube' : 'suben'}`);
  if (r.n_bajan > 0) partes.push(`${r.n_bajan} ${r.n_bajan === 1 ? 'baja' : 'bajan'}`);
  if (partes.length === 0) return r.n_iguales > 0 ? 'Lo medido coincide con el presupuesto' : 'Sin cambios';
  partes.push(textoDelDelta(r.delta_importe));
  return partes.join(' · ');
}

/** «+$1,250.00», «−$100.00» o «$0.00». */
export function textoDelDelta(delta: string | number): string {
  const n = Number(delta);
  if (!Number.isFinite(n) || n === 0) return fmtMXN(0);
  return `${n > 0 ? '+' : '−'}${fmtMXN(Math.abs(n))}`;
}

export function hayCambios(r: Pick<ResumenCorto, 'n_suben' | 'n_bajan'>): boolean {
  return r.n_suben + r.n_bajan > 0;
}
