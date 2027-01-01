/**
 * De lo que entrega el servidor a lo que se dibuja: qué trazo es muro, losa, tubería, línea principal, mueble o salida, y qué marco lleva cada vano.
 * Solo presentación: aquí no se mide ni se cuenta nada.
 */

import type { ArtefactoColocado, OrigenDeInstalacion, TrazoPropiedades } from '@/api/generado/modelo';

import { claseDeLinea, type ClaseDeLinea } from '../artefactos/marcas';
import { desplazarPolilinea } from '../formas';
import { partesDe, type GeometriaGeoJson } from '../geometria';
import { categoriaDeServicio, type Categoria } from './mostrar';
import { MUEBLES } from './muebles';
import type { Punto } from './nodo';
import { claveDeSalida, SALIDAS } from './salidas';
import { materialDelMuro, type Material } from './tramas';

export interface MuroADibujar {
  readonly id: string;
  /** El eje del cuerpo (ya corrido según su alineación), en unidades de plano. */
  readonly puntos: readonly Punto[];
  /** Metros. */
  readonly grosor: number;
  readonly material: Material | null;
  readonly unidoIni: boolean;
  readonly unidoFin: boolean;
  /** Metros que el cuerpo queda corrido del eje en el marco local del vano (`+y`: a la derecha). */
  readonly corrimiento: number;
}

export interface TuboADibujar {
  readonly id: string;
  readonly clase: 'ac' | 'af' | 'dr' | 'el' | 'ga';
  readonly caminos: readonly (readonly Punto[])[];
  /** La eléctrica: el circuito de la línea y si va por la losa de arriba (continua) o por el piso (punteada). */
  readonly circuito?: number;
  readonly vaPor?: 'techo' | 'piso';
}

export interface LineaADibujar {
  readonly id: string;
  readonly clase: ClaseDeLinea;
  readonly caminos: readonly (readonly Punto[])[];
  /** Uno por línea completa: el símbolo y sus metros; los demás tramos no lo repiten. */
  readonly rotulo: { readonly simbolo: string; readonly metros: number } | null;
}

export interface PiezaADibujar {
  readonly id: string;
  readonly punto: Punto;
  readonly giro: number;
  /** La llave del dibujo en `MUEBLES` o `SALIDAS`. */
  readonly clave: string;
  readonly nombre: string;
  /** El circuito de la salida eléctrica. */
  readonly circuito?: number;
}

export interface OrigenADibujar {
  readonly id: string;
  readonly punto: Punto;
  readonly clase: 'af' | 'dr' | 'el' | 'ga';
  readonly letra: string;
}

export interface MarcoDeVano {
  /** `1`: la cara +y (derecha del muro); `-1`: la -y (izquierda). */
  readonly marco: readonly number[];
  /** Hacia dónde queda la única cara de fachada; `0` si no hay o son las dos. */
  readonly fuera: number;
}

export interface DatosDelDibujo {
  readonly unidadesPorMetro: number;
  readonly muros: readonly MuroADibujar[];
  readonly losas: readonly { readonly id: string; readonly anillo: readonly Punto[] }[];
  readonly tubos: readonly TuboADibujar[];
  readonly lineas: readonly LineaADibujar[];
  readonly muebles: readonly PiezaADibujar[];
  readonly salidas: readonly PiezaADibujar[];
  /** Las salidas sin símbolo (un punto suelto) que van en un circuito: el plano les pone su número. */
  readonly numeros: readonly { readonly id: string; readonly punto: Punto; readonly circuito: number }[];
  readonly origenes: readonly OrigenADibujar[];
  readonly marcos: ReadonlyMap<string, MarcoDeVano>;
  /** Los trazos que la capa dibuja: su figura de siempre se queda (para tocarla) pero no se ve. */
  readonly dibujados: ReadonlySet<string>;
  /** A qué clase de «Mostrar» pertenece cada trazo dibujado. */
  readonly categorias: ReadonlyMap<string, Categoria>;
}

export interface TrazoDeDatos {
  readonly id: string;
  readonly geometry: GeometriaGeoJson;
  readonly properties: Partial<TrazoPropiedades>;
}

