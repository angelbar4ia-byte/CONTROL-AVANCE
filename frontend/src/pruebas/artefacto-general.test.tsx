import { describe, expect, it } from 'vitest';

import type { ArtefactoColocado } from '@/api/generado/modelo';
import { anclaDe, marcasDeArtefactos } from '@/cuantificador/artefactos/marcas';
import {
  BORRADOR_VACIO,
  claveDeTipo,
  conForma,
  esGeneral,
  faltaParaGuardar,
  herramientaDeArtefacto,
  idDelGeneral,
  peticionDe,
  rotuloEnElPlano,
  type Borrador,
  type ElementoDelBorrador,
  nombreDeElemento,
} from '@/cuantificador/artefactos/reglas';

const elemento: ElementoDelBorrador = {
  uid: '',
  llave: 'n1',
  nombre: 'Ducto',
  regla: 'uno_cada',
  cantidad: '1',
  cada_m: '3',
  con_extremos: true,
  lugar: 'su_nivel',
  va: true,
  tipos: ['chico'],
  servicio: null,
  lados: null,
  conceptos: [{ concepto_id: 'c1', clave: 'IEC-01010', descripcion: 'Ducto', unidad: 'sal', etiqueta: null }],
};
const borrador: Borrador = { ...BORRADOR_VACIO, nombre: ' Guarnición ', forma: 'linea', elementos: [elemento] };

describe('el artefacto general en pantalla', () => {
  it('nombra el elemento agregado del catálogo sin cortar palabras', () => {
    expect(nombreDeElemento('Chaflán  cemento-arena')).toBe('Chaflán cemento-arena');
    expect(nombreDeElemento('Chaflán cemento-arena 1:4 de 10 cm de ancho, sobre teja. Incluye: Limpieza, material, mano de obra')).toBe(
      'Chaflán cemento-arena 1:4 de 10 cm de ancho, sobre teja. Incluye: Limpieza…',
    );
    expect(nombreDeElemento('a'.repeat(90))).toBe(`${'a'.repeat(79)}…`);
  });

  it('manda los extremos solo en una línea y los tipos solo si el artefacto tiene', () => {
    const p = peticionDe(borrador);
    expect(p.nombre).toBe('Guarnición');
    expect(p.elementos?.[0]).toMatchObject({ uid: null, con_extremos: true, cada_m: '3', tipos: null, conceptos: [{ concepto_id: 'c1', etiqueta: null }] });
    expect(peticionDe({ ...borrador, forma: 'area' }).elementos?.[0]?.con_extremos).toBe(false);
  });

  it('al cambiar la forma, lo que ya no cabe pasa a «por pieza»', () => {
    expect(conForma(borrador, 'punto').elementos[0]?.regla).toBe('por_pieza');
    expect(conForma(borrador, 'area').elementos[0]?.regla).toBe('uno_cada');
  });

  it('dice qué falta antes de guardar', () => {
    expect(faltaParaGuardar(borrador)).toBeNull();
    expect(faltaParaGuardar({ ...borrador, nombre: ' ' })).toBe('Ponle un nombre.');
    expect(faltaParaGuardar({ ...borrador, elementos: [{ ...elemento, cantidad: '0' }] })).toBe('Falta la cantidad de «Ducto».');
    expect(faltaParaGuardar({ ...borrador, elementos: [{ ...elemento, cada_m: '' }] })).toContain('cada cuántos metros');
  });

  it('distingue la selección, nombra los tipos y sigue la herramienta de su forma', () => {
    expect(esGeneral('general:abc')).toBe(true);
    expect(esGeneral('nueva')).toBe(false);
    expect(idDelGeneral('general:abc')).toBe('abc');
    expect(claveDeTipo('Tipo Ánima 2')).toBe('tipo-anima-2');
    expect(herramientaDeArtefacto('area', 'rectangulo')).toBe(true);
    expect(herramientaDeArtefacto('punto', 'linea')).toBe(false);
    expect(herramientaDeArtefacto('punto', 'mano')).toBe(true);
  });

  it('pone la marca en el punto, a media línea y sobre la puerta, con su símbolo o nombre corto', () => {
    expect(anclaDe({ type: 'LineString', coordinates: [[0, 0], [4, 0]] })).toEqual([2, 0]);
    expect(rotuloEnElPlano('Cisterna de 3,000 litros', null)).toBe('Cisterna…');
    const puesto = (cambios: Partial<ArtefactoColocado>) => ({ nombre: 'Murete', simbolo: null, vano_id: null, en_trazo: 't1', ...cambios }) as ArtefactoColocado;
    const marcas = marcasDeArtefactos(
      [puesto({}), puesto({ vano_id: 'v1', simbolo: 'V' }), puesto({ en_trazo: 'no-está' })],
      [{ id: 't1', geometry: { type: 'Point', coordinates: [1, 2] } }],
      [{ id: 'v1', x: 5, y: 6 }],
    );
    expect(marcas).toEqual([
      { tipo: 'artefacto', punto: [1, 2], texto: 'Murete' },
      { tipo: 'artefacto', punto: [5, 6], texto: 'V' },
    ]);
  });
});
