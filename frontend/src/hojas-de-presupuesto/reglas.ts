/** Lo que las pantallas de presupuestos a clientes muestran. Importes, numeración y precios son del servidor (`domain/presupuesto/hoja.py`). */

import type {
  CategoriaExplosion,
  ConceptoDeSobrecosto,
  ExplosionDeHojaRespuesta,
  HojaRespuesta,
  InsumoDeHojaRespuesta,
  RenglonDeHojaRespuesta,
  SobrecostoPeticion,
} from '@/api/generado/modelo';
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

export function hojaACsv(hoja: HojaRespuesta, aVenta = false): string {
  const importe = (r: RenglonDeHojaRespuesta) => (aVenta ? r.importe_venta : r.importe);
  const precio = (r: RenglonDeHojaRespuesta) => (aVenta ? r.precio_venta : r.precio_unitario);
  const total = aVenta ? 'Total a precio de venta' : 'Total a costo directo';
  return aCsv(
    ['Número', 'Clave', 'Descripción', 'Unidad', 'Cantidad', 'Precio unitario', 'Importe'],
    [
      ...hoja.renglones.map((r) =>
        r.tipo === 'partida'
          ? [r.numero, '', r.descripcion, '', '', '', importe(r) == null ? 'Sin precio' : Number(importe(r))]
          : [
              r.numero,
              r.clave,
              r.descripcion,
              r.unidad,
              Number(r.cantidad),
              precio(r) == null ? 'Sin precio' : Number(precio(r)),
              importe(r) == null ? '' : Number(importe(r)),
            ],
      ),
      ['', '', hoja.sin_precio > 0 ? `${total} (faltan ${hoja.sin_precio} sin precio)` : total, '', '', '', Number(aVenta ? hoja.total_venta : hoja.total)],
    ],
  );
}

/** En el orden de la cascada. */
export const CARGOS: Record<ConceptoDeSobrecosto, string> = {
  indirectos: 'Indirectos',
  financiamiento: 'Financiamiento',
  utilidad: 'Utilidad',
  cargos: 'Cargos adicionales',
};

export const fmtPct = (valor: string | number): string =>
  `${Number(valor).toLocaleString('es-MX', { minimumFractionDigits: 2, maximumFractionDigits: 2 })} %`;

/** Lo que un factor significa sobre el costo: 0.7 es 42.857…. Nulo si no es un factor. */
export function sobreElCosto(factor: string): number | null {
  const n = Number(factor);
  return factor.trim() !== '' && n > 0 && n <= 1 ? (1 / n - 1) * 100 : null;
}

export interface FormaDeSobrecosto {
  readonly modo: SobrecostoPeticion['modo'];
  readonly factor: string;
  readonly ajusta: ConceptoDeSobrecosto;
  readonly pct: Record<ConceptoDeSobrecosto, string>;
}

/** Lo que se manda, o por qué no se puede mandar. Un porcentaje vacío es uno sin capturar, no un cero. */
export function leerSobrecosto(f: FormaDeSobrecosto): SobrecostoPeticion | string {
  const porFactor = f.modo === 'factor';
  if (porFactor && (sobreElCosto(f.factor) === null || !/^\d*\.?\d{0,6}$/.test(f.factor.trim()))) {
    return 'El factor va entre 0 y 1, con hasta seis decimales.';
  }
  const pct: Partial<Record<ConceptoDeSobrecosto, string>> = {};
  for (const c of Object.keys(CARGOS) as ConceptoDeSobrecosto[]) {
    const texto = f.pct[c].trim();
    if (texto === '' || (porFactor && c === f.ajusta)) continue;
    if (!/^(\d+\.?\d{0,4}|\.\d{1,4})$/.test(texto) || Number(texto) > 1000) return `${CARGOS[c]}: escribe un porcentaje de hasta cuatro decimales.`;
    pct[c] = texto;
  }
  if (!porFactor && Object.keys(pct).length === 0) return 'Captura al menos un porcentaje.';
  return { modo: f.modo, ajusta: f.ajusta, ...(porFactor && { factor: f.factor.trim() }), ...pct };
}

export const CATEGORIAS: Record<CategoriaExplosion, string> = {
  material: 'Materiales',
  mano_obra: 'Mano de obra',
  equipo: 'Equipo',
  destajo: 'Destajo',
  subcontrato: 'Subcontrato',
  auxiliar: 'Auxiliares',
  matriz: 'Matrices',
  trabajo: 'Trabajos',
  flete: 'Fletes',
};

/** Cuánto suma cada tipo de insumo, de mayor a menor. */
export function porCategoria(insumos: readonly InsumoDeHojaRespuesta[]): { categoria: CategoriaExplosion; importe: number }[] {
  const sumas = new Map<CategoriaExplosion, number>();
  for (const i of insumos) sumas.set(i.categoria, (sumas.get(i.categoria) ?? 0) + Number(i.importe));
  return [...sumas].map(([categoria, importe]) => ({ categoria, importe })).sort((a, b) => b.importe - a.importe);
}

export function explosionACsv(e: ExplosionDeHojaRespuesta): string {
  return aCsv(
    ['Clave', 'Insumo', 'Tipo', 'Unidad', 'Cantidad', 'Costo', 'Importe'],
    [
      ...e.insumos.map((i) => [
        i.clave,
        i.descripcion,
        CATEGORIAS[i.categoria],
        i.unidad,
        Number(i.cantidad),
        i.costo == null ? 'Sin costo' : Number(i.costo),
        i.costo == null ? '' : Number(i.importe),
      ]),
      ...e.sin_desglose.map((s) => [s.clave, s.descripcion, `Sin desglosar: ${s.motivo}`, '', Number(s.cantidad), '', s.importe == null ? '' : Number(s.importe)]),
      ['', 'Total', '', '', '', '', Number(e.total)],
    ],
  );
}
