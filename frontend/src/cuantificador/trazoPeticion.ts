/**
 * El cuerpo de `POST /planos/{id}/trazos` de lo que se acaba de dibujar, y a qué medida se enlaza cuando el
 * concepto ya está elegido. Lo comparten el cajón «Guardar trazo» y el **guardado directo**: con un concepto o una
 * medición activos el trazo se guarda al cerrar la figura, sin botón (D-588).
 *
 * Funciones puras, sin DOM ni React.
 */

import type { ConversionPeticion, TrazoPeticion } from '@/api/generado/modelo';
import type { ParteDeAltura } from './AlturaPorPartes';
import { ALTURA_DE_HERRAMIENTA_M } from './alturaDeHerramienta';
import type { Alineacion, Forma } from './formas';
import { aWkt, MEDIDAS_POR_HERRAMIENTA, type GeometriaBase, type MedidaDeTrazo, type Punto } from './geometria';
import type { TipoDeMedicion } from './tipos';

export interface EnlaceDeTrazo {
  readonly actividadId?: string;
  readonly prototipoNodoId?: string;
  readonly matrizId?: string;
  readonly medida: MedidaDeTrazo;
  readonly factor: string;
  /** Cómo cuenta el trazo para el concepto desde que se traza (D-638): con ella el factor es 1 y la base calcula. */
  readonly conversion?: ConversionPeticion;
}

export interface DatosDelTrazo {
  readonly versionPlano: number;
  readonly fuente?: 'pdf' | 'dwg' | 'ifc';
  readonly capa?: string | null;
  readonly herramienta: GeometriaBase;
  readonly puntos: readonly Punto[];
  readonly grosorM?: number | null;
  readonly alineacion?: Alineacion | null;
  readonly pendientePct?: number | null;
  readonly forma?: Forma | null;
  readonly medicionId?: string | null;
  /** La plantilla de muro (artefacto) con que se traza la línea: su altura base cuenta desde que el muro nace. */
  readonly muroPlantillaId?: string | null;
  /** El nivel y la etapa EXPLÍCITOS del muro (0154): con ellos el artefacto elige la mampostería y el concepto de cada parte sin inferirlos del primer enlace. */
  readonly muroNivelId?: string | null;
  readonly muroEtapaId?: string | null;
  /** El nivel (altura de piso a techo) en que se traza el muro: si no cae bajo una losa dibujada, el muro nace con la altura de ese nivel. */
  readonly nivelPisoTechoId?: string | null;
  readonly enlaces: readonly EnlaceDeTrazo[];
}

/** Qué medidas admite lo dibujado: un muro (línea con grosor) también mide su área; una forma estampada se cuenta. */
export function medidasDeLoDibujado(herramienta: GeometriaBase, conGrosor: boolean, conForma: boolean): readonly MedidaDeTrazo[] {
  if (conGrosor) return ['area', 'longitud', 'conteo'];
  if (conForma) return ['conteo', 'area', 'perimetro'];
  return MEDIDAS_POR_HERRAMIENTA[herramienta];
}

