import { describe, expect, it } from 'vitest';

import type { ArtefactoColocado } from '@/api/generado/modelo';
import { datosDelDibujo, marcoDelVano, type TrazoDeDatos } from '@/cuantificador/dibujo/datos';
import { armarEscena, figuraDeVano, haciaAdentro, type VanoDeEscena } from '@/cuantificador/dibujo/escena';
import type { Nodo, Punto } from '@/cuantificador/dibujo/nodo';
import { recargar, type Muro } from '@/cuantificador/dibujo/recargar';
import { cajaDelRotulo, colocarRotulos, PRIORIDAD, type Peticion } from '@/cuantificador/dibujo/rotulos';
import { claveDeSalida } from '@/cuantificador/dibujo/salidas';
import { materialDelMuro } from '@/cuantificador/dibujo/tramas';
import { unir } from '@/cuantificador/dibujo/unir';
import { dibujaVano, type ComoAbre, type VanoADibujar } from '@/cuantificador/dibujo/vanos';
import { transformacionDeVista, VISTA_NORMAL } from '@/cuantificador/vista';

/** Todos los nodos de una figura, con la clase de cada uno. */
const todos = (nodos: readonly Nodo[]): Nodo[] => nodos.flatMap((x) => [x, ...todos(x.h ?? [])]);
const deClase = (nodos: readonly Nodo[], clase: string) => todos(nodos).filter((x) => String(x.a.className ?? '').split(' ').includes(clase));

const PUERTA: VanoADibujar = { tipo: 'puerta', ancho: 0.9, grosor: 0.15, bisagra: 1, ladoHoja: 1, apertura: 90, comoAbre: null, fuera: 0, marco: [] };
const VENTANA: VanoADibujar = { ...PUERTA, tipo: 'ventana', ancho: 1.5 };

/** Los goznes de una puerta: dónde queda cada uno y hacia qué lado abre, en el marco del vano (`+y`: derecha del muro). */
function goznes(v: VanoADibujar): { x: number; y: number; abre: number; sentido: number }[] {
  return dibujaVano(v, 100)
    .filter((x) => x.e === 'g')
    .map((x) => {
      const [, tx, ty, sx, sy] = /translate\((-?[\d.]+) (-?[\d.]+)\) scale\((-?1) (-?1)\)/.exec(String(x.a.transform))!.map(Number);
      return { x: tx!, y: ty!, sentido: sx!, abre: sy! };
    });
}

describe('la puerta', () => {
  it.each(
    [1, -1].flatMap((bisagra) => [1, -1].flatMap((ladoHoja) => [0, 180].map((angulo) => ({ bisagra, ladoHoja, angulo })))),
  )('en sus ocho posiciones: bisagra $bisagra, lado $ladoHoja, muro a $angulo°', ({ bisagra, ladoHoja, angulo }) => {
    const [gozne] = goznes({ ...PUERTA, bisagra, ladoHoja });
    // El gozne va en la jamba de la bisagra, en la cara hacia donde abre; la hoja corre hacia la otra jamba.
    expect(Math.sign(gozne!.x)).toBe(-bisagra);
    expect(Math.sign(gozne!.y)).toBe(ladoHoja);
    expect(gozne!.abre).toBe(ladoHoja);
    expect(gozne!.sentido).toBe(bisagra);
    // En el plano: con el muro al revés, el gozne y el giro quedan del lado contrario.
    const giro = Math.cos((angulo * Math.PI) / 180);
    expect(Math.sign(gozne!.y * giro)).toBe(ladoHoja * giro);
  });

  it('sin «cómo abre» sale de una hoja; con dos hojas, dos giros; corrediza, sin giro', () => {
    expect(goznes(PUERTA)).toHaveLength(1);
    expect(goznes({ ...PUERTA, comoAbre: 'una_hoja' })).toHaveLength(1);
    expect(goznes({ ...PUERTA, comoAbre: 'dos_hojas' }).map((x) => Math.sign(x.x)).sort()).toEqual([-1, 1]);
    const corrediza = dibujaVano({ ...PUERTA, comoAbre: 'corrediza' }, 150);
    expect(deClase(corrediza, 'v-arco')).toHaveLength(0);
    expect(deClase(corrediza, 'v-flecha')).toHaveLength(1);
  });

  it('cerrada no barre nada, y la chapa y el gozne solo desde 110 px/m', () => {
    expect(deClase(dibujaVano({ ...PUERTA, apertura: 0 }, 150), 'v-barre')).toHaveLength(0);
    expect(deClase(dibujaVano(PUERTA, 109), 'v-chapa')).toHaveLength(0);
    expect(deClase(dibujaVano(PUERTA, 110), 'v-chapa')).toHaveLength(1);
    expect(deClase(dibujaVano(PUERTA, 110), 'v-gozne')).toHaveLength(1);
  });
});