const CLASE_DE_SERVICIO = { agua: 'af', agua_caliente: 'ac', drenaje: 'dr', electrica: 'el', gas: 'ga' } as const;
const ORIGEN = { hidraulica: ['af', 'A'], sanitaria: ['dr', 'D'], electrica: ['el', 'E'], gas: ['ga', 'G'] } as const;

/** Las líneas abiertas de una geometría. */
const caminosDe = (geometria: GeometriaGeoJson): Punto[][] => partesDe(geometria).filter((p) => p.tipo === 'linea' && p.puntos.length > 1).map((p) => [...p.puntos]);

function puntoUnico(geometria: GeometriaGeoJson): Punto | null {
  const partes = partesDe(geometria);
  return partes.length === 1 && partes[0]!.tipo === 'punto' && partes[0]!.puntos.length === 1 ? (partes[0]!.puntos[0] as Punto) : null;
}

/** El marco de cantera y el vuelo de un vano, según lo que su artefacto cuenta y a qué da cada lado de su muro. */
export function marcoDelVano(c: Pick<ArtefactoColocado, 'cara_derecha' | 'cara_izquierda' | 'medidas'>): MarcoDeVano {
  // Solo el de cantera: un marco de madera o de herrería no se dibuja así.
  const marcos = (c.medidas ?? []).filter((m) => /marco.*cantera|cantera.*marco/i.test(m.nombre));
  // La cara la dice el servidor; el renglón que no depende de la cara se dibuja por fuera.
  const porFuera = marcos.some((m) => m.cara !== 'interior');
  const porDentro = marcos.some((m) => m.cara === 'interior');
  const lados = [
    [-1, c.cara_izquierda ?? null],
    [1, c.cara_derecha ?? null],
  ] as const;
  const marco = lados.filter(([, cara]) => (cara === 'fachada' && porFuera) || (cara === 'interior' && porDentro)).map(([y]) => y);
  const deFachada = lados.filter(([, cara]) => cara === 'fachada');
  return { marco, fuera: deFachada.length === 1 ? deFachada[0]![0] : 0 };
}

export interface OpcionesDeDatos {
  readonly unidadesPorMetro: number;
  /** Plantilla de muro → su material, para los muros que no traen el suyo. */
  readonly materialDePlantilla?: ReadonlyMap<string, string>;
  readonly origenes?: readonly Pick<OrigenDeInstalacion, 'servicio' | 'trazo_id'>[];
}