export function trazoPeticion(d: DatosDelTrazo): TrazoPeticion {
  const conGrosor = d.herramienta === 'linea' && d.grosorM != null;
  const capa = d.capa?.trim();
  return {
    version_plano: d.versionPlano,
    fuente: d.fuente ?? 'pdf',
    capa: capa ? capa : null,
    geometria_wkt: aWkt(d.herramienta, d.puntos),
    ...(d.medicionId ? { medicion_id: d.medicionId } : {}),
    ...(conGrosor && d.muroPlantillaId ? { muro_plantilla_id: d.muroPlantillaId } : {}),
    ...(conGrosor && d.muroNivelId ? { muro_nivel_id: d.muroNivelId } : {}),
    ...(conGrosor && d.muroEtapaId ? { muro_etapa_id: d.muroEtapaId } : {}),
    ...(conGrosor && d.nivelPisoTechoId ? { nivel_piso_techo_id: d.nivelPisoTechoId } : {}),
    ...(conGrosor && d.alineacion != null ? { grosor_m: String(d.grosorM), alineacion: d.alineacion } : {}),
    ...(d.herramienta === 'linea' && d.pendientePct != null ? { pendiente_pct: String(d.pendientePct) } : {}),
    ...(d.forma
      ? {
          forma: {
            tipo: d.forma.tipo,
            ancho_m: String(d.forma.anchoM),
            alto_m: String(d.forma.altoM),
            rotacion_grados: String(d.forma.rotacionGrados),
            ...(d.forma.nombre ? { nombre: d.forma.nombre } : {}),
            ...(d.forma.tipo === 'libre' && d.forma.vertices
              ? { vertices: d.forma.vertices.map((v) => [v[0], v[1]] as [number, number]) }
              : {}),
          },
        }
      : {}),
    enlaces: d.enlaces.map((e) => ({
      medida: e.medida,
      factor: e.factor,
      ...(e.conversion ? { conversion: e.conversion } : {}),
      ...(e.prototipoNodoId
        ? { prototipo_nodo_id: e.prototipoNodoId }
        : { actividad_id: e.actividadId as string, ...(e.matrizId ? { matriz_concepto_id: e.matrizId } : {}) }),
    })),
  };
}

/**
 * La medida con la que se enlaza **sin preguntar**, según cómo se mide el concepto (por su unidad) y qué se dibujó;
 * `null` si hay que preguntar: un conteo dibujado como área, un área con una polilínea, un concepto derivado (kg)…
 * El volumen se mide con un área (y un espesor en el factor, que se afina en el detalle).
 */
export function medidaDirecta(
  tipo: TipoDeMedicion | null,
  herramienta: GeometriaBase,
  conGrosor: boolean,
  conForma: boolean,
): MedidaDeTrazo | null {
  const admitidas = medidasDeLoDibujado(herramienta, conGrosor, conForma);
  const elegir = (m: MedidaDeTrazo): MedidaDeTrazo | null => (admitidas.includes(m) ? m : null);
  switch (tipo) {
    case 'area':
      // Un área se mide con un polígono; una línea —con o sin grosor— mide su largo y lo vuelve área con la altura y las
      // caras por defecto (el aplanado de un muro): `factorDeLaMedida` pone ese factor. El grosor es del cuerpo del muro
      // (se dibuja y sirve para sus caras), no la medida: antes un muro con grosor sumaba largo × grosor, su planta.
      return herramienta === 'poligono' ? elegir('area') : herramienta === 'linea' ? elegir('longitud') : null;
    case 'lineal':
      return herramienta === 'linea' ? elegir('longitud') : herramienta === 'poligono' ? elegir('perimetro') : null;
    case 'conteo':
      return herramienta === 'punto' || conForma ? elegir('conteo') : null;
    default:
      return null; // volumen (se mide con área y espesor), derivada o sin tipo: se pregunta
  }
}

/**
 * Altura de partida de un muro (m) para convertir su largo en área: el aplanado, la pintura. Es el valor de partida del driver
 * la de la HERRAMIENTA (3.00 m): el plano ya no lee el driver `altura_estandar`. Con una plantilla elegida, la propuesta es su altura base.
 * Los trazos ya guardados conservan su altura (Q1). Se afina en el detalle.
 */
export const ALTURA_POR_DEFECTO_M = ALTURA_DE_HERRAMIENTA_M;
/** Caras por defecto de un muro: las dos. */
export const CARAS_POR_DEFECTO = 2;

/**
 * El factor del enlace directo. Casi siempre 1; una **línea sobre un concepto en m²** (con o sin grosor) mide su largo y lo
 * convierte en área con su altura base (la de la herramienta, 3.00 m) y las caras por defecto: largo × 3.00 × 2 = largo × 6.
 */
