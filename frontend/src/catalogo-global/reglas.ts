/**
 * Lo que la pantalla del catálogo global muestra y arma. Las reglas (quién autoriza, qué se puede mandar, cuánto cuesta una
 * matriz) son del servidor: `domain/catalogos/version_global.py`.
 */

import type {
  CategoriaExplosion,
  ConceptoGlobalRespuesta,
  EstadoDeVersion,
  InsumoRespuesta,
  PrepararPrecioPeticion,
  RenglonRespuesta,
  VersionDelCatalogoRespuesta,
} from '@/api/generado/modelo';
import type { Rol } from '@/shell/navegacion';
import { aCsv } from '@/lib/csv';

/** Un precio con más de estos días sin cambiar se señala para revisarlo. */
export const DIAS_DE_UN_PRECIO_VIEJO = 180;

export type FiltroDeEstado = '' | 'por_autorizar' | 'por_actualizar' | 'borrador' | 'sin_precio' | 'varias' | 'viejo';

export const FILTROS: readonly { readonly valor: FiltroDeEstado; readonly etiqueta: string }[] = [
  { valor: '', etiqueta: 'Todos los conceptos' },
  { valor: 'por_autorizar', etiqueta: 'Por autorizar' },
  { valor: 'por_actualizar', etiqueta: 'Precio por actualizar' },
  { valor: 'borrador', etiqueta: 'En borrador' },
  { valor: 'sin_precio', etiqueta: 'Sin precio' },
  { valor: 'varias', etiqueta: 'Con varias versiones activas' },
  { valor: 'viejo', etiqueta: `Más de ${DIAS_DE_UN_PRECIO_VIEJO} días sin cambiar` },
];

export type Orden = 'clave' | 'precio' | 'antiguedad';

export const puedePreparar = (rol: Rol): boolean => rol === 'costos' || rol === 'control_obra';
export const puedeAutorizar = (rol: Rol): boolean => rol === 'control_obra';

export function sinPrecio(f: ConceptoGlobalRespuesta): boolean {
  return f.precio_unitario == null || Number(f.precio_unitario) === 0;
}

/** Días desde que rige el precio; `null` si no tiene. */
export function diasDelPrecio(f: ConceptoGlobalRespuesta, hoy: Date): number | null {
  if (sinPrecio(f) || !f.precio_desde) return null;
  const [a, m, d] = f.precio_desde.split('-').map(Number);
  const desde = Date.UTC(a!, m! - 1, d!);
  return Math.max(0, Math.round((Date.UTC(hoy.getFullYear(), hoy.getMonth(), hoy.getDate()) - desde) / 86_400_000));
}

export interface Aviso {
  readonly etiqueta: string;
  readonly tono: 'ok' | 'warn' | 'danger' | 'info' | 'outline';
}

/** Lo que hay que atender de un concepto, lo más urgente primero. Vacío: está al día. */
export function avisosDe(f: ConceptoGlobalRespuesta): Aviso[] {
  const avisos: Aviso[] = [];
  if (sinPrecio(f)) avisos.push({ etiqueta: 'Sin precio', tono: 'danger' });
  if (f.por_autorizar > 0) avisos.push({ etiqueta: 'Por autorizar', tono: 'info' });
  if (f.por_actualizar > 0) avisos.push({ etiqueta: 'Precio por actualizar', tono: 'warn' });
  if (f.borradores > 0) avisos.push({ etiqueta: 'En borrador', tono: 'outline' });
  return avisos;
}

function normal(texto: string): string {
  return texto.normalize('NFD').replace(/\p{M}/gu, '').toLowerCase();
}

function cumple(f: ConceptoGlobalRespuesta, filtro: FiltroDeEstado, hoy: Date): boolean {
  switch (filtro) {
    case 'por_autorizar':
      return f.por_autorizar > 0;
    case 'por_actualizar':
      return f.por_actualizar > 0;
    case 'borrador':
      return f.borradores > 0;
    case 'sin_precio':
      return sinPrecio(f);
    case 'varias':
      return f.activas > 1;
    case 'viejo':
      return (diasDelPrecio(f, hoy) ?? 0) > DIAS_DE_UN_PRECIO_VIEJO;
    default:
      return true;
  }
}

