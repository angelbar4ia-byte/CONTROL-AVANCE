/** «Buscar los iguales» de un mueble y lo que se propone o se guarda (I1). */
import { describe, expect, it } from 'vitest';

import { borrarPorPartes, guardarPorPartes, resumirAvisos, sinLoPuesto } from '@/cuantificador/artefactos/propuestas';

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

describe('borrar lo elegido de 200 en 200', () => {
  const ids = Array.from({ length: 300 }, (_, i) => `t${i}`);

  it('si la segunda llamada falla, dice qué se borró y qué falta', async () => {
    let llamadas = 0;
    const r = await borrarPorPartes(ids, new Set(), async () => {
      llamadas += 1;
      if (llamadas === 2) throw new Error('sin red');
      return { con_su_mueble: [] };
    });
    expect([r.borrados.length, r.faltan.length, (r.error as Error).message]).toEqual([200, 100, 'sin red']);
    expect(r.borrados).toEqual(ids.slice(0, 200));
  });

  it('el mueble va primero y su línea ya no se pide', async () => {
    const pedidas: string[][] = [];
    // «t250» es la línea del mueble «t299»: pedida antes que él se borraría suelta; pedida después, ya no existe.
    const r = await borrarPorPartes(ids, new Set(['t299']), async (parte) => {
      pedidas.push(parte);
      return { con_su_mueble: parte.includes('t299') ? ['t250', 'ajena'] : [] };
    });
    expect(pedidas.flat()).not.toContain('t250');
    expect(pedidas[0]![0]).toBe('t299');
    expect([r.borrados.length, r.conSuMueble, r.faltan, r.error]).toEqual([300, ['t250'], [], null]);
  });
});

describe('avisos al poner varios muebles', () => {
  const falta = (o: string) => `Falta marcar ${o} en esta hoja: el mueble no trae recorrido. Marca ese origen y el recorrido se traza solo.`;

  it('junta los orígenes que faltan en una sola frase', () => {
    const r = resumirAvisos([`${falta('el centro de carga')}`, `${falta('la toma o el hidroneumático')} ${falta('la bajada de aguas negras')}`, falta('el centro de carga')]);
    expect(r).toEqual(['Faltan orígenes en esta hoja: toma o hidroneumático, bajada de aguas negras y centro de carga. Márcalos y los recorridos se trazan solos.']);
  });

  it('con uno solo habla en singular y conserva los demás avisos, una vez', () => {
    const otro = 'Esta hoja no tiene muros trazados.';
    expect(resumirAvisos([`${falta('el tanque de gas')} ${otro}`, otro])).toEqual(['Falta un origen en esta hoja: tanque de gas. Márcalo y los recorridos se trazan solos.', otro]);
  });
});
