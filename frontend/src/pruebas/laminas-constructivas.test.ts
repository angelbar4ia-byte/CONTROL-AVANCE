import { describe, expect, it } from 'vitest';

import type { LaminasRespuesta } from '@/api/generado/modelo';
import { datosDelDibujo, type TrazoDeDatos } from '@/cuantificador/dibujo/datos';
import type { Nodo } from '@/cuantificador/dibujo/nodo';
import { laminaDeAlbanileria, tablasDeAlbanileria, type EntradaDeLamina } from '@/cuantificador/laminas/alb';
import { cadena, comoCota } from '@/cuantificador/laminas/cotas';
import { cadenasDeLaOrilla } from '@/cuantificador/laminas/planta';
import { conDistancia, distanciaAlAnterior, ejesParaEditar, ejesParaGuardar, norteDelPlano } from '@/cuantificador/laminas/ejes';
import { anchosDe, dibujaTabla } from '@/cuantificador/laminas/hoja';
import { armarJuego, norteComoSeVe } from '@/cuantificador/laminas/lamina';
import { anchoDe, LETRA_MINIMA, partir } from '@/cuantificador/laminas/letra';
import { escalaQueCabe, unidadesPorMetroEn } from '@/cuantificador/laminas/papel';
import { documentoSvg } from '@/cuantificador/laminas/svg';
import { laminaDeVanos, listaDePiezas } from '@/cuantificador/laminas/van';
import { transformacionDeVista, VISTA_NORMAL, type VistaDelPlano } from '@/cuantificador/vista';

/** Una casa de 8 × 11 m, con las unidades del plano en metros. */
const PERIMETRO: [number, number][][] = [
  [[0, 0], [8, 0]],
  [[8, 0], [8, 11]],
  [[8, 11], [0, 11]],
  [[0, 11], [0, 0]],
];

const trazos: TrazoDeDatos[] = PERIMETRO.map((coordinates, i) => ({
  id: `t${i}`,
  geometry: { type: 'LineString', coordinates },
  properties: { grosor_m: '0.15', alineacion: 'centro', muro_material: 'tabique_rojo' },
}) as unknown as TrazoDeDatos);

const ejes = [
  ...[0, 3, 8].map((posicion, i) => ({ sentido: 'x' as const, rotulo: 'ABC'[i]!, posicion, vertical: true, distancia_m: null })),
  ...[0, 11].map((posicion, i) => ({ sentido: 'y' as const, rotulo: String(i + 1), posicion, vertical: false, distancia_m: null })),
];

const datos: LaminasRespuesta = {
  plano_id: 'p',
  version_plano: 1,
  cajetin: { organizacion: 'Constructora de prueba', proyecto: 'Proyecto', obra: 'OB-1', prototipo: null, nivel: null, hoja_numero: 3, hojas_total: 4, generado_por: null },
  m_por_unidad: 1,
  ejes,
  ejes_propuestos: true,
  avisos: [],
  sin_capturar: ['artefacto de 2 muros', 'norte'],
  muros: [{ clave: 'M-1', artefacto: 'Tabique rojo recocido con un nombre de artefacto bastante largo para obligar a partir el renglón', material: 'tabique_rojo', grosor_m: null, altura_m: null, m2: null, trazo_ids: ['t0'] }],
  trazos_de_muro: ['t0', 't1', 't2', 't3'],
  piezas: [],
  castillos: [],
  vanos: [{ clave: 'V-1', tipo: 'ventana', que_es: 'Ventana', ancho_m: '1.5', alto_m: '1.2', antepecho_m: '0.9', piezas: 1, vano_ids: ['v1'] }],
  cuartos: [],
  corte: null,
};

