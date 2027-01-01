import { describe, expect, it } from 'vitest';

import type { InstalacionDeLamina, LaminasRespuesta, TramoDeInstalacion } from '@/api/generado/modelo';
import { MUEBLES } from '@/cuantificador/dibujo/muebles';
import type { Nodo } from '@/cuantificador/dibujo/nodo';
import { SALIDAS } from '@/cuantificador/dibujo/salidas';
import { claseDeTubo, laminaDeAgua, laminaDeDrenaje, tablasDeInstalacion } from '@/cuantificador/laminas/instalaciones';
import { LETRA_MINIMA } from '@/cuantificador/laminas/letra';

import { cajasDeLaPlanta, casa, encimados, seTocan, textos, todos, VISTAS } from './casa-de-laminas';

const tramo = (x1: number, y1: number, x2: number, y2: number, mas: Partial<TramoDeInstalacion> = {}): TramoDeInstalacion => ({
  x1, y1, x2, y2, clase: 'af', principal: false, rotulo: '1/2"', estilo: 0, carril: 0, recorridos: [0], ...mas,
});

const agua: InstalacionDeLamina = {
  motivo: null,
  piezas: [
    { trazo_id: 'a', x: 0.3, y: 7, nombre: 'Lavadero', simbolo: 'LDO' },
    { trazo_id: 'b', x: 0.3, y: 9, nombre: 'Lavamanos', aparato: 'lavamanos' },
    { trazo_id: 'c', x: 5, y: 0.3, nombre: 'Tarja', simbolo: 'TAR' },
  ],
  tramos: [
    tramo(1, 11.6, 1, 7, { principal: true, rotulo: 'AF', recorridos: [] }),
    tramo(1, 7, 5, 7, { principal: true, rotulo: 'AF', recorridos: [] }),
    tramo(1, 7, 0.3, 7),
    tramo(1, 9, 0.3, 9, { rotulo: '3/4"', estilo: 1, recorridos: [1] }),
    tramo(5, 7, 5, 0.3, { recorridos: [2] }),
    tramo(5, 7, 5, 0.3, { clase: 'ac', recorridos: [3], estilo: 2, carril: 1 }),
  ],
  tubos: [
    { clase: 'af', principal: true, estilo: 0, texto: 'AF · Línea principal de agua fría', metros: '9.00' },
    { clase: 'af', principal: false, estilo: 0, texto: 'Ramal de CPVC de 1/2", agua fría', diametro: '1/2', metros: '12.00' },
    { clase: 'ac', principal: false, estilo: 2, texto: 'Ramal de CPVC de 1/2", agua caliente', diametro: '1/2', metros: null },
  ],
  muebles: [{ nombre: 'Lavadero', simbolo: 'LDO', fria: '1/2"', caliente: null, piezas: 1 }],
  origenes: [{ x: 1, y: 11.6, letra: 'A' }],
  notas: ['«A» es la entrada de agua.', 'Metros: lo trazado en planta más lo que suben o bajan.', 'Haz la prueba de presión antes de tapar.'],
};

const drenaje: InstalacionDeLamina = {
  ...agua,
  tramos: agua.tramos.map((x) => ({ ...x, clase: 'dr', rotulo: x.principal ? 'DR' : x.rotulo })),
  tubos: [0, 1, 2, 3].map((estilo) => ({ clase: 'dr' as const, principal: false, estilo, texto: `Ramal ${estilo}`, diametro: '2', metros: '1.00' })),
};

const vacia: InstalacionDeLamina = { motivo: 'No hay agua trazada en esta hoja', piezas: [], tramos: [], tubos: [], muebles: [], origenes: [], notas: [] };

const instalaciones: LaminasRespuesta['instalaciones'] = { hidraulica: agua, sanitaria: drenaje, electrica: vacia, hay_gas: false };
const entrada = (cambios: Parameters<typeof casa>[0] = {}) => casa({ ...cambios, datos: { instalaciones, cuartos: [{ nombre: 'Estancia', x: 4, y: 3 }] as never, ...cambios.datos } });

const planta = (nodos: readonly Nodo[]) => todos(nodos.find((x) => x.a.className === 'planta')!);
/** Cada tubo dibujado, con sus dos extremos en la hoja. */
const lineasDeTubo = (nodos: readonly Nodo[]) =>
  planta(nodos).flatMap((x) => {
    const m = /^M(-?[\d.]+) (-?[\d.]+)L(-?[\d.]+) (-?[\d.]+)$/.exec(String(x.a.d ?? ''));
    return m && String(x.a.className).startsWith('i-') ? [{ x1: Number(m[1]), y1: Number(m[2]), x2: Number(m[3]), y2: Number(m[4]) }] : [];
  });
