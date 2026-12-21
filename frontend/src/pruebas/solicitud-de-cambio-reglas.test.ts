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
 *  5. **Autorización parcial (S2.5):** Control decide cada línea; rechazar pide su
 *     motivo y autorizar lo fuera de catálogo pide el precio que fija Control; el
 *     estatus de la solicitud sale de las líneas; «Ver en el plano» lleva a la
 *     solicitud y a la línea.
 */

import { describe, expect, it } from 'vitest';

import {
  autorizacionCompleta,
  CAUSAS,
  cuerpoDeDecisiones,
  DECISION_INICIAL,
  decisionCompleta,
  direccionDelPlano,
  direccionParaCuantificarAmpliacion,
  estatusResultante,
  etiquetaCausa,
  etiquetaEstatusDeLinea,
  etiquetaEstatusSolicitud,
  etiquetaTipoDeLinea,
  lineaCompleta,
  lineaParaEnviar,
  lineaVacia,
  pideElPrecio,
  puedeResolverSolicitud,
  puedeSolicitar,
  solicitudCompleta,
  tonoEstatusDeLinea,
  tonoEstatusSolicitud,
  type DecisionForm,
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


describe('autorización parcial: Control decide cada línea', () => {
  const fuera = { id: 'l1', tipo: 'fuera_catalogo', concepto_id: null };
  const extra = { id: 'l2', tipo: 'extra_catalogo', concepto_id: null };
  const alta = { id: 'l3', tipo: 'alta_catalogo', concepto_id: 'c1' };
  const decide = (cambios: Partial<DecisionForm>): DecisionForm => ({ ...DECISION_INICIAL, ...cambios });

  it('el precio lo fija Control en lo fuera de catálogo y en una sustitución sin concepto', () => {
    expect(pideElPrecio(fuera)).toBe(true);
    expect(pideElPrecio({ tipo: 'sustitucion', concepto_id: null })).toBe(true);
    expect(pideElPrecio({ tipo: 'sustitucion', concepto_id: 'c1' })).toBe(false);
    expect(pideElPrecio(extra)).toBe(false);
    expect(pideElPrecio(alta)).toBe(false);
  });

  it('autorizar lo fuera de catálogo sin precio, o con precio en cero, no se envía', () => {
    expect(decisionCompleta(fuera, decide({}))).toBe(false);
    expect(decisionCompleta(fuera, decide({ precio: '0' }))).toBe(false);
    expect(decisionCompleta(fuera, decide({ precio: '410.50' }))).toBe(true);
    // Lo del catálogo ya trae su precio: el de Control es opcional, pero no negativo.
    expect(decisionCompleta(extra, decide({}))).toBe(true);
    expect(decisionCompleta(alta, decide({ precio: '-3' }))).toBe(false);
  });

  it('rechazar una línea pide su motivo', () => {
    expect(decisionCompleta(extra, decide({ autorizada: false }))).toBe(false);
    expect(decisionCompleta(extra, decide({ autorizada: false, nota: '  ' }))).toBe(false);
    expect(decisionCompleta(extra, decide({ autorizada: false, nota: 'Ya estaba en el contrato' }))).toBe(true);
  });

  it('el estatus de la solicitud sale de las líneas', () => {
    expect(estatusResultante([decide({}), decide({})])).toBe('autorizada');
    expect(estatusResultante([decide({ autorizada: false }), decide({ autorizada: false })])).toBe('rechazada');
    expect(estatusResultante([decide({}), decide({ autorizada: false })])).toBe('parcial');
  });

  it('el cuerpo trae una decisión por línea: motivo solo al rechazar, precio solo al autorizar', () => {
    const cuerpo = cuerpoDeDecisiones([fuera, extra], {
      l1: decide({ precio: ' 410.50 ' }),
      l2: decide({ autorizada: false, nota: ' No procede ', precio: '99' }),
    });
    expect(cuerpo).toEqual([
      { linea_id: 'l1', autorizada: true, nota: null, precio_unitario: '410.50' },
      { linea_id: 'l2', autorizada: false, nota: 'No procede', precio_unitario: null },
    ]);
    // Sin tocar nada, todo se autoriza (lo de S1).
    expect(cuerpoDeDecisiones([extra], {})).toEqual([
      { linea_id: 'l2', autorizada: true, nota: null, precio_unitario: null },
    ]);
  });

  it('el estatus parcial y el de cada línea tienen su etiqueta y su tono', () => {
    expect(etiquetaEstatusSolicitud('parcial')).toBe('Parcial');
    expect(tonoEstatusSolicitud('parcial')).toBe('info');
    expect(etiquetaEstatusDeLinea('rechazada')).toBe('Rechazada');
    expect(tonoEstatusDeLinea('autorizada')).toBe('ok');
    expect(tonoEstatusDeLinea('rechazada')).toBe('danger');
  });

  it('«Ver en el plano» abre el Cuantificador en la obra, el plano, la solicitud y la línea', () => {
    expect(direccionDelPlano('o1', 'p1', 's1', 'l1')).toBe('/cuantificador?obra=o1&plano=p1&solicitud=s1&linea=l1');
  });
  it('ampliación: pide nombre, m² y justificación; la etapa pide además el nivel', () => {
    const base = { ...lineaVacia('ampliacion'), cantidad: '60', justificacion: 'Lo pidió el cliente' };
    expect(lineaCompleta(base)).toBe(false);
    expect(lineaCompleta({ ...base, descripcion: 'Nivel 3' })).toBe(true);
    const etapa = { ...base, descripcion: 'Cochera', ampliacionTipo: 'etapa' as const };
    expect(lineaCompleta(etapa)).toBe(false);
    expect(lineaCompleta({ ...etapa, ampliacionNivelId: 'n1' })).toBe(true);
  });

  it('ampliación: el cuerpo lleva el tipo y el nivel solo si es etapa, y Control no fija precio', () => {
    const nivel = { ...lineaVacia('ampliacion'), cantidad: '60', descripcion: ' Nivel 3 ', justificacion: 'x' };
    expect(lineaParaEnviar(nivel)).toMatchObject({
      tipo: 'ampliacion',
      descripcion: 'Nivel 3',
      ampliacion_tipo: 'nivel',
      ampliacion_nivel_id: null,
      actividad_id: null,
      unidad_id: null,
    });
    const etapa = { ...nivel, ampliacionTipo: 'etapa' as const, ampliacionNivelId: 'n1' };
    expect(lineaParaEnviar(etapa)).toMatchObject({ ampliacion_tipo: 'etapa', ampliacion_nivel_id: 'n1' });
    expect(lineaParaEnviar(lineaVacia())).toMatchObject({ ampliacion_tipo: null, ampliacion_nivel_id: null });
    expect(pideElPrecio({ tipo: 'ampliacion' })).toBe(false);
    expect(etiquetaTipoDeLinea('ampliacion')).toMatch(/Ampliación/);
  });

  it('«Ir a cuantificar» abre el Cuantificador en la obra', () => {
    expect(direccionParaCuantificarAmpliacion('o1')).toBe('/cuantificador?obra=o1');
  });
});