const entrada = (cambios: Partial<EntradaDeLamina> = {}): EntradaDeLamina => ({
  datos,
  dibujo: datosDelDibujo(trazos, [], { unidadesPorMetro: 1 }),
  vanos: [{ id: 'v1', trazoId: 't0', x: 2.125, y: 0, angulo: 0, anchoPlano: 1.5, grosorPlano: 0.15, tipo: 'ventana', clave: 'x', piezas: 1 }],
  vista: VISTA_NORMAL,
  papel: 'doble_carta',
  escala: 'auto',
  cantidades: true,
  ...cambios,
});

const textos = (nodo: Nodo): { texto: string; tam: number }[] => [
  ...(nodo.texto !== undefined ? [{ texto: nodo.texto, tam: Number(nodo.a['font-size']) }] : []),
  ...(nodo.h ?? []).flatMap(textos),
];

const juego = (e: EntradaDeLamina) => {
  const r = laminaDeAlbanileria(e);
  return armarJuego(r.laminas, { datos: e.datos, papel: e.papel, fecha: '31/12/2026', norte: null });
};

const escrito = (e: EntradaDeLamina): string => juego(e).flatMap((l) => l.nodos.flatMap(textos)).map((t) => t.texto).join('\n');

describe('cotas', () => {
  it('las parciales suman exactamente la total aunque las posiciones traigan decimales de más', () => {
    const c = cadena([0, 0.95004, 2.45004, 3.0001, 7.9999, 8]);
    const suma = c.tramos.reduce((s, t) => s + Math.round(Number(t.texto) * 1000), 0);
    expect(suma).toBe(Math.round(c.total * 1000));
    expect(comoCota(c.total)).toBe('8.00');
  });

  it('escribe milímetros solo cuando los hay', () => {
    expect([comoCota(3), comoCota(0.475)]).toEqual(['3.00', '0.475']);
  });
});

describe('escala', () => {
  it('toma la escala normal más grande que cabe', () => {
    expect(escalaQueCabe(8, 11, 2000, 2250)).toBe(50);
    expect(escalaQueCabe(8, 11, 2000, 2150)).toBe(75);
    expect(escalaQueCabe(8000, 11, 2000, 2150)).toBeNull();
  });

  it('a 1:50, 8.00 m miden 160.0 mm', () => {
    expect((8 * unidadesPorMetroEn(50)) / 10).toBe(160);
  });

  it('la casa de 8 × 11 sale a 1:50 en doble carta y en el SVG sus muros miden lo que dicen', () => {
    const r = laminaDeAlbanileria(entrada());
    expect(r.escala).toBe(50);
    const svg = documentoSvg(juego(entrada())[0]!.nodos, 'doble_carta');
    expect(svg).toContain('width="431.8mm" height="279.4mm" viewBox="0 0 4318 2794"');
    // El muro de arriba, de eje a eje (0 → 8 m) más medio grosor en cada esquina: 8.15 m = 163 mm.
    const contornos = [...svg.matchAll(/<path class="muro-borde" d="([^"]+)"/g)].map((m) => [...m[1]!.matchAll(/(-?[\d.]+) (-?[\d.]+)/g)].map((p) => Number(p[1])));
    expect(Math.max(...contornos.map((x) => Math.max(...x) - Math.min(...x)))).toBeCloseTo(1630, 0);
  });

  it('a una escala en la que no cabe no hay lámina y se dice', () => {
    const r = laminaDeAlbanileria(entrada({ escala: 25 }));
    expect(r.laminas).toHaveLength(0);
    expect(r.motivo).toBe('A 1:25 no cabe en doble carta');
  });

  it('hoja sin escala: el aviso del servidor y ninguna lámina', () => {
    const r = laminaDeAlbanileria(entrada({ datos: { ...datos, motivo_sin_laminas: 'Calibra la hoja primero' } }));
    expect(r).toMatchObject({ laminas: [], motivo: 'Calibra la hoja primero' });
  });
});

