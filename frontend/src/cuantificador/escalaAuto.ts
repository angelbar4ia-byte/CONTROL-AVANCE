/**
 * Escala automática (Fase 2): proponer la escala de un plano en PDF a partir del texto de su hoja
 * («ESC. 1:50», «ESCALA 1/100»…). **Solo propone:** el error de escala arrastra todas las cantidades,
 * así que nunca se aplica sola; la confirma una persona.
 *
 * El cálculo vale para un PDF a su tamaño de impresión: un punto de PDF mide 1/72 de pulgada de papel,
 * así que con escala 1:N un punto son `0.0254 / 72 × N` metros reales, y una unidad de plano
 * (1 / `ESCALA_PDF` puntos) la parte que le toca. Si el PDF se exportó «ajustado a la hoja», el cuadro
 * de título miente: por eso se muestra cuánto cubriría la hoja, para que alguien lo juzgue.
 *
 * Funciones puras, sin DOM ni React.
 */

const METROS_POR_PUNTO_DE_PAPEL = 0.0254 / 72;

export interface CandidatoDeEscala {
  readonly denominador: number;
  /** El texto de la hoja del que salió. */
  readonly texto: string;
  /** Dice «escala» expresamente: es más fiable que un 1:N suelto (una relación de aspecto, un nivel). */
  readonly rotulada: boolean;
  /** Cuántas veces aparece en la hoja. */
  readonly veces: number;
}

const ROTULADA = /esc(?:ala|\.)?\s*[:=]?\s*1\s*[:/]\s*(\d{1,4})(?!\d)/gi;
const SUELTA = /(?<![\d.,])1\s*:\s*(\d{1,4})(?![\d.,:])/g;

/** Un denominador de escala de arquitectura o ingeniería creíble (1:1 a 1:5000). */
const creible = (n: number): boolean => Number.isInteger(n) && n >= 2 && n <= 5000;

/**
 * Los candidatos que el texto de la hoja sugiere, los más fiables primero: los que dicen «escala»,
 * luego los más repetidos, luego los de denominador menor.
 */
export function candidatosDeEscala(textos: readonly string[]): CandidatoDeEscala[] {
  const unido = textos.join(' ').replace(/\s+/g, ' ');
  const acumulado = new Map<number, { texto: string; rotulada: boolean; veces: number }>();
  const sumar = (denominador: number, texto: string, rotulada: boolean) => {
    if (!creible(denominador)) return;
    const previo = acumulado.get(denominador);
    acumulado.set(denominador, {
      texto: previo && previo.rotulada && !rotulada ? previo.texto : texto,
      rotulada: (previo?.rotulada ?? false) || rotulada,
      veces: (previo?.veces ?? 0) + 1,
    });
  };
  for (const m of unido.matchAll(ROTULADA)) sumar(Number(m[1]), m[0].trim(), true);
  const sinRotuladas = unido.replace(ROTULADA, ' ');
  for (const m of sinRotuladas.matchAll(SUELTA)) sumar(Number(m[1]), m[0].trim(), false);
  return [...acumulado.entries()]
    .map(([denominador, v]) => ({ denominador, ...v }))
    .sort((a, b) => Number(b.rotulada) - Number(a.rotulada) || b.veces - a.veces || a.denominador - b.denominador);
}

/** Metros reales por unidad de plano de un PDF a su tamaño de impresión, con escala 1:`denominador`. */
export function metrosPorUnidad(denominador: number, escalaDelPdf: number): number {
  return (METROS_POR_PUNTO_DE_PAPEL * denominador) / escalaDelPdf;
}

/** Cuánto cubre en la realidad una hoja de `anchoPt` × `altoPt` puntos con esa escala, en metros. */
export function coberturaDeLaHoja(anchoPt: number, altoPt: number, denominador: number): { ancho: number; alto: number } {
  const porPunto = METROS_POR_PUNTO_DE_PAPEL * denominador;
  return { ancho: anchoPt * porPunto, alto: altoPt * porPunto };
}

/** Qué tan fiable es la propuesta: se muestra siempre junto a ella para que quien la acepta sepa cuánto creerle. */
export interface ConfianzaDeEscala {
  readonly nivel: 'alta' | 'media' | 'baja';
  readonly motivo: string;
}

/**
 * La confianza de proponer el primer candidato:
 * - alta: dice «escala» y es la única escala escrita en la hoja;
 * - media: dice «escala» pero la hoja trae otras (detalles a otra escala) o es una relación 1:N suelta y única;
 * - baja: relación 1:N suelta entre varias, sin rótulo «escala».
 * Ninguna se aplica sola: es solo lo que se le muestra a quien confirma.
 */
export function confianzaDeLaPropuesta(candidatos: readonly CandidatoDeEscala[]): ConfianzaDeEscala | null {
  const primero = candidatos[0];
  if (!primero) return null;
  if (primero.rotulada) {
    return candidatos.length === 1
      ? { nivel: 'alta', motivo: 'dice «escala» y es la única escala escrita en la hoja' }
      : { nivel: 'media', motivo: 'dice «escala», pero la hoja trae otras relaciones (detalles a otra escala)' };
  }
  return candidatos.length === 1
    ? { nivel: 'media', motivo: 'es una relación 1:N suelta, sin la palabra «escala»' }
    : { nivel: 'baja', motivo: 'ninguna dice «escala» y hay varias relaciones 1:N' };
}

/** Largo en unidades de plano de la referencia con que se aplica una escala leída de la hoja (como calibrar con dos puntos). */
export const LARGO_DE_REFERENCIA_DE_HOJA = 1000;

/** El cuerpo de `PUT /planos/{id}/escala` que aplica 1:`denominador` de un PDF a su tamaño de impresión. */
export function cuerpoDeEscalaDeHoja(
  denominador: number,
  escalaDelPdf: number,
): { punto_a: [number, number]; punto_b: [number, number]; distancia_m: string } {
  return {
    punto_a: [0, 0],
    punto_b: [LARGO_DE_REFERENCIA_DE_HOJA, 0],
    distancia_m: (metrosPorUnidad(denominador, escalaDelPdf) * LARGO_DE_REFERENCIA_DE_HOJA).toFixed(6),
  };
}
