/** Lo que las pantallas de presupuestos a clientes muestran. Importes, numeración y precios son del servidor (`domain/presupuesto/hoja.py`). */

import type { HojaRespuesta, RenglonDeHojaRespuesta } from '@/api/generado/modelo';
import type { Rol } from '@/shell/navegacion';
import { aCsv } from '@/lib/csv';

export const puedeArmar = (rol: Rol): boolean => rol === 'proyectos' || rol === 'costos' || rol === 'control_obra';

/** Los rendimientos y cantidades llevan hasta seis decimales; dos los harían ver como cero. */
export function fmtCantidad(valor: string | null | undefined): string {
  return valor == null ? '—' : Number(valor).toLocaleString('es-MX', { maximumFractionDigits: 6 });
}

/** La cantidad que se teclea, o `null` si no es una cantidad válida. Acepta la coma de miles. */
export function leerCantidad(texto: string): string | null {
  const limpio = texto.trim().replace(/,/g, '');
  return /^\d+(\.\d{1,6})?$|^\.\d{1,6}$/.test(limpio) ? limpio : null;
}

/** Las partidas a las que se puede mandar un renglón: todas menos él mismo y lo que lleva dentro. */
export function destinosDe(renglones: readonly RenglonDeHojaRespuesta[], renglon: RenglonDeHojaRespuesta | null): RenglonDeHojaRespuesta[] {
  const dentro = new Set(renglon ? [renglon.id] : []);
  return renglones.filter((r) => {
    if (r.parent_id && dentro.has(r.parent_id)) dentro.add(r.id);
    return r.tipo === 'partida' && !dentro.has(r.id);
  });
}

export function hojaACsv(hoja: HojaRespuesta): string {
  return aCsv(
    ['Número', 'Clave', 'Descripción', 'Unidad', 'Cantidad', 'Precio unitario', 'Importe'],
    [
      ...hoja.renglones.map((r) =>
        r.tipo === 'partida'
          ? [r.numero, '', r.descripcion, '', '', '', r.importe == null ? 'Sin precio' : Number(r.importe)]
          : [
              r.numero,
              r.clave,
              r.descripcion,
              r.unidad,
              Number(r.cantidad),
              r.precio_unitario == null ? 'Sin precio' : Number(r.precio_unitario),
              r.importe == null ? '' : Number(r.importe),
            ],
      ),
      ['', '', hoja.sin_precio > 0 ? `Total a costo directo (faltan ${hoja.sin_precio} sin precio)` : 'Total a costo directo', '', '', '', Number(hoja.total)],
    ],
  );
}
