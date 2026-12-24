/** De los costos anotados de un insumo a lo que dibuja su gráfica (0230). */

import type { CostoDeInsumoRespuesta } from '@/api/generado/modelo';

/** Un costo mientras rigió. */
export interface Tramo {
  readonly desde: number;
  readonly hasta: number;
  readonly costo: number;
  readonly cambio: CostoDeInsumoRespuesta;
}

/** Cada costo rige hasta que entra el siguiente; el último, hasta hoy. Mientras no tuvo costo queda un hueco. */
export function tramosDe(cambios: readonly CostoDeInsumoRespuesta[], hoy: number): Tramo[] {
  return cambios.flatMap((cambio, i) => {
    if (cambio.costo == null) return [];
    const desde = Date.parse(cambio.desde);
    const siguiente = cambios[i + 1];
    return [{ desde, hasta: siguiente ? Date.parse(siguiente.desde) : Math.max(hoy, desde), costo: Number(cambio.costo), cambio }];
  });
}

/** Marcas redondas (1, 2, 2.5 o 5 por una potencia de diez) que cubren todos los costos. */
export function marcasDe(costos: readonly number[]): number[] {
  const minimo = Math.min(...costos);
  const maximo = Math.max(...costos);
  const holgura = (maximo - minimo || maximo) * 0.1;
  const abajo = Math.max(0, minimo - holgura);
  const crudo = (maximo + holgura - abajo) / 4;
  const potencia = 10 ** Math.floor(Math.log10(crudo));
  const paso = [1, 2, 2.5, 5, 10].map((n) => n * potencia).find((n) => n >= crudo)!;
  const primera = Math.floor(abajo / paso);
  const ultima = Math.ceil((maximo + holgura) / paso);
  return Array.from({ length: ultima - primera + 1 }, (_, i) => Number(((primera + i) * paso).toPrecision(12)));
}

/** La línea escalonada. Se corta donde el insumo se quedó sin costo. */
export function trazoDe(tramos: readonly Tramo[], x: (fecha: number) => number, y: (costo: number) => number): string {
  return tramos
    .map((t, i) => {
      const seguido = i > 0 && tramos[i - 1]!.hasta === t.desde;
      return `${seguido ? `V${y(t.costo)}` : `M${x(t.desde)} ${y(t.costo)}`}H${x(t.hasta)}`;
    })
    .join('');
}
