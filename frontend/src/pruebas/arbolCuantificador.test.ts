/**
 * El árbol del cuantificador es el del presupuesto: nivel → etapa → concepto (D-565), con todo
 * lo que hay en la obra —medido o no— y cuántos conceptos van medidos en cada rama.
 */

import { describe, expect, it } from 'vitest';

import type { ActividadRespuesta, NodoCuantificadoRespuesta } from '@/api/generado/modelo';
import { arbolDeCuantificacion, descripcionCorta } from '@/cuantificador/arbol';

const act = (id: string, extra: Partial<ActividadRespuesta>): ActividadRespuesta =>
  ({ id, cant_base: '0', ...extra }) as ActividadRespuesta;

const medido = (id: string, medida: string, base: string, vigentes = 1): NodoCuantificadoRespuesta =>
  ({
    tipo_nodo: 'actividad',
    nodo_id: id,
    cant_base: base,
    cantidad_medida: medida,
    diferencia: String(Number(medida) - Number(base)),
    enlaces_vigentes: vigentes,
    enlaces_reemplazados: 0,
    trazos_por_revisar: 0,
  }) as NodoCuantificadoRespuesta;

const ACTIVIDADES = [
  act('a1', { nivel_clave: 'PB', etapa_clave: 'ECO-2', etapa_descripcion: 'Muros', concepto_clave: 'M-1', descripcion: 'Muro' }),
  act('a2', { nivel_clave: 'PB', etapa_clave: 'ECO-1', etapa_descripcion: 'Cimentación', concepto_clave: 'C-2', descripcion: 'Zapata' }),
  act('a3', { nivel_clave: 'PB', etapa_clave: 'ECO-1', etapa_descripcion: 'Cimentación', concepto_clave: 'C-1', descripcion: 'Plantilla' }),
  act('a4', { nivel_clave: 'PA', etapa_clave: 'ECO-3', concepto_clave: 'L-1' }),
  act('a5', { concepto_clave: 'X-1', descripcion: 'Suelto' }),
];

describe('el árbol del cuantificador', () => {
  it('trae todo lo que hay, medido o no, ordenado como el presupuesto y con lo suelto al final', () => {
    const arbol = arbolDeCuantificacion(ACTIVIDADES, []);
    expect(arbol.map((n) => n.etiqueta)).toEqual(['PA', 'PB', 'Sin nivel']);
    const pb = arbol.find((n) => n.clave === 'PB')!;
    expect(pb.etapas.map((e) => e.clave)).toEqual(['ECO-1', 'ECO-2']);
    expect(pb.etapas[0]!.hojas.map((h) => h.id)).toEqual(['a3', 'a2']); // C-1 antes que C-2
    expect(arbol.at(-1)!.etapas[0]!.etiqueta).toBe('Sin etapa');
    expect(arbol.reduce((s, n) => s + n.total, 0)).toBe(5);
  });

  it('cuenta cuántos conceptos van medidos en cada rama', () => {
    const arbol = arbolDeCuantificacion(ACTIVIDADES, [medido('a3', '12', '10'), medido('a1', '5', '5')]);
    const pb = arbol.find((n) => n.clave === 'PB')!;
    expect([pb.medidas, pb.total]).toEqual([2, 3]);
    expect(pb.etapas.map((e) => [e.clave, e.medidas, e.hojas.length])).toEqual([
      ['ECO-1', 1, 2],
      ['ECO-2', 1, 1],
    ]);
    const plantilla = pb.etapas[0]!.hojas[0]!;
    expect([plantilla.medido, plantilla.medida, plantilla.diferencia]).toEqual([true, '12', '2']);
    const zapata = pb.etapas[0]!.hojas[1]!;
    expect([zapata.medido, zapata.medida]).toEqual([false, null]);
  });

  it('lo que suma sin enlaces (lo que pone un artefacto) cuenta como medido; sin enlaces ni cantidad, no', () => {
    const hojas = (estado: ReturnType<typeof medido>) =>
      arbolDeCuantificacion(ACTIVIDADES, [estado]).flatMap((n) => n.etapas).flatMap((e) => e.hojas).filter((h) => h.medido);
    expect(hojas(medido('a3', '2627', '1', 0))).toHaveLength(1); // cantidad, sin enlaces
    expect(hojas(medido('a3', '12', '10', 1))).toHaveLength(1); // con enlaces
    expect(hojas(medido('a3', '0', '10', 1))).toHaveLength(1); // medido en el plano, aunque dé cero
    expect(hojas(medido('a3', '0', '10', 0))).toHaveLength(0); // nada
  });

  it('un enlace reemplazado ya no cuenta como medido', () => {
    const arbol = arbolDeCuantificacion(ACTIVIDADES, [medido('a3', '0', '10', 0)]);
    expect(arbol.flatMap((n) => n.etapas).flatMap((e) => e.hojas).filter((h) => h.medido)).toHaveLength(0);
  });
});