/** Todas las palabras de la búsqueda, en cualquier orden, sin acentos. */
export function filtrar(
  filas: readonly ConceptoGlobalRespuesta[],
  { texto, filtro, familia }: { texto: string; filtro: FiltroDeEstado; familia: string },
  hoy: Date,
): ConceptoGlobalRespuesta[] {
  const palabras = normal(texto).split(/\s+/).filter(Boolean);
  return filas.filter((f) => {
    if (familia && f.familia !== familia) return false;
    if (!cumple(f, filtro, hoy)) return false;
    const donde = normal(`${f.clave} ${f.descripcion} ${f.elemento_clave ?? ''}`);
    return palabras.every((p) => donde.includes(p));
  });
}

/** Lo que no tiene precio va al final en los dos órdenes que lo usan: no es ni el más barato ni el más viejo. */
export function ordenar(filas: readonly ConceptoGlobalRespuesta[], orden: Orden): ConceptoGlobalRespuesta[] {
  const porClave = (a: ConceptoGlobalRespuesta, b: ConceptoGlobalRespuesta) => a.clave.localeCompare(b.clave, 'es', { numeric: true });
  if (orden === 'clave') return [...filas].sort(porClave);
  return [...filas].sort((a, b) => {
    const faltan = Number(sinPrecio(a)) - Number(sinPrecio(b));
    if (faltan !== 0) return faltan;
    const directo =
      orden === 'precio' ? Number(b.precio_unitario) - Number(a.precio_unitario) : (a.precio_desde ?? '').localeCompare(b.precio_desde ?? '');
    return directo || porClave(a, b);
  });
}

export function catalogoACsv(filas: readonly ConceptoGlobalRespuesta[]): string {
  return aCsv(
    ['Clave', 'Descripción', 'Unidad', 'Familia', 'Versión', 'Precio unitario', 'Destajo', 'Desde', 'Versiones activas', 'Estado'],
    filas.map((f) => [
      f.clave,
      f.descripcion,
      f.unidad,
      f.familia,
      f.version,
      sinPrecio(f) ? 'Sin precio' : Number(f.precio_unitario),
      sinPrecio(f) || f.precio_destajo == null ? '' : Number(f.precio_destajo),
      f.precio_desde,
      f.activas,
      avisosDe(f)
        .map((a) => a.etiqueta)
        .join(' · ') || 'Al día',
    ]),
  );
}

export function estadoDeVersion(v: VersionDelCatalogoRespuesta): Aviso {
  if (v.es_principal) return { etiqueta: 'Principal', tono: 'ok' };
  const estados: Record<EstadoDeVersion, Aviso> = {
    activa: { etiqueta: 'Activa', tono: 'ok' },
    por_autorizar: { etiqueta: 'Por autorizar', tono: 'info' },
    precio_por_actualizar: { etiqueta: 'Precio por actualizar', tono: 'warn' },
    borrador: { etiqueta: 'Borrador', tono: 'outline' },
    retirada: { etiqueta: 'Retirada', tono: 'outline' },
  };
  return estados[v.estado];
}

/** «+12.5 %» contra la principal; `null` si no hay contra qué comparar. */
export function diferenciaPct(precio: string, principal: string | undefined): number | null {
  const base = Number(principal);
  if (!principal || base === 0) return null;
  return ((Number(precio) - base) / base) * 100;
}

// --- Preparar un precio ---------------------------------------------------------------------------------------

export interface RenglonEditable {
  readonly llave: string;
  readonly esMatriz: boolean;
  readonly clave: string;
  readonly descripcion: string;
  readonly unidad: string;
  readonly categoria: CategoriaExplosion;
  readonly cantidad: string;
  /** Vacío: el costo de catálogo. El de una matriz lo calcula el servidor. */
  readonly costo: string;
  readonly costoDeCatalogo: string | null;
}

export function aEditables(renglones: readonly RenglonRespuesta[]): RenglonEditable[] {
  return renglones.map((r, i) => ({
    llave: `${i}-${r.clave}`,
    esMatriz: r.tipo_hijo === 'concepto',
    clave: r.clave,
    descripcion: r.descripcion ?? '',
    unidad: r.unidad ?? '',
    categoria: r.categoria as CategoriaExplosion,
    cantidad: String(Number(r.cantidad)),
    costo: r.costo_unitario == null ? '' : String(Number(r.costo_unitario)),
    costoDeCatalogo: r.costo_de_catalogo ?? null,
  }));
}

