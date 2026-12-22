import { describe, expect, it } from 'vitest';

import { avisoDeAutorizacion, sePuedeTrazar, textoDeOpcion, versionParaTrazar } from './autorizacionDelArtefacto';

const base = { id: 'v3', version: 3, nombre: 'Confinado K-2', validacion: 'validada', clave: 'ART-1' };

describe('qué artefacto se puede trazar', () => {
  it('validado y con clave definitiva se traza', () => {
    expect(sePuedeTrazar(base)).toBe(true);
    expect(avisoDeAutorizacion(base)).toBeNull();
    expect(textoDeOpcion(base)).toBe('Confinado K-2 · v3');
  });
  it('por validar o sin clave no se traza y dice qué falta', () => {
    expect(sePuedeTrazar({ ...base, validacion: 'por_validar', clave: null })).toBe(false);
    expect(avisoDeAutorizacion({ ...base, validacion: 'por_validar', clave: null })).toBe('Falta que Control de obra lo valide y le ponga clave.');
    expect(avisoDeAutorizacion({ ...base, validacion: 'por_validar' })).toBe('Falta que Control de obra lo valide.');
    expect(avisoDeAutorizacion({ ...base, clave: null })).toBe('Falta que Control de obra le ponga clave.');
    expect(textoDeOpcion({ ...base, clave: null })).toBe('Confinado K-2 · v3 (sin autorizar)');
  });
  it('con la vigente en revisión se traza con la última autorizada y lo dice', () => {
    const p = {
      ...base,
      validacion: 'por_validar',
      autorizacion: { autorizado: true, se_traza_con_id: 'v2', se_traza_con_version: 2, en_revision: true, aviso: 'Se traza con la v2; la v3 está en revisión.' },
    };
    expect(sePuedeTrazar(p)).toBe(true);
    expect(versionParaTrazar(p)).toEqual({ id: 'v2', version: 2 });
    expect(avisoDeAutorizacion(p)).toBe('Se traza con la v2; la v3 está en revisión.');
    expect(textoDeOpcion(p)).toBe('Confinado K-2 · v2');
  });
});