describe('ventanas y canceles', () => {
  const cristales = (comoAbre: ComoAbre | null, tipo = 'ventana', ancho = 1.5) => deClase(dibujaVano({ ...VENTANA, tipo, ancho, comoAbre }, 150), 'v-cristal').length;

  it('sin elegir, solo su vidrio', () => {
    expect(cristales(null)).toBe(0);
    expect(deClase(dibujaVano(VENTANA, 150), 'v-vidrio')).toHaveLength(1);
    expect(deClase(dibujaVano(VENTANA, 150), 'v-flecha')).toHaveLength(0);
  });

  it('corrediza con sus hojas encimadas (cuatro desde 2.20 m), fija de un cristal', () => {
    expect(cristales('corrediza')).toBe(2);
    expect(cristales('corrediza', 'ventanal', 2.4)).toBe(4);
    expect(cristales('fija')).toBe(1);
  });

  it('el cancel de acceso siempre corre, sobre su riel y sin vidrio de cara a cara', () => {
    const cancel = dibujaVano({ ...VENTANA, tipo: 'cancel_acceso', comoAbre: null }, 150);
    expect(deClase(cancel, 'v-riel')).toHaveLength(1);
    expect(deClase(cancel, 'v-vidrio')).toHaveLength(0);
    expect(deClase(cancel, 'v-cristal')).toHaveLength(2);
  });

  it('la proyección vuela hacia el lado de fachada; sin saberlo, no vuela', () => {
    const vuelo = (fuera: number) => deClase(dibujaVano({ ...VENTANA, comoAbre: 'proyeccion', fuera }, 100), 'v-proy').map((x) => String(x.a.d));
    expect(vuelo(0)).toEqual([]);
    expect(vuelo(1)).toEqual(['M-70.5 7.5V31.5H70.5V7.5']);
    expect(vuelo(-1)).toEqual(['M-70.5 -7.5V-31.5H70.5V-7.5']);
  });

  it('de lejos solo queda el vidrio', () => {
    const lejos = dibujaVano({ ...VENTANA, comoAbre: 'corrediza' }, 40);
    expect(deClase(lejos, 'v-cristal')).toHaveLength(0);
    expect(deClase(lejos, 'v-luna')).toHaveLength(1);
  });

  it.each([0, 90, 37])('sigue al muro a %d grados', (angulo) => {
    const datos = datosDelDibujo([], [], { unidadesPorMetro: 100 });
    const v: VanoDeEscena = { id: 'v', x: 200, y: 300, angulo, anchoPlano: 150, grosorPlano: 15, tipo: 'ventana', clave: 'V-01', piezas: 1 };
    expect(figuraDeVano(v, datos, 1, 0, false).a.transform).toBe(`translate(200 300) rotate(${angulo}) translate(0 0)`);
  });
});

const colocado = (mas: Partial<ArtefactoColocado>): ArtefactoColocado => ({
  id: 'c', trazo_id: null, vano_id: null, en_trazo: 't', plano_id: 'p', artefacto_id: 'a', raiz_id: 'r', version: 1, nombre: 'Pieza', forma: 'punto', simbolo: null,
  tipo: null, espacio_id: null, opciones: {}, version_para_actualizar: null, ...mas,
});
const medida = (nombre: string, cara = 'fachada') => ({ uid: nombre, nombre, concepto_id: 'x', clave: 'ACA', unidad: 'ml', cantidad: '1', cara });
const DE_FACHADA = [medida('Marco de cantera de fachada'), medida('Sellado del marco de fachada')];
const POR_DENTRO = [...DE_FACHADA, medida('Marco de cantera interior', 'interior')];

describe('el marco de cantera', () => {
  const lados = { cara_izquierda: 'fachada', cara_derecha: 'interior' } as const;

  it('solo en fachada va del lado que da a fachada; también por dentro, en los dos; sin marco, en ninguno', () => {
    expect(marcoDelVano({ ...colocado({ medidas: DE_FACHADA }), ...lados })).toEqual({ marco: [-1], fuera: -1 });
    expect(marcoDelVano({ ...colocado({ medidas: POR_DENTRO }), ...lados })).toEqual({ marco: [-1, 1], fuera: -1 });
    expect(marcoDelVano({ ...colocado({ medidas: [medida('Boquilla fina')] }), ...lados })).toEqual({ marco: [], fuera: -1 });
    expect(marcoDelVano({ ...colocado({ medidas: [medida('Marco de madera')] }), ...lados }).marco).toEqual([]);
  });

  it('sin lados conocidos no se dibuja ni marco ni vuelo', () => {
    expect(marcoDelVano(colocado({ medidas: POR_DENTRO }))).toEqual({ marco: [], fuera: 0 });
  });
});

