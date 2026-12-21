/**
 * Entrega al ERP externo (S6, D-660): reglas puras de la pantalla.
 *
 * El ERP que lleva el control de cambios y extraordinarios es externo y no se puede modificar:
 * ObraCtrl **entrega** un archivo con lo que ya se autorizó. Nada de aquí lo llama ni escribe en él.
 *
 * Entregan Control de obra, Costos y el Super intendente (este último solo en las obras a su cargo; no gana
 * ningún otro permiso); el resto de los roles no ve la sección. La frontera real es el
 * servidor y la base: esto solo evita mostrar un botón que daría 403.
 */

import type { Rol } from '@/shell/navegacion';

export const ROLES_QUE_ENTREGAN: readonly Rol[] = ['control_obra', 'costos', 'super_intendente'];

export function puedeEntregar(rol: Rol): boolean {
  return ROLES_QUE_ENTREGAN.includes(rol);
}

export type TipoEntrega = 'extra_catalogo' | 'alta_catalogo' | 'fuera_catalogo' | 'sustitucion';
export type FormatoEntrega = 'csv' | 'json' | 'xlsx';

export const TIPOS_DE_ENTREGA: readonly { readonly valor: TipoEntrega; readonly etiqueta: string }[] = [
  { valor: 'extra_catalogo', etiqueta: 'Más cantidad' },
  { valor: 'alta_catalogo', etiqueta: 'Del catálogo' },
  { valor: 'fuera_catalogo', etiqueta: 'Fuera de catálogo' },
  { valor: 'sustitucion', etiqueta: 'Sustitución' },
];

export const FORMATOS: readonly { readonly valor: FormatoEntrega; readonly etiqueta: string }[] = [
  { valor: 'csv', etiqueta: 'CSV (UTF-8 con BOM, coma)' },
  { valor: 'json', etiqueta: 'JSON' },
  { valor: 'xlsx', etiqueta: 'Excel' },
];

export function etiquetaTipoDeEntrega(tipo: string): string {
  return TIPOS_DE_ENTREGA.find((t) => t.valor === tipo)?.etiqueta ?? tipo;
}

const PAGA: Readonly<Record<string, string>> = {
  contratista: 'El contratista',
  empresa: 'La empresa',
  cliente: 'El cliente',
  no_aplica: 'No aplica (es de tiempo)',
  depende_de_dano: 'Depende de si dañó',
};

export function etiquetaQuienPaga(valor: string | null | undefined): string {
  if (!valor) return '—';
  return PAGA[valor] ?? valor;
}

export interface FiltrosForm {
  readonly desde: string;
  readonly hasta: string;
  readonly tipos: readonly TipoEntrega[];
  readonly soloNoExportado: boolean;
}

export const FILTROS_INICIALES: FiltrosForm = { desde: '', hasta: '', tipos: [], soloNoExportado: true };

/** Una fecha vacía no se manda; el servidor entiende «sin límite». */
export function paramsDeFiltros(f: FiltrosForm) {
  return {
    desde: f.desde || undefined,
    hasta: f.hasta || undefined,
    tipos: f.tipos.length > 0 ? [...f.tipos] : undefined,
    solo_no_exportado: f.soloNoExportado,
  };
}

/** `desde` posterior a `hasta` no tiene sentido y el servidor lo rechaza. */
export function rangoValido(f: FiltrosForm): boolean {
  return !(f.desde && f.hasta && f.desde > f.hasta);
}

export interface ConteoDeVista {
  readonly total: number;
  readonly nuevas: number;
  readonly ya_exportadas: number;
}

/** ¿Hay que pedir confirmación? Sí si lo que saldría incluye algo que ya se entregó. */
export function pideConfirmarReexportacion(v: ConteoDeVista): boolean {
  return v.ya_exportadas > 0;
}

/** Se puede generar si hay algo por entregar, el rango es válido y lo ya entregado está confirmado. */
export function puedeGenerar(v: ConteoDeVista | undefined, f: FiltrosForm, confirmado: boolean): boolean {
  if (!v || v.total === 0 || !rangoValido(f)) return false;
  return !pideConfirmarReexportacion(v) || confirmado;
}

export function avisoDeReexportacion(v: ConteoDeVista): string {
  return v.ya_exportadas === v.total
    ? `Las ${v.total} líneas ya se entregaron antes.`
    : `${v.ya_exportadas} de ${v.total} líneas ya se entregaron antes.`;
}

/** Los primeros 12 caracteres del hash bastan para citarlo; el completo va en el archivo. */
export function hashCorto(hash: string): string {
  return hash.slice(0, 12);
}

export function nombreDeFormato(formato: string): string {
  return FORMATOS.find((f) => f.valor === formato)?.etiqueta.split(' ')[0] ?? formato;
}

/** Los filtros que quedaron en la bitácora, en una línea legible. */
export function resumenDeFiltros(filtros: Record<string, unknown>): string {
  const partes: string[] = [];
  const desde = filtros.desde as string | null | undefined;
  const hasta = filtros.hasta as string | null | undefined;
  if (desde || hasta) partes.push(`${desde ?? '…'} a ${hasta ?? '…'}`);
  const tipos = (filtros.tipos as string[] | undefined) ?? [];
  if (tipos.length > 0) partes.push(tipos.map(etiquetaTipoDeEntrega).join(', '));
  partes.push(filtros.solo_no_exportado === false ? 'incluye lo ya entregado' : 'solo lo no entregado');
  return partes.join(' · ');
}
