/**
 * Reglas de UX del modo «Solicitud» del Cuantificador (fase S2 de la solicitud de cambio; D-660).
 *
 * El residente marca sobre el plano lo que cambia o se amplía, con el mismo trazo simple del resto del Cuantificador. Esas marcas **no son trazos del proyecto**: caen en la
 * solicitud (su borrador) y el proyecto no cambia hasta que Control de obra autoriza. Sin lógica de negocio: lo que vale lo decide el servidor
 * (`domain/cuantificacion/solicitud_en_plano.py`); esto elige la medida que cabe, arma la petición y dice en claro qué falta.
 *
 * Funciones puras, sin DOM ni React.
 */

import type { MarcaDeSolicitudPeticion } from '@/api/generado/modelo';
import { ALTURA_DE_HERRAMIENTA_M } from '../alturaDeHerramienta';
import { aWkt, type GeometriaBase, type MedidaDeTrazo, type Punto } from '../geometria';
import { medidaDirecta } from '../trazoPeticion';
import { tipoDeMedicion, type TipoDeMedicion } from '../tipos';

/** Lo que se marca sobre el plano: más cantidad de lo que existe, una partida del catálogo o un trabajo fuera de catálogo. La sustitución se pide tecleada. */
export const TIPOS_DESDE_PLANO = [
  { valor: 'extra_catalogo', etiqueta: 'Más cantidad de algo que ya está' },
  { valor: 'alta_catalogo', etiqueta: 'Partida del catálogo que faltaba' },
  { valor: 'fuera_catalogo', etiqueta: 'Trabajo fuera de catálogo' },
] as const;

export type TipoDesdePlano = (typeof TIPOS_DESDE_PLANO)[number]['valor'];

/** Solo el residente solicita (§4), así que solo él marca. */
export function puedeMarcarEnSolicitud(rol: string | null | undefined): boolean {
  return rol === 'residente';
}

/** Lo que se eligió pedir; es la identidad de la línea: varias marcas del mismo objetivo suman en una sola. */
export interface ObjetivoElegido {
  readonly tipo: TipoDesdePlano;
  readonly actividadId: string;
  readonly conceptoId: string;
  readonly descripcion: string;
  readonly unidadId: string;
}

export const OBJETIVO_VACIO: ObjetivoElegido = {
  tipo: 'extra_catalogo',
  actividadId: '',
  conceptoId: '',
  descripcion: '',
  unidadId: '',
};

/** ¿Ya se puede marcar? Cada tipo pide lo suyo: la actividad, el concepto o la descripción con su unidad (no se inventan claves). */
export function objetivoCompleto(o: ObjetivoElegido): boolean {
  switch (o.tipo) {
    case 'extra_catalogo':
      return o.actividadId !== '';
    case 'alta_catalogo':
      return o.conceptoId !== '';
    case 'fuera_catalogo':
      return o.descripcion.trim() !== '' && o.unidadId !== '';
  }
}

/** Lo que falta para poder marcar, en claro. */
export function faltaParaMarcar(o: ObjetivoElegido): string | null {
  if (objetivoCompleto(o)) return null;
  switch (o.tipo) {
    case 'extra_catalogo':
      return 'Elige la actividad de la que pides más cantidad.';
    case 'alta_catalogo':
      return 'Elige el concepto del catálogo que faltaba.';
    case 'fuera_catalogo':
      return o.descripcion.trim() === '' ? 'Describe el trabajo fuera de catálogo.' : 'Elige la unidad del trabajo.';
  }
}

/** Cómo se mide lo que se pide, según su unidad. `null` si la unidad no se reconoce (cualquier figura cabe). */
export function tipoDeLoPedido(unidad: string | null | undefined): TipoDeMedicion | null {
  return tipoDeMedicion(unidad);
}

/** La medida con la que se marca: la misma regla del trazo directo. `null` si la figura no mide lo que pide la unidad (un conteo dibujado como área, por ejemplo). */
export function medidaDeLaMarca(tipo: TipoDeMedicion | null, herramienta: GeometriaBase): MedidaDeTrazo | null {
  if (tipo === null) {
    // Una unidad que no se reconoce: lo natural de cada figura.
    return herramienta === 'poligono' ? 'area' : herramienta === 'linea' ? 'longitud' : 'conteo';
  }
  return medidaDirecta(tipo, herramienta, false, false);
}