export function datosDelDibujo(trazos: readonly TrazoDeDatos[], colocados: readonly ArtefactoColocado[], o: OpcionesDeDatos): DatosDelDibujo {
  const u = o.unidadesPorMetro;
  const muros: MuroADibujar[] = [];
  const losas: { id: string; anillo: readonly Punto[] }[] = [];
  const tubos: TuboADibujar[] = [];
  const lineas: LineaADibujar[] = [];
  const muebles: PiezaADibujar[] = [];
  const salidas: PiezaADibujar[] = [];
  const origenes: OrigenADibujar[] = [];
  const marcos = new Map<string, MarcoDeVano>();
  const dibujados = new Set<string>();
  const porId = new Map(trazos.map((t) => [String(t.id), t]));
  const deLinea = new Map(colocados.filter((c) => (c.lineas?.length ?? 0) > 0).map((c) => [c.en_trazo, c]));

  // Una sola etiqueta por línea completa, en su tramo más largo.
  const largo = (id: string) => caminosDe(porId.get(id)?.geometry ?? { type: 'Point' }).reduce((s, c) => s + c.slice(1).reduce((t, q, i) => t + Math.hypot(q[0] - c[i]![0], q[1] - c[i]![1]), 0), 0);
  const conRotulo = new Map<string, string>();
  for (const [id, c] of deLinea) {
    const linea = `${c.raiz_id}|${c.tipo ?? ''}`;
    const actual = conRotulo.get(linea);
    if (actual === undefined || largo(id) > largo(actual)) conRotulo.set(linea, id);
  }

  for (const t of trazos) {
    const id = String(t.id);
    const p = t.properties;
    const principal = deLinea.get(id);
    const caminos = caminosDe(t.geometry);
    if (principal && caminos.length > 0) {
      const l = principal.lineas![0]!;
      const elRotulo = conRotulo.get(`${principal.raiz_id}|${principal.tipo ?? ''}`) === id;
      lineas.push({
        id, clase: claseDeLinea(principal.simbolo), caminos,
        rotulo: elRotulo ? { simbolo: principal.simbolo ?? principal.nombre, metros: Number(l.largo_m) } : null,
      });
      dibujados.add(id);
    } else if (p.servicio && caminos.length > 0) {
      tubos.push({ id, clase: CLASE_DE_SERVICIO[p.servicio], caminos, ...(p.circuito != null ? { circuito: p.circuito, vaPor: p.va_por ?? 'techo' } : {}) });
      dibujados.add(id);
    } else if (p.losa_zona_id && t.geometry.type === 'Polygon') {
      const anillo = partesDe(t.geometry).find((x) => !x.hueco)?.puntos;
      if (anillo && anillo.length >= 3) {
        losas.push({ id, anillo: [...anillo] });
        dibujados.add(id);
      }
    } else if (Number(p.grosor_m) > 0 && p.alineacion && !p.revestimiento_de && caminos.length > 0) {
      const grosor = Number(p.grosor_m);
      const corre = p.alineacion === 'izquierda' ? grosor / 2 : p.alineacion === 'derecha' ? -grosor / 2 : 0;
      const material = materialDelMuro(p.muro_material ?? (p.muro_plantilla_id ? o.materialDePlantilla?.get(p.muro_plantilla_id) : null));
      for (const c of caminos) {
        muros.push({
          id, grosor, material, corrimiento: -corre,
          puntos: corre === 0 ? c : desplazarPolilinea(c, corre * u),
          unidoIni: (p.conexiones ?? []).some((x) => x.extremo === 'ini'),
          unidoFin: (p.conexiones ?? []).some((x) => x.extremo === 'fin'),
        });
      }
      dibujados.add(id);
    }
  }

  for (const c of colocados) {
    if (c.vano_id !== null) {
      marcos.set(c.vano_id, marcoDelVano(c));
      continue;
    }
    if (c.trazo_id === null || !c.simbolo) continue;
    const t = porId.get(c.trazo_id);
    const punto = t ? puntoUnico(t.geometry) : null;
    if (!punto) continue;
    const salida = claveDeSalida(c.simbolo, c.tipo);
    const circuito = t?.properties.circuito;
    const pieza = { id: c.trazo_id, punto, giro: Number(c.giro_grados ?? 0), nombre: c.nombre, ...(circuito != null ? { circuito } : {}) };
    if (MUEBLES[c.simbolo]) muebles.push({ ...pieza, clave: c.simbolo });
    else if (SALIDAS[salida]) salidas.push({ ...pieza, clave: salida });
    else continue; // un artefacto propio sin dibujo se queda con su marca de siempre
    dibujados.add(c.trazo_id);
  }

  for (const origen of o.origenes ?? []) {
    const t = porId.get(origen.trazo_id);
    const punto = t ? puntoUnico(t.geometry) : null;
    if (!punto) continue;
    const [clase, letra] = ORIGEN[origen.servicio];
    origenes.push({ id: origen.trazo_id, punto, clase, letra });
    dibujados.add(origen.trazo_id);
  }

  const conPieza = new Set(colocados.map((c) => c.trazo_id));
  const numeros = trazos.flatMap((t) => {
    const punto = t.properties.circuito != null && !conPieza.has(String(t.id)) ? puntoUnico(t.geometry) : null;
    return punto ? [{ id: String(t.id), punto, circuito: t.properties.circuito! }] : [];
  });

  const categorias = new Map<string, Categoria>();
  const poner = (id: string, c: Categoria | null) => c && categorias.set(id, c);
  muros.forEach((m) => poner(m.id, 'muros'));
  losas.forEach((l) => poner(l.id, 'losa'));
  [...tubos, ...lineas].forEach((t) => poner(t.id, categoriaDeServicio(t.clase)));
  muebles.forEach((m) => poner(m.id, 'muebles'));
  salidas.forEach((s) => poner(s.id, categoriaDeServicio(SALIDAS[s.clave]!.servicio)));
  origenes.forEach((q) => poner(q.id, categoriaDeServicio(q.clase)));

  return { unidadesPorMetro: u, muros, losas, tubos, lineas, muebles, salidas, numeros, origenes, marcos, dibujados, categorias };
}