describe('la fila del concepto usa su descripción corta del catálogo', () => {
  const larga = 'Colocación de acero en cimentación K1, armado completo con varilla del número 3 y alambre recocido';
  it('muestra el nombre breve del catálogo cuando lo trae', () => {
    const [n] = arbolDeCuantificacion(
      [act('a1', { nivel_clave: 'PB', concepto_clave: 'EST-10010', descripcion: larga, concepto_descripcion_corta: 'Acero K1' })],
      [],
    );
    const hoja = n!.etapas[0]!.hojas[0]!;
    expect(hoja.corta).toBe('EST-10010 · Acero K1');
    expect(hoja.etiqueta).toContain('armado completo'); // la completa sigue para la búsqueda y la ayuda
  });
  it('sin descripción corta, recorta la completa como antes', () => {
    const [n] = arbolDeCuantificacion([act('a1', { nivel_clave: 'PB', concepto_clave: 'EST-10011', descripcion: larga })], []);
    expect(n!.etapas[0]!.hojas[0]!.corta.endsWith('…')).toBe(true);
  });
});

describe('descripcionCorta', () => {
  it('deja intacta una descripción corta', () => {
    expect(descripcionCorta('Firme de concreto')).toBe('Firme de concreto');
  });
  it('corta una larga en una palabra completa y pone «…»', () => {
    const larga = 'Suministro y colocación de aplanado fino acabado rústico en muros interiores y exteriores con mortero';
    const c = descripcionCorta(larga, 48);
    expect(c.endsWith('…')).toBe(true);
    expect(c.length).toBeLessThanOrEqual(49);
    expect(larga.startsWith(c.slice(0, -1))).toBe(true);
  });
  it('tolera nulos y espacios repetidos', () => {
    expect(descripcionCorta(null)).toBe('');
    expect(descripcionCorta('  a   b ')).toBe('a b');
  });
});

import { textoDeEquivalencia } from '@/cuantificador/CambioDeUnidadDelConcepto';

describe('equivalencia de un cambio de unidad', () => {
  it('se lee en el sentido en que se divide', () => {
    expect(textoDeEquivalencia('pza', 'm²', 'area')).toBe('m² por cada pza');
    expect(textoDeEquivalencia('m²', 'pza', 'conteo')).toBe('m² por cada pza');
  });
});

import { reordenar } from '@/cuantificador/arbol';

describe('reordenar niveles, etapas y partidas', () => {
  it('subir un lugar intercambia con el de arriba y numera a todos', () => {
    const r = reordenar(['a', 'b', 'c'], 'c', 'up');
    expect([...(r ?? [])]).toEqual([['a', 1], ['c', 2], ['b', 3]]);
  });
  it('bajar el primero lo pasa al segundo lugar', () => {
    expect(reordenar(['a', 'b'], 'a', 'down')?.get('a')).toBe(2);
  });
  it('en el extremo no hay nada que cambiar', () => {
    expect(reordenar(['a', 'b'], 'a', 'up')).toBeNull();
    expect(reordenar(['a', 'b'], 'b', 'down')).toBeNull();
    expect(reordenar(['a', 'b'], 'zzz', 'up')).toBeNull();
  });

  it('cada concepto trae las columnas de la tabla guía: clave, descripción corta, unidad y cómo va su solicitud', () => {
    const arbol = arbolDeCuantificacion(
      [
        act('b1', { nivel_clave: 'PB', etapa_clave: 'E', concepto_clave: 'M-1', descripcion: 'Muro de tabique', unidad: 'm2' }),
        act('b2', { nivel_clave: 'PB', etapa_clave: 'E', concepto_clave: 'NVO-1', descripcion: 'Concepto pedido', unidad: 'pza', solicitud_de_concepto_estado: 'pendiente' }),
        act('b3', { nivel_clave: 'PB', etapa_clave: 'E', concepto_clave: 'NVO-2', descripcion: 'Otro', unidad: 'pza', solicitud_de_concepto_estado: 'rechazada' }),
        act('b4', { nivel_clave: 'PB', etapa_clave: 'E', concepto_clave: 'EST-9', descripcion: 'Ya autorizado', unidad: 'pza', solicitud_de_concepto_estado: 'autorizada' }),
      ],
      [],
    );
    const hojas = arbol[0]!.etapas[0]!.hojas;
    const por = (id: string) => hojas.find((h) => h.id === id)!;
    expect([por('b1').clave, por('b1').unidad, por('b1').solicitud]).toEqual(['M-1', 'm2', null]);
    expect(por('b1').descripcionCorta).toBeTruthy();
    expect(por('b2').solicitud).toBe('pendiente');
    expect(por('b3').solicitud).toBe('rechazada');
    expect(por('b4').solicitud).toBeNull(); // autorizada: ya es del catálogo, sin insignia
  });
});
