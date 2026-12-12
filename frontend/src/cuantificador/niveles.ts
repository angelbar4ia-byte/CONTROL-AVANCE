/**
 * Los niveles de la obra y sus cotas (fase 3.2; MODELO-DEL-CUANTIFICADOR §10 y §14).
 *
 * Las cotas son del **nivel**, no de la hoja: un nivel tiene varias hojas (arquitectónica, estructural, instalaciones). Un solo dato con
 * dos accesos: el engrane del nivel en la barra de niveles y la pestaña Planos al asignar una hoja. Aquí vive lo puro: unir los niveles
 * del catálogo del árbol con los niveles que la obra ya dio de alta, el borrador que se teclea y la petición que sale de él.
 *
 * Reglas que el servidor también impone (`domain/cuantificacion/niveles_de_obra.py`): cimentación = nivel 0 y azotea = última planta + 1
 * (la azotea no se captura: el sistema la numera); una planta lleva un número de 1 en adelante; el espesor de la losa es menor que el entrepiso.
 */

import type { NivelDeObra, NivelDeObraPeticion } from '@/api/generado/modelo';
import type { TipoDeNivel } from './paletas';

/** Un nivel del catálogo (el del árbol de presupuesto, que es de la organización). */
export interface NivelDelCatalogo {
  readonly id: string;
  readonly clave: string;
  readonly descripcion: string;
  readonly orden?: number | null;
  readonly numero_de_nivel?: number | null;
  readonly numero_efectivo?: number | null;
}

/** Un nivel del catálogo, con lo que la obra ya guardó de él (`null` si aún no lo da de alta). */
export interface FilaDeNivel {
  readonly nivelId: string;
  readonly clave: string;
  readonly descripcion: string;
  readonly catalogo: NivelDelCatalogo;
  readonly deObra: NivelDeObra | null;
}

export const NOMBRE_DE_TIPO_DE_NIVEL: Readonly<Record<TipoDeNivel, string>> = {
  cimentacion: 'Cimentación',
  planta: 'Planta',
  azotea: 'Azotea',
};

/** El número con que se ordena un nivel: el de obra (el efectivo del catálogo), luego el explícito, luego el orden del árbol. */
function numeroParaOrdenar(f: FilaDeNivel): number {
  return f.deObra?.numero_de_nivel ?? f.catalogo.numero_efectivo ?? f.catalogo.numero_de_nivel ?? (f.catalogo.orden ?? 0) + 1000;
}

/** Los niveles del catálogo con su alta en la obra, de abajo hacia arriba (cimentación, plantas, azotea). */
export function filasDeNiveles(catalogo: readonly NivelDelCatalogo[], deObra: readonly NivelDeObra[]): readonly FilaDeNivel[] {
  const porNivel = new Map(deObra.map((n) => [n.nivel_id, n]));
  const filas: FilaDeNivel[] = catalogo.map((c) => ({
    nivelId: c.id,
    clave: c.clave,
    descripcion: c.descripcion,
    catalogo: c,
    deObra: porNivel.get(c.id) ?? null,
  }));
  // Un nivel de obra cuyo nivel ya no está en el árbol de la obra no se esconde: se ve con lo que guardó.
  for (const n of deObra) {
    if (filas.some((f) => f.nivelId === n.nivel_id)) continue;
    filas.push({
      nivelId: n.nivel_id,
      clave: n.clave,
      descripcion: n.descripcion,
      catalogo: { id: n.nivel_id, clave: n.clave, descripcion: n.descripcion, orden: n.orden, numero_de_nivel: n.numero_de_nivel, numero_efectivo: n.numero_de_nivel },
      deObra: n,
    });
  }
  return [...filas].sort((a, b) => numeroParaOrdenar(a) - numeroParaOrdenar(b) || a.clave.localeCompare(b.clave, 'es', { numeric: true }));
}

/** Los niveles que la obra ya dio de alta, en el mismo orden (los que lleva la barra de niveles). */
export function nivelesDadosDeAlta(filas: readonly FilaDeNivel[]): readonly (FilaDeNivel & { readonly deObra: NivelDeObra })[] {
  return filas.filter((f): f is FilaDeNivel & { readonly deObra: NivelDeObra } => f.deObra !== null);
}

/** Lo que se teclea en el engrane del nivel: todo texto, para poder escribir «0.» sin que el campo lo reescriba. */
export interface BorradorDeNivel {
  readonly tipo: TipoDeNivel;
  readonly numero: string;
  readonly cotaPiso: string;
  readonly alturaEntrepiso: string;
  readonly espesorLosa: string;
}

function texto(valor: string | number | null | undefined): string {
  if (valor === null || valor === undefined || valor === '') return '';
  const n = Number(valor);
  // Las cotas llegan a milímetro («3.000»): se muestran sin ceros de más.
  return Number.isFinite(n) ? String(n) : String(valor);
}