describe('lo que falta y las cantidades', () => {
  it('sin datos dice «Sin capturar», nunca cero', () => {
    const texto = escrito(entrada());
    expect(texto).toContain('Sin capturar');
    expect(texto).toContain('artefacto de 2 muros');
    expect(texto).toContain('Sin norte');
    expect(texto).not.toMatch(/(^|\s)0(\.00)? m²/);
  });

  it('sin cantidades solo se quita lo que se cuenta: las medidas se quedan', () => {
    expect(tablasDeAlbanileria(datos, false).map((t) => t.columnas.map((c) => c.titulo))).toEqual([
      ['Clave', '', 'Muro', 'Grosor', 'Altura'],
      ['Clave', '', 'Sección y armado', 'Dónde va'],
      ['Clave', 'Qué es', 'Ancho', 'Alto', 'Antepecho'],
    ]);
    expect(tablasDeAlbanileria(datos, true)[2]!.filas[0]).toEqual(['V-1', 'Ventana', '1.50', '1.20', '0.90', '1']);
  });

  it('las piezas van sin decimales', () => {
    const pieza = { clave: 'K-1', clase: 'castillo' as const, elemento: { clave: 'K-1', seccion: '15 × 15 cm' }, donde: ['Todos los marcados'], estimado: false };
    const filas = tablasDeAlbanileria({ ...datos, piezas: [{ ...pieza, piezas: '28.000000' }, { ...pieza, piezas: '2.400000', estimado: true }] }, true)[1]!.filas;
    expect(filas.map((f) => f.at(-1))).toEqual(['28 pzas', '2.40 pzas (estimado)']);
  });

  it('la clave sale del lugar de la hoja en la obra y cada lámina lleva su sello de borrador', () => {
    const [l] = juego(entrada());
    expect(l!.clave).toBe('ALB-03');
    const texto = escrito(entrada());
    expect(texto).toContain('BORRADOR');
    expect(texto).toContain('1 de 1');
    expect(texto).toContain('Ejes propuestos');
    expect(texto).not.toContain('$');
  });

  it('una tabla que no cabe sigue en otra hoja sin perder renglones', () => {
    const muchos = Array.from({ length: 120 }, (_, i) => ({ ...datos.vanos![0]!, clave: `V-${i + 1}`, vano_ids: [`n${i}`] }));
    const e = entrada({ datos: { ...datos, vanos: muchos }, vanos: [] });
    const laminas = juego(e);
    expect(laminas.length).toBeGreaterThan(1);
    expect(laminas.map((l) => `${l.numero} de ${l.total}`)[0]).toBe(`1 de ${laminas.length}`);
    const claves = laminas.flatMap((l) => l.nodos.flatMap(textos)).map((t) => t.texto).filter((t) => /^V-\d+$/.test(t));
    expect(claves).toHaveLength(120);
  });
});

/** Dos tipos de muro y dos de castillo, con un vano a 0.20 de la esquina y un eje que cae dentro de un tramo de cotas. */
const variada = (): EntradaDeLamina => {
  const muros = [...trazos, { id: 'i1', geometry: { type: 'LineString', coordinates: [[3, 0], [3, 11]] }, properties: { grosor_m: '0.15', alineacion: 'centro', muro_material: 'block' } } as unknown as TrazoDeDatos];
  const castillos = [
    ...[[0, 0], [8, 0], [8, 11], [0, 11]].map(([x, y]) => ({ clave: 'K-1', x: x!, y: y!, ancho: 0.15, alto: 0.15, angulo: 0 })),
    { clave: 'K-2', x: 3, y: 0, ancho: 0.15, alto: 0.2, angulo: 0 },
  ];
  return entrada({
    datos: {
      ...datos,
      muros: [{ ...datos.muros![0]!, trazo_ids: ['t0', 't1', 't2', 't3'] }, { clave: 'M-2', artefacto: 'Block', material: 'block', grosor_m: '0.15', altura_m: '2.7', m2: '29.7', trazo_ids: ['i1'] }],
      trazos_de_muro: muros.map((m) => m.id),
      ejes: [...ejes, { sentido: 'x', rotulo: 'D', posicion: 4.3, vertical: true }],
      castillos,
      castillo_sin_clave: 'K-1',
      vanos: [{ ...datos.vanos![0]!, ancho_m: '0.9', vano_ids: ['v1'] }, { ...datos.vanos![0]!, clave: 'V-2', ancho_m: '1.0', vano_ids: ['v2'] }],
    },
    dibujo: datosDelDibujo(muros, [], { unidadesPorMetro: 1 }),
    vanos: [
      { id: 'v1', trazoId: 't0', x: 0.65, y: 0, angulo: 0, anchoPlano: 0.9, grosorPlano: 0.15, tipo: 'ventana', clave: 'x', piezas: 1 },
      { id: 'v2', trazoId: 't0', x: 4.3, y: 0, angulo: 0, anchoPlano: 1, grosorPlano: 0.15, tipo: 'ventana', clave: 'x', piezas: 1 },
    ],
  });
};

