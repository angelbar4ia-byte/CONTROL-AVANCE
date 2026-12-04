import { renderHook } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';

import { ATAJOS, esCampoDeTexto, useAtajosDeHerramienta, useTeclasDeAyudas } from './atajos';
import type { Herramienta } from './geometria';

function opciones(sobre: { hayCajon?: boolean; hayAlgoElegido?: boolean; herramienta?: Herramienta } = {}) {
  const cambiarHerramienta = vi.fn<(h: Herramienta) => void>();
  const pedirBorrado = vi.fn();
  const alternarMedidas = vi.fn();
  const alternarCotas = vi.fn();
  const alternarDatos = vi.fn();
  return {
    hayCajon: false,
    hayAlgoElegido: false,
    herramienta: 'seleccionar' as Herramienta,
    herramientasDisponibles: ['seleccionar', 'poligono', 'linea'] as readonly Herramienta[],
    ...sobre,
    cambiarHerramienta,
    pedirBorrado,
    alternarMedidas,
    alternarCotas,
    alternarDatos,
  };
}

const teclear = (key: string, init: KeyboardEventInit = {}, destino: EventTarget = window) =>
  destino.dispatchEvent(new KeyboardEvent('keydown', { key, bubbles: true, ...init }));

describe('atajos de herramienta', () => {
  it('cada letra elige su herramienta si está disponible', () => {
    const o = opciones();
    renderHook(() => useAtajosDeHerramienta(o, []));
    teclear('p');
    teclear('L');
    teclear('r'); // rectángulo: no está en las disponibles
    expect(o.cambiarHerramienta.mock.calls).toEqual([['poligono'], ['linea']]);
  });

  it('M, C y D alternan medidas, cotas y datos', () => {
    const o = opciones();
    renderHook(() => useAtajosDeHerramienta(o, []));
    teclear('m');
    teclear('c');
    teclear('d');
    expect(o.alternarMedidas).toHaveBeenCalledTimes(1);
    expect(o.alternarCotas).toHaveBeenCalledTimes(1);
    expect(o.alternarDatos).toHaveBeenCalledTimes(1);
  });

  it('Supr pide borrar lo elegido, salvo dibujando un polígono o una línea', () => {
    const o = opciones({ hayAlgoElegido: true });
    const { unmount } = renderHook(() => useAtajosDeHerramienta(o, []));
    teclear('Delete');
    expect(o.pedirBorrado).toHaveBeenCalledTimes(1);
    unmount();
    const dibujando = opciones({ hayAlgoElegido: true, herramienta: 'poligono' });
    renderHook(() => useAtajosDeHerramienta(dibujando, []));
    teclear('Delete');
    expect(dibujando.pedirBorrado).not.toHaveBeenCalled();
  });

  it('se callan con un cajón abierto, con Ctrl y con un campo de formulario enfocado', () => {
    const cerrado = opciones({ hayCajon: true });
    const { unmount } = renderHook(() => useAtajosDeHerramienta(cerrado, []));
    teclear('p');
    expect(cerrado.cambiarHerramienta).not.toHaveBeenCalled();
    unmount();

    const o = opciones();
    renderHook(() => useAtajosDeHerramienta(o, []));
    teclear('p', { ctrlKey: true });
    const campo = document.createElement('input');
    document.body.appendChild(campo);
    teclear('p', {}, campo);
    campo.remove();
    expect(o.cambiarHerramienta).not.toHaveBeenCalled();
  });

  it('las teclas apuntan a herramientas distintas', () => {
    expect(new Set(Object.values(ATAJOS)).size).toBe(Object.keys(ATAJOS).length);
    expect(esCampoDeTexto(document.createElement('textarea'))).toBe(true);
    expect(esCampoDeTexto(document.createElement('button'))).toBe(false);
  });
});

describe('teclas de las ayudas de dibujo', () => {
  it('Mayús se recuerda mientras se mantiene y F8 y F3 alternan', () => {
    const mayus = { current: false };
    const ortogonal = vi.fn();
    const referencias = vi.fn();
    renderHook(() => useTeclasDeAyudas(mayus, ortogonal, referencias));
    teclear('Shift');
    expect(mayus.current).toBe(true);
    window.dispatchEvent(new KeyboardEvent('keyup', { key: 'Shift' }));
    expect(mayus.current).toBe(false);
    teclear('F8');
    teclear('F3');
    expect(ortogonal).toHaveBeenCalledTimes(1);
    expect(referencias).toHaveBeenCalledTimes(1);
  });
});