/** El borrador con que abre el engrane: lo guardado en la obra o, si el nivel aún no está dado de alta, una planta con el número del catálogo. */
export function borradorDeNivel(fila: FilaDeNivel): BorradorDeNivel {
  const n = fila.deObra;
  const numero = n?.numero_de_nivel ?? fila.catalogo.numero_de_nivel ?? fila.catalogo.numero_efectivo ?? null;
  return {
    tipo: n?.tipo ?? (numero === 0 ? 'cimentacion' : 'planta'),
    numero: numero === null ? '' : String(numero),
    cotaPiso: texto(n?.cota_piso_m),
    alturaEntrepiso: texto(n?.altura_entrepiso_m),
    espesorLosa: texto(n?.espesor_losa_m),
  };
}

function numeroOpcional(t: string): number | null | 'ilegible' {
  const limpio = t.trim().replace(',', '.');
  if (limpio === '') return null;
  const n = Number(limpio);
  return Number.isFinite(n) ? n : 'ilegible';
}

export type PeticionDeNivel =
  | { readonly ok: true; readonly numero: number | null; readonly datos: NivelDeObraPeticion }
  | { readonly ok: false; readonly error: string };

/**
 * La petición que sale del borrador, o por qué no se puede guardar. Valida lo evidente para no mandar al servidor lo que va a rechazar;
 * lo demás (la azotea es la última planta + 1, una zona que hereda una cota) lo dice el servidor.
 */
export function peticionDeNivel(b: BorradorDeNivel): PeticionDeNivel {
  const cota = numeroOpcional(b.cotaPiso);
  const entrepiso = numeroOpcional(b.alturaEntrepiso);
  const espesor = numeroOpcional(b.espesorLosa);
  if (cota === 'ilegible') return { ok: false, error: 'La cota del piso tiene que ser un número en metros.' };
  if (entrepiso === 'ilegible') return { ok: false, error: 'La altura de entrepiso tiene que ser un número en metros.' };
  if (espesor === 'ilegible') return { ok: false, error: 'El espesor de la losa tiene que ser un número en metros.' };
  if (entrepiso !== null && entrepiso <= 0) return { ok: false, error: 'La altura de entrepiso tiene que ser mayor que cero.' };
  if (espesor !== null && espesor <= 0) return { ok: false, error: 'El espesor de la losa tiene que ser mayor que cero.' };
  if (entrepiso !== null && espesor !== null && espesor >= entrepiso) {
    return { ok: false, error: 'El espesor de la losa tiene que ser menor que la altura de entrepiso: si no, no queda altura libre.' };
  }
  let numero: number | null;
  if (b.tipo === 'cimentacion') numero = 0;
  else if (b.tipo === 'azotea') numero = null;
  else {
    const n = numeroOpcional(b.numero);
    if (n === 'ilegible' || (n !== null && (!Number.isInteger(n) || n < 1 || n > 99))) {
      return { ok: false, error: 'El número de una planta es un entero de 1 (planta baja) en adelante.' };
    }
    numero = n;
  }
  return { ok: true, numero, datos: { tipo: b.tipo, cota_piso_m: cota, altura_entrepiso_m: entrepiso, espesor_losa_m: espesor } };
}

/** La altura libre que saldría de los dos datos tecleados (entrepiso menos espesor), para mostrarla antes de guardar. */
export function alturaLibreDelBorrador(b: BorradorDeNivel): number | null {
  const entrepiso = numeroOpcional(b.alturaEntrepiso);
  const espesor = numeroOpcional(b.espesorLosa);
  if (typeof entrepiso !== 'number' || typeof espesor !== 'number' || espesor >= entrepiso) return null;
  return Math.round((entrepiso - espesor) * 1000) / 1000;
}

/** El número del nivel como se rotula en la barra: «0», «1»… o «—» si no lo tiene. */
export function rotuloDelNumero(fila: FilaDeNivel): string {
  const n = fila.deObra?.numero_de_nivel ?? fila.catalogo.numero_efectivo ?? fila.catalogo.numero_de_nivel;
  return n === null || n === undefined ? '—' : String(n);
}

/** Una línea con las cotas guardadas del nivel (para la lista de Planos y el título del engrane). */
export function resumenDeCotas(n: NivelDeObra): string {
  const partes = [
    n.cota_piso_m != null ? `piso ${texto(n.cota_piso_m)} m` : null,
    n.altura_entrepiso_m != null ? `entrepiso ${texto(n.altura_entrepiso_m)} m` : null,
    n.espesor_losa_m != null ? `losa ${texto(n.espesor_losa_m)} m` : null,
    n.altura_libre_m != null ? `libre ${texto(n.altura_libre_m)} m` : null,
  ].filter((p): p is string => p !== null);
  return partes.length > 0 ? partes.join(' · ') : 'sin cotas capturadas';
}

/** La hoja a la que lleva un nivel al elegirlo en la barra: la que ya está abierta si es de ese nivel; si no, la más nueva de las que apuntan a él. */
export function hojaDelNivel(
  planos: readonly { readonly id: string; readonly version: number; readonly created_at: string; readonly nivel_de_obra_id?: string | null }[],
  nivelDeObraId: string,
  planoActualId: string,
): string | null {
  const suyas = planos.filter((p) => p.nivel_de_obra_id === nivelDeObraId);
  if (suyas.length === 0) return null;
  if (suyas.some((p) => p.id === planoActualId)) return planoActualId;
  return [...suyas].sort((a, b) => b.created_at.localeCompare(a.created_at) || b.version - a.version)[0]?.id ?? null;
}
