import { act, renderHook } from '@testing-library/react';
import { describe, expect, it } from 'vitest';

import { MURO_NUEVO_INICIAL, modoDeColocacion, useHerramientas } from './useHerramientas';

describe('useHerramientas', () => {
  it('arranca en Seleccionar, sin nada por colocar y con el muro sin clasificar', () => {
    const { result } = renderHook(() => useHerramientas());
    expect(result.current.herramienta).toBe('seleccionar');
    expect(result.current.muroNuevo).toEqual(MURO_NUEVO_INICIAL);
    expect(result.current.muroNuevo.tipo).toBeNull();
    expect(result.current.revestimientoPorColocar).toBeNull();
    expect(result.current.elementoPorColocar).toBeNull();
    expect(result.current.zonaPorColocar).toBeNull();
    expect(result.current.modoDeColocacion).toBeNull();
  });

  it('Esc suelta el elemento por colocar y lo demás sigue como estaba', () => {
    const { result } = renderHook(() => useHerramientas());
    act(() => {
      result.current.setHerramienta('punto');
      result.current.setElementoPorColocar({ id: 'e1', clave: 'K1', tipo: 'castillo' });
      result.current.setZonaPorColocar({ tipo: 'nivel', cotaM: '3.00', rotulo: 'N+3' });
    });
    expect(result.current.modoDeColocacion).toBe('elemento');
    act(() => {
      window.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape' }));
    });
    expect(result.current.elementoPorColocar).toBeNull();
    expect(result.current.zonaPorColocar).toBeNull();
    expect(result.current.herramienta).toBe('punto');
  });

  it('una tecla que no es Esc no suelta nada', () => {
    const { result } = renderHook(() => useHerramientas());
    act(() => result.current.setElementoPorColocar({ id: 'e1', clave: 'K1', tipo: 'zapata' }));
    act(() => {
      window.dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter' }));
    });
    expect(result.current.elementoPorColocar).not.toBeNull();
  });

  it('dice qué se está colocando', () => {
    const nada = { revestimientoPorColocar: null, elementoPorColocar: null, zonaPorColocar: null };
    expect(modoDeColocacion(nada)).toBeNull();
    expect(modoDeColocacion({ ...nada, zonaPorColocar: { tipo: 'bajada', rellenoId: 'r' } })).toBe('zona');
    expect(modoDeColocacion({ ...nada, elementoPorColocar: { id: 'e', clave: 'K', tipo: 'lineal' } })).toBe('elemento');
  });
});
