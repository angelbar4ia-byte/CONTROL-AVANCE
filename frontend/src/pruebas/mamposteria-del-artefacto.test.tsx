/**
 * La mampostería del artefacto: solo se pinta lo que responde el servidor; el material, el muro de la plantilla y su junta se mandan tal cual y el block
 * hueco bloquea sin pedir cálculo.
 */

import { render, screen, waitFor } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';

const m = vi.hoisted(() => ({ calcular: vi.fn() }));

vi.mock('@/api/generado/artefacto-de-muros/artefacto-de-muros', () => ({
  useCalcularLaMamposteriaApiV1MuroArtefactoMamposteriaCalcularPost: () => ({ mutateAsync: m.calcular }),
}));

import { MamposteriaDelArtefacto } from '@/cuantificador/elementos/MamposteriaDelArtefacto';
import type { ElementoBorrador } from '@/cuantificador/elementos/plantillaDeMuro';

const CALCULO = {
  nombre: 'Muro de cantera rosa 20 cm, a hilo',
  piezas: { por_unidad: 8.27 },
  mezcla: { por_unidad: 0.0238 },
  drivers_usados: [{ clave: 'desperdicio_mamposteria', nombre: 'Desperdicio de mampostería', unidad: '%', valor: 5, fuente: 'defecto' }],
  artefacto: {
    material: 'cantera_rosa', elemento: 'EJ-840', espesor_cm: 20, junta_cm: 2, junta_fuente: 'defecto', driver_de_desperdicio: 'desperdicio_mamposteria',
    desperdicio_pct: 5, mortero: 'MEZ-07010', concepto: 'EJ-840', concepto_propuesto: true,
  },
};

const muro = (e: Partial<ElementoBorrador>): ElementoBorrador => ({
  uid: 'EJ-840', ref: 'EJ-840', clase: 'muro', sep: '', posicion: '', z: '', regla: '', piezasPorMl: '', totalM: '', baseM2: '', origen: '', junta: '', ...e,
});

describe('MamposteriaDelArtefacto', () => {
  beforeEach(() => {
    m.calcular.mockReset();
    m.calcular.mockResolvedValue(CALCULO);
  });

  it('pinta espesor, junta, mortero, piezas y el driver del desperdicio que respondió el servidor', async () => {
    render(<MamposteriaDelArtefacto material="cantera_rosa" elementos={[]} obraId="o1" />);
    await waitFor(() => expect(screen.getByTestId('mamposteria-piezas')).toHaveTextContent('8.27 pza'));
    expect(m.calcular).toHaveBeenCalledWith({ data: { material: 'cantera_rosa', cantidad: 1, junta_cm: null, obra_id: 'o1' } });
    expect(screen.getByTestId('mamposteria-espesor')).toHaveTextContent('20.0 cm');
    expect(screen.getByTestId('mamposteria-mortero')).toHaveTextContent('MEZ-07010');
    expect(screen.getByTestId('mamposteria-junta')).toHaveAttribute('data-fuente', 'defecto');
    expect(screen.getByTestId('mamposteria-elemento')).toHaveTextContent('concepto propuesto');
    expect(document.querySelector('[data-driver-usado="desperdicio_mamposteria"]')).not.toBeNull();
  });

  it('manda la junta propia y el muro de la plantilla', async () => {
    render(<MamposteriaDelArtefacto material="sillar_amarillo" elementos={[muro({ ref: 'BAP-01010', uid: 'BAP-01010', junta: '1.5' })]} />);
    await waitFor(() => expect(m.calcular).toHaveBeenCalled());
    expect(m.calcular).toHaveBeenLastCalledWith({ data: { material: 'sillar_amarillo', cantidad: 1, junta_cm: 1.5, elemento_ref: 'BAP-01010' } });
  });

  it('el block hueco bloquea y no pide cálculo; el tabique rojo no muestra el bloque', () => {
    const { rerender } = render(<MamposteriaDelArtefacto material="block_hueco" elementos={[]} />);
    expect(screen.getByTestId('mamposteria-bloquea')).toHaveTextContent('no tiene concepto');
    rerender(<MamposteriaDelArtefacto material="tabique_rojo" elementos={[]} />);
    expect(screen.queryByTestId('mamposteria-del-artefacto')).toBeNull();
    expect(m.calcular).not.toHaveBeenCalled();
  });
});
