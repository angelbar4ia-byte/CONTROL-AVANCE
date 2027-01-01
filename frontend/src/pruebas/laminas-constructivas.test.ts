import { describe, expect, it } from 'vitest';

import type { LaminasRespuesta } from '@/api/generado/modelo';
import { dibujaVano } from '@/cuantificador/dibujo/vanos';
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
  vanos: [{ clave: 'V-1', tipo: 'ventana', que_es: 'Ventana', ancho_m: '1.5', alto_m: '1.2', antepecho_m: '0.9', piezas: 1, vano_ids: ['v1'], vano_de_frente: 'v1' }],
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
  const vano = { clave: 'V-1', tipo: 'ventana', que_es: 'Ventana', ancho_m: '1.5', alto_m: '1.2', antepecho_m: '0.9', piezas: 2, vano_ids: ['v1'], vano_de_frente: 'v1', exterior: 'derecha' as const, como_abre: 'corrediza', donde: ['Cocina, al exterior'], area_m2: '3.600000' };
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
    expect(texto).toContain('Las flechas dicen que la hoja corre; cuántas hojas lleva se confirma con el fabricante.');
    expect(texto).toContain('De frente; los de fachada, vistos desde afuera. Escala 1:25');
  });

  it('la vista de frente va a escala: 1.50 m miden 30.0 mm a 1:50 y 60.0 mm a 1:25', () => {
    for (const [escala, unidades] of [[50, 300], [25, 600]] as const) {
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

describe('VAN: señas de cómo abre, escala y hojas', () => {
  const base = { clave: 'V-1', tipo: 'ventana', que_es: 'Ventana', ancho_m: '1.5', alto_m: '1.2', antepecho_m: '0.9', piezas: 1, vano_ids: ['v1'], vano_de_frente: 'v1', como_abre: 'fija', donde: ['Cocina, al exterior'], area_m2: '1.800000' };
  const con = (tipo: string, comoAbre: string | null, cambios: Partial<EntradaDeLamina> = {}, cuantos = 1): EntradaDeLamina => ({
    ...entrada({
      datos: {
        ...datos,
        vanos: Array.from({ length: cuantos }, (_, i) => ({ ...base, clave: `V-${i + 1}`, tipo, como_abre: comoAbre as string })),
      },
    }),
    vanos: [{ ...entrada().vanos[0]!, tipo, comoAbre: comoAbre as never }],
    ...cambios,
  });
  const hojasDe = (e: EntradaDeLamina) => armarJuego(laminaDeVanos(e).laminas, { datos: e.datos, papel: e.papel, fecha: '31/12/2026', norte: null });
  const senas = (e: EntradaDeLamina) => {
    const nodos = hojasDe(e).flatMap((l) => l.nodos.flatMap(todos));
    return {
      punteadas: nodos.filter((x) => x.a.className === 'lam-abre').map((x) => String(x.a.d)),
      texto: nodos.flatMap((x) => (x.texto !== undefined ? [x.texto] : [])),
    };
  };

  it.each([
    ['ventana', 'una_hoja', 1], ['ventana', 'dos_hojas', 2], ['puerta', 'una_hoja', 1], ['puerta', 'dos_hojas', 2], ['ventana', 'proyeccion', 1],
  ])('%s %s lleva punteadas a la bisagra', (tipo, comoAbre, lineas) => {
    const r = senas(con(tipo, comoAbre));
    expect(r.punteadas).toHaveLength(lineas);
    expect(r.texto).toContain('Las líneas punteadas apuntan a las bisagras.');
    expect(r.texto).not.toContain('F: cristal fijo.');
  });

  it('en proyección las punteadas se juntan arriba', () => {
    const [d] = senas(con('ventana', 'proyeccion')).punteadas;
    const ys = [...d!.matchAll(/(-?[\d.]+) (-?[\d.]+)/g)].map((m) => Number(m[2]));
    expect(ys[1]).toBeLessThan(ys[0]!);
    expect(ys[0]).toBe(ys[2]);
  });

  it('el cristal fijo lleva «F» y sin capturar no lleva señas', () => {
    const fija = senas(con('cancel', 'fija'));
    expect(fija.texto).toContain('F');
    expect(fija.texto).toContain('F: cristal fijo.');
    expect(fija.punteadas).toHaveLength(0);
    const nada = senas(con('ventana', null));
    expect(nada.punteadas).toHaveLength(0);
    expect(nada.texto).not.toContain('F');
  });

  it('con puertas dice en qué lámina se ve hacia dónde abren', () => {
    expect(senas(con('puerta', 'una_hoja')).texto.join(' ')).toContain('se ven en la planta de ALB-03.');
    expect(senas(con('ventana', 'fija')).texto.join(' ')).not.toContain('bisagras y hacia dónde');
  });

  it('la escala automática es la mayor en que todo cabe en una hoja; si ninguna, 1:50 y sigue', () => {
    const pocos = laminaDeVanos(con('ventana', 'fija'));
    expect([pocos.escala, pocos.laminas.length]).toEqual([25, 1]);
    const muchos = laminaDeVanos(con('ventana', 'fija', {}, 60));
    expect(muchos.escala).toBe(50);
    expect(muchos.laminas.length).toBeGreaterThan(1);
  });

  it('una hoja que solo lleva la lista no dice «De frente»', () => {
    let vistos = 0;
    for (let cuantos = 6; cuantos <= 30; cuantos += 2) {
      for (const l of hojasDe(con('ventana', 'fija', { escala: 50 }, cuantos))) {
        const conVistas = l.nodos.flatMap(todos).some((x) => x.a.className === 'frente');
        const dice = l.nodos.flatMap(textos).some((x) => x.texto.startsWith('De frente'));
        expect(dice).toBe(conVistas);
        if (!conVistas) vistos += 1;
      }
    }
    expect(vistos).toBeGreaterThan(0);
  });

  it('en la tabla, la letra que sigue a una cifra se separa', () => {
    const { nodos } = dibujaTabla(listaDePiezas(con('ventana', 'fija').datos, false), 0, 0, 2000, 5000);
    const x = (contenido: string) => Number(nodos.find((n) => n.texto === contenido)!.a.x);
    // «Antepecho» termina en su borde derecho; «Cómo abre» empieza a 36 de ahí.
    expect(x('Cómo abre') - x('Antepecho')).toBe(36);
    expect(x('Fijo') - x('0.90')).toBe(36);
  });
});

describe('planta: un pasillo con dos puertas encontradas y una al fondo', () => {
  const linea = (id: string, a: [number, number], b: [number, number]) =>
    ({ id, geometry: { type: 'LineString', coordinates: [a, b] }, properties: { grosor_m: '0.15', alineacion: 'centro', muro_material: 'tabique_rojo' } }) as unknown as TrazoDeDatos;
  const muros = [
    ...trazos,
    linea('a', [0, 3.6], [3.4, 3.6]), linea('b', [4.6, 3.6], [8, 3.6]), linea('c', [3.4, 0], [3.4, 3.6]), linea('d', [4.6, 0], [4.6, 3.6]),
    linea('f', [3.4, 2.6], [4.6, 2.6]),
  ];
  const puerta = (id: string, clave: string, x: number, y: number, angulo: number, ancho: number, ladoHoja: number) =>
    ({ id, x, y, angulo, anchoPlano: ancho, grosorPlano: 0.15, tipo: 'puerta', clave, piezas: 1, ladoHoja, bisagra: 1, comoAbre: 'una_hoja' as const });
  const casa = entrada({
    dibujo: datosDelDibujo(muros, [], { unidadesPorMetro: 1 }),
    vanos: [puerta('p1', 'P-02', 3.4, 3.1, 90, 0.8, 1), puerta('p2', 'P-02', 4.6, 3.1, 90, 0.8, -1), puerta('p3', 'P-03', 4, 2.6, 0, 0.7, -1)],
    datos: {
      ...datos,
      trazos_de_muro: muros.map((m) => m.id!),
      muros: [{ ...datos.muros![0]!, trazo_ids: muros.map((m) => m.id!) }],
      ejes: [
        ...[0, 3, 3.4, 4.6, 8].map((posicion, i) => ({ sentido: 'x' as const, rotulo: 'ABCDE'[i]!, posicion, vertical: true, distancia_m: null })),
        ...[0, 3.6, 7, 11].map((posicion, i) => ({ sentido: 'y' as const, rotulo: String(i + 1), posicion, vertical: false, distancia_m: null })),
      ],
      vanos: [
        { clave: 'P-02', tipo: 'puerta', que_es: 'Puerta', ancho_m: '0.8', alto_m: '2.1', antepecho_m: '0', piezas: 2, vano_ids: ['p1', 'p2'], vano_de_frente: 'p1' },
        { clave: 'P-03', tipo: 'puerta', que_es: 'Puerta', ancho_m: '0.7', alto_m: '2.1', antepecho_m: '0', piezas: 1, vano_ids: ['p3'], vano_de_frente: 'p3' },
      ],
      cuartos: [
        { nombre: 'Baño', x: 4, y: 1.3, area_m2: 3.55, ancho_m: 1.05, largo_m: 2.45 },
        { nombre: 'Recámara 1', x: 1.7, y: 1.8, area_m2: 11.21, ancho_m: 3.25, largo_m: 3.45 },
        { nombre: 'Recámara 2', x: 6.3, y: 1.8, area_m2: 11.21, ancho_m: 3.25, largo_m: 3.45 },
      ] as never,
    },
    escala: 50,
  });

  const numeros = (d: unknown) => [...String(d).matchAll(/-?\d+(\.\d+)?/g)].map((m) => Number(m[0]));
  const cajaDe = (xs: number[], ys: number[]): Caja => ({ x1: Math.min(...xs), y1: Math.min(...ys), x2: Math.max(...xs), y2: Math.max(...ys) });
  const deCamino = (d: unknown) => {
    const v = numeros(d);
    return cajaDe(v.filter((_, i) => i % 2 === 0), v.filter((_, i) => i % 2 === 1));
  };

  function rotulos(nodo: Nodo, girado = false): Caja[] {
    const suyo = girado || String(nodo.a.transform ?? '').startsWith('rotate(-90');
    const { className, x, y, width, height, rx } = nodo.a;
    if (nodo.e === 'rect' && (className === 'papel' || (className === 'p18 papel' && rx))) {
      const [w, h, px, py] = [Number(width), Number(height), Number(x), Number(y)];
      const [cx, cy] = [px + w / 2, py + h / 2];
      // La píldora de un muro vertical va girada alrededor de su centro; la cifra ya trae su caja girada.
      return [suyo && rx ? { x1: cx - h / 2, x2: cx + h / 2, y1: cy - w / 2, y2: cy + w / 2 } : { x1: px, y1: py, x2: px + w, y2: py + h }];
    }
    if (nodo.e === 'path' && className === 'p18 papel') return [deCamino(nodo.a.d)];
    return (nodo.h ?? []).flatMap((h) => rotulos(h, suyo));
  }

  const planta = () => todos({ e: 'g', a: {}, h: [...juego(casa)[0]!.nodos] }).find((x) => x.a.className === 'planta')!;

  it('ningún rótulo se encima con otro', () => {
    const cajas = rotulos(planta());
    const textosDeLaPlanta = textos(planta()).map((x) => x.texto);
    expect(textosDeLaPlanta).toEqual(expect.arrayContaining(['P-02', 'P-03', 'M-1', 'BAÑO']));
    expect(cajas.length).toBeGreaterThan(20);
    const encimados = cajas.flatMap((a, i) => cajas.slice(i + 1).filter((b) => seTocan(a, b)).map((b) => [a, b]));
    expect(encimados).toEqual([]);
  });

  it('ninguna cadena interior cruza un muro intermedio', () => {
    const todo = todos(planta());
    const [dx, dy] = numeros(todo.find((x) => String(x.a.transform ?? '').includes('rotate(0) scale'))!.a.transform);
    const paredes = todo.filter((x) => x.a.className === 'muro-borde').map((x) => deCamino(x.a.d)).map((c) => ({ x1: c.x1 + dx!, x2: c.x2 + dx!, y1: c.y1 + dy!, y2: c.y2 + dy! }));
    const casaEntera = cajaDe(paredes.flatMap((c) => [c.x1, c.x2]), paredes.flatMap((c) => [c.y1, c.y2]));
    const cadenas = todo
      .filter((x) => x.a.className === 'fino' && x.e === 'path')
      .map((x) => numeros(x.a.d))
      .map((v) => cajaDe([v[0]!, v.at(-2)!], [v[1]!, v.at(-1)!]))
      .filter((c) => Math.max(c.x2 - c.x1, c.y2 - c.y1) > 60 && c.x1 > casaEntera.x1 && c.x2 < casaEntera.x2 && c.y1 > casaEntera.y1 && c.y2 < casaEntera.y2);
    expect(cadenas.length).toBeGreaterThanOrEqual(2);
    for (const c of cadenas) {
      // En los extremos la cadena llega al muro donde termina.
      const acostada = c.x2 - c.x1 > c.y2 - c.y1;
      const dentro = acostada ? { x1: c.x1 + 26, x2: c.x2 - 26, y1: c.y1 - 1, y2: c.y1 + 1 } : { x1: c.x1 - 1, x2: c.x1 + 1, y1: c.y1 + 26, y2: c.y2 - 26 };
      expect(paredes.filter((m) => seTocan(m, dentro))).toEqual([]);
    }
  });
});


describe('VAN: la vista de frente y las bisagras', () => {
  const puerta = {
    clave: 'P-01', tipo: 'puerta', que_es: 'Puerta', ancho_m: '0.9', alto_m: '2.1', antepecho_m: '0', piezas: 1, vano_ids: ['v1'],
    vano_de_frente: 'v1', como_abre: 'una_hoja', donde: ['Sala, al exterior'], area_m2: '1.890000',
  };
  // La misma puerta en un muro que tiene la calle hacia -y, trazado hacia +x o al revés: la bisagra queda hacia -x y la hoja abre hacia +y.
  const SENTIDOS = [
    { angulo: 0, bisagra: 1, ladoHoja: 1, exterior: 'izquierda' },
    { angulo: 180, bisagra: -1, ladoHoja: -1, exterior: 'derecha' },
  ] as const;
  const con = (s: (typeof SENTIDOS)[number], volteoH = false, volteoV = false, cambios: Record<string, unknown> = {}): EntradaDeLamina => ({
    ...entrada({ datos: { ...datos, vanos: [{ ...puerta, exterior: s.exterior, ...cambios }] } }),
    vanos: [{ ...entrada().vanos[0]!, tipo: 'puerta', comoAbre: 'una_hoja', anchoPlano: 0.9, angulo: s.angulo, bisagra: s.bisagra, ladoHoja: s.ladoHoja }],
    vista: { ...VISTA_NORMAL, volteoH, volteoV },
    escala: 50,
  });
  const nodosDe = (e: EntradaDeLamina) => laminaDeVanos(e).laminas.flatMap((l) => l.nodos.flatMap(todos));
  const frenteDe = (e: EntradaDeLamina) => nodosDe(e).find((x) => x.a.className === 'frente')!;
  /** Las punteadas van de la chapa a la bisagra y regresan. */
  const bisagraDeFrente = (e: EntradaDeLamina) => {
    const [, chapa, eje] = /^M(-?[\d.]+) -?[\d.]+L(-?[\d.]+)/.exec(String(todos(frenteDe(e)).find((x) => x.a.className === 'lam-abre')!.a.d))!;
    return Number(eje) > Number(chapa) ? 'derecha' : 'izquierda';
  };
  /** Dónde queda el gozne que dibuja la planta, visto en pantalla por quien está parado en la calle. */
  const bisagraEnPlanta = (s: (typeof SENTIDOS)[number], volteoH: boolean, volteoV: boolean) => {
    const figura = dibujaVano({ tipo: 'puerta', ancho: 0.9, grosor: 0.15, bisagra: s.bisagra, ladoHoja: s.ladoHoja, apertura: 90, comoAbre: 'una_hoja', fuera: 0, marco: [] }, 200);
    const hoja = figura.flatMap(todos).find((x) => x.h?.some((h) => h.a.className === 'v-gozne'))!;
    const local = Number(/translate\((-?[\d.]+)/.exec(String(hoja.a.transform))![1]);
    const x = local * Math.cos((s.angulo * Math.PI) / 180) * (volteoH ? -1 : 1);
    // La calle queda arriba (abajo si se volteó de arriba abajo); mirando a la casa, la derecha es -x (o +x).
    return x * (volteoV ? 1 : -1) > 0 ? 'derecha' : 'izquierda';
  };

  it.each([[false, false], [true, false], [false, true], [true, true]])(
    'con volteo (%s, %s) se dibuja igual en los dos sentidos del muro, con la bisagra donde la ve la planta desde la calle',
    (volteoH, volteoV) => {
      const [ida, vuelta] = SENTIDOS.map((s) => con(s, volteoH, volteoV));
      expect(frenteDe(ida!)).toEqual(frenteDe(vuelta!));
      for (const s of SENTIDOS) expect(bisagraDeFrente(con(s, volteoH, volteoV))).toBe(bisagraEnPlanta(s, volteoH, volteoV));
      expect(bisagraDeFrente(ida!)).toBe(volteoH === volteoV ? 'derecha' : 'izquierda');
    },
  );

  it('de frente va la pieza que dice el servidor y la calle no se toma del artefacto', () => {
    const e = con(SENTIDOS[0]);
    const otra = { ...e.vanos[0]!, id: 'v0', bisagra: -1 };
    const artefacto = { vano_id: 'v1', cara_izquierda: 'interior', cara_derecha: 'fachada', medidas: [] } as unknown as NonNullable<EntradaDeLamina['colocados']>[number];
    const conOtra = { ...e, datos: { ...e.datos, vanos: [{ ...puerta, exterior: 'izquierda' as const, vano_ids: ['v0', 'v1'], piezas: 2 }] }, vanos: [otra, e.vanos[0]!], colocados: [artefacto] };
    expect(bisagraDeFrente(conOtra)).toBe('derecha');
  });

  it('solo promete «vistos desde afuera» si alguna pieza dibujada da a la calle, y avisa de las que no tienen cuartos', () => {
    const textoDe = (e: EntradaDeLamina) => nodosDe(e).flatMap((x) => (x.texto !== undefined ? [x.texto] : []));
    const deFachada = textoDe(con(SENTIDOS[0]));
    expect(deFachada).toContain('De frente; los de fachada, vistos desde afuera. Escala 1:50');
    expect(deFachada.join(' ')).not.toContain('Sin cuartos cerrados');
    const sinCuartos = textoDe(con(SENTIDOS[0], false, false, { exterior: null, donde: [], clave: 'P-07' }));
    expect(sinCuartos).toContain('De frente. Escala 1:50');
    expect(sinCuartos.join(' ')).toContain('Sin cuartos cerrados junto a P-07: su vista puede ser');
    // Sin mano no hay nada que confundir: ni una corrediza de vidrio lo lleva.
    expect(textoDe(con(SENTIDOS[0], false, false, { tipo: 'ventana', como_abre: 'corrediza', exterior: null, donde: [] })).join(' ')).not.toContain('Sin cuartos cerrados');
  });
});

describe('el rótulo de la planta de albañilería', () => {
  const VISTAS_DE_LA_HOJA: readonly (readonly [string, VistaDelPlano])[] = [
    ['derecha', VISTA_NORMAL],
    ['girada 90°', { rotacionGrados: 90, volteoH: false, volteoV: false }],
    ['en espejo', { rotacionGrados: 0, volteoH: true, volteoV: false }],
  ];
  const puesto = (e: EntradaDeLamina) => {
    const nodos = juego(e)[0]!.nodos;
    const planta = todos({ e: 'g', a: {}, h: [...nodos] }).find((x) => x.a.className === 'planta')!;
    const nombre = nodos.find((x) => x.texto?.startsWith('PLANTA') || x.texto === 'Planta')!;
    return { planta: todos(planta), nombre };
  };

  it.each(VISTAS_DE_LA_HOJA)('con la hoja %s en 90 × 60 cm va debajo de la planta, sin tocar cotas ni claves', (_, vista) => {
    const { planta, nombre } = puesto({ ...variada(), vista, papel: 'noventa_por_sesenta' });
    // El renglón ocupa desde 30 unidades sobre su línea base.
    const arriba = Number(nombre.a.y) - 30;
    const alturas = planta.flatMap((x): number[] => {
      if (x.texto !== undefined) return [Number(x.a.y ?? 0)];
      if (x.e === 'rect') return [Number(x.a.y) + Number(x.a.height)];
      return [...String(x.a.d ?? '').matchAll(/[ML](-?[\d.]+) (-?[\d.]+)/g)].map((m) => Number(m[2]));
    });
    expect(Math.max(...alturas)).toBeLessThan(arriba);
    expect(Math.max(...alturas)).toBeGreaterThan(arriba - 200);
  });

  it.each(VISTAS_DE_LA_HOJA.filter(([, v]) => v.rotacionGrados === 0))('con la hoja %s en doble carta a 1:50 sigue en la esquina', (_, vista) => {
    const e = { ...variada(), vista };
    expect(laminaDeAlbanileria(e).escala).toBe(50);
    expect(Number(puesto(e).nombre.a.y)).toBeLessThan(200);
  });

  it('girada 90° en doble carta la planta sale a 1:75 y, como ahí sí hay lugar, va debajo', () => {
    const e = { ...variada(), vista: VISTAS_DE_LA_HOJA[1]![1] };
    expect(laminaDeAlbanileria(e).escala).toBe(75);
    expect(Number(puesto(e).nombre.a.y)).toBeGreaterThan(1500);
  });
});
