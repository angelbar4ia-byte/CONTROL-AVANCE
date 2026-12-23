import { describe, expect, it } from 'vitest';

import {
  alturaTecleada,
  avisoDeMuros,
  candidatosDeArranque,
  hojasParaElNivel,
  nivelActivo,
  nivelesDeLaPlanta,
  partesDeLaEtiqueta,
  peticionDeAlta,
  textoDelArranque,
  tituloDeCotas,
  nombreDeLaPlanta,
  arranqueInferido,
  dosDecimales,
  nivelDeAbajoSinAlta,
  textoDeMetros,
} from './nivelesDePisoATecho';
import type { NivelDePisoATecho, PlantaDeLaObra } from './tiposDeNiveles';

function nivel(parcial: Partial<NivelDePisoATecho> & { numero: number }): NivelDePisoATecho {
  return {
    id: `n${parcial.numero}`,
    planta_id: 'pb',
    planta_clave: 'PB',
    planta_tipo: 'planta',
    nombre: `Nivel ${parcial.numero}`,
    etiqueta: `${parcial.numero} PB +3.00`,
    altura_m: '3.000',
    espesor_m: '0.250',
    piso_m: '0.000',
    techo_m: '3.000',
    arranca_en: [],
    arranque_elegido: false,
    arranque_pendiente: false,
    nodo_id: null,
    partida: null,
    partida_sugerida_id: null,
    plano_id: null,
    hoja: null,
    uso_de_losa: 'entrepiso',
    de_alta: true,
    ajusta_piso: false,
    ajusta_altura: false,
    n_muros: 0,
    n_poligonos: 0,
    faltas: [],
    falta_partida: false,
    falta_altura: false,
    ...parcial,
  };
}

const PLANTAS: PlantaDeLaObra[] = [
  { id: 'cim', clave: 'CIM', clave_corta: 'CIM', descripcion: 'Cimentación', tipo: 'cimentacion', numero_de_nivel: 0, altura_libre_m: null },
  { id: 'pb', clave: 'PB', clave_corta: 'PB', descripcion: 'Planta baja', tipo: 'planta', numero_de_nivel: 1, altura_libre_m: '3.000' },
  { id: 'pa', clave: 'PA', clave_corta: 'PA', descripcion: 'Planta alta', tipo: 'planta', numero_de_nivel: 2, altura_libre_m: null },
];

describe('nivel activo', () => {
  const niveles = [nivel({ numero: 1 }), nivel({ numero: 2 }), nivel({ numero: 3, planta_id: 'pa', planta_clave: 'PA' })];

  it('conserva el nivel elegido si es de la planta de la hoja', () => {
    expect(nivelActivo(niveles, 'pb', 'n2')?.numero).toBe(2);
  });

  it('con varios niveles y ninguno elegido no adivina', () => {
    expect(nivelActivo(niveles, 'pb', null)).toBeNull();
  });

  it('una planta con un solo nivel lo toma', () => {
    expect(nivelActivo(niveles, 'pa', null)?.numero).toBe(3);
  });

  it('un nivel elegido de otra planta no vale al cambiar de planta', () => {
    expect(nivelActivo(niveles, 'pa', 'n1')?.numero).toBe(3);
  });

  it('una planta sin niveles dados de alta no tiene nivel', () => {
    expect(nivelesDeLaPlanta([nivel({ numero: 1, id: null })], 'pb')).toHaveLength(0);
  });
});

