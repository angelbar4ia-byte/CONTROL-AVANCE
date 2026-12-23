/**
 * Geometría de los clics sobre la red de muros para los castillos y para partir un tramo (fase 2.2).
 *
 * Los nodos y los tramos vienen del servidor (`GET /planos/{id}/red-de-muros`): un tramo va de su nodo inicial al final y su largo de nodo a nodo está en metros.
 * Aquí solo se traduce un clic (en unidades de plano) a «qué tramo y a cuántos metros de su nodo inicial»; el servidor valida (largo mínimo, vanos, revestimientos).
 */

export interface NodoDeClic {
  readonly id: string;
  readonly x: number;
  readonly y: number;
}

export interface TramoDeClic {
  readonly trazo_id: string;
  readonly nodo_ini_id: string;
  readonly nodo_fin_id: string;
  /** De nodo a nodo, en metros. */
  readonly largo_m: number;
}

export interface ClicSobreTramo {
  readonly trazoId: string;
  /** Metros desde el nodo inicial del tramo (a 3 decimales). */
  readonly distanciaM: number;
  readonly largoM: number;
  /** La proyección del clic sobre el tramo, en unidades de plano. */
  readonly punto: readonly [number, number];
}

/** El tramo más cercano al clic `p` dentro de `tolerancia` (unidades de plano) y a cuántos metros de su nodo inicial cae la proyección; `null` si ninguno está tan cerca. */
export function tramoBajoElClic(
  nodos: readonly NodoDeClic[],
  tramos: readonly TramoDeClic[],
  p: readonly [number, number],
  tolerancia: number,
): ClicSobreTramo | null {
  const porId = new Map(nodos.map((n) => [n.id, n]));
  let mejor: ClicSobreTramo | null = null;
  let distancia = Math.max(tolerancia, 0);
  for (const t of tramos) {
    const a = porId.get(t.nodo_ini_id);
    const b = porId.get(t.nodo_fin_id);
    if (!a || !b) continue;
    const dx = b.x - a.x;
    const dy = b.y - a.y;
    const largo2 = dx * dx + dy * dy;
    if (largo2 === 0) continue;
    const k = Math.min(Math.max(((p[0] - a.x) * dx + (p[1] - a.y) * dy) / largo2, 0), 1);
    const qx = a.x + dx * k;
    const qy = a.y + dy * k;
    const d = Math.hypot(p[0] - qx, p[1] - qy);
    if (d <= distancia) {
      distancia = d;
      mejor = { trazoId: t.trazo_id, distanciaM: Math.round(k * t.largo_m * 1000) / 1000, largoM: t.largo_m, punto: [qx, qy] };
    }
  }
  return mejor;
}

/** Lo que de un castillo importa para decir de dónde viene y dibujarlo (lo demás del servidor no hace falta aquí). */
export interface CastilloParaMostrar {
  readonly id: string;
  readonly elemento_ref: string;
  readonly origen: string;
  readonly suprimido: boolean;
  readonly movido: boolean;
  readonly tipo_a_mano?: boolean | null;
  readonly fuente?: string | null;
  readonly x?: number | null;
  readonly y?: number | null;
  readonly cargo_tramo_id?: string | null;
  readonly tramo_id?: string | null;
  readonly nodo_id?: string | null;
  readonly distancia_m?: number | string | null;
  readonly ancho_m?: number | string | null;
  /** Lo que sube el castillo y se paga (lo da el servidor). */
  readonly alto_m?: number | string | null;
  readonly nivel_numero?: number | null;
  readonly nivel_etiqueta?: string | null;
}

/**
 * De dónde viene un castillo, en palabras de obra: «Del artefacto», «De la hoja», «A mano», «Movido» o «Tipo cambiado» (los dos últimos juntos si se hicieron los dos). Nunca el
 * código interno de la regla que lo puso.
 */
export function origenDelCastillo(c: CastilloParaMostrar): string {
  if (c.origen === 'manual') return 'A mano';
  const cambios = [c.movido ? 'Movido' : null, c.tipo_a_mano ? 'Tipo cambiado' : null].filter((x): x is string => x !== null);
  if (cambios.length > 0) return cambios.join(' · ');
  return c.fuente === 'artefacto' ? 'Del artefacto' : 'De la hoja';
}

const ES_CAMBIADO = (c: CastilloParaMostrar) => c.origen !== 'manual' && (c.movido || c.tipo_a_mano === true);

