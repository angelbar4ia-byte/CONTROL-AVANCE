/**
 * Alineación de dos hojas del mismo nivel (migración 0197): la parte pura de la pantalla. NO calcula la alineación (la calcula, valida y confirma el servidor: `POST /planos/{id}/alineacion`);
 * aquí solo se lleva la red de muros de la hoja base a las coordenadas de la hoja de instalaciones con el ajuste que devolvió el servidor, para VERLA sobre la hoja antes de confirmar, y se dicen
 * en palabras el error de ajuste y el estado de una alineación ya confirmada.
 */

import type { GeometriaGeoJson, Punto } from '../geometria';

/** La semejanza hoja base → hoja de instalaciones, tal como la devuelve el servidor (`giro_grados` de +x hacia +y). */
export interface AjusteDeHojas {
  readonly escala: number;
  readonly giro_grados: number;
  readonly tx: number;
  readonly ty: number;
}

/** Lleva un punto de la hoja base a las coordenadas de la hoja de instalaciones: `z_hoja = escala · e^{iθ} · z_base + t`. */
export function aplicarAjuste(ajuste: AjusteDeHojas, p: Punto): Punto {
  const giro = (ajuste.giro_grados * Math.PI) / 180;
  const c = Math.cos(giro) * ajuste.escala;
  const s = Math.sin(giro) * ajuste.escala;
  return [c * p[0] - s * p[1] + ajuste.tx, s * p[0] + c * p[1] + ajuste.ty];
}

interface NodoDeRed {
  readonly id: string;
  readonly x: number;
  readonly y: number;
}
interface TramoDeRed {
  readonly trazo_id: string;
  readonly nodo_ini_id: string;
  readonly nodo_fin_id: string;
}

/** Los tramos de la red de la hoja base ya en las coordenadas de la hoja de instalaciones, uno por uno (línea de dos vértices). Un tramo con un nodo que no está en la red se omite. */
export function murosAlineados(
  red: { readonly nodos: readonly NodoDeRed[]; readonly tramos: readonly TramoDeRed[] },
  ajuste: AjusteDeHojas,
): { readonly id: string; readonly geometry: GeometriaGeoJson }[] {
  const nodos = new Map(red.nodos.map((n) => [n.id, n] as const));
  const salida: { id: string; geometry: GeometriaGeoJson }[] = [];
  for (const t of red.tramos) {
    const a = nodos.get(t.nodo_ini_id);
    const b = nodos.get(t.nodo_fin_id);
    if (!a || !b) continue;
    salida.push({
      id: `alineado-${t.trazo_id}`,
      geometry: { type: 'LineString', coordinates: [aplicarAjuste(ajuste, [a.x, a.y]), aplicarAjuste(ajuste, [b.x, b.y])] },
    });
  }
  return salida;
}

/** El punto del vértice más cercano a `p` dentro de `radio` (unidades de plano), o `p` si no hay ninguno: marcar una esquina es pegarse a su vértice, no apuntar con el ratón. */
export function pegarAlVertice(p: Punto, vertices: readonly Punto[], radio: number): Punto {
  let mejor: Punto = p;
  let distancia = radio;
  for (const v of vertices) {
    const d = Math.hypot(v[0] - p[0], v[1] - p[1]);
    if (d <= distancia) {
      distancia = d;
      mejor = v;
    }
  }
  return mejor;
}

const cm = (m: number) => `${(m * 100).toFixed(m * 100 < 10 ? 1 : 0)} cm`;

/** El error de ajuste en palabras: los dos puntos están a tantos metros en cada hoja y cada uno queda a tantos cm de donde lo pondrían las escalas calibradas. */
export function textoDelError(a: {
  readonly distancia_hoja_m: number;
  readonly distancia_base_m: number;
  readonly residuo_m: number;
  readonly discrepancia_de_escala: number;
}): string {
  return (
    `Los dos puntos están a ${a.distancia_hoja_m.toFixed(2)} m en esta hoja y a ${a.distancia_base_m.toFixed(2)} m en la hoja base: ` +
    `error de ajuste ${cm(a.residuo_m)} por punto (${(a.discrepancia_de_escala * 100).toFixed(1)} % de diferencia de escala).`
  );
}

export type MotivoDeInvalidez = 'version_de_la_hoja' | 'version_de_la_hoja_base' | 'escala_de_la_hoja' | 'escala_de_la_hoja_base' | 'nivel';

/** Qué se le dice a la persona de una alineación ya confirmada: vigente, o invalidada y por qué (no se usa hasta volver a confirmarla). */
export function estadoDeLaAlineacion(a: { readonly vigente: boolean; readonly texto_de_invalidez?: string | null }): { readonly clave: 'vigente' | 'invalidada'; readonly texto: string } {
  if (a.vigente) return { clave: 'vigente', texto: 'Vigente: los recorridos de esta hoja se rutean por los muros de la hoja base.' };
  return {
    clave: 'invalidada',
    texto: `Invalidada (${a.texto_de_invalidez ?? 'cambió una de las hojas'}): no se usa; los recorridos van por los muros de esta hoja hasta que se vuelva a confirmar.`,
  };
}
