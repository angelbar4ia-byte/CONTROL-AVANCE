import { describe, expect, it } from 'vitest';

import { datosDelDibujo, type TrazoDeDatos } from '@/cuantificador/dibujo/datos';
import { armarEscena } from '@/cuantificador/dibujo/escena';
import { desdeLaFachada, laminaVano, llevaLamina, renglonesDeLamina, type VanoDeLamina } from '@/cuantificador/dibujo/lamina';
import { avisosSinSumar, categoriasPresentes, trazosOcultos } from '@/cuantificador/dibujo/mostrar';
import type { Nodo, Punto } from '@/cuantificador/dibujo/nodo';
import { encuadreLibre, transformacionDeVista, VISTA_NORMAL } from '@/cuantificador/vista';

const todos = (nodos: readonly Nodo[]): Nodo[] => nodos.flatMap((x) => [x, ...todos(x.h ?? [])]);
const deClase = (nodos: readonly Nodo[], clase: string) => todos(nodos).filter((x) => String(x.a.className ?? '').split(' ').includes(clase));
const textos = (nodos: readonly Nodo[]) => todos(nodos).flatMap((x) => (x.e === 'text' ? [x.texto] : []));

const linea = (id: string, puntos: Punto[], properties: TrazoDeDatos['properties']): TrazoDeDatos => ({ id, geometry: { type: 'LineString', coordinates: puntos }, properties });

const DATOS = datosDelDibujo(
  [
    linea('muro', [[0, 0], [400, 0]], { grosor_m: '0.15', alineacion: 'centro' }),
    linea('agua', [[0, 50], [300, 50]], { servicio: 'agua_caliente' }),
    linea('luz', [[0, 90], [300, 90]], { servicio: 'electrica' }),
  ],
  [],
  { unidadesPorMetro: 100 },
);

const escena = (ocultas: ReadonlySet<'agua' | 'muros' | 'rotulos'> = new Set()) =>
  armarEscena(DATOS, {
    porPixel: 0.4, vista: transformacionDeVista(VISTA_NORMAL), idDeTramas: 't', trazos: new Map(), elegidos: new Set(), vanoElegidoId: null, castillos: [], castilloElegidoId: null,
    vanos: [{ id: 'v', trazoId: 'muro', x: 200, y: 0, angulo: 0, anchoPlano: 90, grosorPlano: 15, tipo: 'puerta', clave: 'P-01', piezas: 1 }], ocultas,
  });

describe('«Mostrar»', () => {
  it('solo ofrece lo que hay en la hoja, en su orden', () => {
    expect(categoriasPresentes(DATOS.categorias.values(), true)).toEqual(['muros', 'vanos', 'agua', 'electrica', 'rotulos']);
    expect(categoriasPresentes([], false)).toEqual([]);
  });

  it('oculta los trazos de lo apagado, pero no muros ni vanos', () => {
    expect([...trazosOcultos(DATOS.categorias, new Set(['agua', 'muros', 'vanos']))]).toEqual(['agua']);
  });

  it('lo oculto no se dibuja y lo atenuado sigue ahí, sin rótulo', () => {
    const clases = (e: ReturnType<typeof escena>) => e.piezas.map((p) => `${p.clave.split('-')[0]}${p.tenue ? ' tenue' : ''}`);
    expect(clases(escena())).toEqual(['borde', 'cuerpo', 'vano', 'tubos', 'tubos']);
    expect(clases(escena(new Set(['agua'])))).toEqual(['borde', 'cuerpo', 'vano', 'tubos']);
    expect(clases(escena(new Set(['muros'])))).toEqual(['borde tenue', 'cuerpo tenue', 'vano', 'tubos', 'tubos']);
    expect(escena().rotulos.map((r) => r.texto)).toEqual(['P-01']);
    expect(escena(new Set(['rotulos'])).rotulos).toEqual([]);
  });
});

describe('la marca «–»', () => {
  it('junta por trazo qué parte no suma y por qué, también en las filas de varios muros', () => {
    const avisos = avisosSinSumar([
      { trazo_id: 'a', trazo_ids: ['a', 'b'], parte: 'Capa Aplanado', texto: 'No tiene partida.' },
      { trazo_id: 'a', trazo_ids: ['a'], parte: 'Mampostería', texto: 'Falta su nivel.' },
      { trazo_id: null, trazo_ids: [], parte: 'Domo', texto: 'Sin partida.' },
    ]);
    expect([...avisos.keys()]).toEqual(['a', 'b']);
    expect(avisos.get('a')).toBe('No suma · Capa Aplanado: No tiene partida. · Mampostería: Falta su nivel.');
  });
});

const VENTANA: VanoDeLamina = {
  tipo: 'ventana', ancho: 1.5, alto: 1.2, antepecho: 0.9, llegaAlPiso: false, comoAbre: 'corrediza', bisagra: 1, ladoHoja: 1, apertura: 90, grosor: 0.15, material: 'tabique',
  caraIzquierda: 'interior', caraDerecha: 'fachada', marco: [1], boquilla: true, sellado: true,
};