const MURO_ARRIBA: Muro = { a: [0, 0], b: [4, 0], e: 0.2 };
const MURO_IZQUIERDO: Muro = { a: [0, 0], b: [0, 4], e: 0.2 };

describe('muebles y salidas contra su muro', () => {
  it('se recarga en la cara del muro más cercano, mirando al cuarto', () => {
    const r = recargar([2, 0.5], [MURO_ARRIBA], 0.4, 0.7, 0.6)!;
    expect(r.p).toEqual([2, 0.1]);
    expect(r.g).toBeCloseTo(0);
    expect(r.n).toEqual([-0, 1]);
  });

  it('en el rincón, el muro de al lado lo empuja', () => {
    const r = recargar([0.2, 0.4], [MURO_ARRIBA, MURO_IZQUIERDO], 0.8, 0.6, 0.3)!;
    // Contra el de la izquierda (el más cercano); el de arriba lo baja hasta que cabe su ancho.
    expect(r.p[0]).toBeCloseTo(0.1);
    expect(r.p[1]).toBeCloseTo(0.5);
  });

  it('sin muro cerca se queda en su punto', () => {
    expect(recargar([2, 2], [MURO_ARRIBA], 0.4, 0.7, 0.6)).toBeNull();
  });
});

describe('tuberías', () => {
  it('los tramos encimados del mismo camino son una sola línea, aunque se hayan trazado al revés', () => {
    expect(unir([[[0, 0], [2, 0]], [[3, 0], [1, 0]]])).toEqual([[[0, 0], [3, 0]]]);
  });

  it('lo que no se toca queda suelto', () => {
    expect(unir([[[0, 0], [1, 0]], [[2, 0], [3, 0]], [[0, 1], [1, 1]]])).toHaveLength(3);
  });
});

describe('rótulos', () => {
  const pide = (id: string, prioridad: number, x: number): Peticion => ({
    id, texto: 'P-01', clase: 'r-vano', prioridad, letra: 11, caja: true, lugares: [{ x, y: 0, lado: 0 }],
  });

  it('no se enciman: el de más importancia se queda y el otro no sale', () => {
    const puestos = colocarRotulos([pide('mueble', PRIORIDAD.mueble, 10), pide('linea', PRIORIDAD.linea, 0)], [], []);
    expect(puestos.map((r) => r.id)).toEqual(['linea']);
  });

  it('el de lo elegido sale siempre, aunque tape', () => {
    const tapado = cajaDelRotulo(pide('x', 0, 0), { x: 0, y: 0, lado: 0 });
    expect(colocarRotulos([pide('elegido', PRIORIDAD.elegido, 0)], [tapado], [tapado]).map((r) => r.id)).toEqual(['elegido']);
    expect(colocarRotulos([pide('salida', PRIORIDAD.salida, 0)], [tapado], [tapado])).toEqual([]);
  });
});

it('el material del muro sale de su texto, y sin material no hay trama', () => {
  expect([materialDelMuro('tabique_rojo'), materialDelMuro('cantera_rosa'), materialDelMuro('sillar_amarillo'), materialDelMuro('Block 15'), materialDelMuro(null), materialDelMuro('otro')])
    .toEqual(['tabique', 'cantera', 'sillar', 'block', null, null]);
});

it('la salida se dibuja según el tipo elegido', () => {
  expect([claveDeSalida('APA', 'Doble'), claveDeSalida('APA', 'de escalera'), claveDeSalida('CON', 'De fuerza duplex'), claveDeSalida('CON', null)])
    .toEqual(['APA·doble', 'APA·escalera', 'CON·fuerza', 'CON']);
});

it('el contorno de la losa se mete hacia adentro en cualquier sentido', () => {
  const cuadro: Punto[] = [[0, 0], [10, 0], [10, 10], [0, 10], [0, 0]];
  expect(haciaAdentro(cuadro, 1)).toEqual([[1, 1], [9, 1], [9, 9], [1, 9]]);
  expect(haciaAdentro([...cuadro].reverse(), 1)).toEqual([[1, 1], [1, 9], [9, 9], [9, 1]]);
});

