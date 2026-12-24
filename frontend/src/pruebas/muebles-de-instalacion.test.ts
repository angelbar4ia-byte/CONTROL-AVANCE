/** «Buscar los iguales» de un mueble y lo que se propone o se guarda (I1). */
import { describe, expect, it } from 'vitest';

import { guardarPorPartes, sinLoPuesto } from '@/cuantificador/artefactos/propuestas';

describe('lo que se propone al buscar los iguales', () => {
  it('no propone sobre lo ya puesto y dice qué hay ahí cuando es otro mueble', () => {
    const puestos = [
      { punto: [0, 0] as [number, number], nombre: 'Contacto', esElMismo: true },
      { punto: [10, 0] as [number, number], nombre: 'Apagador', esElMismo: false },
      { punto: [20, 0] as [number, number], nombre: 'Apagador', esElMismo: false },
    ];
    const r = sinLoPuesto([[0, 0.1], [10, 0.1], [20, 0.1], [30, 0]], puestos, 1);
    expect(r.libres).toEqual([[30, 0]]);
    expect(r.aviso).toBe('1 ya tenía su mueble puesto y no se propone. 2 no se proponen: ahí ya hay Apagador.');
  });

  it('sin nada puesto no avisa', () => {
    expect(sinLoPuesto([[1, 1]], [], 1)).toEqual({ libres: [[1, 1]], aviso: null });
  });
});

describe('guardar lo aceptado de 200 en 200', () => {
  const cosas = Array.from({ length: 450 }, (_, i) => i);

  it('si la segunda llamada falla, lo primero queda como guardado', async () => {
    let llamadas = 0;
    const r = await guardarPorPartes(cosas, async (parte) => {
      llamadas += 1;
      if (llamadas === 2) throw new Error('sin red');
      return { ids: parte.map(String), avisos: ['Falta marcar el centro de carga.'] };
    });
    expect([r.guardadas, r.ids.length, (r.error as Error).message]).toEqual([200, 200, 'sin red']);
    expect(r.avisos).toEqual(['Falta marcar el centro de carga.']);
  });

  it('dice cada aviso una sola vez', async () => {
    const r = await guardarPorPartes(cosas, async (parte) => ({ ids: parte.map(String), avisos: ['A', 'A'] }));
    expect([r.guardadas, r.ids.length, r.avisos, r.error]).toEqual([450, 450, ['A'], null]);
  });
});
