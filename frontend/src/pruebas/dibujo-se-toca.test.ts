import { describe, expect, it } from 'vitest';

import { esperaLaPrimera } from '../cuantificador/dibujo/espera';
import { piezaEnPunto, type Punto } from '../cuantificador/geometria';

const cuadro = (x: number, y: number, lado: number): Punto[] => [[x, y], [x + lado, y], [x + lado, y + lado], [x, y + lado]];

describe('lo que se ve se toca', () => {
  const huellas = new Map([['grande', cuadro(0, 0, 100)], ['chica', cuadro(40, 40, 20)]]);
  const puntos = [{ trazoId: 'salida', punto: [50, 50] as Punto }, { trazoId: 'otra', punto: [56, 50] as Punto }];

  it('primero el punto de un artefacto a la mano, el más cercano', () => {
    expect(piezaEnPunto([51, 50], puntos, huellas, 8)).toBe('salida');
    expect(piezaEnPunto([55, 50], puntos, huellas, 8)).toBe('otra');
  });
  it('luego la huella que lo contiene, la más chica si hay dos', () => {
    expect(piezaEnPunto([42, 42], puntos, huellas, 8)).toBe('chica');
    expect(piezaEnPunto([5, 90], puntos, huellas, 8)).toBe('grande');
  });
  it('fuera de todo no hay pieza', () => {
    expect(piezaEnPunto([300, 300], puntos, huellas, 8)).toBeNull();
  });
});

describe('el dibujo espera solo la primera respuesta', () => {
  it('no espera los reintentos', () => {
    expect(esperaLaPrimera({ isLoading: true, failureCount: 0 })).toBe(true);
    expect(esperaLaPrimera({ isLoading: true, failureCount: 1 })).toBe(false);
    expect(esperaLaPrimera({ isLoading: false, failureCount: 0 })).toBe(false);
  });
});
