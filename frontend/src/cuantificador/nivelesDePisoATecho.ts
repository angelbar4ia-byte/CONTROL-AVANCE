/**
 * Los niveles por altura de piso a techo (D-662, 0214): lo puro de la pantalla.
 *
 * Dos palabras que no se confunden en pantalla: **nivel** es una altura de piso a techo (una losa con su altura) y **planta** es la planta de la obra
 * (planta baja, planta alta, azotea), que conserva sus hojas y su capítulo del presupuesto. El número del nivel lo pone el servidor (de abajo hacia arriba);
 * aquí solo se elige cuál está activo, se arma lo que se manda y se dicen en palabras de obra los avisos.
 */

import type { HojaDeLaObra, NivelDePisoATecho, NivelDelCatalogoLike, PlantaDeLaObra, PartidaElegible } from './tiposDeNiveles';

export type { NivelDePisoATecho } from './tiposDeNiveles';

/** Los niveles dados de alta de una planta, en el orden que ya trae el servidor (por altura). */
export function nivelesDeLaPlanta(niveles: readonly NivelDePisoATecho[], plantaId: string | null): readonly NivelDePisoATecho[] {
  if (plantaId === null) return [];
  return niveles.filter((n) => n.planta_id === plantaId && n.id !== null);
}

/**
 * El nivel activo al trazar: el que se eligió si es de la planta de la hoja abierta (se conserva al cambiar de hoja de la misma planta); si no, el único nivel de la
 * planta; si hay varios y no se eligió, ninguno (no se adivina) y lo que se trace toma las cotas de la planta como hasta hoy.
 */
export function nivelActivo(niveles: readonly NivelDePisoATecho[], plantaId: string | null, elegidoId: string | null): NivelDePisoATecho | null {
  const propios = nivelesDeLaPlanta(niveles, plantaId);
  const elegido = elegidoId === null ? undefined : propios.find((n) => n.id === elegidoId);
  if (elegido) return elegido;
  return propios.length === 1 ? (propios[0] ?? null) : null;
}

/** «3.00 m» o «sin altura»: con dos decimales, como se lee en obra. */
export function textoDeMetros(valor: string | number | null | undefined): string {
  if (valor === null || valor === undefined || valor === '') return 'sin dato';
  const n = Number(valor);
  return Number.isFinite(n) ? `${n.toFixed(2)} m` : String(valor);
}

/** El rótulo de una pestaña: «1 PB +3.00» llega del servidor; aquí se parte en número y resto para poner el número en gris. */
export function partesDeLaEtiqueta(etiqueta: string): { readonly numero: string; readonly resto: string } {
  const i = etiqueta.indexOf(' ');
  return i < 0 ? { numero: etiqueta, resto: '' } : { numero: etiqueta.slice(0, i), resto: etiqueta.slice(i + 1) };
}

/** La altura siempre con dos decimales, como se lee en obra: «4.20». */
export function dosDecimales(valor: string | number | null | undefined): string {
  if (valor === null || valor === undefined || valor === '') return '';
  const n = Number(valor);
  return Number.isFinite(n) ? n.toFixed(2) : String(valor);
}

/** «Nivel 0» o «Niveles 3 y 4»: sobre qué losa arranca, dicho corto (para el campo «Arranca en» cuando se infiere). */
export function arranqueInferido(n: Pick<NivelDePisoATecho, 'arranca_en'>): string | null {
  const numeros = n.arranca_en.map((a) => a.numero);
  if (numeros.length === 0) return null;
  return numeros.length === 1 ? `Nivel ${numeros[0]}` : `Niveles ${numeros.slice(0, -1).join(', ')} y ${numeros[numeros.length - 1]}`;
}

