import { describe, expect, it } from 'vitest';

import type { ArtefactoColocado } from '@/api/generado/modelo';
import { BORRADOR_VACIO, loQueNoEsNormal, peticionDe, type Borrador, type ElementoDelBorrador } from '@/cuantificador/artefactos/reglas';
import { estadoDe, peticionDelVano } from '@/cuantificador/artefactosDelVano';

const boquilla: ElementoDelBorrador = {
  llave: 'a', uid: 'u1', nombre: 'Boquilla', regla: 'por_metro_de_perimetro', cantidad: '1', cada_m: '', con_extremos: false, lugar: 'su_nivel', va: true,
  tipos: null, servicio: null, lados: 3, cara: 'fachada',
  conceptos: [{ concepto_id: 'c1', clave: 'ACA-01052', descripcion: 'Boquilla', unidad: 'ml', etiqueta: null }],
};
const borrador: Borrador = { ...BORRADOR_VACIO, nombre: 'Boquillas', forma: 'vano', elementos: [boquilla] };

describe('el vano completo en pantalla', () => {
  it('la cara se manda solo en un artefacto de puerta o ventana, y se ve sin abrir «Más»', () => {
    expect(peticionDe(borrador).elementos?.[0]).toMatchObject({ cara: 'fachada', lados: 3 });
    expect(peticionDe({ ...borrador, forma: 'area' }).elementos?.[0]?.cara).toBeNull();
    expect(loQueNoEsNormal(boquilla, [])).toEqual(['cara de fachada', '3 lados']);
  });

  it('los nombres de los tipos van entre comillas', () => {
    const tipos = [{ clave: 'a', nombre: 'Marco solo en fachada' }, { clave: 'b', nombre: 'Marco también por dentro' }, { clave: 'c', nombre: 'Sin marco' }];
    const de = (suyos: string[]) => loQueNoEsNormal({ ...boquilla, cara: null, lados: null, tipos: suyos }, tipos);
    expect(de(['a', 'b'])).toEqual(['solo en «Marco solo en fachada» y «Marco también por dentro»']);
    expect(de(['c'])).toEqual(['solo en «Sin marco»']);
    expect(de([])).toEqual(['solo en ningún tipo']);
  });

  it('volver a poner un vano repite su artefacto con lo que se le cambió, o ninguno', () => {
    const colocado = { artefacto_id: 'a1', tipo: 'sin_marco', espacio_id: null, opciones: { u1: { va: false } } } as unknown as ArtefactoColocado;
    expect(peticionDelVano(estadoDe(colocado))).toEqual({
      artefacto: { artefacto_id: 'a1', tipo: 'sin_marco', espacio_id: null, opciones: { u1: { va: false } }, restaurar: true },
    });
    expect(peticionDelVano(null)).toEqual({ sin_artefacto: true });
  });
});
