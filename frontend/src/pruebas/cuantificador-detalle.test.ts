import { describe, expect, it } from 'vitest';

import { cajaVisible, LIMITE_DE_LIENZO, pedazoDeDetalle, tamanoDeLaBase, TOPE_DE_PIXELES, TOPE_DE_PIXELES_TACTIL, topeDelDetalle } from '@/cuantificador/detalle';
import { transformacionDeVista, VISTA_NORMAL, type VistaDelPlano } from '@/cuantificador/vista';

/** Una hoja de 90 × 60 cm a `ESCALA_PDF`, en una pantalla de 1000 × 600. */
const HOJA = { ancho: 5103, alto: 3402 };
const PANTALLA = { ancho: 1000, alto: 600 };
const derecha = transformacionDeVista(VISTA_NORMAL);
const con = (v: Partial<VistaDelPlano>) => transformacionDeVista({ ...VISTA_NORMAL, ...v });
const pedir = (vista: { x: number; y: number; ancho: number; alto: number }, extra: Partial<Parameters<typeof pedazoDeDetalle>[0]> = {}) =>
  pedazoDeDetalle({ vista, pantalla: PANTALLA, T: derecha, hoja: HOJA, escalaBase: 1, dpr: 1, tope: TOPE_DE_PIXELES, ...extra });

describe('Lo que se ve del plano', () => {
  const vista = { x: 1000, y: 500, ancho: 500, alto: 300 };

  it('con la hoja derecha es la vista', () => {
    expect(cajaVisible(vista, PANTALLA, derecha)).toEqual({ minX: 1000, minY: 500, maxX: 1500, maxY: 800 });
  });

  it('incluye las franjas que sobran cuando la vista y la pantalla no tienen la misma proporción', () => {
    const caja = cajaVisible({ x: 0, y: 0, ancho: 500, alto: 500 }, PANTALLA, derecha);
    expect(caja.maxY - caja.minY).toBeCloseTo(500);
    expect(caja.maxX - caja.minX).toBeCloseTo(500 * (1000 / 600));
  });

  it('girada 90° se invierte al plano', () => {
    // Girada a la derecha, el punto (x, y) del plano se ve en (-y, x).
    expect(cajaVisible({ x: -800, y: 1000, ancho: 300, alto: 180 }, PANTALLA, con({ rotacionGrados: 90 }))).toEqual({ minX: 1000, minY: 500, maxX: 1180, maxY: 800 });
  });

  it('en espejo se invierte al plano', () => {
    expect(cajaVisible({ x: -1500, y: 500, ancho: 500, alto: 300 }, PANTALLA, con({ volteoH: true }))).toEqual({ minX: 1000, minY: 500, maxX: 1500, maxY: 800 });
  });

  it('el pedazo cubre lo visible también girado y en espejo a la vez', () => {
    const T = con({ rotacionGrados: 270, volteoV: true });
    const centro = T.aplicar([2000, 1500]);
    const p = pedir({ x: centro[0] - 250, y: centro[1] - 150, ancho: 500, alto: 300 }, { T })!;
    expect(p.x).toBeLessThan(2000);
    expect(p.x + p.ancho).toBeGreaterThan(2000);
    expect(p.y).toBeLessThan(1500);
    expect(p.y + p.alto).toBeGreaterThan(1500);
    // Girada 270°, el ancho de la pantalla corre a lo alto del plano.
    expect(p.alto).toBeGreaterThan(p.ancho);
  });
});

