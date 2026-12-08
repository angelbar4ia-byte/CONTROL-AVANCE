/**
 * El panel de un vano colocado sobre un tramo (fase 2.3): dice con qué concepto por pieza cuenta (el de su tipo o el suyo) y si lleva castillos en las jambas, y deja cambiar ambos
 * en ese vano y teclear la distancia a un nodo. Solo se pinta lo que responde el servidor.
 */

import { cleanup, fireEvent, render, screen } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';

import type { VanoEnPlanoRespuesta } from '@/api/generado/modelo';
import { VanoElegido } from '@/cuantificador/VanoElegido';

const vano = (cambios: Partial<VanoEnPlanoRespuesta> = {}): VanoEnPlanoRespuesta =>
  ({
    id: 'v1', trazo_id: 't1', clave: 'P-01', tipo: 'puerta', ancho_m: '0.9', alto_m: '2.1', antepecho_m: '0', piezas: 1, posicion_m: '5',
    bisagra: 1, lado_hoja: 1, apertura_grados: 90, concepto: null, concepto_propio_id: null, concepto_propuesto: false, con_jambas: false, jambas_propias: null,
    x: 0, y: 0, angulo: 0, ancho_plano: 0.9, ...cambios,
  }) as unknown as VanoEnPlanoRespuesta;

const conceptos = [
  { id: 'c1', clave: 'CAR-02010', descripcion: 'Puerta de intercomunicación' },
  { id: 'c2', clave: 'CAR-02020', descripcion: 'Puerta de baño' },
];

function pintar(v: VanoEnPlanoRespuesta, extra: Partial<Parameters<typeof VanoElegido>[0]> = {}) {
  const alcances = { onConcepto: vi.fn(), onJambas: vi.fn(), onDistanciaAlNodo: vi.fn() };
  render(
    <VanoElegido
      vano={v} colocadoEn="Muro" caras={2} puedeEditar onPiezas={vi.fn()} onHoja={vi.fn()} conceptos={conceptos}
      onIrAlTrazo={vi.fn()} onQuitar={vi.fn()} {...alcances} {...extra}
    />,
  );
  return alcances;
}

describe('un vano sobre un tramo: concepto por pieza y jambas', () => {
  it('dice que el concepto viene de su tipo', () => {
    pintar(vano({ concepto: { id: 'c1', clave: 'CAR-02010', descripcion: 'Puerta', unidad: 'pza', origen: 'tipo' } as never }));
    expect(screen.getByText('CAR-02010 (de su tipo)')).toBeTruthy();
  });

  it('sin concepto avisa que no suma piezas, y si está propuesto, que espera autorización', () => {
    pintar(vano({ tipo: 'ventana', clave: 'V-01' }));
    expect(screen.getByText('sin concepto: no suma piezas')).toBeTruthy();
    cleanup();
    pintar(vano({ tipo: 'ventana', clave: 'V-01', concepto_propuesto: true }));
    expect(screen.getByText('propuesto: espera autorización')).toBeTruthy();
  });

  it('un concepto propio se elige por su clave y vacío vuelve al de su tipo', () => {
    const a = pintar(vano());
    const campo = screen.getByPlaceholderText('El de su tipo');
    fireEvent.change(campo, { target: { value: 'car-02020' } });
    fireEvent.blur(campo);
    expect(a.onConcepto).toHaveBeenCalledWith('c2');
    fireEvent.change(campo, { target: { value: '' } });
    fireEvent.blur(campo);
    expect(a.onConcepto).toHaveBeenLastCalledWith(null);
  });

  it('las jambas del vano: las de su tipo, sí o no', () => {
    const a = pintar(vano());
    const selector = screen.getByLabelText('Castillos en las jambas');
    fireEvent.change(selector, { target: { value: 'si' } });
    expect(a.onJambas).toHaveBeenLastCalledWith(true);
    fireEvent.change(selector, { target: { value: 'no' } });
    expect(a.onJambas).toHaveBeenLastCalledWith(false);
    fireEvent.change(selector, { target: { value: 'tipo' } });
    expect(a.onJambas).toHaveBeenLastCalledWith(null);
  });

  it('teclear la distancia a un nodo con Enter la manda con el nodo elegido', () => {
    const a = pintar(vano());
    const campo = screen.getByLabelText('A (m) del nodo');
    fireEvent.change(campo, { target: { value: '0,8' } });
    fireEvent.click(screen.getByRole('button', { name: 'Final' }));
    fireEvent.keyDown(campo, { key: 'Enter' });
    expect(a.onDistanciaAlNodo).toHaveBeenCalledWith(0.8, 'fin');
  });
});