const CATEGORIA_DE_INSUMO: Record<string, CategoriaExplosion> = {
  material: 'material',
  mano_obra: 'mano_obra',
  equipo: 'equipo',
  herramienta: 'equipo',
  subcontrato: 'subcontrato',
  acarreo: 'flete',
};

export function renglonDeInsumo(i: InsumoRespuesta, unidad: string): RenglonEditable {
  const costo = Number(i.costo_base_actualizado) || Number(i.costo_base) || 0;
  return {
    llave: `nuevo-${i.clave}-${Date.now()}`,
    esMatriz: false,
    clave: i.clave,
    descripcion: i.descripcion,
    unidad,
    categoria: CATEGORIA_DE_INSUMO[i.tipo] ?? 'material',
    cantidad: '1',
    costo: '',
    costoDeCatalogo: costo > 0 ? String(costo) : null,
  };
}

export function renglonDeMatriz(c: ConceptoGlobalRespuesta): RenglonEditable {
  return {
    llave: `nuevo-${c.clave}-${Date.now()}`,
    esMatriz: true,
    clave: c.clave,
    descripcion: c.descripcion,
    unidad: c.unidad ?? '',
    categoria: c.tipo === 'auxiliar' ? 'auxiliar' : 'matriz',
    cantidad: '1',
    costo: sinPrecio(c) ? '' : String(Number(c.precio_unitario)),
    costoDeCatalogo: null,
  };
}

/** El costo con que se cuenta un renglón mientras se edita; `null` si no se sabe. */
export function costoDe(r: RenglonEditable): number | null {
  const n = r.costo.trim() === '' ? Number(r.costoDeCatalogo ?? NaN) : Number(r.costo);
  return Number.isFinite(n) && n > 0 ? n : null;
}

/** El total de lo que se sabe y qué renglones faltan. El precio definitivo lo calcula el servidor al guardar. */
export function totalPrevio(renglones: readonly RenglonEditable[]): { total: number; faltan: string[] } {
  let total = 0;
  const faltan: string[] = [];
  for (const r of renglones) {
    const costo = costoDe(r);
    if (costo === null) faltan.push(r.clave);
    else total += (Number(r.cantidad) || 0) * costo;
  }
  return { total, faltan };
}

export interface FormularioDePrecio {
  readonly modo: 'matriz' | 'captura';
  readonly renglones: readonly RenglonEditable[];
  readonly precio: string;
  readonly destajo: string;
  readonly motivo: string;
}

/** Lo que falta para poder guardar, en palabras; `null` si está completo. */
export function faltaEn(f: FormularioDePrecio): string | null {
  if (f.motivo.trim().length < 3) return 'Di por qué cambia el precio.';
  if (f.modo === 'captura') {
    if (f.precio.trim() === '' || !(Number(f.precio) >= 0)) return 'Captura el precio unitario.';
    if (f.destajo.trim() === '' || !(Number(f.destajo) >= 0)) return 'Captura el destajo. Si no hay, pon 0.';
    if (Number(f.destajo) > Number(f.precio)) return 'El destajo no puede ser mayor que el precio unitario.';
    return null;
  }
  if (f.renglones.length === 0) return 'La matriz no tiene renglones. Agrega alguno o captura el precio a mano.';
  const mala = f.renglones.find((r) => r.cantidad.trim() === '' || !Number.isFinite(Number(r.cantidad)));
  if (mala) return `Revisa la cantidad de ${mala.clave}.`;
  const costoMalo = f.renglones.find((r) => !r.esMatriz && r.costo.trim() !== '' && !(Number(r.costo) >= 0));
  return costoMalo ? `Revisa el costo de ${costoMalo.clave}.` : null;
}

export function aPeticion(f: FormularioDePrecio, versionId: string | null, enviar: boolean): PrepararPrecioPeticion {
  const base = { version_id: versionId, motivo: f.motivo.trim(), enviar };
  if (f.modo === 'captura') return { ...base, precio_unitario: f.precio.trim(), precio_destajo: f.destajo.trim() };
  return {
    ...base,
    renglones: f.renglones.map((r) => ({
      tipo_hijo: r.esMatriz ? 'concepto' : 'insumo',
      clave: r.clave,
      categoria: r.categoria,
      cantidad: r.cantidad.trim(),
      costo_unitario: r.esMatriz || r.costo.trim() === '' ? null : r.costo.trim(),
    })),
  };
}
