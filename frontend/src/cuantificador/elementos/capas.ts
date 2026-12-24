/**
 * Las capas de acabado como se editan en pantalla (A1e): qué se ofrece en cada cara, qué se manda al servidor y cuántos m² por metro de muro
 * salen de lo que él midió. Funciones puras (sin React) para probarlas. No calcula cantidades: eso es del servidor.
 */

import type { CapaDeAcabado, CapaDeComposicion, CapaGuardada, CapaPeticion, CapasDelArtefacto } from '@/api/generado/modelo';

export type CaraDeCapa = 'interior' | 'fachada';

/** Una capa de una cara. `nueva`: se eligió del catálogo y aún no se guarda (basta mandar su `capa_id`; el servidor copia lo demás). */
export interface CapaElegida extends CapaGuardada {
  readonly nueva?: boolean;
}

export type CapasPorCara = Readonly<Record<CaraDeCapa, readonly CapaElegida[]>>;

export const SIN_CAPAS: CapasPorCara = { interior: [], fachada: [] };

export function capasDe(capas: CapasDelArtefacto | null | undefined): CapasPorCara {
  return capas ? { interior: capas.interior, fachada: capas.fachada } : SIN_CAPAS;
}

/** Lo ya guardado se manda tal cual; lo recién elegido, solo de qué capa del catálogo se copia. */
export function peticionDeCapa(c: CapaElegida): CapaPeticion {
  if (c.nueva) return { uid: c.uid, capa_id: c.capa_id };
  return {
    uid: c.uid,
    capa_id: c.capa_id,
    nombre: c.nombre,
    dibujo: c.dibujo,
    sigue_bajo_azulejo: c.sigue_bajo_azulejo,
    conceptos: c.conceptos.map((x) => ({ concepto_id: x.concepto_id, clave: x.clave, desde_m: x.desde_m, hasta_m: x.hasta_m })),
  };
}

/** `null` = sin acabados. */
export function peticionDeCapas(capas: CapasPorCara): { interior: CapaPeticion[]; fachada: CapaPeticion[] } | null {
  if (capas.interior.length === 0 && capas.fachada.length === 0) return null;
  return { interior: capas.interior.map(peticionDeCapa), fachada: capas.fachada.map(peticionDeCapa) };
}

const conceptosDeLaCara = (capa: CapaDeAcabado, cara: CaraDeCapa) => capa.conceptos.filter((c) => c.cara === cara);

/** Un identificador que no use ya ninguna capa de las que se conocen. */
export function uidLibre(usados: readonly { readonly uid: string }[]): string {
  const ya = new Set(usados.map((c) => c.uid));
  let n = 1;
  while (ya.has(`n${n}`)) n += 1;
  return `n${n}`;
}

export function capaDelCatalogo(capa: CapaDeAcabado, cara: CaraDeCapa, uid: string): CapaElegida {
  return {
    uid,
    capa_id: capa.id,
    nombre: capa.nombre,
    dibujo: capa.dibujo,
    sigue_bajo_azulejo: capa.sigue_bajo_azulejo,
    conceptos: conceptosDeLaCara(capa, cara).map((c) => ({
      concepto_id: c.concepto_id,
      clave: c.clave,
      desde_m: c.desde_m ?? '0',
      hasta_m: c.hasta_m ?? null,
    })),
    nueva: true,
  };
}

/** Las capas del catálogo que se pueden poner en esa cara: activas, con conceptos para ella y que la cara no lleve ya (salvo la del renglón). */
export function ofrecibles(
  catalogo: readonly CapaDeAcabado[],
  cara: CaraDeCapa,
  puestas: readonly CapaElegida[],
  delRenglon?: CapaElegida,
): CapaDeAcabado[] {
  const ya = new Set(puestas.filter((c) => c !== delRenglon).map((c) => c.capa_id));
  return catalogo.filter((c) => c.activa && !ya.has(c.id) && conceptosDeLaCara(c, cara).length > 0);
}

/** La que agrega «+ Capa»: la primera del catálogo que falte y no repita un concepto de las puestas (el servidor lo rechazaría). */
export function primeraQueFalta(catalogo: readonly CapaDeAcabado[], cara: CaraDeCapa, puestas: readonly CapaElegida[]): CapaDeAcabado | undefined {
  const usados = new Set(puestas.flatMap((c) => c.conceptos.map((x) => x.concepto_id)));
  return ofrecibles(catalogo, cara, puestas).find((c) => !conceptosDeLaCara(c, cara).some((x) => usados.has(x.concepto_id)));
}

export function subirCapa<T>(capas: readonly T[], i: number): T[] {
  const salida = [...capas];
  if (i > 0 && i < salida.length) [salida[i - 1], salida[i]] = [salida[i] as T, salida[i - 1] as T];
  return salida;
}

export interface MedidaPorMetro {
  readonly clave: string;
  readonly m2: number;
}

/**
 * Los m² por metro de muro de cada capa de una cara, con el muro de muestra que midió el servidor. Un muro interior trae los dos lados con lo
 * mismo: se toma uno. `null` = el servidor no midió esa capa.
 */
export function m2PorMetro(medidas: readonly CapaDeComposicion[], cara: CaraDeCapa, uid: string, largoM: number): MedidaPorMetro[] | null {
  const deLaCapa = medidas.filter((m) => m.cara === cara && m.uid === uid);
  if (deLaCapa.length === 0 || !(largoM > 0)) return null;
  const lado = deLaCapa[0]!.lado;
  return deLaCapa.filter((m) => m.lado === lado).map((m) => ({ clave: m.concepto_clave, m2: Number(m.cantidad) / largoM }));
}
