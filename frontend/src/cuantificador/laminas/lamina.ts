/** Lo que es cualquier lámina antes de ponerle su cajetín: se arma primero el juego completo, para que cada una diga «1 de 3». */

import type { LaminasRespuesta } from '@/api/generado/modelo';

import type { Nodo } from '../dibujo/nodo';

import { cajetin, medidasDeLaHoja } from './hoja';
import type { Papel } from './papel';

export type TipoDeLamina = 'ALB' | 'VAN' | 'ACA' | 'ELE' | 'HID' | 'SAN';

export interface LaminaSinCajetin {
  readonly tipo: TipoDeLamina;
  /** «ALB-03»: el número es el lugar de la hoja en la obra. */
  readonly clave: string;
  readonly titulo: string;
  readonly contenido: readonly string[];
  /** «1:50». */
  readonly escala: string;
  readonly nodos: readonly Nodo[];
}

export interface LaminaArmada extends LaminaSinCajetin {
  readonly numero: number;
  readonly total: number;
}

export const claveDeLamina = (tipo: TipoDeLamina, datos: LaminasRespuesta): string => `${tipo}-${String(datos.cajetin.hoja_numero).padStart(2, '0')}`;

/** Entre 0 y 359.9, con un decimal (el que se guarda). */
export const gradosALaDecima = (grados: number): number => (Math.round((((grados % 360) + 360) % 360) * 10) / 10) % 360;

/** El norte como se ve en la hoja: la dirección del plano pasada por su vista, en grados desde arriba. */
export function norteComoSeVe(grados: number, aplicar: (p: readonly [number, number]) => readonly [number, number]): number {
  const r = (grados * Math.PI) / 180;
  const [x, y] = aplicar([Math.sin(r), -Math.cos(r)]);
  return gradosALaDecima((Math.atan2(x, -y) * 180) / Math.PI);
}

export function armarJuego(
  laminas: readonly LaminaSinCajetin[],
  o: { readonly datos: LaminasRespuesta; readonly papel: Papel; readonly fecha: string; readonly norte: number | null },
): LaminaArmada[] {
  const { W, H } = medidasDeLaHoja(o.papel);
  return laminas.map((l, i) => {
    const numero = i + 1;
    const total = laminas.length;
    return {
      ...l,
      numero,
      total,
      nodos: [
        { e: 'rect', a: { x: 0, y: 0, width: W, height: H, className: 'papel' } },
        ...l.nodos,
        ...cajetin({ datos: o.datos, papel: o.papel, escala: l.escala, fecha: o.fecha, clave: l.clave, titulo: l.titulo, contenido: l.contenido, numero, total, norte: o.norte }),
      ],
    };
  });
}