describe('el plano entero', () => {
  const linea = (id: string, puntos: Punto[], properties: TrazoDeDatos['properties'] = {}): TrazoDeDatos => ({ id, geometry: { type: 'LineString', coordinates: puntos }, properties });
  const trazos: TrazoDeDatos[] = [
    linea('muro', [[0, 0], [400, 0]], { grosor_m: '0.15', alineacion: 'centro', muro_plantilla_id: 'p' }),
    linea('a-mano', [[0, 300], [400, 300]]),
    linea('tubo', [[0, 100], [400, 100]], { servicio: 'agua' }),
    { id: 'wc', geometry: { type: 'Point', coordinates: [200, 30] }, properties: {} },
    { id: 'propio', geometry: { type: 'Point', coordinates: [300, 200] }, properties: {} },
  ];
  const datos = datosDelDibujo(
    trazos,
    [colocado({ simbolo: 'WC', nombre: 'WC', trazo_id: 'wc', en_trazo: 'wc' }), colocado({ simbolo: 'XYZ', nombre: 'Mío', trazo_id: 'propio', en_trazo: 'propio' })],
    { unidadesPorMetro: 100, materialDePlantilla: new Map([['p', 'tabique_rojo']]) },
  );

  it('toma cada trazo como lo que es y deja como estaban los trazados a mano y los artefactos sin dibujo', () => {
    expect(datos.muros.map((m) => [m.id, m.material])).toEqual([['muro', 'tabique']]);
    expect(datos.tubos.map((t) => t.clase)).toEqual(['af']);
    expect(datos.muebles.map((m) => m.clave)).toEqual(['WC']);
    expect([...datos.dibujados].sort()).toEqual(['muro', 'tubo', 'wc']);
  });

  it('el cuerpo del muro va donde dice su alineación', () => {
    const corrido = (alineacion: 'derecha' | 'izquierda') =>
      datosDelDibujo([linea('m', [[0, 0], [400, 0]], { grosor_m: '0.2', alineacion })], [], { unidadesPorMetro: 100 }).muros[0]!;
    // Trazado hacia +x, la izquierda del muro queda hacia -y.
    expect(corrido('izquierda').puntos.map((p) => p[1])).toEqual([-10, -10]);
    expect(corrido('derecha').puntos.map((p) => p[1])).toEqual([10, 10]);
    expect(corrido('derecha').corrimiento).toBe(0.1);
  });

  it('arma los muros, el mueble girado hacia el cuarto y sus rótulos solo de cerca', () => {
    const opciones = {
      vista: transformacionDeVista(VISTA_NORMAL), idDeTramas: 't', trazos: new Map(), elegidos: new Set<string>(), vanos: [], vanoElegidoId: null, castillos: [],
      castilloElegidoId: null,
    };
    const lejos = armarEscena(datos, { ...opciones, porPixel: 2 });
    expect(lejos.piezas.map((p) => p.clave.split('-')[0])).toEqual(['borde', 'cuerpo', 'tubos', 'mueble']);
    expect(lejos.rotulos).toEqual([]);
    expect(armarEscena(datos, { ...opciones, porPixel: 0.4 }).rotulos.map((r) => r.texto)).toEqual(['WC']);
    expect(armarEscena(datos, { ...opciones, porPixel: 2, elegidos: new Set(['wc']) }).rotulos.map((r) => r.texto)).toEqual(['WC']);
  });

  it('elegir un muro agrega piezas y no cambia la clave de las demás, y el mueble dice dónde se toca', () => {
    const opciones = {
      porPixel: 2, vista: transformacionDeVista(VISTA_NORMAL), idDeTramas: 't', trazos: new Map(), vanos: [], vanoElegidoId: null, castillos: [], castilloElegidoId: null,
    };
    const antes = armarEscena(datos, { ...opciones, elegidos: new Set<string>() });
    const despues = armarEscena(datos, { ...opciones, elegidos: new Set([datos.muros[0]!.id]) });
    const claves = despues.piezas.map((p) => p.clave);
    expect(claves).toHaveLength(antes.piezas.length + 1);
    expect(claves).toEqual(expect.arrayContaining(antes.piezas.map((p) => p.clave)));
    expect(new Set(claves).size).toBe(claves.length);
    // La huella, en unidades del plano: nunca menos de 12 px por lado (con 2 unidades por píxel, 24).
    const lejos = armarEscena(datos, { ...opciones, porPixel: 20, elegidos: new Set<string>() }).huellas.get('wc')!;
    const lado = (i: number) => Math.hypot(lejos[i + 1]![0] - lejos[i]![0], lejos[i + 1]![1] - lejos[i]![1]);
    expect(Math.min(lado(0), lado(1))).toBeCloseTo(240);
  });
});