describe('Cuándo hace falta el detalle', () => {
  it('en la hoja completa no', () => {
    expect(pedir({ x: 0, y: 0, ancho: 5103, alto: 3402 })).toBeNull();
  });

  it('en la hoja completa no, aunque la pantalla pida más píxeles que la base (una hoja chica)', () => {
    expect(pedir({ x: 0, y: 0, ancho: 600, alto: 400 }, { hoja: { ancho: 600, alto: 400 }, dpr: 2 })).toBeNull();
  });

  it('hasta un píxel de pantalla por píxel de la base no; pasando de ahí sí', () => {
    expect(pedir({ x: 1000, y: 1000, ancho: 1000, alto: 600 })).toBeNull();
    expect(pedir({ x: 1000, y: 1000, ancho: 990, alto: 594 })).not.toBeNull();
  });

  it('en una pantalla de dos píxeles por punto entra antes', () => {
    const p = pedir({ x: 1000, y: 1000, ancho: 1500, alto: 900 }, { dpr: 2 });
    expect(p!.escala).toBeCloseTo((1000 / 1500) * 2);
  });

  it('con la base más chica entra antes', () => {
    const vista = { x: 1000, y: 1000, ancho: 1010, alto: 606 };
    expect(pedir(vista)).toBeNull();
    expect(pedir(vista, { escalaBase: 0.98 })).not.toBeNull();
  });

  it('si no se ve nada de la hoja, no', () => {
    expect(pedir({ x: -900, y: -900, ancho: 300, alto: 180 })).toBeNull();
  });
});

describe('Qué parte y a qué escala', () => {
  it('lo visible con un 25 % de margen por lado, a los píxeles de la pantalla', () => {
    const p = pedir({ x: 1000, y: 1000, ancho: 500, alto: 300 })!;
    expect(p.escala).toBe(2);
    expect([p.x, p.y, p.ancho, p.alto]).toEqual([875, 925, 750, 450]);
    expect([p.pxAncho, p.pxAlto]).toEqual([1500, 900]);
  });

  it('los píxeles del lienzo son enteros y el pedazo empieza en uno', () => {
    const p = pedir({ x: 1000.3, y: 1000.7, ancho: 437, alto: 262.2 })!;
    expect(Number.isInteger(p.pxAncho) && Number.isInteger(p.pxAlto)).toBe(true);
    expect(p.x * p.escala).toBeCloseTo(Math.round(p.x * p.escala), 6);
    expect(p.pxAncho / p.ancho).toBeCloseTo(p.escala, 6);
  });

  it('se recorta a la hoja', () => {
    const p = pedir({ x: -100, y: 3300, ancho: 500, alto: 300 })!;
    expect(p.x).toBe(0);
    expect(p.y + p.alto).toBeLessThanOrEqual(HOJA.alto + 1 / p.escala);
    expect(p.x + p.ancho).toBeCloseTo(525);
  });

  it('si con margen no cabe en el tope, primero quita margen sin bajar la escala', () => {
    const pantalla = { ancho: 1500, alto: 900 };
    const p = pedir({ x: 1000, y: 1000, ancho: 1500, alto: 900 }, { pantalla, dpr: 2.4 })!;
    expect(p.escala).toBeCloseTo(2.4);
    expect(p.pxAncho * p.pxAlto).toBeLessThanOrEqual(TOPE_DE_PIXELES);
    expect(p.ancho).toBeGreaterThan(1500);
    expect(p.ancho).toBeLessThan(1500 * 1.5);
  });

  it('si ni sin margen cabe, baja la escala', () => {
    const pantalla = { ancho: 3000, alto: 1800 };
    const p = pedir({ x: 1000, y: 1000, ancho: 1500, alto: 900 }, { pantalla, dpr: 2 })!;
    expect(p.pxAncho * p.pxAlto).toBeLessThanOrEqual(TOPE_DE_PIXELES);
    expect(p.pxAncho * p.pxAlto).toBeGreaterThan(TOPE_DE_PIXELES * 0.98);
    expect(p.escala).toBeLessThan(4);
    expect(p.ancho).toBeCloseTo(1500, 0);
  });

  it('el tope es de 12 millones, y de 6 en pantallas táctiles', () => {
    expect(topeDelDetalle(false)).toBe(12_000_000);
    expect(topeDelDetalle(true)).toBe(6_000_000);
  });

  it('en un iPad de 1024 × 1366 a dos píxeles por punto, lo visible cabe en el tope táctil sin bajar la escala', () => {
    const pantalla = { ancho: 1024, alto: 1366 };
    const vista = { x: 1000, y: 800, ancho: 512, alto: 683 };
    const tactil = pedir(vista, { pantalla, dpr: 2, tope: TOPE_DE_PIXELES_TACTIL })!;
    const escritorio = pedir(vista, { pantalla, dpr: 2 })!;
    expect(tactil.escala).toBe(4);
    expect(tactil.pxAncho * tactil.pxAlto).toBeLessThanOrEqual(TOPE_DE_PIXELES_TACTIL);
    expect(tactil.pxAncho * tactil.pxAlto).toBeGreaterThan(1024 * 1366 * 4);
    // Se paga en margen: el de escritorio es más grande.
    expect(escritorio.pxAncho * escritorio.pxAlto).toBeGreaterThan(TOPE_DE_PIXELES_TACTIL);
  });

  it('si al bajarla ya no gana nada sobre la base, no se dibuja', () => {
    const pantalla = { ancho: 6000, alto: 4000 };
    expect(pedir({ x: 100, y: 100, ancho: 4900, alto: 3200 }, { pantalla, dpr: 1 })).toBeNull();
  });
});

