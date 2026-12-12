import { describe, expect, it } from 'vitest';

import type { NivelDeObra } from '@/api/generado/modelo';
import {
  type NivelDelCatalogo,
  alturaLibreDelBorrador,
  borradorDeNivel,
  filasDeNiveles,
  hojaDelNivel,
  nivelesDadosDeAlta,
  peticionDeNivel,
  resumenDeCotas,
  rotuloDelNumero,
  type BorradorDeNivel,
} from './niveles';

const cat = (id: string, clave: string, numero: number | null, orden = 0): NivelDelCatalogo => ({
  id,
  clave,
  descripcion: `Nivel ${clave}`,
  orden,
  numero_de_nivel: numero,
  numero_efectivo: numero,
});

const deObra = (nivelId: string, clave: string, extra: Partial<NivelDeObra> = {}): NivelDeObra =>
  ({
    id: `no-${nivelId}`,
    obra_id: 'o1',
    nivel_id: nivelId,
    clave,
    descripcion: `Nivel ${clave}`,
    orden: 0,
    numero_de_nivel: 1,
    tipo: 'planta',
    cota_piso_m: '0.000',
    altura_entrepiso_m: '3.000',
    espesor_losa_m: '0.120',
    altura_libre_m: '2.880',
    n_hojas: 1,
    created_at: '',
    updated_at: '',
    ...extra,
  }) as NivelDeObra;

const borrador = (extra: Partial<BorradorDeNivel> = {}): BorradorDeNivel => ({
  tipo: 'planta',
  numero: '1',
  cotaPiso: '0',
  alturaEntrepiso: '3',
  espesorLosa: '0.12',
  ...extra,
});

describe('niveles de la obra', () => {
  it('une el árbol con lo que la obra dio de alta y ordena de la cimentación a la azotea', () => {
    const filas = filasDeNiveles(
      [cat('a', 'AZ', 3), cat('b', 'PB', 1), cat('c', 'CIM', 0), cat('d', 'N2', 2)],
      [deObra('b', 'PB'), deObra('c', 'CIM', { tipo: 'cimentacion', numero_de_nivel: 0 })],
    );
    expect(filas.map((f) => f.clave)).toEqual(['CIM', 'PB', 'N2', 'AZ']);
    expect(nivelesDadosDeAlta(filas).map((f) => f.clave)).toEqual(['CIM', 'PB']);
    expect(filas.find((f) => f.clave === 'N2')?.deObra).toBeNull();
  });

  it('un nivel de obra cuyo nivel salió del árbol no se esconde', () => {
    const filas = filasDeNiveles([cat('b', 'PB', 1)], [deObra('x', 'VIEJO', { numero_de_nivel: 2 })]);
    expect(filas.map((f) => f.clave)).toEqual(['PB', 'VIEJO']);
  });

  it('el borrador de un nivel sin alta arranca como planta con el número del catálogo, o como cimentación si es el 0', () => {
    const [pb] = filasDeNiveles([cat('b', 'PB', 1)], []);
    expect(borradorDeNivel(pb!)).toMatchObject({ tipo: 'planta', numero: '1', cotaPiso: '', alturaEntrepiso: '' });
    const [cim] = filasDeNiveles([cat('c', 'CIM', 0)], []);
    expect(borradorDeNivel(cim!)).toMatchObject({ tipo: 'cimentacion', numero: '0' });
  });

  it('el borrador de un nivel guardado quita los ceros de más de las cotas', () => {
    const [pb] = filasDeNiveles([cat('b', 'PB', 1)], [deObra('b', 'PB')]);
    expect(borradorDeNivel(pb!)).toMatchObject({ cotaPiso: '0', alturaEntrepiso: '3', espesorLosa: '0.12' });
  });

  it('la petición lleva las cotas como número y el número del nivel según su tipo', () => {
    const p = peticionDeNivel(borrador({ alturaEntrepiso: '3,2' }));
    expect(p).toEqual({ ok: true, numero: 1, datos: { tipo: 'planta', cota_piso_m: 0, altura_entrepiso_m: 3.2, espesor_losa_m: 0.12 } });
    expect(peticionDeNivel(borrador({ tipo: 'cimentacion', numero: '7' }))).toMatchObject({ ok: true, numero: 0 });
    expect(peticionDeNivel(borrador({ tipo: 'azotea', numero: '9' }))).toMatchObject({ ok: true, numero: null });
    expect(peticionDeNivel(borrador({ cotaPiso: '', alturaEntrepiso: '', espesorLosa: '' }))).toMatchObject({
      ok: true,
      datos: { cota_piso_m: null, altura_entrepiso_m: null, espesor_losa_m: null },
    });
  });

  it('no manda lo que el servidor va a rechazar', () => {
    expect(peticionDeNivel(borrador({ cotaPiso: 'abc' }))).toMatchObject({ ok: false });
    expect(peticionDeNivel(borrador({ alturaEntrepiso: '0' }))).toMatchObject({ ok: false });
    expect(peticionDeNivel(borrador({ espesorLosa: '3', alturaEntrepiso: '3' }))).toMatchObject({ ok: false });
    expect(peticionDeNivel(borrador({ numero: '0' }))).toMatchObject({ ok: false });
    expect(peticionDeNivel(borrador({ numero: '1.5' }))).toMatchObject({ ok: false });
  });

  it('la altura libre sale de entrepiso menos espesor y no se inventa', () => {
    expect(alturaLibreDelBorrador(borrador())).toBe(2.88);
    expect(alturaLibreDelBorrador(borrador({ espesorLosa: '' }))).toBeNull();
    expect(alturaLibreDelBorrador(borrador({ espesorLosa: '4' }))).toBeNull();
  });

  it('rotula el número y resume las cotas', () => {
    const [pb] = filasDeNiveles([cat('b', 'PB', 1)], [deObra('b', 'PB')]);
    expect(rotuloDelNumero(pb!)).toBe('1');
    expect(rotuloDelNumero({ ...pb!, deObra: null, catalogo: cat('b', 'PB', null) })).toBe('—');
    expect(resumenDeCotas(pb!.deObra!)).toBe('piso 0 m · entrepiso 3 m · losa 0.12 m · libre 2.88 m');
    expect(resumenDeCotas(deObra('b', 'PB', { cota_piso_m: null, altura_entrepiso_m: null, espesor_losa_m: null, altura_libre_m: null }))).toBe('sin cotas capturadas');
  });

  it('elegir un nivel abre la hoja abierta si es suya, y si no la más nueva de las suyas', () => {
    const planos = [
      { id: 'p1', version: 1, created_at: '2026-01-01', nivel_de_obra_id: 'n1' },
      { id: 'p2', version: 2, created_at: '2026-02-01', nivel_de_obra_id: 'n1' },
      { id: 'p3', version: 1, created_at: '2026-03-01', nivel_de_obra_id: 'n2' },
      { id: 'p4', version: 1, created_at: '2026-04-01', nivel_de_obra_id: null },
    ];
    expect(hojaDelNivel(planos, 'n1', 'p1')).toBe('p1');
    expect(hojaDelNivel(planos, 'n1', 'p3')).toBe('p2');
    expect(hojaDelNivel(planos, 'n3', 'p1')).toBeNull();
  });
});