const todos = (nodo: Nodo): Nodo[] => [nodo, ...(nodo.h ?? []).flatMap(todos)];
interface Caja { x1: number; y1: number; x2: number; y2: number }
const seTocan = (a: Caja, b: Caja): boolean => a.x1 < b.x2 && b.x1 < a.x2 && a.y1 < b.y2 && b.y1 < a.y2;

/** Las cajas de las cifras de cota y las de las líneas de cotas y ejes de la planta. */
function cifrasYLineas(e: EntradaDeLamina) {
  const planta = todos({ e: 'g', a: {}, h: [...juego(e)[0]!.nodos] }).find((x) => x.a.className === 'planta')!;
  const cifras = (planta.h ?? []).filter((x) => x.a.className === 'cota').map((x) => {
    const r = x.h![0]!.a;
    return { texto: x.h![1]!.texto!, x1: Number(r.x), y1: Number(r.y), x2: Number(r.x) + Number(r.width), y2: Number(r.y) + Number(r.height) };
  });
  const lineas = (planta.h ?? []).filter((x) => x.e === 'path' && ['fino', 'tenue', 'p25', 'eje'].includes(String(x.a.className))).map((x) => {
    const p = [...String(x.a.d).matchAll(/(-?[\d.]+) (-?[\d.]+)/g)].map((m) => [Number(m[1]), Number(m[2])]);
    return { x1: Math.min(...p.map((q) => q[0]!)), y1: Math.min(...p.map((q) => q[1]!)), x2: Math.max(...p.map((q) => q[0]!)), y2: Math.max(...p.map((q) => q[1]!)) };
  });
  return { cifras, lineas };
}

describe('la planta', () => {
  it('ninguna cifra cruza una línea ni otra cifra, con un vano a 0.20 de la esquina', () => {
    const { cifras, lineas } = cifrasYLineas(variada());
    expect(cifras.map((c) => c.texto)).toContain('0.20');
    expect(lineas.length).toBeGreaterThan(20);
    const contra = cifras.flatMap((c, i) => [
      ...lineas.filter((l) => seTocan(c, l)).map(() => `${c.texto} con una línea`),
      ...cifras.slice(i + 1).filter((o) => seTocan(c, o)).map((o) => `${c.texto} con ${o.texto}`),
    ]);
    expect(contra).toEqual([]);
  });

  it('con dos tipos de muro cada uno lleva su clave; el castillo que se repite va sin ella y se dice en la nota', () => {
    const texto = escrito(variada());
    expect(texto.split('\n').filter((t) => t === 'M-1').length).toBeGreaterThan(3);
    expect(texto.split('\n').filter((t) => t === 'M-2').length).toBeGreaterThan(1);
    expect(texto.split('\n').filter((t) => t === 'K-2')).toHaveLength(1);
    expect(texto.split('\n').filter((t) => t === 'K-1')).toHaveLength(0);
    expect(texto).toContain('Los castillos sin clave son K-1.');
  });

  it('los ejes van debajo de los muros y los castillos van macizos', () => {
    const svg = documentoSvg(juego(variada())[0]!.nodos, 'doble_carta');
    expect(svg.indexOf('class="eje"')).toBeLessThan(svg.indexOf('class="muro-borde"'));
    expect(svg).not.toContain('class="k-estribo"');
  });

  it('sin cuartos ni castillos no queda nota ni clave de castillo', () => {
    const texto = escrito(entrada());
    expect(texto).not.toContain('castillos sin clave');
    expect(texto).not.toContain('paño de muro');
    expect(texto).toContain('No hay castillos ni cadenas en esta hoja.');
  });
});

