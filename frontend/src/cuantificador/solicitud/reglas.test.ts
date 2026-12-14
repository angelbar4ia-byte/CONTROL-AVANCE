import { describe, expect, it } from 'vitest';

import {
  OBJETIVO_VACIO,
  alturaTecleada,
  faltaParaEnviar,
  faltaParaMarcar,
  factorDeLaMarca,
  herramientasEnSolicitud,
  medidaDeLaMarca,
  motivoDeLaFigura,
  objetivoCompleto,
  peticionDeMarca,
  puedeMarcarEnSolicitud,
  tipoDeLoPedido,
} from './reglas';

describe('modo Solicitud: quién marca', () => {
  it('solo el residente', () => {
    expect(puedeMarcarEnSolicitud('residente')).toBe(true);
    for (const rol of ['supervisor', 'control_obra', 'super_intendente', 'costos', null, undefined]) {
      expect(puedeMarcarEnSolicitud(rol)).toBe(false);
    }
  });
});

describe('el objetivo de la marca', () => {
  it('cada tipo pide lo suyo y nadie inventa claves', () => {
    expect(objetivoCompleto(OBJETIVO_VACIO)).toBe(false);
    expect(objetivoCompleto({ ...OBJETIVO_VACIO, actividadId: 'a' })).toBe(true);
    expect(objetivoCompleto({ ...OBJETIVO_VACIO, tipo: 'alta_catalogo' })).toBe(false);
    expect(objetivoCompleto({ ...OBJETIVO_VACIO, tipo: 'alta_catalogo', conceptoId: 'c' })).toBe(true);
    const fuera = { ...OBJETIVO_VACIO, tipo: 'fuera_catalogo' as const };
    expect(objetivoCompleto(fuera)).toBe(false);
    expect(objetivoCompleto({ ...fuera, descripcion: 'Registro' })).toBe(false);
    expect(objetivoCompleto({ ...fuera, descripcion: '   ', unidadId: 'u' })).toBe(false);
    expect(objetivoCompleto({ ...fuera, descripcion: 'Registro', unidadId: 'u' })).toBe(true);
  });

  it('dice qué falta, en claro', () => {
    expect(faltaParaMarcar(OBJETIVO_VACIO)).toContain('actividad');
    expect(faltaParaMarcar({ ...OBJETIVO_VACIO, tipo: 'fuera_catalogo' })).toContain('Describe');
    expect(faltaParaMarcar({ ...OBJETIVO_VACIO, tipo: 'fuera_catalogo', descripcion: 'x' })).toContain('unidad');
    expect(faltaParaMarcar({ ...OBJETIVO_VACIO, actividadId: 'a' })).toBeNull();
  });
});

describe('la medida de la marca', () => {
  it('un concepto en m² se marca con un polígono (área) o con una línea (largo × altura)', () => {
    const area = tipoDeLoPedido('m2');
    expect(medidaDeLaMarca(area, 'poligono')).toBe('area');
    expect(medidaDeLaMarca(area, 'linea')).toBe('longitud');
    expect(medidaDeLaMarca(area, 'punto')).toBeNull();
    expect(factorDeLaMarca(area, 'linea', 'longitud', 2.5)).toBe(2.5);
    expect(factorDeLaMarca(area, 'poligono', 'area', 2.5)).toBe(1);
  });

  it('un concepto lineal se marca con una línea; uno por piezas, con un punto', () => {
    expect(medidaDeLaMarca(tipoDeLoPedido('ml'), 'linea')).toBe('longitud');
    expect(factorDeLaMarca(tipoDeLoPedido('ml'), 'linea', 'longitud', 3)).toBe(1);
    expect(medidaDeLaMarca(tipoDeLoPedido('pza'), 'punto')).toBe('conteo');
    expect(medidaDeLaMarca(tipoDeLoPedido('pza'), 'poligono')).toBeNull();
  });

  it('una unidad que no se reconoce admite lo natural de cada figura', () => {
    expect(tipoDeLoPedido('rollo')).toBeNull();
    expect(medidaDeLaMarca(null, 'poligono')).toBe('area');
    expect(medidaDeLaMarca(null, 'linea')).toBe('longitud');
    expect(medidaDeLaMarca(null, 'punto')).toBe('conteo');
  });

  it('dice por qué una figura no sirve', () => {
    expect(motivoDeLaFigura(tipoDeLoPedido('pza'), 'poligono')).toContain('Punto');
    expect(motivoDeLaFigura(tipoDeLoPedido('m2'), 'punto')).toContain('área');
    expect(motivoDeLaFigura(tipoDeLoPedido('m2'), 'poligono')).toBeNull();
  });

  it('la altura tecleada acepta coma y rechaza lo que no vale', () => {
    expect(alturaTecleada('2,5')).toBe(2.5);
    expect(alturaTecleada(' 3 ')).toBe(3);
    expect(alturaTecleada('0')).toBeNull();
    expect(alturaTecleada('abc')).toBeNull();
    expect(alturaTecleada('')).toBeNull();
  });
});

describe('la petición de una marca', () => {
  it('arma el cuerpo con el objetivo de su tipo y la figura en WKT', () => {
    const cuerpo = peticionDeMarca({
      objetivo: { ...OBJETIVO_VACIO, actividadId: 'act-1' },
      herramienta: 'poligono',
      puntos: [[0, 0], [10, 0], [10, 4], [0, 4]],
      medida: 'area',
      factor: 1,
    });
    expect(cuerpo.objetivo).toEqual({ tipo: 'extra_catalogo', actividad_id: 'act-1' });
    expect(cuerpo.geometria_wkt).toMatch(/^POLYGON/);
    expect(cuerpo.medida).toBe('area');
    expect(cuerpo.factor).toBe('1');
  });

  it('lo fuera de catálogo viaja con descripción limpia y unidad, sin clave', () => {
    const cuerpo = peticionDeMarca({
      objetivo: { ...OBJETIVO_VACIO, tipo: 'fuera_catalogo', descripcion: ' Registro pluvial ', unidadId: 'u-pza' },
      herramienta: 'punto',
      puntos: [[5, 5]],
      medida: 'conteo',
      factor: 1,
    });
    expect(cuerpo.objetivo).toEqual({ tipo: 'fuera_catalogo', descripcion: 'Registro pluvial', unidad_id: 'u-pza' });
  });
});

describe('modo Solicitud: qué herramientas', () => {
  it('ofrece el trazo simple y ninguna que cambie los trazos del proyecto', () => {
    const todas = ['seleccionar', 'mano', 'zoom', 'poligono', 'linea', 'punto', 'mover', 'borrar', 'hueco', 'copiar', 'conteo_auto', 'nota', 'enlace', 'escala', 'muro', 'vano', 'cancel_bano', 'domo'];
    expect(herramientasEnSolicitud(todas)).toEqual(['seleccionar', 'mano', 'zoom', 'poligono', 'linea', 'punto']);
  });
});

describe('enviar', () => {
  const linea = { justificacion: 'Falta el eje 3', descripcion: 'Muro' };
  it('pide marcas, motivo y la justificación de cada línea', () => {
    expect(faltaParaEnviar('x', [])).toContain('Marca algo');
    expect(faltaParaEnviar('  ', [linea])).toContain('por qué hace falta');
    expect(faltaParaEnviar('x', [{ ...linea, justificacion: ' ' }])).toContain('«Muro»');
    expect(faltaParaEnviar('x', [linea])).toBeNull();
  });
});