describe('El pedazo cae en píxeles enteros de la pantalla', () => {
  const vistas: [string, Partial<VistaDelPlano>][] = [
    ['derecha', {}],
    ['girada 90°', { rotacionGrados: 90 }],
    ['girada 180°', { rotacionGrados: 180 }],
    ['girada 270°', { rotacionGrados: 270 }],
    ['en espejo', { volteoH: true }],
    ['de cabeza en espejo', { volteoV: true }],
    ['girada 90° y en espejo', { rotacionGrados: 90, volteoH: true }],
  ];
  const origen: [number, number] = [13.49, -207.2];
  const entero = (v: number) => expect(Math.abs(v - Math.round(v))).toBeLessThan(1e-6);

  it.each(vistas)('con la hoja %s', (_nombre, v) => {
    const T = con(v);
    const centro = T.aplicar([2000.37, 1500.81]);
    const vista = { x: centro[0] - 217, y: centro[1] - 130.2, ancho: 434, alto: 260.4 };
    const dpr = 1.25;
    const p = pedir(vista, { T, dpr, origen })!;
    expect(p.escala).toBeCloseTo((1000 / 434) * dpr);
    for (const esquina of [
      [p.x, p.y],
      [p.x + p.ancho, p.y + p.alto],
    ] as [number, number][]) {
      const [x, y] = T.aplicar(esquina);
      entero(origen[0] + x * p.escala);
      entero(origen[1] + y * p.escala);
    }
    // Y sigue cubriendo lo que se ve.
    const visible = cajaVisible(vista, PANTALLA, T);
    expect(p.x).toBeLessThanOrEqual(visible.minX);
    expect(p.y).toBeLessThanOrEqual(visible.minY);
    expect(p.x + p.ancho).toBeGreaterThanOrEqual(visible.maxX);
    expect(p.y + p.alto).toBeGreaterThanOrEqual(visible.maxY);
  });
});

describe('El tamaño de la imagen base', () => {
  const hasta = (limite: number) => (ancho: number, alto: number) => ancho * alto <= limite;

  it('el de la hoja cuando el aparato lo pinta', () => {
    expect(tamanoDeLaBase(HOJA, () => true)).toEqual(HOJA);
  });

  it('si el lienzo grande no pinta, uno que quepa, con la misma proporción', () => {
    const t = tamanoDeLaBase(HOJA, hasta(LIMITE_DE_LIENZO))!;
    expect(t.ancho * t.alto).toBeLessThanOrEqual(LIMITE_DE_LIENZO);
    expect(t.ancho * t.alto).toBeGreaterThan(LIMITE_DE_LIENZO * 0.99);
    expect(t.ancho / t.alto).toBeCloseTo(HOJA.ancho / HOJA.alto, 2);
  });

  it('si tampoco pinta ese, sigue bajando', () => {
    const t = tamanoDeLaBase(HOJA, hasta(5_000_000))!;
    expect(t.ancho * t.alto).toBeLessThanOrEqual(5_000_000);
  });

  it('si no pinta ninguno, lo dice', () => {
    expect(tamanoDeLaBase(HOJA, () => false)).toBeNull();
  });
});