/** Las cifras de cotas que salieron en la planta. */
function cifrasDeLaPlanta(e: EntradaDeLamina): string[] {
  const planta = todos({ e: 'g', a: {}, h: [...juego(e)[0]!.nodos] }).find((x) => x.a.className === 'planta')!;
  return (planta.h ?? []).filter((x) => x.a.className === 'cota').map((x) => x.h![1]!.texto!);
}

describe('textos', () => {
  it('ninguno baja de 2 mm', () => {
    for (const t of juego(entrada()).flatMap((l) => l.nodos.flatMap(textos))) expect(t.tam).toBeGreaterThanOrEqual(LETRA_MINIMA);
  });

  it('partidos caben en su celda, también una palabra sin espacios', () => {
    for (const texto of ['Tabique rojo recocido con castillos y cadenas de desplante', 'PALABRALARGUISIMASINNINGUNESPACIOQUELAPARTA']) {
      for (const r of partir(texto, 22, 200)) expect(anchoDe(r, 22)).toBeLessThanOrEqual(200);
    }
    for (const tabla of tablasDeAlbanileria(datos, true).filter((t) => t.filas.length > 0)) {
      const anchos = anchosDe(tabla, 1400);
      const { nodos } = dibujaTabla(tabla, 0, 0, 1400, 5000);
      for (const n of nodos.filter((x) => x.e === 'text' && x.a['font-size'] === 22)) {
        const x = Number(n.a.x);
        const ancho = anchoDe(n.texto!, 22, n.a['font-weight'] === 'bold' ? 600 : 400);
        const inicio = n.a['text-anchor'] === 'end' ? x - ancho : x;
        const borde = anchos.reduce<number[]>((s, a) => [...s, s.at(-1)! + a], [0]);
        const i = borde.findIndex((b) => b > inicio) - 1;
        expect(inicio + ancho).toBeLessThanOrEqual(borde[i + 1]! + 0.5);
      }
    }
  });
});

describe('ejes y norte con la hoja girada', () => {
  const vistas: VistaDelPlano[] = [VISTA_NORMAL, { rotacionGrados: 90, volteoH: false, volteoV: false }, { rotacionGrados: 270, volteoH: true, volteoV: false }];

  it('lo que se edita como se ve regresa a las coordenadas del plano', () => {
    for (const vista of vistas) {
      const acostada = vista.rotacionGrados % 180 !== 0;
      const vistos = ejes.map((e) => ({ ...e, vertical: acostada ? !e.vertical : e.vertical }));
      const guardados = ejesParaGuardar(ejesParaEditar(vistos, vista), vista);
      expect(guardados.map((e) => `${e.sentido}${e.posicion}`).sort()).toEqual(ejes.map((e) => `${e.sentido}${e.posicion}`).sort());
    }
  });

  it('la distancia mueve solo ese eje respecto del anterior', () => {
    const editados = ejesParaEditar(ejes, VISTA_NORMAL);
    const b = editados.find((e) => e.rotulo === 'B')!;
    const movidos = conDistancia(editados, b.llave, 3.5, 1);
    expect(movidos.filter((e) => e.vertical).map((e) => e.en)).toEqual([0, 3.5, 8]);
  });

  it('el norte se ve y se guarda en el mismo sentido', () => {
    for (const vista of vistas) {
      for (const grados of [0, 45, 200]) {
        expect(norteComoSeVe(norteDelPlano(grados, vista), transformacionDeVista(vista).aplicar)).toBe(grados);
      }
    }
  });
});