/** Si el nivel de abajo es una planta sin niveles dados de alta, el aviso para la fila del nivel de arriba; `null` si no aplica. */
export function nivelDeAbajoSinAlta(niveles: readonly NivelDePisoATecho[], n: NivelDePisoATecho): NivelDePisoATecho | null {
  if (n.arranca_en.length > 0 || n.planta_tipo === 'cimentacion') return null;
  return [...niveles].filter((x) => x.id === null && x.numero < n.numero).sort((x, y) => y.numero - x.numero)[0] ?? null;
}

/** Lo que dice la fila del nivel sobre dónde arranca cuando no hay un campo que lo diga (el arranque ya inferido va dentro del campo). */
export function textoDelArranque(n: NivelDePisoATecho, niveles: readonly NivelDePisoATecho[] = []): string {
  if (n.planta_tipo === 'cimentacion') return 'Es la base de la obra';
  if (n.arranque_pendiente) return 'Elige sobre cuál';
  const sinAlta = nivelDeAbajoSinAlta(niveles, n);
  if (sinAlta) return `Falta dar de alta el nivel ${sinAlta.numero}`;
  if (n.arranca_en.length === 0) return 'No hay un nivel abajo';
  return `Arranca sobre ${arranqueInferido(n)?.toLowerCase() ?? ''}`;
}

/** Los niveles sobre cuya losa puede arrancar uno de la planta dada: los de plantas de abajo (nunca el mismo ni los de su planta). */
export function candidatosDeArranque(
  niveles: readonly NivelDePisoATecho[],
  plantas: readonly PlantaDeLaObra[],
  plantaId: string | null,
  propioId: string | null = null,
): readonly NivelDePisoATecho[] {
  const planta = plantas.find((p) => p.id === plantaId);
  const numeroDePlanta = planta?.numero_de_nivel ?? null;
  return niveles.filter((n) => {
    if (n.id === null || n.id === propioId || n.planta_id === plantaId) return false;
    if (n.planta_tipo === 'azotea') return false;
    const de = plantas.find((p) => p.id === n.planta_id)?.numero_de_nivel ?? null;
    return numeroDePlanta === null || de === null || de < numeroDePlanta;
  });
}

/** Las hojas que puede usar un nivel de la planta: las de la planta o las que aún no tienen planta. */
export function hojasParaElNivel(hojas: readonly HojaDeLaObra[], plantaId: string | null): readonly HojaDeLaObra[] {
  return hojas.filter((h) => h.nivel_de_obra_id === null || h.nivel_de_obra_id === plantaId);
}

/** Lo que se teclea al dar de alta un nivel: todo texto. */
export interface BorradorDeAlta {
  readonly plantaId: string;
  readonly planoId: string;
  readonly arrancaEnId: string;
  readonly altura: string;
  readonly nodoId: string;
  readonly nombre: string;
}

export const ALTA_VACIA: BorradorDeAlta = { plantaId: '', planoId: '', arrancaEnId: '', altura: '', nodoId: '', nombre: '' };

export type PeticionDeAlta =
  | { readonly ok: true; readonly datos: { planta_id?: string; nivel_catalogo_id?: string; plano_id: string | null; altura_libre_m: string | null; arranca_en_id: string | null; nodo_id: string | null; nombre: string | null } }
  | { readonly ok: false; readonly error: string };

/** La altura de piso a techo tecleada, en metros con punto, o por qué no vale. Vacía es válida (`null`). */
export function alturaTecleada(t: string): { readonly ok: true; readonly valor: string | null } | { readonly ok: false; readonly error: string } {
  const limpio = t.trim().replace(',', '.');
  if (limpio === '') return { ok: true, valor: null };
  const n = Number(limpio);
  if (!Number.isFinite(n)) return { ok: false, error: 'La altura de piso a techo tiene que ser un número en metros.' };
  if (n <= 0 || n > 30) return { ok: false, error: 'La altura de piso a techo va de más de 0 a 30 m.' };
  return { ok: true, valor: String(n) };
}

/**
 * La petición de alta, o por qué no se puede mandar. La altura es obligatoria salvo en la cimentación, la azotea y la planta que ya trae la suya (entrepiso menos
 * losa); el servidor lo vuelve a exigir.
 */
