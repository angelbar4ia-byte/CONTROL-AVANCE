/**
 * El catálogo de tipos de espacio (0177): helpers puros. Los 13 tipos base de `espacios.ts` son el respaldo mientras llega el catálogo de la organización; los datos de
 * acabado describen el cuarto y no cambian ninguna cantidad. El servidor valida: aquí solo se arma la petición y se avisa pronto.
 */

import { NOMBRE_DE_TIPO_DE_ESPACIO, TIPOS_DE_ESPACIO } from './espacios';

export interface TipoDelCatalogo {
  readonly clave: string;
  readonly nombre: string;
}

/** Las opciones de un selector de tipo: el catálogo si ya llegó; si no, los 13 base. Un tipo ya guardado que no esté se conserva para no perderlo. */
export function opcionesDeTipo(catalogo: readonly TipoDelCatalogo[] | undefined, actual?: string | null): TipoDelCatalogo[] {
  const lista: TipoDelCatalogo[] =
    catalogo !== undefined && catalogo.length > 0
      ? catalogo.map((t) => ({ clave: t.clave, nombre: t.nombre }))
      : TIPOS_DE_ESPACIO.map((t) => ({ clave: t, nombre: NOMBRE_DE_TIPO_DE_ESPACIO[t] }));
  if (actual && !lista.some((t) => t.clave === actual)) lista.push({ clave: actual, nombre: actual });
  return lista;
}

export function nombreDelTipo(clave: string, catalogo: readonly TipoDelCatalogo[] | undefined): string {
  return (
    catalogo?.find((t) => t.clave === clave)?.nombre ?? (NOMBRE_DE_TIPO_DE_ESPACIO as Record<string, string | undefined>)[clave] ?? clave
  );
}

export interface BorradorDeTipo {
  nombre: string;
  muro_cara_interior: string;
  muro_cara_exterior: string;
  azulejo_altura_m: string;
  piso: string;
  plafon: string;
  altura_libre_m: string;
}

export const BORRADOR_DE_TIPO_VACIO: BorradorDeTipo = {
  nombre: '',
  muro_cara_interior: '',
  muro_cara_exterior: '',
  azulejo_altura_m: '',
  piso: '',
  plafon: '',
  altura_libre_m: '',
};

type Valor = string | number | null | undefined;
export interface FilaDeAcabado {
  readonly nombre?: string;
  readonly muro_cara_interior?: string | null;
  readonly muro_cara_exterior?: string | null;
  readonly azulejo_altura_m?: Valor;
  readonly piso?: string | null;
  readonly plafon?: string | null;
  readonly altura_libre_m?: Valor;
}

const texto = (v: Valor): string => (v === null || v === undefined ? '' : String(v));
const metros = (v: Valor): string => (v === null || v === undefined || v === '' ? '' : String(Number(v)));

export function borradorDeTipo(t: FilaDeAcabado): BorradorDeTipo {
  return {
    nombre: t.nombre ?? '',
    muro_cara_interior: texto(t.muro_cara_interior),
    muro_cara_exterior: texto(t.muro_cara_exterior),
    azulejo_altura_m: metros(t.azulejo_altura_m),
    piso: texto(t.piso),
    plafon: texto(t.plafon),
    altura_libre_m: metros(t.altura_libre_m),
  };
}

export interface PeticionDeAcabado {
  muro_cara_interior: string | null;
  muro_cara_exterior: string | null;
  azulejo_altura_m: number | null;
  piso: string | null;
  plafon: string | null;
  altura_libre_m: number | null;
}

function altura(valor: string, etiqueta: string): { ok: true; valor: number | null } | { ok: false; error: string } {
  const t = valor.trim().replace(',', '.');
  if (t === '') return { ok: true, valor: null };
  const n = Number(t);
  if (!Number.isFinite(n) || n <= 0 || n > 9) return { ok: false, error: `${etiqueta} va de más de 0 a 9 m.` };
  return { ok: true, valor: Math.round(n * 100) / 100 };
}

/** El acabado listo para enviar; lo vacío va como `null` (en un ajuste de obra, «se hereda del catálogo»). */
export function peticionDeAcabado(b: BorradorDeTipo): { ok: true; peticion: PeticionDeAcabado } | { ok: false; error: string } {
  const az = altura(b.azulejo_altura_m, 'La altura del azulejo');
  if (!az.ok) return az;
  const al = altura(b.altura_libre_m, 'La altura libre');
  if (!al.ok) return al;
  const t = (v: string): string | null => {
    const l = v.split(/\s+/).filter(Boolean).join(' ');
    return l === '' ? null : l;
  };
  for (const v of [b.muro_cara_interior, b.muro_cara_exterior, b.piso, b.plafon]) {
    if (v.trim().length > 60) return { ok: false, error: 'Un acabado va de 1 a 60 caracteres.' };
  }
  return {
    ok: true,
    peticion: {
      muro_cara_interior: t(b.muro_cara_interior),
      muro_cara_exterior: t(b.muro_cara_exterior),
      azulejo_altura_m: az.valor,
      piso: t(b.piso),
      plafon: t(b.plafon),
      altura_libre_m: al.valor,
    },
  };
}

/** El tipo nuevo o editado listo para enviar: nombre de 1 a 40 y acabado válido. */
export function peticionDeTipo(
  b: BorradorDeTipo,
): { ok: true; peticion: PeticionDeAcabado & { nombre: string } } | { ok: false; error: string } {
  const nombre = b.nombre.split(/\s+/).filter(Boolean).join(' ');
  if (nombre.length < 1 || nombre.length > 40) return { ok: false, error: 'El nombre del tipo va de 1 a 40 caracteres.' };
  const a = peticionDeAcabado(b);
  if (!a.ok) return a;
  return { ok: true, peticion: { nombre, ...a.peticion } };
}

/** Resumen corto del acabado para la fila del catálogo. */
export function resumenDeAcabado(t: FilaDeAcabado): string {
  const partes: string[] = [];
  if (t.azulejo_altura_m !== null && t.azulejo_altura_m !== undefined && t.azulejo_altura_m !== '') partes.push(`azulejo ${metros(t.azulejo_altura_m)} m`);
  if (t.altura_libre_m !== null && t.altura_libre_m !== undefined && t.altura_libre_m !== '') partes.push(`altura libre ${metros(t.altura_libre_m)} m`);
  if (t.piso) partes.push(`piso ${t.piso}`);
  if (t.plafon) partes.push(`plafón ${t.plafon}`);
  if (t.muro_cara_interior) partes.push(`muro int. ${t.muro_cara_interior}`);
  if (t.muro_cara_exterior) partes.push(`muro ext. ${t.muro_cara_exterior}`);
  return partes.length > 0 ? partes.join(' · ') : 'sin acabado capturado';
}