describe('textos', () => {
  it('dice los metros con dos decimales', () => {
    expect(textoDeMetros('4.200')).toBe('4.20 m');
    expect(textoDeMetros(null)).toBe('sin dato');
  });

  it('parte la etiqueta en número y resto', () => {
    expect(partesDeLaEtiqueta('1 PB +3.00')).toEqual({ numero: '1', resto: 'PB +3.00' });
  });

  it('dice dónde arranca y si es una inferencia', () => {
    expect(textoDelArranque(nivel({ numero: 3, arranca_en: [{ id: 'n1', numero: 1, etiqueta: '1 PB' }] }))).toBe('Arranca sobre nivel 1');
    expect(textoDelArranque(nivel({ numero: 3, arranque_pendiente: true }))).toBe('Elige sobre cuál');
  });

  it('dice cuál es el arranque inferido, uno o varios', () => {
    expect(arranqueInferido({ arranca_en: [{ id: 'a', numero: 0, etiqueta: '0 CIM' }] })).toBe('Nivel 0');
    expect(
      arranqueInferido({
        arranca_en: [
          { id: 'a', numero: 3, etiqueta: '3' },
          { id: 'b', numero: 4, etiqueta: '4' },
        ],
      }),
    ).toBe('Niveles 3 y 4');
    expect(arranqueInferido({ arranca_en: [] })).toBeNull();
  });

  it('si abajo hay una planta sin niveles dados de alta, lo dice en vez de «no hay un nivel abajo»', () => {
    const abajo = nivel({ numero: 0, id: null, planta_id: 'cim', planta_tipo: 'cimentacion' });
    const arriba = nivel({ numero: 1, arranca_en: [] });
    expect(nivelDeAbajoSinAlta([abajo, arriba], arriba)).toBe(abajo);
    expect(textoDelArranque(arriba, [abajo, arriba])).toBe('Falta dar de alta el nivel 0');
    expect(textoDelArranque(arriba, [arriba])).toBe('No hay un nivel abajo');
  });

  it('con un código de catálogo (NIV-00002) las cotas se titulan con la descripción', () => {
    expect(tituloDeCotas('NIV-00002', 'PLANTA BAJA')).toBe('Cotas de Planta baja');
    expect(tituloDeCotas('PB', 'Planta baja')).toBe('Cotas de la planta PB');
    expect(nombreDeLaPlanta({ clave: 'NIV-00002', clave_corta: 'PB', descripcion: 'PLANTA BAJA' })).toBe('PB · PLANTA BAJA');
  });

  it('la altura siempre lleva dos decimales', () => {
    expect(dosDecimales('4.2')).toBe('4.20');
    expect(dosDecimales('3.000')).toBe('3.00');
    expect(dosDecimales(null)).toBe('');
  });

  it('una planta del catálogo se manda como tal y no exige altura', () => {
    const r = peticionDeAlta({ plantaId: 'catalogo:c1', planoId: '', arrancaEnId: '', altura: '', nodoId: '', nombre: '' }, null);
    expect(r).toEqual({ ok: true, datos: { nivel_catalogo_id: 'c1', plano_id: null, altura_libre_m: null, arranca_en_id: null, nodo_id: null, nombre: null } });
  });

  it('avisa cuántos muros siguen con la altura de antes', () => {
    expect(avisoDeMuros(7, '4.200')).toBe('7 muros de este nivel siguen en 4.20');
    expect(avisoDeMuros(1, '4.2')).toBe('1 muro de este nivel sigue en 4.20');
    expect(avisoDeMuros(0, '4.2')).toBeNull();
  });
});

describe('alta de un nivel', () => {
  const borrador = { plantaId: 'pa', planoId: '', arrancaEnId: '', altura: '', nodoId: '', nombre: '' };

  it('exige la altura si la planta no trae la suya', () => {
    const r = peticionDeAlta(borrador, PLANTAS[2] ?? null);
    expect(r.ok).toBe(false);
  });

  it('no la exige si la planta ya trae su altura', () => {
    const r = peticionDeAlta({ ...borrador, plantaId: 'pb' }, PLANTAS[1] ?? null);
    expect(r.ok).toBe(true);
  });

  it('no la exige en la cimentación', () => {
    expect(peticionDeAlta({ ...borrador, plantaId: 'cim' }, PLANTAS[0] ?? null).ok).toBe(true);
  });

  it('acepta coma decimal y rechaza lo que no es número', () => {
    expect(alturaTecleada('4,20')).toEqual({ ok: true, valor: '4.2' });
    expect(alturaTecleada('mucha').ok).toBe(false);
    expect(alturaTecleada('31').ok).toBe(false);
  });

  it('manda lo tecleado y deja en null lo vacío', () => {
    const r = peticionDeAlta({ ...borrador, altura: '3', arrancaEnId: 'n1', nombre: ' Planta alta ' }, PLANTAS[2] ?? null);
    expect(r).toEqual({
      ok: true,
      datos: { planta_id: 'pa', plano_id: null, altura_libre_m: '3', arranca_en_id: 'n1', nodo_id: null, nombre: 'Planta alta' },
    });
  });
});

describe('listas del formulario', () => {
  it('solo ofrece para arrancar los niveles de plantas de abajo', () => {
    const niveles = [nivel({ numero: 1 }), nivel({ numero: 2 }), nivel({ numero: 3, planta_id: 'pa', planta_clave: 'PA' })];
    expect(candidatosDeArranque(niveles, PLANTAS, 'pa').map((n) => n.numero)).toEqual([1, 2]);
    expect(candidatosDeArranque(niveles, PLANTAS, 'pb')).toHaveLength(0);
  });

  it('las hojas de un nivel son las de su planta o las que no tienen planta', () => {
    const hojas = [
      { id: 'h1', nombre: 'PB', nivel_de_obra_id: 'pb' },
      { id: 'h2', nombre: 'PA', nivel_de_obra_id: 'pa' },
      { id: 'h3', nombre: 'Suelta', nivel_de_obra_id: null },
    ];
    expect(hojasParaElNivel(hojas, 'pb').map((h) => h.id)).toEqual(['h1', 'h3']);
  });
});
