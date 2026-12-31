import { act, render } from '@testing-library/react';
import { createRef } from 'react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { ESPERA_DEL_DETALLE_MS } from '@/cuantificador/detalle';
import { DetalleNitido } from '@/cuantificador/DetalleNitido';
import type { HojaPdf } from '@/cuantificador/pdf';
import { transformacionDeVista, VISTA_NORMAL } from '@/cuantificador/vista';

/** La capa del detalle: espera a que la vista se quede quieta, cancela, libera, y si algo falla no deja nada encima. */

const T = transformacionDeVista(VISTA_NORMAL);
const CERCA = { x: 100, y: 100, ancho: 300, alto: 200 };
const MAS_ALLA = { x: 200, y: 100, ancho: 300, alto: 200 };

const liberadas: string[] = [];

beforeEach(() => {
  vi.useFakeTimers();
  liberadas.length = 0;
  vi.stubGlobal(
    'ResizeObserver',
    class {
      constructor(private readonly avisar: () => void) {}
      observe() {
        this.avisar();
      }
      disconnect() {}
    },
  );
  vi.stubGlobal(
    'Image',
    class {
      src = '';
      decode = () => Promise.resolve();
    },
  );
  URL.revokeObjectURL = (url: string) => void liberadas.push(url);
});

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

function montar(dibujar: HojaPdf['dibujar'], ocupado = () => false) {
  const lienzo = createRef<SVGSVGElement>();
  const hoja: HojaPdf = { ancho: 5000, alto: 3000, escalaBase: 1, dibujar };
  const capa = (vista: typeof CERCA) => (
    <svg
      ref={(el) => {
        if (el) {
          Object.defineProperty(el, 'clientWidth', { value: 900, configurable: true });
          Object.defineProperty(el, 'clientHeight', { value: 600, configurable: true });
        }
        (lienzo as { current: SVGSVGElement | null }).current = el;
      }}
    >
      <DetalleNitido hoja={hoja} vista={vista} T={T} lienzo={lienzo} ocupado={ocupado} />
    </svg>
  );
  const r = render(capa(CERCA));
  return {
    imagenes: () => [...r.container.querySelectorAll('image')].map((i) => i.getAttribute('href')),
    mover: (vista: typeof CERCA) => r.rerender(capa(vista)),
    salir: r.unmount,
  };
}

const esperar = (ms = ESPERA_DEL_DETALLE_MS) => act(async () => void (await vi.advanceTimersByTimeAsync(ms)));
const dibujoQue = (imagen: () => Promise<string>, cancelar = () => {}) => vi.fn(() => ({ imagen: imagen(), cancelar }));

describe('La capa del detalle', () => {
  it('no dibuja hasta que la vista lleva un rato quieta', async () => {
    const dibujar = dibujoQue(() => Promise.resolve('blob:uno'));
    const capa = montar(dibujar);
    await esperar(ESPERA_DEL_DETALLE_MS - 20);
    capa.mover(MAS_ALLA);
    await esperar(ESPERA_DEL_DETALLE_MS - 20);
    expect(dibujar).not.toHaveBeenCalled();
    await esperar(30);
    expect(dibujar).toHaveBeenCalledTimes(1);
    expect(capa.imagenes()).toEqual(['blob:uno']);
  });

  it('con un arrastre a medias sigue esperando', async () => {
    let arrastrando = true;
    const dibujar = dibujoQue(() => Promise.resolve('blob:uno'));
    montar(dibujar, () => arrastrando);
    await esperar(ESPERA_DEL_DETALLE_MS * 3);
    expect(dibujar).not.toHaveBeenCalled();
    arrastrando = false;
    await esperar();
    expect(dibujar).toHaveBeenCalledTimes(1);
  });

  it('un gesto nuevo cancela el dibujo en curso y lo que llegue tarde no se pinta', async () => {
    let llega: (url: string) => void = () => {};
    const cancelar = vi.fn();
    const capa = montar(dibujoQue(() => new Promise((ok) => (llega = ok)), cancelar));
    await esperar();
    capa.mover(MAS_ALLA);
    expect(cancelar).toHaveBeenCalledTimes(1);
    await act(async () => llega('blob:tarde'));
    expect(capa.imagenes()).toEqual([]);
    expect(liberadas).toContain('blob:tarde');
  });

  it('si falla, no queda nada encima de la base', async () => {
    let vez = 0;
    const capa = montar(dibujoQue(() => (vez++ === 0 ? Promise.resolve('blob:uno') : Promise.reject(new Error('sin memoria')))));
    await esperar();
    expect(capa.imagenes()).toEqual(['blob:uno']);
    capa.mover(MAS_ALLA);
    expect(capa.imagenes()).toEqual(['blob:uno']); // mientras tanto, el anterior se queda
    await esperar();
    expect(capa.imagenes()).toEqual([]);
    expect(liberadas).toEqual(['blob:uno']);
  });

  it.each([
    ['con puntero fino el detalle llega a 12 millones de píxeles', false, 6_000_000, 12_000_000],
    ['en una pantalla táctil no pasa de 6 millones', true, 4_000_000, 6_000_000],
  ])('%s', async (_nombre, tactil, desde, hasta) => {
    vi.stubGlobal('devicePixelRatio', 3);
    vi.stubGlobal('matchMedia', (consulta: string) => ({ matches: tactil && consulta === '(pointer: coarse)' }));
    const dibujar = vi.fn((_pedazo: Parameters<HojaPdf['dibujar']>[0]) => ({ imagen: Promise.resolve('blob:uno'), cancelar: () => {} }));
    montar(dibujar);
    await esperar();
    const { pxAncho, pxAlto } = dibujar.mock.calls[0]![0];
    expect(pxAncho * pxAlto).toBeGreaterThan(desde);
    expect(pxAncho * pxAlto).toBeLessThanOrEqual(hasta);
  });

  it('al salir libera la imagen puesta', async () => {
    const capa = montar(dibujoQue(() => Promise.resolve('blob:uno')));
    await esperar();
    capa.salir();
    expect(liberadas).toEqual(['blob:uno']);
  });
});