describe('cotas de un plano trazado a mano', () => {
  const M = 0.0127;
  /** Metros a unidades del plano, con un error de milímetros. */
  const u = (m: number, mm = 0) => (m + mm / 1000) / M;
  const aMano: TrazoDeDatos[] = [
    [[u(0, 2), u(0, -3)], [u(8, -2), u(0, 1)]],
    [[u(8, 3), u(0, -1)], [u(8, -3), u(11, 2)]],
    [[u(8, 1), u(11, -2)], [u(0, -3), u(11, 3)]],
    [[u(0, -1), u(11, 1)], [u(0, 2), u(0, -2)]],
  ].map((coordinates, i) => ({
    id: `t${i}`,
    geometry: { type: 'LineString', coordinates },
    properties: { grosor_m: '0.15', alineacion: 'centro', muro_material: 'tabique_rojo' },
  }) as unknown as TrazoDeDatos);
  const chueca = (): EntradaDeLamina => ({
    ...entrada(),
    datos: {
      ...datos,
      m_por_unidad: M,
      ejes: [
        ...[u(0, 1), u(3, 4), u(8, -2)].map((posicion, i) => ({ sentido: 'x' as const, rotulo: 'ABC'[i]!, posicion, vertical: true, distancia_m: null })),
        ...[u(0, -2), u(11, 3)].map((posicion, i) => ({ sentido: 'y' as const, rotulo: String(i + 1), posicion, vertical: false, distancia_m: null })),
      ],
    },
    dibujo: datosDelDibujo(aMano, [], { unidadesPorMetro: 1 / M }),
    vanos: [{ id: 'v1', trazoId: 't0', x: u(2.125, 3), y: u(0), angulo: 0, anchoPlano: u(1.5), grosorPlano: u(0.15), tipo: 'ventana', clave: 'x', piezas: 1 }],
  });

  it('todas salen al centímetro', () => {
    const cifras = cifrasDeLaPlanta(chueca());
    expect(cifras.length).toBeGreaterThanOrEqual(7);
    for (const c of cifras) expect(c).toMatch(/^\d+\.\d\d$/);
  });

  it('las parciales suman la total y el ancho del vano sale exacto', () => {
    const c = cadenasDeLaOrilla([0.0012, 3.0041, 7.9979], [{ en: 2.1283, ancho: 1.5 }]);
    const suma = (x: NonNullable<typeof c.vanos>) => x.tramos.reduce((s, t) => s + Math.round(Number(t.texto) * 100), 0);
    for (const x of [c.vanos!, c.ejes]) expect(suma(x)).toBe(Math.round(Number(c.total.tramos[0]!.texto) * 100));
    expect(c.vanos!.tramos.map((t) => t.texto)).toContain('1.50');
  });

  it('una puerta de 0.95 a 3.925 del eje: 3.93 + 0.95 + 3.12 = 8.00', () => {
    const c = cadenasDeLaOrilla([0, 8], [{ en: 3.925 + 0.475, ancho: 0.95 }]);
    expect(c.vanos!.tramos.map((t) => t.texto)).toEqual(['3.93', '0.95', '3.12']);
    expect(c.total.tramos[0]!.texto).toBe('8.00');
  });

  it('la distancia entre ejes se lee como la cota', () => {
    const suyos = ejesParaEditar(chueca().datos.ejes!, VISTA_NORMAL).filter((e) => e.vertical);
    expect([distanciaAlAnterior(suyos, 1, M), distanciaAlAnterior(suyos, 2, M)]).toEqual([3, 5]);
  });
});