/** El factor: una **línea sobre un concepto en m²** (un muro) se vuelve área con su altura (el eje, 1 cara); lo demás vale 1. */
export function factorDeLaMarca(tipo: TipoDeMedicion | null, herramienta: GeometriaBase, medida: MedidaDeTrazo, alturaM: number): number {
  return tipo === 'area' && herramienta === 'linea' && medida === 'longitud' ? alturaM : 1;
}

/** La altura que se teclea; `null` si no vale (cero, negativa o no es número). */
export function alturaTecleada(texto: string): number | null {
  const n = Number(texto.trim().replace(',', '.'));
  return Number.isFinite(n) && n > 0 ? n : null;
}

export const ALTURA_INICIAL_TEXTO = String(ALTURA_DE_HERRAMIENTA_M);

/** Por qué una figura no sirve para lo que se pide, o `null` si sirve. */
export function motivoDeLaFigura(tipo: TipoDeMedicion | null, herramienta: GeometriaBase): string | null {
  if (medidaDeLaMarca(tipo, herramienta) !== null) return null;
  if (tipo === 'conteo') return 'Lo que pides se cuenta por piezas: márcalo con Punto.';
  if (tipo === 'lineal') return 'Lo que pides se mide por largo: márcalo con Línea (o el perímetro de un área).';
  if (tipo === 'area' || tipo === 'volumen') return 'Lo que pides se mide por área: márcalo con un polígono, o con una línea si es un muro.';
  return 'Esta unidad se deriva de otra medición: pídela tecleada.';
}

export interface DatosDeLaMarca {
  readonly objetivo: ObjetivoElegido;
  readonly herramienta: GeometriaBase;
  readonly puntos: readonly Punto[];
  readonly medida: MedidaDeTrazo;
  readonly factor: number;
}

/** El cuerpo de `POST /planos/{id}/marcas-de-solicitud`. */
export function peticionDeMarca(d: DatosDeLaMarca): MarcaDeSolicitudPeticion {
  const o = d.objetivo;
  return {
    objetivo: {
      tipo: o.tipo,
      ...(o.tipo === 'extra_catalogo' ? { actividad_id: o.actividadId } : {}),
      ...(o.tipo === 'alta_catalogo' ? { concepto_id: o.conceptoId } : {}),
      ...(o.tipo === 'fuera_catalogo' ? { descripcion: o.descripcion.trim(), unidad_id: o.unidadId } : {}),
    },
    geometria_wkt: aWkt(d.herramienta, d.puntos),
    medida: d.medida,
    factor: String(d.factor),
  };
}

/** Qué herramientas se ofrecen en modo Solicitud: ver el plano (seleccionar, mano, zoom) y el trazo simple. **Nada que cambie los trazos del proyecto** (mover, borrar, hueco, copiar, conteo automático, nota, enlace, escala, muro, vano…). */
export const HERRAMIENTAS_DE_SOLICITUD: readonly string[] = [
  'seleccionar',
  'mano',
  'zoom',
  'poligono',
  'rectangulo',
  'circulo',
  'elipse',
  'contorno',
  'linea',
  'polilinea',
  'arco',
  'rectangulo_l',
  'circulo_l',
  'elipse_l',
  'punto',
];

export function herramientasEnSolicitud<T extends string>(todas: readonly T[]): readonly T[] {
  return todas.filter((h) => HERRAMIENTAS_DE_SOLICITUD.includes(h));
}

/** El motivo y la justificación de cada línea son lo que Control lee: sin ellos no se envía. Devuelve lo que falta, o `null` si ya se puede enviar. */
export function faltaParaEnviar(motivo: string, lineas: readonly { readonly justificacion: string; readonly descripcion: string }[]): string | null {
  if (lineas.length === 0) return 'Marca algo sobre el plano antes de enviar.';
  if (motivo.trim() === '') return 'Di por qué hace falta: Control de obra no estuvo y es todo lo que tiene para decidir.';
  const sin = lineas.find((l) => l.justificacion.trim() === '');
  if (sin) return `Falta decir por qué «${sin.descripcion}».`;
  return null;
}

/** La descripción del aviso de una parte ya autorizada, tal como la manda el servidor (no se reescribe aquí). */
export const TITULO_DEL_AVISO = 'Parte ya autorizada';
