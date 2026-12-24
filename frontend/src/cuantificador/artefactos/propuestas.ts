/** «Buscar los iguales» de un mueble: qué se propone de lo encontrado y cómo se guarda lo aceptado. */

import type { Punto } from '../geometria';

export const POR_LLAMADA = 200;

export interface Puesto {
  readonly punto: Punto;
  readonly nombre: string;
  readonly esElMismo: boolean;
}

/** Lo que cae sobre algo ya puesto no se propone (se contaría doble); se dice qué hay, para ponerlo a mano si falta. */
export function sinLoPuesto(centros: readonly Punto[], puestos: readonly Puesto[], radio: number): { libres: Punto[]; aviso: string | null } {
  const libres: Punto[] = [];
  let mismos = 0;
  let otros = 0;
  const nombres = new Set<string>();
  for (const c of centros) {
    const ahi = puestos.filter((p) => Math.hypot(p.punto[0] - c[0], p.punto[1] - c[1]) <= radio);
    if (ahi.length === 0) libres.push(c);
    else if (ahi.some((p) => p.esElMismo)) mismos += 1;
    else {
      otros += 1;
      for (const p of ahi) nombres.add(p.nombre);
    }
  }
  const avisos = [
    mismos === 1 ? '1 ya tenía su mueble puesto y no se propone.' : mismos > 1 ? `${mismos} ya tenían su mueble puesto y no se proponen.` : null,
    otros > 0 ? `${otros === 1 ? '1 no se propone' : `${otros} no se proponen`}: ahí ya hay ${[...nombres].join(', ')}.` : null,
  ].filter(Boolean);
  return { libres, aviso: avisos.join(' ') || null };
}

/** Guarda de 200 en 200. Si una llamada falla, lo anterior ya quedó: se devuelve junto con el error. */
export async function guardarPorPartes<T>(
  cosas: readonly T[],
  guardar: (parte: readonly T[]) => Promise<{ ids: string[]; avisos: string[] }>,
): Promise<{ ids: string[]; avisos: string[]; guardadas: number; error: unknown }> {
  const ids: string[] = [];
  const avisos = new Set<string>();
  let guardadas = 0;
  for (let i = 0; i < cosas.length; i += POR_LLAMADA) {
    const parte = cosas.slice(i, i + POR_LLAMADA);
    try {
      const hecho = await guardar(parte);
      ids.push(...hecho.ids);
      for (const a of hecho.avisos) avisos.add(a);
      guardadas += parte.length;
    } catch (error) {
      return { ids, avisos: [...avisos], guardadas, error };
    }
  }
  return { ids, avisos: [...avisos], guardadas, error: null };
}