/** «4 castillos: 3 del artefacto, 1 cambiado» (los quitados no cuentan como castillos; se dicen aparte). */
export function resumenDeCastillos(castillos: readonly CastilloParaMostrar[]): string {
  const vivos = castillos.filter((c) => !c.suprimido);
  const quitados = castillos.length - vivos.length;
  const cambiados = vivos.filter(ES_CAMBIADO).length;
  const resto = vivos.filter((c) => !ES_CAMBIADO(c));
  const partes = [
    [resto.filter((c) => c.origen !== 'manual' && c.fuente === 'artefacto').length, 'del artefacto', 'del artefacto'],
    [resto.filter((c) => c.origen !== 'manual' && c.fuente !== 'artefacto').length, 'de la hoja', 'de la hoja'],
    [resto.filter((c) => c.origen === 'manual').length, 'a mano', 'a mano'],
    [cambiados, 'cambiado', 'cambiados'],
    [quitados, 'quitado', 'quitados'],
  ] as const;
  const dichas = partes.filter(([n]) => n > 0).map(([n, uno, varios]) => `${n} ${n === 1 ? uno : varios}`);
  const total = `${vivos.length} ${vivos.length === 1 ? 'castillo' : 'castillos'}`;
  return dichas.length === 0 ? total : `${total}: ${dichas.join(', ')}`;
}

/** Los castillos que carga un muro (el tramo al que se les resta el ancho). */
export function castillosDelMuro<T extends CastilloParaMostrar>(castillos: readonly T[], trazoId: string): T[] {
  return castillos.filter((c) => (c.cargo_tramo_id ?? c.tramo_id) === trazoId);
}

/** Lo que pide un muro (de `pedidos` de la hoja). */
export interface PedidoDeMuro {
  readonly tramo_id: string;
  readonly con_artefacto: boolean;
  readonly pide: boolean;
  readonly nodo_ref?: string | null;
  readonly inter_ref?: string | null;
  readonly inter_sep_m?: number | string | null;
}

/** El título del panel: lo que pide el artefacto del muro («K-2 cada 3.00 m», «K-1 en extremos y K-2 cada 2.50 m») o «Castillos de la hoja» si no tiene artefacto. */
export function loQuePideElMuro(pedido: PedidoDeMuro | undefined): string {
  if (!pedido || !pedido.con_artefacto) return 'Castillos de la hoja';
  if (!pedido.pide) return 'Sin castillos: el artefacto no los lleva';
  const cada = pedido.inter_ref && pedido.inter_sep_m != null ? `${pedido.inter_ref} cada ${Number(pedido.inter_sep_m).toFixed(2)} m` : null;
  if (cada && pedido.nodo_ref && pedido.nodo_ref !== pedido.inter_ref) return `${pedido.nodo_ref} en extremos y ${cada}`;
  if (cada) return cada;
  return pedido.nodo_ref ? `${pedido.nodo_ref} en extremos` : 'Sin castillos: el artefacto no los lleva';
}

/** Los niveles (altura de piso a techo) donde están parados los castillos de un muro, de abajo hacia arriba. Un muro que cruza de un nivel a otro dice los dos. */
export function nivelesDelMuro(castillos: readonly CastilloParaMostrar[]): { readonly numero: number; readonly etiqueta: string }[] {
  const por: Map<number, string> = new Map();
  for (const c of castillos) if (!c.suprimido && c.nivel_numero != null && c.nivel_etiqueta) por.set(c.nivel_numero, c.nivel_etiqueta);
  return [...por.entries()].sort((a, b) => a[0] - b[0]).map(([numero, etiqueta]) => ({ numero, etiqueta }));
}

/** El eje de un muro en la planta: sus dos puntas (unidades de plano) y su largo en metros. */
export interface EjeDeMuro {
  readonly ini: readonly [number, number];
  readonly fin: readonly [number, number];
  readonly largoM: number;
}

/** (a lo largo en m, de lado en m) de un punto del plano respecto al eje de un muro. */
function sobreElEje(eje: EjeDeMuro, x: number, y: number): { readonly alo: number; readonly lado: number } | null {
  const dx = eje.fin[0] - eje.ini[0];
  const dy = eje.fin[1] - eje.ini[1];
  const largoPlano = Math.hypot(dx, dy);
  if (largoPlano === 0) return null;
  const metrosPorUnidad = eje.largoM / largoPlano;
  const alo = (((x - eje.ini[0]) * dx + (y - eje.ini[1]) * dy) / largoPlano) * metrosPorUnidad;
  const lado = (Math.abs((x - eje.ini[0]) * dy - (y - eje.ini[1]) * dx) / largoPlano) * metrosPorUnidad;
  return { alo, lado };
}

/** A cuántos metros del inicio del muro está un castillo: los de las puntas dicen 0.00 y el largo, no «en un nodo». `null` si no se sabe. */
export function distanciaEnElMuro(c: CastilloParaMostrar, trazoId: string, eje: EjeDeMuro | undefined): number | null {
  if (c.tramo_id === trazoId && c.distancia_m != null) return Number(c.distancia_m);
  if (!eje || c.x == null || c.y == null) return null;
  const p = sobreElEje(eje, c.x, c.y);
  if (!p) return null;
  return Math.min(Math.max(p.alo, 0), eje.largoM);
}