const pastillas = (nodos: readonly Nodo[]) =>
  planta(nodos)
    .filter((x) => x.e === 'rect' && /^i-\w+-t$/.test(String(x.a.className)))
    .map((x) => ({ x1: Number(x.a.x), y1: Number(x.a.y), x2: Number(x.a.x) + Number(x.a.width), y2: Number(x.a.y) + Number(x.a.height) }));

const soloAgua = (tramos: TramoDeInstalacion[], piezas: InstalacionDeLamina['piezas'] = []): LaminasRespuesta['instalaciones'] => ({
  ...instalaciones, hidraulica: { ...agua, piezas, tramos, origenes: [] },
});

type Par = readonly (readonly [number, number])[];
const puntosDe = (d: string): Par => [...d.matchAll(/[ML](-?[\d.]+) (-?[\d.]+)/g)].map((m) => [Number(m[1]), Number(m[2])] as const);
const giro = (a: Par[number], b: Par[number], c: Par[number]) => (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0]);
const seCruzan = (p: Par, q: Par) => giro(p[0]!, p[1]!, q[0]!) * giro(p[0]!, p[1]!, q[1]!) < 0 && giro(q[0]!, q[1]!, p[0]!) * giro(q[0]!, q[1]!, p[1]!) < 0;
const distanciaARecta = (p: Par[number], l: Par) => Math.abs(giro(l[0]!, l[1]!, p)) / Math.hypot(l[1]![0] - l[0]![0], l[1]![1] - l[0]![1]);
const alturasDe = ({ e, a }: Nodo): number[] => {
  const v = (k: string) => Number(a[k] ?? 0);
  if (e === 'rect') return [v('y'), v('y') + v('height')];
  if (e === 'circle') return [v('cy') - v('r'), v('cy') + v('r')];
  if (e === 'ellipse') return [v('cy') - v('ry'), v('cy') + v('ry')];
  if (e !== 'path') return [];
  return [
    ...puntosDe(String(a.d)).map((p) => p[1]),
    ...[...String(a.d).matchAll(/A([\d.]+) [\d.]+ 0 0 0 -?[\d.]+ (-?[\d.]+)/g)].flatMap((m) => [Number(m[2]), Number(m[2]) + Number(m[1])]),
  ];
};

describe.each([['agua (HID)', laminaDeAgua], ['drenaje (SAN)', laminaDeDrenaje]] as const)('lámina de %s', (_, lamina) => {
  it.each(VISTAS)('con la hoja %s ningún rótulo se encima con otro ni con un tubo', (__, vista) => {
    const r = lamina(entrada({ vista }));
    expect(r.motivo).toBeUndefined();
    const nodos = r.laminas[0]!.nodos;
    expect(encimados(cajasDeLaPlanta(nodos).textos)).toEqual([]);
    const puestas = pastillas(nodos);
    expect(puestas.length).toBeGreaterThanOrEqual(3);
    // Entre dos pastillas quedan al menos 0.6 mm.
    const conAire = puestas.map((p) => ({ x1: p.x1 - 5.9, y1: p.y1 - 5.9, x2: p.x2 + 5.9, y2: p.y2 + 5.9 }));
    expect(conAire.flatMap((a, i) => puestas.slice(i + 1).filter((b) => seTocan(a, b)))).toEqual([]);
    // Cada uno de los cuatro ramales dice su diámetro.
    expect(planta(nodos).filter((x) => x.texto?.endsWith('"'))).toHaveLength(4);
    // Cada nombre de cuarto lleva su rectángulo blanco detrás.
    const dentro = planta(nodos);
    const i = dentro.findIndex((x) => x.texto === 'ESTANCIA');
    const [fondo, nombre] = [dentro[i - 1]!, dentro[i]!];
    expect(fondo.a.className).toBe('papel');
    expect(Number(fondo.a.x)).toBeLessThan(Number(nombre.a.x));
    expect(Number(fondo.a.x) + Number(fondo.a.width)).toBeGreaterThan(Number(nombre.a.x));
    // Todos los tubos de la casa de prueba son derechos: su caja es la línea misma.
    const lineas = lineasDeTubo(nodos).map((t) => ({ x1: Math.min(t.x1, t.x2), y1: Math.min(t.y1, t.y2), x2: Math.max(t.x1, t.x2), y2: Math.max(t.y1, t.y2) }));
    expect(lineas.length).toBeGreaterThanOrEqual(6);
    expect(puestas.filter((p) => lineas.some((l) => seTocan(p, l)))).toEqual([]);
    expect(Math.min(...textos(nodos).map((x) => x.tam))).toBeGreaterThanOrEqual(LETRA_MINIMA);
  });
});