export function factorDeLaMedida(
  tipo: TipoDeMedicion | null,
  herramienta: GeometriaBase,
  conGrosor: boolean,
  medida: MedidaDeTrazo,
  alturaM: number = ALTURA_POR_DEFECTO_M,
): string {
  void conGrosor; // el grosor no cambia el factor: con o sin él, largo × altura × caras
  if (tipo === 'area' && herramienta === 'linea' && medida === 'longitud') {
    return String(Number((alturaM * CARAS_POR_DEFECTO).toFixed(6)));
  }
  return '1';
}


/** Lo que se elige antes de trazar un muro sobre un concepto en m² (el panel «Muro · medir por», D-638). */
export interface OpcionesDeMuro {
  readonly mide: 'eje' | 'cara1' | 'cara2';
  readonly cara: 'int' | 'ext';
  readonly lado: 'izq' | 'der';
  /** La altura, como se teclea. */
  readonly alt: string;
  /** Altura por partes (D-627): con partes, la altura única no se usa. */
  readonly partes: readonly ParteDeAltura[];
}

/** Las opciones con que nace un muro, con la altura base que se le pase (la de la plantilla) o, sin ella, la de la herramienta. Mide por el **eje** (el muro, 1 cara):
 *  el defecto de 2 caras duplicaba los m² de la mampostería (repello y fino se piden aparte, con 2 caras). */
export function opcionesDeMuroIniciales(alturaM: number = ALTURA_POR_DEFECTO_M): OpcionesDeMuro {
  return { mide: 'eje', cara: 'int', lado: 'der', alt: String(alturaM), partes: [] };
}

export const OPCIONES_DE_MURO_INICIALES: OpcionesDeMuro = opcionesDeMuroIniciales();

/** La conversión con que nace un muro (o una línea) sobre un concepto en m²: su superficie por caras × altura. Una altura que no
 *  vale cae a `alturaPorDefectoM` (la base). */
export function conversionDeMuro(
  o: OpcionesDeMuro,
  alturaPorDefectoM: number = ALTURA_POR_DEFECTO_M,
  /** `false`: la altura del panel es solo la propuesta (no se tecleó): se manda sin `alt` y el servidor toma la de la zona de losa
   *  bajo la que cae el muro, o la base del artefacto o de la herramienta (3.00 m) si no hay zona. */
  alturaTecleada: boolean = true,
): ConversionPeticion {
  const alt = Number(String(o.alt).replace(',', '.'));
  return {
    modo: 'area',
    mide: o.mide,
    cara: o.cara,
    lado: o.lado,
    ...(alturaTecleada || o.partes.length > 0 ? { alt: Number.isFinite(alt) && alt > 0 ? alt : alturaPorDefectoM } : {}),
    ...(o.partes.length > 0 ? { partes: o.partes.map((p) => ({ ...p })) } : {}),
  } as ConversionPeticion;
}

/** Cómo se dijo que se midió, para la barra: «largo del eje × 3 m de altura», «2 caras × 3 m de altura». */
export function textoDeMuro(o: OpcionesDeMuro, alturaPorDefectoM: number = ALTURA_POR_DEFECTO_M, alturaTecleada: boolean = true): string {
  const alt = conversionDeMuro(o, alturaPorDefectoM).alt ?? alturaPorDefectoM;
  const alturas =
    o.partes.length > 0
      ? `${o.partes.filter((p) => p.suma).length} de ${o.partes.length} partes de altura`
      : alturaTecleada
        ? `${alt} m de altura`
        : `la altura de su zona de losa (o ${alt} m si no cae bajo ninguna)`;
  const base = o.mide === 'eje' ? 'largo del eje' : o.mide === 'cara1' ? `1 cara (${o.cara === 'ext' ? 'exterior' : 'interior'})` : '2 caras';
  return `${base} × ${alturas}`;
}