/** Los castillos de las puntas del muro que se cuentan en otro muro (la esquina se paga una vez): se dicen aparte para que no parezca que faltan. */
export function enLaEsquinaContadosEnOtroMuro<T extends CastilloParaMostrar>(castillos: readonly T[], trazoId: string, eje: EjeDeMuro | undefined): T[] {
  if (!eje) return [];
  return castillos.filter((c) => {
    if (c.suprimido || c.x == null || c.y == null || (c.cargo_tramo_id ?? c.tramo_id) === trazoId) return false;
    const p = sobreElEje(eje, c.x, c.y);
    return p !== null && p.lado <= 0.3 && (Math.abs(p.alo) <= 0.2 || Math.abs(p.alo - eje.largoM) <= 0.2);
  });
}

/** El tipo de cada castillo, legible en la planta sin abrir nada («K-2»); el elegido va entre corchetes. */
export function etiquetasDeCastillos(
  castillos: readonly CastilloParaMostrar[],
  elegido: string | null,
): { readonly tipo: 'longitud'; readonly punto: readonly [number, number]; readonly texto: string }[] {
  return castillos
    .filter((c) => !c.suprimido && c.x != null && c.y != null)
    .map((c) => ({ tipo: 'longitud' as const, punto: [c.x as number, c.y as number] as const, texto: c.id === elegido ? `[${c.elemento_ref}]` : c.elemento_ref }));
}

/** Lo que dice el panel de los niveles de un muro: con uno, «Nivel 1 PB +3.00»; con varios, «Castillos en los niveles 1 y 2» (tres o más: «1, 2 y 3»). Sin niveles, nada. */
export function rotuloDeNiveles(niveles: readonly { readonly numero: number; readonly etiqueta: string }[]): string | null {
  if (niveles.length === 0) return null;
  if (niveles.length === 1) return `Nivel ${niveles[0]!.etiqueta}`;
  const numeros = niveles.map((n) => String(n.numero));
  return `Castillos en los niveles ${numeros.slice(0, -1).join(', ')} y ${numeros[numeros.length - 1]}`;
}

/**
 * En qué renglón va el rótulo de cada castillo: los de castillos cercanos se escalonan hacia arriba para no encimarse. ``cercania`` es el ancho de una letra en unidades de plano
 * (``px`` × el ancho de un carácter) y ``alto`` lo que ocupa un renglón. Lo decide el orden de izquierda a derecha, así que no cambia al arrastrar otro castillo.
 */
export function renglonesDeRotulos(
  rotulos: readonly { readonly id: string; readonly x: number; readonly y: number; readonly letras: number }[],
  letra: number,
  alto: number,
): Map<string, number> {
  const puestos: { x: number; y: number; ancho: number; renglon: number }[] = [];
  const salida = new Map<string, number>();
  for (const r of [...rotulos].sort((a, b) => a.x - b.x || a.y - b.y)) {
    const ancho = r.letras * letra;
    let renglon = 0;
    while (puestos.some((p) => p.renglon === renglon && Math.abs(p.x - r.x) < (p.ancho + ancho) / 2 + letra && Math.abs(p.y - r.y) < alto)) renglon += 1;
    puestos.push({ x: r.x, y: r.y, ancho, renglon });
    salida.set(r.id, renglon);
  }
  return salida;
}

/** El castillo más cercano al clic dentro de `tolerancia` (unidades de plano); `null` si ninguno está tan cerca. Los quitados no se eligen en la planta. */
export function castilloBajoElClic<T extends CastilloParaMostrar>(castillos: readonly T[], p: readonly [number, number], tolerancia: number): T | null {
  let mejor: T | null = null;
  let distancia = Math.max(tolerancia, 0);
  for (const c of castillos) {
    if (c.suprimido || c.x == null || c.y == null) continue;
    const d = Math.hypot(p[0] - c.x, p[1] - c.y);
    if (d <= distancia) {
      distancia = d;
      mejor = c;
    }
  }
  return mejor;
}