export function peticionDeAlta(b: BorradorDeAlta, planta: PlantaDeLaObra | null): PeticionDeAlta {
  if (b.plantaId === '') return { ok: false, error: 'Elige la planta del nivel.' };
  const delCatalogo = b.plantaId.startsWith('catalogo:');
  const altura = alturaTecleada(b.altura);
  if (!altura.ok) return altura;
  // Una planta del catálogo aún no tiene tipo ni altura: el servidor la da de alta junto con el nivel (el 0 es cimentación; azotea y planta, por su nombre).
  const exige = !delCatalogo && (planta === null || (planta.tipo === 'planta' && planta.altura_libre_m === null));
  if (exige && altura.valor === null) return { ok: false, error: 'Falta la altura de piso a techo: es la altura que toman los muros del nivel.' };
  return {
    ok: true,
    datos: {
      ...(delCatalogo ? { nivel_catalogo_id: b.plantaId.slice('catalogo:'.length) } : { planta_id: b.plantaId }),
      plano_id: b.planoId === '' ? null : b.planoId,
      altura_libre_m: altura.valor,
      arranca_en_id: b.arrancaEnId === '' ? null : b.arrancaEnId,
      nodo_id: b.nodoId === '' ? null : b.nodoId,
      nombre: b.nombre.trim() === '' ? null : b.nombre.trim(),
    },
  };
}

/** El aviso al cambiar la altura de un nivel: cuántos muros siguen con la de antes (no se cambia nada medido en silencio). */
export function avisoDeMuros(numeroDeMuros: number, alturaAnterior: string | number | null | undefined): string | null {
  if (numeroDeMuros <= 0) return null;
  const quien = numeroDeMuros === 1 ? '1 muro de este nivel sigue' : `${numeroDeMuros} muros de este nivel siguen`;
  return `${quien} en ${textoDeMetros(alturaAnterior).replace(' m', '')}`;
}

/** Cómo se llama la planta en las listas: «PB · Planta baja». */
export function nombreDeLaPlanta(p: Pick<PlantaDeLaObra, 'clave' | 'descripcion'> & { readonly clave_corta?: string }): string {
  const corta = p.clave_corta ?? p.clave;
  return p.descripcion && p.descripcion !== corta ? `${corta} · ${p.descripcion}` : corta;
}

/** Los códigos que deja la carga de un presupuesto (NIV-00002) no se leen: ahí va la descripción. */
export function esCodigoDeCatalogo(clave: string): boolean {
  return /^NIV-?\d+$/i.test(clave.trim());
}

/** «Planta baja» desde «PLANTA BAJA»: oración, como se lee en pantalla. */
export function enOracion(texto: string): string {
  const t = texto.trim().toLowerCase();
  return t === '' ? t : t[0]!.toUpperCase() + t.slice(1);
}

/** El título de las cotas de una planta: «Cotas de la planta PB» o, con un código de catálogo, «Cotas de Planta baja». */
export function tituloDeCotas(clave: string, descripcion: string): string {
  return esCodigoDeCatalogo(clave) && descripcion.trim() !== '' ? `Cotas de ${enOracion(descripcion)}` : `Cotas de la planta ${clave}`;
}

export function nombreDeLaPartida(p: Pick<PartidaElegible, 'nombre' | 'ruta'>): string {
  return p.ruta || p.nombre;
}

/** Las plantas del catálogo que la obra aún no usa: se pueden dar de alta al agregar un nivel (el servidor numera la azotea). */
export function plantasPorDarDeAlta(catalogo: readonly NivelDelCatalogoLike[], plantas: readonly PlantaDeLaObra[]): readonly NivelDelCatalogoLike[] {
  const usadas = new Set(plantas.map((p) => p.clave));
  return catalogo.filter((c) => !usadas.has(c.clave));
}
