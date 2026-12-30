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

/**
 * Borra de 200 en 200. Los puntos de mueble y de salida van primero: sus líneas se van con ellos (el servidor las nombra) y ya no se piden.
 * Si una llamada falla, lo anterior ya quedó borrado: se devuelve junto con lo que falta.
 */
export async function borrarPorPartes(
  ids: readonly string[],
  primero: ReadonlySet<string>,
  borrar: (parte: string[]) => Promise<{ con_su_mueble: readonly string[] }>,
): Promise<{ borrados: string[]; conSuMueble: string[]; faltan: string[]; error: unknown }> {
  let faltan = [...ids.filter((id) => primero.has(id)), ...ids.filter((id) => !primero.has(id))];
  const borrados: string[] = [];
  const conSuMueble = new Set<string>();
  const pedidos = new Set(ids);
  while (faltan.length > 0) {
    const parte = faltan.slice(0, POR_LLAMADA);
    try {
      const r = await borrar(parte);
      const idas = r.con_su_mueble.filter((id) => pedidos.has(id));
      for (const id of idas) conSuMueble.add(id);
      const fuera = new Set([...parte, ...idas]);
      // Una línea que venía en esta misma llamada se cuenta una vez.
      borrados.push(...fuera);
      faltan = faltan.filter((id) => !fuera.has(id));
    } catch (error) {
      return { borrados, conSuMueble: [...conSuMueble], faltan, error };
    }
  }
  return { borrados, conSuMueble: [...conSuMueble], faltan, error: null };
}

// La frase del servidor por cada origen sin marcar (`autotrazo_de_instalaciones.py`).
// Agua y drenaje también se resuelven trazando su línea principal (I2): el servidor lo dice en la misma frase.
const FALTA_ORIGEN =
  /Falta marcar (.+?)(?:, o trazar (la línea de (?:agua|drenaje)),)? en esta hoja: el mueble no trae recorrido\. Marca ese origen(?: o traza la línea)? y el recorrido se traza solo\./g;
const ORDEN_DE_ORIGENES = ['toma o hidroneumático', 'bajada de aguas negras', 'centro de carga', 'tanque de gas'];

/** Al poner varios, los orígenes que faltan se dicen juntos y una sola vez; lo demás queda como vino, sin repetirse. */
export function resumirAvisos(avisos: readonly string[]): string[] {
  const faltan = new Set<string>();
  const resto = new Set<string>();
  const lineas = new Set<string>();
  for (const aviso of avisos) {
    const sobra = aviso.replace(FALTA_ORIGEN, (_, origen: string, linea: string | undefined) => {
      if (linea) lineas.add(linea);
      faltan.add(origen.replace(/^(el|la) /, '').replace(' o el ', ' o '));
      return '';
    });
    const texto = sobra.replace(/\s+/g, ' ').trim();
    if (texto) resto.add(texto);
  }
  const origenes = [...faltan].sort((a, b) => ORDEN_DE_ORIGENES.indexOf(a) - ORDEN_DE_ORIGENES.indexOf(b));
  const ultimo = origenes.pop();
  if (ultimo === undefined) return [...resto];
  const junto =
    origenes.length === 0
      ? `Falta un origen en esta hoja: ${ultimo}. Márcalo y los recorridos se trazan solos.`
      : `Faltan orígenes en esta hoja: ${origenes.join(', ')} y ${ultimo}. Márcalos y los recorridos se trazan solos.`;
  const tambien = lineas.size === 0 ? [] : [`También sirve trazar ${[...lineas].sort().join(' y ')}.`];
  return [junto, ...tambien, ...resto];
}