/** Un castillo ya listo para dibujarse a escala sobre su muro: su ancho a lo largo y el grosor del muro a lo ancho. Todo en unidades de plano salvo lo que dice metros. */
export interface CastilloEnPlanta {
  readonly id: string;
  /** El muro a lo largo del cual se arrastra (el tramo donde cuelga o, si cuelga de un nodo, el que lo carga). */
  readonly trazoId: string;
  readonly x: number;
  readonly y: number;
  /** Hacia dónde corre el muro, en grados. */
  readonly angulo: number;
  readonly anchoPlano: number;
  readonly grosorPlano: number;
  readonly tipo: string;
  /** Lo que se ve de él: «movido», «otro tipo» o «a mano» (vacío si es tal cual lo pone el artefacto o la hoja). */
  readonly ajuste: 'movido' | 'otro tipo' | 'a mano' | null;
  /** Distancia desde el inicio del muro, en unidades de plano, y el largo del muro (también en unidades de plano). */
  readonly distanciaPlano: number;
  readonly largoPlano: number;
  /** Metros por unidad de plano de este muro (para leer las distancias mientras se arrastra). */
  readonly metrosPorUnidad: number;
}

interface NodoConXY {
  readonly id: string;
  readonly x: number;
  readonly y: number;
}
interface TramoConLargo {
  readonly trazo_id: string;
  readonly nodo_ini_id: string;
  readonly nodo_fin_id: string;
  readonly largo_m: number;
  readonly grosor_m: string;
}

/** Los castillos (sin los quitados) con lo que hace falta para dibujarlos a escala sobre su muro, arrastrarlos y leer las distancias. */
export function castillosEnPlanta(castillos: readonly CastilloParaMostrar[], nodos: readonly NodoConXY[], tramos: readonly TramoConLargo[]): CastilloEnPlanta[] {
  const porNodo = new Map(nodos.map((n) => [n.id, n]));
  const porTramo = new Map(tramos.map((t) => [t.trazo_id, t]));
  const salida: CastilloEnPlanta[] = [];
  for (const c of castillos) {
    if (c.suprimido || c.x == null || c.y == null) continue;
    const trazoId = c.tramo_id ?? c.cargo_tramo_id;
    const t = trazoId ? porTramo.get(trazoId) : undefined;
    const a = t ? porNodo.get(t.nodo_ini_id) : undefined;
    const b = t ? porNodo.get(t.nodo_fin_id) : undefined;
    if (!t || !a || !b || !trazoId) continue;
    const largoPlano = Math.hypot(b.x - a.x, b.y - a.y);
    if (largoPlano === 0 || t.largo_m <= 0) continue;
    const metrosPorUnidad = t.largo_m / largoPlano;
    const ancho = c.ancho_m;
    const distancia = Math.hypot(c.x - a.x, c.y - a.y);
    salida.push({
      id: c.id,
      trazoId,
      x: c.x,
      y: c.y,
      angulo: (Math.atan2(b.y - a.y, b.x - a.x) * 180) / Math.PI,
      anchoPlano: Number(ancho ?? 0.15) / metrosPorUnidad,
      grosorPlano: Number(t.grosor_m) / metrosPorUnidad,
      tipo: c.elemento_ref,
      ajuste: c.origen === 'manual' ? 'a mano' : c.movido ? 'movido' : c.tipo_a_mano ? 'otro tipo' : null,
      distanciaPlano: distancia,
      largoPlano,
      metrosPorUnidad,
    });
  }
  return salida;
}

/** Por tipo, cuántas piezas y cuántos metros suben (lo que se paga: el alto de cada una, que da el servidor), sin los quitados: la tablita del panel del muro. */
export function tablaPorTipo(castillos: readonly CastilloParaMostrar[]): { tipo: string; piezas: number; metros: number }[] {
  const por = new Map<string, { piezas: number; metros: number }>();
  for (const c of castillos) {
    if (c.suprimido) continue;
    const f = por.get(c.elemento_ref) ?? { piezas: 0, metros: 0 };
    f.piezas += 1;
    f.metros += Number(c.alto_m ?? 0);
    por.set(c.elemento_ref, f);
  }
  return [...por.entries()].sort(([a], [b]) => a.localeCompare(b)).map(([tipo, f]) => ({ tipo, piezas: f.piezas, metros: Math.round(f.metros * 1000) / 1000 }));
}

/** Dónde agregar un castillo en un muro: a la mitad del hueco más largo entre los castillos que ya tiene (y las puntas del tramo), en metros desde su inicio. */
export function lugarParaAgregar(distanciasM: readonly number[], largoM: number): number {
  const puntos = [0, largoM, ...distanciasM].filter((d) => Number.isFinite(d)).sort((a, b) => a - b);
  let mejor = { desde: 0, largo: -1 };
  for (let i = 0; i + 1 < puntos.length; i += 1) {
    const hueco = (puntos[i + 1] as number) - (puntos[i] as number);
    if (hueco > mejor.largo) mejor = { desde: puntos[i] as number, largo: hueco };
  }
  return Math.round((mejor.desde + Math.max(mejor.largo, 0) / 2) * 1000) / 1000;
}
