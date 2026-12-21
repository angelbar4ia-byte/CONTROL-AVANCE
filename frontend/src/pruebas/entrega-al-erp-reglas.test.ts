/**
 * La entrega al ERP externo en pantalla (S6, D-660).
 *
 * Lo que fijan:
 *
 *  1. **Entregan Control de obra y Costos**; nadie más ve la sección.
 *  2. Los filtros vacíos no se mandan y un rango al revés no es válido.
 *  3. **Lo ya entregado pide confirmación** antes de volver a salir; sin nada por entregar no se genera.
 *  4. Los textos de la bitácora (filtros, huella, formatos) y «quién paga» (D-559).
 */

import { describe, expect, it } from 'vitest';

import {
  avisoDeReexportacion,
  etiquetaQuienPaga,
  etiquetaTipoDeEntrega,
  FILTROS_INICIALES,
  hashCorto,
  nombreDeFormato,
  paramsDeFiltros,
  pideConfirmarReexportacion,
  puedeEntregar,
  puedeGenerar,
  rangoValido,
  resumenDeFiltros,
} from '@/solicitud-de-cambio/entregaAlErp';

describe('quién entrega', () => {
  it('Control de obra, Costos y el Super intendente', () => {
    expect(puedeEntregar('control_obra')).toBe(true);
    expect(puedeEntregar('costos')).toBe(true);
    expect(puedeEntregar('super_intendente')).toBe(true);
    for (const rol of ['residente', 'supervisor'] as const) {
      expect(puedeEntregar(rol)).toBe(false);
    }
  });
});

describe('filtros', () => {
  it('sin filtros se pide solo lo no entregado y no se mandan fechas ni tipos vacíos', () => {
    expect(paramsDeFiltros(FILTROS_INICIALES)).toEqual({
      desde: undefined,
      hasta: undefined,
      tipos: undefined,
      solo_no_exportado: true,
    });
  });

  it('manda lo que se eligió', () => {
    expect(
      paramsDeFiltros({ desde: '2026-12-01', hasta: '2026-12-31', tipos: ['fuera_catalogo'], soloNoExportado: false }),
    ).toEqual({ desde: '2026-12-01', hasta: '2026-12-31', tipos: ['fuera_catalogo'], solo_no_exportado: false });
  });

  it('un rango al revés no es válido', () => {
    expect(rangoValido({ ...FILTROS_INICIALES, desde: '2026-12-31', hasta: '2026-12-01' })).toBe(false);
    expect(rangoValido({ ...FILTROS_INICIALES, desde: '2026-12-01' })).toBe(true);
    expect(rangoValido({ ...FILTROS_INICIALES, desde: '2026-12-01', hasta: '2026-12-01' })).toBe(true);
  });
});

describe('generar', () => {
  const nuevas = { total: 4, nuevas: 4, ya_exportadas: 0 };
  const mezcla = { total: 4, nuevas: 1, ya_exportadas: 3 };

  it('lo nuevo se genera sin confirmar', () => {
    expect(pideConfirmarReexportacion(nuevas)).toBe(false);
    expect(puedeGenerar(nuevas, FILTROS_INICIALES, false)).toBe(true);
  });

  it('lo ya entregado pide confirmación', () => {
    expect(pideConfirmarReexportacion(mezcla)).toBe(true);
    expect(puedeGenerar(mezcla, FILTROS_INICIALES, false)).toBe(false);
    expect(puedeGenerar(mezcla, FILTROS_INICIALES, true)).toBe(true);
  });

  it('sin vista, sin líneas o con el rango al revés no se genera', () => {
    expect(puedeGenerar(undefined, FILTROS_INICIALES, true)).toBe(false);
    expect(puedeGenerar({ total: 0, nuevas: 0, ya_exportadas: 0 }, FILTROS_INICIALES, true)).toBe(false);
    expect(puedeGenerar(nuevas, { ...FILTROS_INICIALES, desde: '2026-12-31', hasta: '2026-12-01' }, true)).toBe(false);
  });

  it('el aviso dice cuántas ya salieron', () => {
    expect(avisoDeReexportacion(mezcla)).toBe('3 de 4 líneas ya se entregaron antes.');
    expect(avisoDeReexportacion({ total: 2, nuevas: 0, ya_exportadas: 2 })).toBe('Las 2 líneas ya se entregaron antes.');
  });
});

describe('textos', () => {
  it('quién paga sigue D-559', () => {
    expect(etiquetaQuienPaga('contratista')).toBe('El contratista');
    expect(etiquetaQuienPaga('empresa')).toBe('La empresa');
    expect(etiquetaQuienPaga('cliente')).toBe('El cliente');
    expect(etiquetaQuienPaga('')).toBe('—');
    expect(etiquetaQuienPaga('otro')).toBe('otro');
  });

  it('tipos, formatos y huella', () => {
    expect(etiquetaTipoDeEntrega('fuera_catalogo')).toBe('Fuera de catálogo');
    expect(etiquetaTipoDeEntrega('ampliacion')).toBe('ampliacion');
    expect(nombreDeFormato('xlsx')).toBe('Excel');
    expect(nombreDeFormato('csv')).toBe('CSV');
    expect(hashCorto('a'.repeat(64))).toBe('aaaaaaaaaaaa');
  });

  it('los filtros de la bitácora se leen en una línea', () => {
    expect(resumenDeFiltros({ desde: '2026-12-01', hasta: null, tipos: ['sustitucion'], solo_no_exportado: true })).toBe(
      '2026-12-01 a … · Sustitución · solo lo no entregado',
    );
    expect(resumenDeFiltros({ desde: null, hasta: null, tipos: [], solo_no_exportado: false })).toBe(
      'incluye lo ya entregado',
    );
  });
});
