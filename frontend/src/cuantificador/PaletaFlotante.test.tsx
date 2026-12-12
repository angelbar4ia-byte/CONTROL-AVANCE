import { act, fireEvent, render, screen } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it } from 'vitest';

import { acomodar, MARGEN, PaletaFlotante } from './PaletaFlotante';

/** jsdom no calcula diseño: la paleta mide 40×100 dentro de un lienzo de 400×300 y arranca en (10, 10). */
function simularDiseno() {
  Object.defineProperty(HTMLElement.prototype, 'offsetParent', {
    configurable: true,
    get() {
      return { clientWidth: 400, clientHeight: 300, getBoundingClientRect: () => ({ left: 0, top: 0, width: 400, height: 300 }) };
    },
  });
  Object.defineProperty(HTMLElement.prototype, 'offsetWidth', { configurable: true, get: () => 40 });
  Object.defineProperty(HTMLElement.prototype, 'offsetHeight', { configurable: true, get: () => 100 });
  HTMLElement.prototype.getBoundingClientRect = function () {
    const e = this as HTMLElement;
    const x = e.style.left ? parseFloat(e.style.left) : 10;
    const y = e.style.top ? parseFloat(e.style.top) : 10;
    return { left: x, top: y, right: x + 40, bottom: y + 100, width: 40, height: 100, x, y, toJSON: () => ({}) };
  };
}

const paleta = () => document.querySelector('[data-paleta="medir"]') as HTMLElement;
/** jsdom no trae `PointerEvent` completo: se arma un evento de ratón con el nombre del de puntero. */
function puntero(tipo: 'pointerdown' | 'pointermove' | 'pointerup', x: number, y: number) {
  const ev = new MouseEvent(tipo, { bubbles: true, cancelable: true, clientX: x, clientY: y, button: 0 });
  Object.defineProperty(ev, 'pointerId', { value: 1 });
  act(() => {
    asa().dispatchEvent(ev);
  });
}
const asa = () => screen.getByRole('group', { name: 'Mover la paleta Medir' });

beforeEach(() => {
  window.localStorage.clear();
  simularDiseno();
});
afterEach(() => {
  window.localStorage.clear();
});

describe('acomodar', () => {
  it('no deja la paleta salir del lienzo', () => {
    const paleta = { ancho: 40, alto: 100 };
    const lienzo = { ancho: 400, alto: 300 };
    expect(acomodar({ x: -50, y: -50 }, paleta, lienzo)).toEqual({ x: MARGEN, y: MARGEN });
    expect(acomodar({ x: 999, y: 999 }, paleta, lienzo)).toEqual({ x: 400 - 40 - MARGEN, y: 300 - 100 - MARGEN });
    expect(acomodar({ x: 100, y: 50 }, paleta, lienzo)).toEqual({ x: 100, y: 50 });
  });
});

describe('PaletaFlotante', () => {
  it('arranca anclada a su borde y muestra su contenido', () => {
    render(
      <PaletaFlotante id="medir" titulo="Medir" lado="izquierda">
        <button type="button">Línea</button>
      </PaletaFlotante>,
    );
    expect(paleta()).toHaveClass('paleta--izquierda');
    expect(paleta().style.left).toBe('');
    expect(screen.getByRole('button', { name: 'Línea' })).toBeInTheDocument();
  });

  it('se mueve arrastrando el asa y recuerda dónde quedó', () => {
    const { unmount } = render(
      <PaletaFlotante id="medir" titulo="Medir" lado="izquierda">
        <button type="button">Línea</button>
      </PaletaFlotante>,
    );
    puntero('pointerdown', 15, 15);
    puntero('pointermove', 115, 75);
    puntero('pointerup', 115, 75);
    expect(paleta().style.left).toBe('110px');
    expect(paleta().style.top).toBe('70px');
    expect(JSON.parse(window.localStorage.getItem('cuantificador:paleta:medir') ?? '{}')).toMatchObject({ x: 110, y: 70 });

    unmount();
    render(
      <PaletaFlotante id="medir" titulo="Medir" lado="izquierda">
        <button type="button">Línea</button>
      </PaletaFlotante>,
    );
    expect(paleta().style.left).toBe('110px');
  });

  it('arrastrada más allá del borde, se queda dentro del lienzo', () => {
    render(
      <PaletaFlotante id="medir" titulo="Medir" lado="izquierda">
        <span>x</span>
      </PaletaFlotante>,
    );
    puntero('pointerdown', 15, 15);
    puntero('pointermove', 5000, 5000);
    expect(paleta().style.left).toBe(`${400 - 40 - MARGEN}px`);
    expect(paleta().style.top).toBe(`${300 - 100 - MARGEN}px`);
  });

  it('se mueve con las flechas (Mayús, pasos grandes)', () => {
    render(
      <PaletaFlotante id="medir" titulo="Medir" lado="izquierda">
        <span>x</span>
      </PaletaFlotante>,
    );
    fireEvent.keyDown(asa(), { key: 'ArrowRight' });
    expect(paleta().style.left).toBe('20px');
    fireEvent.keyDown(asa(), { key: 'ArrowDown', shiftKey: true });
    expect(paleta().style.top).toBe('60px');
  });

  it('se pliega y despliega, y recuerda que estaba plegada', () => {
    const { unmount } = render(
      <PaletaFlotante id="medir" titulo="Medir" lado="izquierda">
        <button type="button">Línea</button>
      </PaletaFlotante>,
    );
    fireEvent.click(screen.getByRole('button', { name: 'Plegar la paleta Medir' }));
    expect(screen.queryByRole('button', { name: 'Línea' })).toBeNull();
    unmount();
    render(
      <PaletaFlotante id="medir" titulo="Medir" lado="izquierda">
        <button type="button">Línea</button>
      </PaletaFlotante>,
    );
    expect(screen.queryByRole('button', { name: 'Línea' })).toBeNull();
    fireEvent.click(screen.getByRole('button', { name: 'Desplegar la paleta Medir' }));
    expect(screen.getByRole('button', { name: 'Línea' })).toBeInTheDocument();
  });

  it('funciona sin almacenamiento (ventana privada)', () => {
    const original = Storage.prototype.setItem;
    Storage.prototype.setItem = () => {
      throw new Error('bloqueado');
    };
    try {
      render(
        <PaletaFlotante id="medir" titulo="Medir" lado="izquierda">
          <span>x</span>
        </PaletaFlotante>,
      );
      fireEvent.keyDown(asa(), { key: 'ArrowRight' });
      expect(paleta().style.left).toBe('20px');
    } finally {
      Storage.prototype.setItem = original;
    }
  });
});
