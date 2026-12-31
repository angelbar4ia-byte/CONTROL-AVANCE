/**
 * Corregir los ejes como se ven en la hoja. Los ejes se guardan en coordenadas del plano; aquí cada uno tiene además su lugar en la hoja (`en`),
 * que es lo que se edita: la distancia al eje anterior que se ve igual.
 */

import type { EjeAGuardar, EjeDeLamina } from '@/api/generado/modelo';

import { transformacionDeVista, type VistaDelPlano } from '../vista';

import { enCentimetros } from './cotas';
import { gradosALaDecima } from './lamina';

export interface EjeEditado {
  readonly llave: string;
  /** Se ve vertical (lleva letra). */
  readonly vertical: boolean;
  readonly rotulo: string;
  /** Lugar en la hoja, en unidades del plano: crece hacia la derecha o hacia abajo. */
  readonly en: number;
}

/** Qué eje del plano (`x` o `y`) se ve así, y con qué signo corre en la hoja. */
export function sentidoVisto(vertical: boolean, vista: VistaDelPlano): { sentido: 'x' | 'y'; signo: 1 | -1 } {
  const { aplicar } = transformacionDeVista(vista);
  const k = vertical ? 0 : 1;
  const conX = aplicar([1, 0])[k];
  if (Math.abs(conX) > 0.5) return { sentido: 'x', signo: conX > 0 ? 1 : -1 };
  return { sentido: 'y', signo: aplicar([0, 1])[k] > 0 ? 1 : -1 };
}

export function ejesParaEditar(ejes: readonly EjeDeLamina[], vista: VistaDelPlano): EjeEditado[] {
  return ejes
    .map((e, i) => ({ llave: `${i}-${e.sentido}-${e.posicion}`, vertical: e.vertical, rotulo: e.rotulo, en: e.posicion * sentidoVisto(e.vertical, vista).signo }))
    .sort((a, b) => Number(b.vertical) - Number(a.vertical) || a.en - b.en);
}

/** Lo que el eje `i` dista del anterior de su sentido, al centímetro y con la misma cuenta que las cotas: se redondea cada posición y se resta. */
export function distanciaAlAnterior(deUnSentido: readonly EjeEditado[], i: number, metrosPorUnidad: number): number {
  const cm = (j: number) => enCentimetros((deUnSentido[j]!.en - deUnSentido[0]!.en) * metrosPorUnidad);
  return (cm(i) - cm(i - 1)) / 100;
}

/** Mueve un eje para que quede a `metros` del anterior; los demás no se mueven. */
export function conDistancia(ejes: readonly EjeEditado[], llave: string, metros: number, metrosPorUnidad: number): EjeEditado[] {
  const i = ejes.findIndex((e) => e.llave === llave);
  const eje = ejes[i];
  const anterior = ejes[i - 1];
  if (!eje || !anterior || anterior.vertical !== eje.vertical) return [...ejes];
  return ejes.map((e) => (e.llave === llave ? { ...e, en: anterior.en + metros / metrosPorUnidad } : e));
}

/** La letra o el número que sigue (sin I, Ñ ni O). */
function siguiente(rotulos: readonly string[], vertical: boolean): string {
  if (!vertical) {
    let n = 1;
    while (rotulos.includes(String(n))) n += 1;
    return String(n);
  }
  const letras = 'ABCDEFGHJKLMNPQRSTUVWXYZ';
  return [...letras, ...[...letras].map((l) => `A${l}`)].find((l) => !rotulos.includes(l)) ?? '';
}

/** Un eje más, un metro después del último de su sentido. */
export function conUnoMas(ejes: readonly EjeEditado[], vertical: boolean, metrosPorUnidad: number): EjeEditado[] {
  const iguales = ejes.filter((e) => e.vertical === vertical);
  const nuevo: EjeEditado = {
    llave: `nuevo-${vertical ? 'v' : 'h'}-${iguales.length}-${ejes.length}`,
    vertical,
    rotulo: siguiente(iguales.map((e) => e.rotulo), vertical),
    en: (iguales.at(-1)?.en ?? 0) + (iguales.length ? 1 / metrosPorUnidad : 0),
  };
  return [...ejes, nuevo].sort((a, b) => Number(b.vertical) - Number(a.vertical) || a.en - b.en);
}

export function ejesParaGuardar(ejes: readonly EjeEditado[], vista: VistaDelPlano): EjeAGuardar[] {
  return ejes.map((e) => {
    const { sentido, signo } = sentidoVisto(e.vertical, vista);
    return { sentido, rotulo: e.rotulo.trim(), posicion: Math.round(e.en * signo * 1e6) / 1e6 };
  });
}

/** Grados guardados (en el plano sin girar) a partir de los que se ven en la hoja. */
export function norteDelPlano(vistos: number, vista: VistaDelPlano): number {
  const r = (vistos * Math.PI) / 180;
  const [x, y] = transformacionDeVista(vista).invertir([Math.sin(r), -Math.cos(r)]);
  return gradosALaDecima((Math.atan2(x, -y) * 180) / Math.PI);
}
