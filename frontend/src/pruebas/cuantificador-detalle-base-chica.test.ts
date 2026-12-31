import { afterEach, describe, expect, it, vi } from 'vitest';

import { cargarImagenGris } from '@/cuantificador/imagenGris';
import { buscarPlantilla, factorDeReduccion, recortar } from '@/cuantificador/plantilla';
import { binarizar, contornoDe, regionesCerradas, simplificar } from '@/cuantificador/takeoff';

/**
 * Con la base más chica de un iPhone o iPad, el conteo y el takeoff dan los mismos puntos: la imagen mide
 * menos píxeles, pero el tamaño de la hoja en unidades de plano llega del PDF.
 */

const HOJA = { ancho: 1600, alto: 1200 };
const CHICA = { ancho: 1568, alto: 1176 };

/** Un cuarto cerrado y tres símbolos iguales (un aro con una raya), en unidades de plano. */
function esNegro(x: number, y: number): boolean {
  const caja = (x0: number, y0: number, w: number, h: number) => x >= x0 && x < x0 + w && y >= y0 && y < y0 + h;
  if (caja(200, 200, 600, 16) || caja(200, 584, 600, 16) || caja(200, 200, 16, 400) || caja(784, 200, 16, 400)) return true;
  return [[1000, 300], [1300, 300], [1000, 800]].some(([cx, cy]) => {
    const r = Math.hypot(x - cx!, y - cy!);
    return (r > 28 && r < 40) || caja(cx! - 40, cy! - 5, 40, 10);
  });
}

/** La imagen base de `tamano` píxeles y un lienzo que la copia reducida (al píxel más cercano). */
function ponerImagen(tamano: { ancho: number; alto: number }) {
  class Imagen {
    crossOrigin = '';
    naturalWidth = tamano.ancho;
    naturalHeight = tamano.alto;
    onload: (() => void) | null = null;
    onerror: (() => void) | null = null;
    set src(_: string) {
      queueMicrotask(() => this.onload?.());
    }
  }
  vi.stubGlobal('Image', Imagen);
  let datos = new Uint8ClampedArray();
  vi.spyOn(HTMLCanvasElement.prototype, 'getContext').mockImplementation(function (this: HTMLCanvasElement) {
    return {
      fillStyle: '',
      fillRect: () => undefined,
      drawImage: (_img: unknown, _x: number, _y: number, ancho: number, alto: number) => {
        datos = new Uint8ClampedArray(ancho * alto * 4);
        for (let j = 0; j < alto; j++)
          for (let i = 0; i < ancho; i++) {
            const bx = Math.floor(((i + 0.5) / ancho) * tamano.ancho);
            const by = Math.floor(((j + 0.5) / alto) * tamano.alto);
            const v = esNegro(((bx + 0.5) / tamano.ancho) * HOJA.ancho, ((by + 0.5) / tamano.alto) * HOJA.alto) ? 0 : 255;
            datos.set([v, v, v, 255], (j * ancho + i) * 4);
          }
      },
      getImageData: () => ({ data: datos }),
    } as unknown as CanvasRenderingContext2D;
  } as unknown as HTMLCanvasElement['getContext']);
}

async function takeoffYConteo(tamano: { ancho: number; alto: number }, declarado?: typeof HOJA) {
  ponerImagen(tamano);
  const { gris, factor, anchoOriginal, altoOriginal } = await cargarImagenGris('hoja', (w, h) => factorDeReduccion(100, 100, w, h, 24, 500), declarado);
  const f = factor;
  const lineas = binarizar(gris, 128);
  const esquinas = regionesCerradas(lineas, { areaMin: 2000, areaMax: lineas.datos.length * 0.6 }).map((r) =>
    simplificar(contornoDe(r.mascara, lineas.ancho, lineas.alto), 1.5).map((p) => [p[0] * f, p[1] * f] as const),
  );
  const plantilla = recortar(gris, 950 / f, 250 / f, 100 / f, 100 / f);
  const centros = (await buscarPlantilla(gris, plantilla, { minimo: 0.7 })).map((c) => [(c.x + plantilla.ancho / 2) * f, (c.y + plantilla.alto / 2) * f] as const);
  return { factor: f, anchoOriginal, altoOriginal, esquinas, centros: [...centros].sort((a, b) => a[0] - b[0] || a[1] - b[1]) };
}

afterEach(() => {
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

describe('Conteo y takeoff con la base más chica', () => {
  it('dan los mismos puntos que con la base entera', async () => {
    const entera = await takeoffYConteo(HOJA);
    const chica = await takeoffYConteo(CHICA, HOJA);

    expect(chica.factor).toBe(entera.factor);
    expect([chica.anchoOriginal, chica.altoOriginal]).toEqual([HOJA.ancho, HOJA.alto]);
    expect(entera.centros).toHaveLength(3);
    expect(chica.centros).toHaveLength(3);
    expect(entera.esquinas.length).toBeGreaterThan(0);
    expect(chica.esquinas).toHaveLength(entera.esquinas.length);

    // A lo más un píxel de la imagen reducida: el remuestreo, no un cambio de escala.
    const cerca = (a: readonly (readonly [number, number])[], b: readonly (readonly [number, number])[]) => {
      for (const p of a) expect(Math.min(...b.map((q) => Math.hypot(p[0] - q[0], p[1] - q[1])))).toBeLessThanOrEqual(entera.factor * 1.5);
    };
    cerca(chica.centros, entera.centros);
    chica.esquinas.forEach((e, i) => cerca(e, entera.esquinas[i]!));
  });

  it('sin el tamaño del PDF los puntos se correrían: por eso lo recibe', async () => {
    const entera = await takeoffYConteo(HOJA);
    const sinTamano = await takeoffYConteo({ ancho: 1200, alto: 900 });
    expect(Math.abs(sinTamano.centros[0]![0] - entera.centros[0]![0])).toBeGreaterThan(100);
  });
});