describe('láminas de instalaciones', () => {
  it('el nombre de la planta queda debajo de la entrada de agua que sale de los muros', () => {
    const nodos = laminaDeAgua(entrada()).laminas[0]!.nodos;
    const origen = planta(nodos).find((x) => x.e === 'circle' && x.a.className === 'i-af-t')!;
    const rotulo = nodos.flatMap(todos).find((x) => x.texto?.startsWith('PLANTA'))!;
    expect(Number(rotulo.a.y) - 30).toBeGreaterThan(Number(origen.a.cy) + Number(origen.a.r));
    expect(laminaDeAgua(entrada()).escala).toBe(50);
  });

  it('dos tubos distintos por el mismo muro se dibujan separados 1.2 mm', () => {
    const deArriba = lineasDeTubo(laminaDeAgua(entrada()).laminas[0]!.nodos).filter((t) => t.x1 === t.x2 && Math.abs(t.y2 - t.y1) > 1200);
    expect(deArriba).toHaveLength(2);
    expect(Math.abs(deArriba[0]!.x1 - deArriba[1]!.x1)).toBeCloseTo(12);
  });

  it('en 90 × 60 cm un ramal que queda entero dentro del muro y del mueble dice su diámetro', () => {
    // La línea va por el eje del muro de la izquierda y el mueble, recargado en él: la pastilla tiene que librarlo entero.
    const inst = soloAgua([tramo(0, 5, 0, 1, { principal: true, rotulo: 'AF' }), tramo(0, 3, 0.3, 3)], [{ trazo_id: 'a', x: 0.3, y: 3, nombre: 'Regadera', simbolo: 'REG' }]);
    const r = laminaDeAgua(entrada({ papel: 'noventa_por_sesenta', datos: { instalaciones: inst } }));
    expect(r.escala).toBe(25);
    expect(planta(r.laminas[0]!.nodos).filter((x) => x.texto?.endsWith('"'))).toHaveLength(1);
  });

  it.each(VISTAS)('con la hoja %s la fría y la caliente doblan sin cruzarse y cada ramal llega a su línea', (_, vista) => {
    // Dos L, una hacia cada lado, con las dos líneas por el mismo eje; de cada una nace un ramal de su servicio.
    for (const x2 of [5, -3]) {
      const inst = soloAgua([
        tramo(1, 9, 1, 5, { principal: true, rotulo: 'AF' }), tramo(1, 5, x2, 5, { principal: true, rotulo: 'AF' }),
        tramo(1, 9, 1, 5, { principal: true, clase: 'ac', rotulo: 'AC', carril: 1 }), tramo(1, 5, x2, 5, { principal: true, clase: 'ac', rotulo: 'AC', carril: 1 }),
        tramo(1, 7, 2, 7), tramo(1, 7, 2, 7.1, { clase: 'ac', recorridos: [2] }),
      ]);
      const nodos = laminaDeAgua(entrada({ vista, datos: { instalaciones: inst } })).laminas[0]!.nodos;
      const de = (clase: RegExp) => planta(nodos).filter((x) => x.e === 'path' && clase.test(String(x.a.className))).map((x) => puntosDe(String(x.a.d)));
      const [frias, calientes] = [de(/^i-af-grueso/), de(/^i-ac-grueso/)];
      for (const [a, b] of [frias, calientes] as const) expect(a!.filter((p) => b!.some((q) => Math.hypot(p[0] - q[0], p[1] - q[1]) < 0.2))).toHaveLength(1);
      for (const f of frias) for (const c of calientes) expect(seCruzan(f, c)).toBe(false);
      for (const [ramales, lineas] of [[de(/^i-af$/), frias], [de(/^i-ac /), calientes]] as const) {
        expect(Math.min(...lineas.map((l) => distanciaARecta(ramales[0]![0]!, l)))).toBeLessThan(0.2);
      }
    }
  });

  it('un tramo solo queda donde estaba', () => {
    const nodos = laminaDeAgua(entrada({ datos: { instalaciones: soloAgua([tramo(1, 9, 1, 5)]) } })).laminas[0]!.nodos;
    const otro = laminaDeAgua(entrada({ datos: { instalaciones: soloAgua([tramo(1, 9, 1, 5), tramo(3, 9, 3, 5)]) } })).laminas[0]!.nodos;
    const [solo] = lineasDeTubo(nodos);
    expect(solo!.x1).toBeCloseTo(solo!.x2, 1);
    expect(lineasDeTubo(otro)[1]!.x1 - lineasDeTubo(otro)[0]!.x1).toBeCloseTo(400, 0);
  });

  it('una etiqueta no salta el tubo de otro mueble', () => {
    // El lavamanos con fría y caliente y el WC a 35 cm; del otro lado, un refrigerador no deja lugar: la caliente se queda sin etiqueta.
    const inst = soloAgua(
      [tramo(0, 3, 0.3, 3), tramo(0, 3.05, 0.3, 3.05, { clase: 'ac', recorridos: [2] }), tramo(0, 3.4, 1, 3.4, { estilo: 1, recorridos: [1] })],
      [
        { trazo_id: 'a', x: 0.3, y: 3, nombre: 'Lavamanos', aparato: 'lavamanos' }, { trazo_id: 'b', x: 0.9, y: 3.4, nombre: 'WC', simbolo: 'WC' },
        { trazo_id: 'c', x: 0.3, y: 2.35, nombre: 'Refrigerador', simbolo: 'REF' },
      ],
    );
    const nodos = laminaDeAgua(entrada({ datos: { instalaciones: inst } })).laminas[0]!.nodos;
    const wc = lineasDeTubo(nodos).reduce((a, b) => (b.x2 - b.x1 > a.x2 - a.x1 ? b : a));
    const rojas = planta(nodos).filter((x) => x.e === 'rect' && x.a.className === 'i-ac-t');
    expect(rojas.filter((r) => Number(r.a.y) + Number(r.a.height) > wc.y1)).toEqual([]);
  });

  it('ninguna muestra de la tabla de muebles se sale de su renglón', () => {
    const claves = [...Object.keys(MUEBLES).map((simbolo) => ({ simbolo })), ...Object.keys(SALIDAS).filter((k) => !k.includes('·')).map((simbolo) => ({ simbolo }))];
    for (const { simbolo } of claves) {
      const celda = tablasDeInstalacion({ ...agua, muebles: [{ nombre: simbolo, simbolo, piezas: 1 }] }, 'hidraulica', false)[1]!.filas[0]![0]!;
      if (typeof celda === 'string' || !('dibujo' in celda)) throw new Error(simbolo);
      const ys = celda.dibujo(0, 0).flatMap((grupo) => {
        const dy = Number(/translate\(\S+ (\S+)\)/.exec(String(grupo.a.transform))![1]);
        return todos(grupo).flatMap((x) => alturasDe(x)).map((y) => y + dy);
      });
      expect(Math.min(...ys), simbolo).toBeGreaterThanOrEqual(-0.5);
      expect(Math.max(...ys), simbolo).toBeLessThanOrEqual(celda.alto! + 0.5);
    }
  });

  it('la caliente va cortada y cada ramal de drenaje lleva su trazo', () => {
    expect(claseDeTubo('hidraulica', { clase: 'af', principal: false, estilo: 0 })).not.toContain('i-corte');
    expect(claseDeTubo('hidraulica', { clase: 'ac', principal: false, estilo: 1 })).toContain('i-corte');
    expect(new Set([0, 1, 2, 3].map((estilo) => claseDeTubo('sanitaria', { clase: 'dr', principal: false, estilo }))).size).toBe(4);
    expect(claseDeTubo('sanitaria', { clase: 'dr', principal: true, estilo: 0 })).toBe('i-dr-grueso');
  });

  it('sin cantidades no hay metros ni piezas y los diámetros se quedan', () => {
    const con = tablasDeInstalacion(agua, 'hidraulica', true);
    expect(con[0]!.columnas.map((c) => c.titulo)).toEqual(['Línea', 'Qué es', 'Metros']);
    expect(con[0]!.filas.at(-1)!.at(-1)).toBe('Sin medir');
    const sin = tablasDeInstalacion(agua, 'hidraulica', false);
    expect(sin.flatMap((t) => t.columnas.map((c) => c.titulo))).toEqual(['Línea', 'Qué es', 'Símbolo', 'Mueble', 'Agua fría', 'Agua caliente']);
    expect(sin[1]!.filas[0]!.slice(2)).toEqual(['1/2"', '–']);
    const escrito = textos(laminaDeAgua(entrada({ cantidades: false })).laminas.flatMap((l) => l.nodos)).map((x) => x.texto).join(' ');
    expect(escrito).not.toContain('Metros');
    expect(escrito).toContain('1/2"');
  });

  it('sin nada de ese servicio en la hoja no hay lámina y dice por qué', () => {
    const r = laminaDeAgua(entrada({ datos: { instalaciones: { ...instalaciones, hidraulica: vacia } } }));
    expect(r.laminas).toEqual([]);
    expect(r.motivo).toBe('No hay agua trazada en esta hoja');
  });
});
