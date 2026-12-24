/** Lo que las pantallas de presupuestos a clientes muestran. Importes, numeración y precios son del servidor (`domain/presupuesto/hoja.py`). */

import type {
  CambioDeCotizacionRespuesta,
  CategoriaExplosion,
  ComparacionDeCotizacionesRespuesta,
  ConceptoDeSobrecosto,
  CotizacionComparableRespuesta,
  CotizacionDeHojaRespuesta,
  CotizarHojaPeticion,
  ExplosionDeHojaRespuesta,
  HojaRespuesta,
  InsumoDeHojaRespuesta,
  Razon,
  RenglonDeHojaRespuesta,
  RenglonDelClienteRespuesta,
  SobrecostoPeticion,
  TipoDeCambio,
  VentaRespuesta,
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

/** Cómo se llama un renglón en un título o un aviso: su clave o el principio de su descripción, que puede ser de varias hojas. */
export function nombreDe({ clave, descripcion }: Pick<RenglonDeHojaRespuesta, 'clave' | 'descripcion'>): string {
  return clave ?? (descripcion.length > 80 ? `${descripcion.slice(0, 80).trimEnd()}…` : descripcion);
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
  const delCliente = hoja.renglones.some((r) => r.descripcion_cliente != null);
  return aCsv(
    [
      ...['Número', 'Clave', 'Descripción', 'Unidad', 'Cantidad', 'Precio unitario', 'Importe'],
      ...(delCliente ? ['Clave del cliente', 'Descripción del cliente', 'Unidad del cliente'] : []),
    ],
    [
      ...hoja.renglones.map((r) => [
        ...(r.tipo === 'partida'
          ? [r.numero, '', r.descripcion, '', '', '', importe(r) == null ? 'Sin precio' : Number(importe(r))]
          : [
              r.numero,
              r.clave,
              r.descripcion,
              r.unidad,
              Number(r.cantidad),
              precio(r) == null ? 'Sin precio' : Number(precio(r)),
              importe(r) == null ? '' : Number(importe(r)),
            ]),
        ...(delCliente ? [r.clave_cliente, r.descripcion_cliente, r.unidad_cliente] : []),
      ]),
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

/** El sobrecosto guardado, como se captura. El derivado va vacío: lo calcula el servidor. */
export function formaDeVenta(venta: VentaRespuesta): FormaDeSobrecosto {
  return {
    modo: venta.modo,
    factor: String(Number(venta.factor)),
    ajusta: venta.ajusta,
    pct: Object.fromEntries(
      (Object.keys(CARGOS) as ConceptoDeSobrecosto[]).map((c) => {
        const cargo = venta.cargos.find((x) => x.concepto === c);
        return [c, cargo?.pct == null || cargo.derivado ? '' : String(Number(cargo.pct))];
      }),
    ) as Record<ConceptoDeSobrecosto, string>,
  };
}

/** En cuánto quedaría sobre el costo, para decirlo antes de guardar. Nulo si lo capturado no se puede leer. */
export function sobrecostoDe(f: FormaDeSobrecosto): number | null {
  if (typeof leerSobrecosto(f) === 'string') return null;
  if (f.modo === 'factor') return sobreElCosto(f.factor);
  return (Object.keys(CARGOS) as ConceptoDeSobrecosto[]).reduce((total, c) => total * (1 + Number(f.pct[c]) / 100), 1) * 100 - 100;
}

/** A dos decimales, como lo revisa el servidor: el factor 0.7 cumple un mínimo de 42.86 %. */
export const quedaBajoElMinimo = (pct: number | null, minimo: string | null | undefined): boolean =>
  pct !== null && minimo != null && Math.round(pct * 100) < Math.round(Number(minimo) * 100);

/** El factor que equivale a un sobrecosto: 42.86 % es 0.7. */
export const factorDe = (pct: number): string => String(Number((100 / (100 + pct)).toFixed(4)));

/** El mínimo que se teclea: `null` es «sin mínimo» y `undefined`, que no se entiende. */
export function leerMinimo(texto: string): string | null | undefined {
  const limpio = texto.trim();
  if (limpio === '') return null;
  return /^\d{1,4}(\.\d{1,2})?$/.test(limpio) && Number(limpio) <= 1000 ? limpio : undefined;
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

/** Cómo va una cotización. La vencida es una enviada que ya no se puede aceptar. */
export function estadoDeCotizacion(c: Pick<CotizacionDeHojaRespuesta, 'estado' | 'vencida'>): { texto: string; tono: 'info' | 'ok' | 'danger' | 'warn' | 'outline' } {
  if (c.estado === 'aceptada') return { texto: 'Aceptada', tono: 'ok' };
  if (c.estado === 'rechazada') return { texto: 'Rechazada', tono: 'danger' };
  if (c.estado === 'reemplazada') return { texto: 'Reemplazada', tono: 'outline' };
  return c.vencida ? { texto: 'Vencida', tono: 'warn' } : { texto: 'Esperando respuesta', tono: 'info' };
}

/** Por qué no se puede emitir otra, o nulo. El servidor lo vuelve a revisar. */
export function impideCotizar(hoja: HojaRespuesta, aceptada: boolean, rol: Rol): string | null {
  if (hoja.archivada_en) return 'Está archivado: sácalo del archivo para cotizarlo.';
  if (aceptada) return 'El cliente ya aceptó una. Duplica el presupuesto para cotizar algo distinto.';
  const conCantidad = hoja.renglones.filter((r) => r.tipo === 'concepto' && Number(r.cantidad) > 0);
  if (conCantidad.length === 0) return 'Ningún concepto tiene cantidad.';
  const faltan = conCantidad.filter((r) => r.precio_unitario == null).length;
  if (faltan > 0) return `${faltan === 1 ? 'Falta el precio de un concepto' : `Faltan los precios de ${faltan} conceptos`} con cantidad.`;
  if (hoja.bajo_el_minimo && rol !== 'control_obra') return 'El sobrecosto está debajo del mínimo. Súbelo o pide a Control de obra que lo autorice.';
  return null;
}

/** Lo que se manda al emitir, o por qué no. Un IVA vacío es «más IVA», no 0 %. */
export function leerCotizacion(f: { cliente: string; vigencia: string; iva: string; condiciones: string }): CotizarHojaPeticion | string {
  if (!f.cliente.trim()) return 'Falta el cliente.';
  const dias = f.vigencia.trim();
  if (dias && (!/^\d{1,3}$/.test(dias) || Number(dias) < 1 || Number(dias) > 365)) return 'La vigencia va de 1 a 365 días.';
  const iva = f.iva.trim();
  if (iva && (!/^\d{1,3}(\.\d{1,2})?$/.test(iva) || Number(iva) > 100)) return 'El IVA va de 0 a 100, con hasta dos decimales.';
  return { cliente: f.cliente.trim(), vigencia_dias: dias ? Number(dias) : null, iva_pct: iva || null, condiciones: f.condiciones.trim() || null };
}

/** Con cuál se compara de entrada: la anterior de la misma hoja; si no hay, la más cercana de la hoja o del cliente. Vienen de la más reciente a la más antigua. */
export function conCualComparar(creadaEn: string, otras: readonly CotizacionComparableRespuesta[]): CotizacionComparableRespuesta | undefined {
  const deLaHoja = otras.filter((c) => c.misma_hoja);
  const candidatas = deLaHoja.length > 0 ? deLaHoja : otras;
  return candidatas.find((c) => Date.parse(c.creada_en) < Date.parse(creadaEn)) ?? candidatas.at(-1);
}

/** Los motivos de la diferencia, en el orden en que se leen. */
export const MOTIVOS = [
  ['agregado', 'Conceptos que se agregaron'],
  ['quitado', 'Conceptos que se quitaron'],
  ['por_cantidad', 'Cambió la cantidad'],
  ['por_costo', 'Cambió el costo directo'],
  ['por_sobrecosto', 'Cambió el sobrecosto'],
] as const satisfies readonly (readonly [keyof ComparacionDeCotizacionesRespuesta, string])[];

export const CAMBIO: Record<TipoDeCambio, { texto: string; tono: 'ok' | 'danger' | 'info' }> = {
  agregado: { texto: 'Se agregó', tono: 'ok' },
  quitado: { texto: 'Se quitó', tono: 'danger' },
  cambiado: { texto: 'Cambió', tono: 'info' },
};

export function comparacionACsv(c: ComparacionDeCotizacionesRespuesta): string {
  const numero = (valor: string | undefined) => (valor === undefined ? '' : Number(valor));
  const fila = (x: CambioDeCotizacionRespuesta) => [
    CAMBIO[x.tipo].texto,
    x.partida,
    x.clave,
    x.descripcion,
    x.unidad,
    numero(x.antes?.cantidad),
    numero(x.ahora?.cantidad),
    numero(x.antes?.precio),
    numero(x.ahora?.precio),
    numero(x.antes?.importe),
    numero(x.ahora?.importe),
    Number(x.diferencia),
  ];
  const de = (que: string) => [`${que} ${c.antes.folio}`, `${que} ${c.ahora.folio}`];
  return aCsv(
    ['Cambio', 'Partida', 'Clave', 'Descripción', 'Unidad', ...de('Cantidad'), ...de('Precio'), ...de('Importe'), 'Diferencia'],
    [
      ...c.cambios.map(fila),
      ['', '', '', 'Subtotal antes de IVA', '', '', '', '', '', Number(c.antes.subtotal), Number(c.ahora.subtotal), Number(c.diferencia)],
    ],
  );
}

/** El porcentaje que se teclea en la simulación: sin signo sube, con «-» baja. `null` si no se entiende. */
export function leerCambio(texto: string): string | null {
  const limpio = texto.trim().replace('−', '-').replace(/\s*%$/, '').replace(/^\+/, '');
  return /^-?\d{1,4}(\.\d{1,2})?$/.test(limpio) && Number(limpio) >= -99 && Number(limpio) <= 1000 ? limpio : null;
}

/** Lo que una persona eligió al importar el catálogo de un cliente. Va por texto: el mismo concepto en cinco partidas se decide una vez. Nulo: fuera de catálogo. */
export type Decisiones = ReadonlyMap<string, string | null>;

export type EstadoDeLoPedido = 'ligado' | 'por_revisar' | 'fuera';

export const RAZONES: Record<Razon, string> = {
  ligado_antes: 'Ya se había ligado',
  misma_clave: 'La misma clave',
  mismo_texto: 'El mismo texto',
};

export const loQuePide = (r: Pick<RenglonDelClienteRespuesta, 'descripcion' | 'unidad'>): string => `${r.unidad ?? ''}|${r.descripcion}`;

/** El concepto nuestro con que entra: el que eligió la persona o, si no ha dicho nada, el que se ligó solo. */
export function conQueEntra(r: RenglonDelClienteRespuesta, decisiones: Decisiones): string | null {
  const elegido = decisiones.get(loQuePide(r));
  return elegido === undefined ? (r.concepto_id ?? null) : elegido;
}

/** Por revisar: se parece a alguno y nadie ha dicho si es ese. */
export function estadoDeLoPedido(r: RenglonDelClienteRespuesta, decisiones: Decisiones): EstadoDeLoPedido {
  if (conQueEntra(r, decisiones) !== null) return 'ligado';
  return r.sugerencias.length > 0 && !decisiones.has(loQuePide(r)) ? 'por_revisar' : 'fuera';
}