describe('vanos en diagonal', () => {
  const inclinado = { id: 'd1', geometry: { type: 'LineString', coordinates: [[1, 1], [5, 5]] }, properties: { grosor_m: '0.15', alineacion: 'centro', muro_material: 'tabique_rojo' } } as unknown as TrazoDeDatos;
  const conDiagonal = (conVentana: boolean): EntradaDeLamina => ({
    ...entrada({ datos: { ...datos, trazos_de_muro: [...datos.trazos_de_muro!, 'd1'], vanos: [{ ...datos.vanos![0]!, piezas: 2, vano_ids: ['v1', 'v2'] }] } }),
    dibujo: datosDelDibujo([...trazos, inclinado], [], { unidadesPorMetro: 1 }),
    vanos: conVentana ? [...entrada().vanos, { id: 'v2', trazoId: 'd1', x: 3, y: 3, angulo: 45, anchoPlano: 1.1, grosorPlano: 0.15, tipo: 'ventana', clave: 'x', piezas: 1 }] : entrada().vanos,
  });

  it('el vano de un muro a 45° no entra en ninguna cadena y se dice', () => {
    expect(cifrasDeLaPlanta(conDiagonal(true)).sort()).toEqual(cifrasDeLaPlanta(conDiagonal(false)).sort());
    expect(escrito(conDiagonal(true))).toContain('Los vanos en muros en diagonal van sin cota.');
    expect(escrito(conDiagonal(false))).not.toContain('muros en diagonal');
  });
});

describe('secciones que no caben', () => {
  const conElementos = (cuantos: number): EntradaDeLamina => {
    const piezas = Array.from({ length: cuantos }, (_, i) => ({
      clave: `K-${i + 1}`, clase: 'castillo' as const, donde: ['Todos los marcados'], estimado: false, piezas: '1',
      elemento: { clave: `K-${i + 1}`, ancho_m: '0.15', alto_m: '0.15', varillas: 4, armado: '4 varillas del 3, estribos del 2 a cada 20 cm' },
    }));
    return entrada({ datos: { ...datos, piezas } });
  };
  const porHoja = (e: EntradaDeLamina) => juego(e).map((l) => l.nodos.flatMap(textos).map((t) => t.texto));

  it('pasan completas a otra hoja, sin decir que falta un dato', () => {
    const hojas = porHoja(conElementos(24));
    expect(hojas.length).toBeGreaterThan(1);
    const conSecciones = hojas.filter((h) => h.includes('Secciones'));
    expect(conSecciones).toHaveLength(1);
    expect(hojas.indexOf(conSecciones[0]!)).toBeGreaterThan(0);
    // Cada clave sale en su renglón de la tabla y, además, bajo su sección.
    for (let i = 1; i <= 24; i += 1) expect(hojas.flat().filter((t) => t === `K-${i}`)).toHaveLength(2);
    expect(hojas.flat().join(' ')).not.toMatch(/lugar para|No cup/);
  });

  it('si ni solas caben, se dice en una nota aparte', () => {
    const texto = porHoja(conElementos(150)).flat().join(' ');
    expect(texto).toMatch(/No cupieron las secciones de/);
    expect(texto).not.toContain('lugar para');
  });
});

