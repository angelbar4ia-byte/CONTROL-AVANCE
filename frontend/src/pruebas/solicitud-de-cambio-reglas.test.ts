/**
 * La solicitud de cambio (SOV de obra) en pantalla (D-557 a D-559, D-660).
 *
 * Lo que fijan:
 *
 *  1. **Solo el residente solicita; solo Control de obra y el Super
 *     intendente resuelven.**
 *  2. **Cada tipo de renglón pide lo suyo**, y todos su justificación. Lo fuera
 *     de catálogo se pide con descripción y unidad: no se inventan claves.
 *  3. **Autorizar pide causa, impacto y orden de cambio.**
 *  4. Las nueve causas están todas, con su etiqueta en español.
 */

import { describe, expect, it } from 'vitest';

import {
  autorizacionCompleta,
  CAUSAS,
  etiquetaCausa,
  etiquetaEstatusSolicitud,
  etiquetaTipoDeLinea,
  lineaCompleta,
  lineaParaEnviar,
  lineaVacia,
  puedeResolverSolicitud,
  puedeSolicitar,
  solicitudCompleta,
  tonoEstatusSolicitud,
  type FormularioLinea,
} from '@/solicitud-de-cambio/reglas';

const con = (cambios: Partial<FormularioLinea>): FormularioLinea => ({
  ...lineaVacia(),
  cantidad: '5',
  justificacion: 'Falta el eje 3',
  ...cambios,
});

describe('quién solicita y quién resuelve', () => {
  it('solo el residente solicita', () => {
    expect(puedeSolicitar('residente')).toBe(true);
    for (const rol of ['supervisor', 'control_obra', 'super_intendente', 'costos'] as const) {
      expect(puedeSolicitar(rol)).toBe(false);
    }
  });

  it('Control de obra y el Super intendente resuelven; el residente no, ni lo suyo', () => {
    expect(puedeResolverSolicitud('control_obra')).toBe(true);
    expect(puedeResolverSolicitud('super_intendente')).toBe(true);
    expect(puedeResolverSolicitud('residente')).toBe(false);
    expect(puedeResolverSolicitud('supervisor')).toBe(false);
  });
});

describe('cada renglón pide lo suyo', () => {
  it('más cantidad pide la actividad', () => {
    expect(lineaCompleta(con({ tipo: 'extra_catalogo' }))).toBe(false);
    expect(lineaCompleta(con({ tipo: 'extra_catalogo', actividadId: 'a1' }))).toBe(true);
  });

  it('traer del catálogo pide el concepto', () => {
    expect(lineaCompleta(con({ tipo: 'alta_catalogo' }))).toBe(false);
    expect(lineaCompleta(con({ tipo: 'alta_catalogo', conceptoId: 'c1' }))).toBe(true);
  });

  it('lo fuera de catálogo pide descripción y unidad, y no precio', () => {
    expect(lineaCompleta(con({ tipo: 'fuera_catalogo', descripcion: 'Demoler muro' }))).toBe(false);
    expect(lineaCompleta(con({ tipo: 'fuera_catalogo', unidadId: 'u1' }))).toBe(false);
    expect(
      lineaCompleta(con({ tipo: 'fuera_catalogo', descripcion: 'Demoler muro', unidadId: 'u1' })),
    ).toBe(true);
  });

  it('una sustitución dice a quién reemplaza y con qué', () => {
    expect(lineaCompleta(con({ tipo: 'sustitucion', descripcion: 'Muro de block' }))).toBe(false);
    expect(lineaCompleta(con({ tipo: 'sustitucion', sustituyeA: 'a1' }))).toBe(false);
    expect(
      lineaCompleta(con({ tipo: 'sustitucion', sustituyeA: 'a1', descripcion: 'Muro de block' })),
    ).toBe(true);
    expect(lineaCompleta(con({ tipo: 'sustitucion', sustituyeA: 'a1', conceptoId: 'c1' }))).toBe(true);
  });

  it('la cantidad es positiva y la justificación no queda vacía', () => {
    const base = { tipo: 'extra_catalogo', actividadId: 'a1' } as const;
    expect(lineaCompleta(con({ ...base, cantidad: '0' }))).toBe(false);
    expect(lineaCompleta(con({ ...base, cantidad: '' }))).toBe(false);
    expect(lineaCompleta(con({ ...base, cantidad: '-3' }))).toBe(false);
    expect(lineaCompleta(con({ ...base, justificacion: '  ' }))).toBe(false);
  });

  it('la solicitud pide motivo y al menos una línea, todas completas', () => {
    const ok = con({ actividadId: 'a1' });
    expect(solicitudCompleta('', [ok])).toBe(false);
    expect(solicitudCompleta('Cambios', [])).toBe(false);
    expect(solicitudCompleta('Cambios', [ok, con({})])).toBe(false);
    expect(solicitudCompleta('Cambios', [ok])).toBe(true);
  });
});

describe('lo que se manda al servidor', () => {
  it('solo viaja lo que corresponde al tipo', () => {
    const fuera = lineaParaEnviar(
      con({ tipo: 'fuera_catalogo', descripcion: ' Demoler muro ', unidadId: 'u1', actividadId: 'sobra' }),
    );
    expect(fuera.actividad_id).toBeNull();
    expect(fuera.descripcion).toBe('Demoler muro');
    expect(fuera.unidad_id).toBe('u1');
    expect(fuera.concepto_id).toBeNull();

    const extra = lineaParaEnviar(con({ tipo: 'extra_catalogo', actividadId: 'a1', descripcion: 'sobra' }));
    expect(extra.actividad_id).toBe('a1');
    expect(extra.descripcion).toBeNull();
    expect(extra.adjunto_url).toBeNull();
  });
});

describe('autorizar', () => {
  it('pide causa, impacto y orden de cambio', () => {
    const ok = { causa: 'omision_de_proyecto', impacto: 'Sube 18 mil', orden: 'OC-1' };
    expect(autorizacionCompleta(ok)).toBe(true);
    expect(autorizacionCompleta({ ...ok, causa: '' })).toBe(false);
    expect(autorizacionCompleta({ ...ok, impacto: ' ' })).toBe(false);
    expect(autorizacionCompleta({ ...ok, orden: '' })).toBe(false);
  });
});

describe('las etiquetas', () => {
  it('las nueve causas están y tienen etiqueta propia', () => {
    expect(CAUSAS).toHaveLength(9);
    expect(new Set(CAUSAS.map((c) => c.valor)).size).toBe(9);
    expect(etiquetaCausa('mejora_de_proyecto')).toBe('Mejora de proyecto');
    expect(etiquetaCausa(null)).toBe('—');
    expect(etiquetaCausa('rara')).toBe('rara');
  });

  it('los estatus tienen tono y texto claro', () => {
    expect(tonoEstatusSolicitud('solicitada')).toBe('warn');
    expect(tonoEstatusSolicitud('autorizada')).toBe('ok');
    expect(tonoEstatusSolicitud('rechazada')).toBe('danger');
    expect(tonoEstatusSolicitud('rara')).toBe('outline');
    expect(etiquetaEstatusSolicitud('solicitada')).toBe('Por resolver');
  });

  it('los cuatro tipos de renglón se leen en español', () => {
    expect(etiquetaTipoDeLinea('fuera_catalogo')).toBe('Trabajo fuera de catálogo');
    expect(etiquetaTipoDeLinea('extra_catalogo')).toBe('Más cantidad de algo que ya está');
  });
});