describe('la lámina del vano', () => {
  const nodos = (v: Partial<VanoDeLamina>) => laminaVano({ ...VENTANA, ...v }, 'l').nodos;

  it('la puerta de una hoja y la de dos, de frente; sin «cómo abre», de una', () => {
    const puerta = { tipo: 'puerta', antepecho: 0, llegaAlPiso: true, alto: 2.1, ancho: 0.9 } as const;
    // Cada hoja: el paño y sus dos tableros.
    expect(deClase(nodos({ ...puerta, comoAbre: 'una_hoja' }), 'lam-hoja')).toHaveLength(3);
    expect(deClase(nodos({ ...puerta, comoAbre: null }), 'lam-hoja')).toHaveLength(3);
    expect(deClase(nodos({ ...puerta, comoAbre: 'dos_hojas' }), 'lam-hoja')).toHaveLength(6);
  });

  it('la ventana corrediza lleva dos hojas con vidrio y antepecho; sin «cómo abre», solo el vidrio', () => {
    expect(deClase(nodos({}), 'lam-vidrio')).toHaveLength(2);
    expect(textos(nodos({}))).toEqual(expect.arrayContaining(['1.50', '1.20', '0.90', 'antepecho', 'De frente', 'En planta', 'Fachada', 'Interior']));
    const sola = nodos({ comoAbre: null });
    expect(deClase(sola, 'lam-vidrio')).toHaveLength(1);
    expect(deClase(sola, 'lam-trazo')).toHaveLength(0);
  });

  it('el sellado rodea tres lados si llega al piso y cuatro si no; sin lo que no lleva', () => {
    const sellado = (v: Partial<VanoDeLamina>) => String(deClase(nodos(v), 'lam-sellado')[0]?.a.d ?? '');
    expect(sellado({}).endsWith('Z')).toBe(true);
    expect(sellado({ llegaAlPiso: true, antepecho: 0 }).endsWith('Z')).toBe(false);
    expect(sellado({ sellado: false })).toBe('');
    expect(deClase(nodos({ marco: [] }), 'lam-cantera')).toHaveLength(0);
    expect(deClase(nodos({ boquilla: false }), 'lam-boquilla')).toHaveLength(0);
  });

  it('se mira desde la fachada: si queda a la izquierda del muro, todo se gira media vuelta', () => {
    const girado = desdeLaFachada({ ...VENTANA, caraIzquierda: 'fachada', caraDerecha: 'interior', marco: [-1], bisagra: 1, ladoHoja: -1 });
    expect(girado).toMatchObject({ caraIzquierda: 'interior', caraDerecha: 'fachada', marco: [1], bisagra: -1, ladoHoja: 1 });
    expect(desdeLaFachada(VENTANA)).toBe(VENTANA);
  });

  it('sin caras no nombra los lados, y el domo y el castillo no llevan lámina', () => {
    expect(textos(nodos({ caraIzquierda: null, caraDerecha: null }))).not.toContain('Fachada');
    expect(['puerta', 'domo', 'castillo'].map(llevaLamina)).toEqual([true, false, false]);
  });

  it('enseña las cantidades que dio el servidor, sin sumarlas, y dice lo que no lleva', () => {
    const m = (nombre: string, cantidad: string) => ({ nombre, cantidad, unidad: 'ml' });
    const r = renglonesDeLamina([m('Boquilla gruesa interior', '5.1'), m('Boquilla fina interior', '5.1'), m('Sellado del durmiente', '0.9')]);
    expect(r.map((x) => [x.nombre, x.cantidad])).toEqual([['Boquilla', '5.10 ml'], ['Marco de cantera', null], ['Sellado', null]]);
  });
});

describe('el encuadre y las paletas', () => {
  const base = { x: 0, y: 0, ancho: 1000, alto: 600 };
  const pantalla = { ancho: 1000, alto: 600 };
  const tapas = [{ x1: 10, y1: 10, x2: 150, y2: 590 }, { x1: 790, y1: 44, x2: 990, y2: 500 }];

  it('no cambia si nada queda debajo', () => {
    expect(encuadreLibre(base, { minX: 200, minY: 100, maxX: 700, maxY: 500 }, pantalla, tapas)).toBe(base);
  });

  it('si algo queda debajo, lo que se veía cabe entre las paletas', () => {
    const v = encuadreLibre(base, { minX: 0, minY: 0, maxX: 1000, maxY: 600 }, pantalla, tapas);
    const escala = pantalla.ancho / v.ancho;
    expect((0 - v.x) * escala).toBeCloseTo(150);
    expect((1000 - v.x) * escala).toBeCloseTo(790);
  });

  it('en un lienzo muy angosto se queda como estaba', () => {
    const angosto = { ancho: 360, alto: 600 };
    expect(encuadreLibre(base, { minX: 0, minY: 0, maxX: 1000, maxY: 600 }, angosto, [{ x1: 0, y1: 0, x2: 150, y2: 600 }, { x1: 230, y1: 0, x2: 360, y2: 600 }])).toBe(base);
  });
});