describe('puertas, ventanas y canceles (VAN)', () => {
  const vano = { clave: 'V-1', tipo: 'ventana', que_es: 'Ventana', ancho_m: '1.5', alto_m: '1.2', antepecho_m: '0.9', piezas: 2, vano_ids: ['v1'], como_abre: 'corrediza', donde: ['Cocina, al exterior'], area_m2: '3.600000' };
  const con = (cambios: Partial<EntradaDeLamina> = {}, vanos = [vano]): EntradaDeLamina => ({
    ...entrada({ datos: { ...datos, vanos } }),
    vanos: [{ ...entrada().vanos[0]!, comoAbre: 'corrediza' }],
    ...cambios,
  });
  const hojasDe = (e: EntradaDeLamina) => armarJuego(laminaDeVanos(e).laminas, { datos: e.datos, papel: e.papel, fecha: '31/12/2026', norte: null });
  const escritoVan = (e: EntradaDeLamina) => hojasDe(e).flatMap((l) => l.nodos.flatMap(textos)).map((t) => t.texto);

  it('dice medidas, cómo abre, dónde va, piezas y área, con la clave VAN de la hoja', () => {
    const texto = escritoVan(con());
    for (const t of ['VAN-03', '1.50', '1.20', '0.90', 'Corrediza · 2 piezas', 'Cocina, al exterior', '3.60 m²', 'DÓNDE VA CADA UNO']) expect(texto).toContain(t);
    expect(texto).toContain('Las flechas dicen hacia dónde corre cada hoja.');
  });

  it('la vista de frente va a escala: 1.50 m miden 30.0 mm a 1:50 y 60.0 mm a 1:25', () => {
    for (const [escala, unidades] of [['auto', 300], [25, 600]] as const) {
      const frente = todos({ e: 'g', a: {}, h: [...hojasDe(con({ escala }))[0]!.nodos] }).find((x) => x.a.className === 'frente')!;
      // La cota del ancho: su línea, dentro del grupo, por el doble con que se dibuja.
      const cota = todos(frente).find((x) => x.a.className === 'lam-cota')!;
      const [, x1, x2] = /^M(-?[\d.]+) -?[\d.]+H(-?[\d.]+)/.exec(String(cota.a.d))!;
      expect((Number(x2) - Number(x1)) * 2).toBeCloseTo(unidades, 0);
      expect(String(frente.a.transform)).toContain('scale(2)');
    }
  });

  it('ningún texto baja de 2 mm, tampoco los del frente que va al doble', () => {
    const [hoja] = hojasDe(con({ escala: 100 }));
    const frente = todos({ e: 'g', a: {}, h: [...hoja!.nodos] }).find((x) => x.a.className === 'frente')!;
    for (const t of textos(frente)) expect(t.tam * 2).toBeGreaterThanOrEqual(LETRA_MINIMA);
    const svg = documentoSvg(hoja!.nodos, 'doble_carta');
    expect(svg).not.toContain('textAnchor');
  });

  it('sin cómo abre dice «Sin capturar»; sin cantidades no lleva piezas ni área', () => {
    expect(escritoVan(con({}, [{ ...vano, como_abre: null as unknown as string, donde: [] }]))).toContain('Sin capturar: cómo abre de V-1.');
    const tabla = listaDePiezas(con().datos, false);
    expect(tabla.columnas.map((c) => c.titulo)).toEqual(['Clave', 'Qué es', 'Ancho', 'Alto', 'Antepecho', 'Cómo abre', 'Dónde va']);
    expect(escritoVan(con({ cantidades: false }))).not.toContain('3.60 m²');
  });

  it('muchos tipos siguen en otra hoja sin perder ninguno', () => {
    const muchos = Array.from({ length: 60 }, (_, i) => ({ ...vano, clave: `V-${i + 1}`, vano_ids: [`n${i}`] }));
    const hojas = hojasDe(con({}, muchos));
    expect(hojas.length).toBeGreaterThan(1);
    expect(hojas.at(-1)!.numero).toBe(hojas.length);
    const texto = hojas.flatMap((l) => l.nodos.flatMap(textos)).map((t) => t.texto);
    // Una vez bajo su vista y otra en la lista.
    for (let i = 1; i <= 60; i += 1) expect(texto.filter((t) => t === `V-${i}`).length).toBeGreaterThanOrEqual(2);
  });

  it('una hoja sin vanos no lleva lámina y lo dice', () => {
    expect(laminaDeVanos(con({}, [])).motivo).toBe('No hay puertas ni ventanas en esta hoja');
  });
});

