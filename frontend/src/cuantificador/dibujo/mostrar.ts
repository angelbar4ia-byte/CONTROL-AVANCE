/**
 * «Mostrar»: qué clases de dibujo se ven. Lo de cada especialidad se oculta; los muros y los vanos solo se atenúan, porque sin ellos el plano no se lee.
 * Es cómo se mira la hoja: no cambia ningún dato.
 */

export const CATEGORIAS = ['muros', 'losa', 'vanos', 'muebles', 'agua', 'drenaje', 'electrica', 'gas', 'rotulos'] as const;
export type Categoria = (typeof CATEGORIAS)[number];

export const NOMBRE_DE_CATEGORIA: Readonly<Record<Categoria, string>> = {
  muros: 'Muros', losa: 'Losa', vanos: 'Vanos', muebles: 'Muebles', agua: 'Agua', drenaje: 'Drenaje', electrica: 'Eléctrica', gas: 'Gas', rotulos: 'Rótulos',
};

/** Las que no desaparecen: se ven atenuadas y se pueden seguir eligiendo. */
export const SE_ATENUAN: ReadonlySet<Categoria> = new Set(['muros', 'vanos']);

/** La categoría de cada servicio o clase de línea: agua fría, caliente, cisterna y toma van juntas. */
export function categoriaDeServicio(clase: string): Categoria | null {
  if (clase === 'dr') return 'drenaje';
  if (clase === 'el') return 'electrica';
  if (clase === 'ga') return 'gas';
  return ['af', 'ac', 'ch', 'td'].includes(clase) ? 'agua' : null;
}

/** Solo las que hay en la hoja, en su orden; «Rótulos» sale si hay algo que rotular. */
export function categoriasPresentes(deTrazos: Iterable<Categoria>, hayVanos: boolean): Categoria[] {
  const hay = new Set(deTrazos);
  if (hayVanos) hay.add('vanos');
  if (hay.size > 0) hay.add('rotulos');
  return CATEGORIAS.filter((c) => hay.has(c));
}

/** Los trazos que no se dibujan ni se pueden tocar. */
export function trazosOcultos(categorias: ReadonlyMap<string, Categoria>, ocultas: ReadonlySet<Categoria>): Set<string> {
  return new Set([...categorias].filter(([, c]) => ocultas.has(c) && !SE_ATENUAN.has(c)).map(([id]) => id));
}

/** La marca «–» de cada trazo con algo que no suma: qué parte y por qué, según las filas de «Sin sumar». */
export function avisosSinSumar(
  filas: readonly { readonly trazo_id: string | null; readonly trazo_ids?: readonly string[]; readonly parte: string; readonly texto: string }[],
): Map<string, string> {
  const porTrazo = new Map<string, Set<string>>();
  for (const f of filas) {
    for (const id of f.trazo_ids?.length ? f.trazo_ids : f.trazo_id ? [f.trazo_id] : []) {
      const suyas = porTrazo.get(id) ?? new Set<string>();
      suyas.add(`${f.parte}: ${f.texto}`);
      porTrazo.set(id, suyas);
    }
  }
  return new Map([...porTrazo].map(([id, partes]) => [id, `No suma · ${[...partes].join(' · ')}`]));
}
