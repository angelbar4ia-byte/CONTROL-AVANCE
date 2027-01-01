import { describe, expect, it } from 'vitest';

import type { InstalacionDeLamina, LaminasRespuesta, TramoDeInstalacion } from '@/api/generado/modelo';
import type { Nodo } from '@/cuantificador/dibujo/nodo';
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

  it('en 90 × 60 cm, donde los muebles ocupan más papel, cada ramal sigue diciendo su diámetro', () => {
    const r = laminaDeAgua(entrada({ papel: 'noventa_por_sesenta' }));
    expect(planta(r.laminas[0]!.nodos).filter((x) => x.texto?.endsWith('"'))).toHaveLength(4);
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
