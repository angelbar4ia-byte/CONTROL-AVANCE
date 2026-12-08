import { describe, expect, it } from 'vitest';

import { TIPOS_DE_VANO, claveSiguiente, llevaAntepecho, vanoPorDefecto } from './vanos';

describe('vanos de la fase 2.6', () => {
  it('el ventanal y la ventana llevan antepecho; el cancel de acceso no', () => {
    expect(llevaAntepecho('ventana')).toBe(true);
    expect(llevaAntepecho('ventanal')).toBe(true);
    expect(llevaAntepecho('cancel_acceso')).toBe(false);
    expect(llevaAntepecho('puerta')).toBe(false);
  });

  it('el cancel de acceso sale del piso y nace con la altura de la cadena intermedia (2.30 m)', () => {
    const d = vanoPorDefecto('cancel_acceso');
    expect(d.alto).toBe(2.3);
    expect(d.antepecho).toBe(0);
    expect(TIPOS_DE_VANO.cancel_acceso.llegaAlPiso).toBe(true);
  });

  it('el ventanal es un vano grande que no llega al piso', () => {
    const d = vanoPorDefecto('ventanal');
    expect(d.ancho).toBeGreaterThan(2);
    expect(d.antepecho).toBeGreaterThan(0);
    expect(TIPOS_DE_VANO.ventanal.llegaAlPiso).toBe(false);
  });

  it('las claves siguen su prefijo: VT-01, VT-02… y CA-01…', () => {
    expect(claveSiguiente('ventanal', ['VT-01'])).toBe('VT-02');
    expect(claveSiguiente('cancel_acceso', [])).toBe('CA-01');
  });
});
