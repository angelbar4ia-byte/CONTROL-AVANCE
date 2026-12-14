/**
 * Escalera, cimiento, zapata corrida y muro de concreto desde la paleta Construir (retiro de los «Usar como…», plan 3.1).
 *
 * Lo que se verifica: el trazo hecho desde Construir llama al MISMO endpoint, con el MISMO cuerpo y las MISMAS reglas de
 * validación que tenía la asignación desde el detalle del trazo (esos formularios ya no existen). Las cantidades las
 * calcula el servidor a partir de esa llamada, así que mismo cuerpo = mismas cantidades.
 */

import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { useState } from 'react';
import { beforeEach, describe, expect, it, vi } from 'vitest';

const m = vi.hoisted(() => ({
  escalera: vi.fn(),
  cimiento: vi.fn(),
  muro: vi.fn(),
  zapata: vi.fn(),
}));

vi.mock('@/api/generado/cimientos/cimientos', () => ({
  useAgregarCimientoApiV1ZonasDeLosaZonaIdCimientosPost: () => ({ mutateAsync: m.cimiento, isPending: false }),
}));
vi.mock('@/api/generado/muros-de-concreto/muros-de-concreto', () => ({
  useAgregarMuroDeConcretoApiV1ZonasDeLosaZonaIdMurosDeConcretoPost: () => ({ mutateAsync: m.muro, isPending: false }),
}));
vi.mock('@/api/generado/zapatas-corridas/zapatas-corridas', () => ({
  useAgregarZapataCorridaApiV1ZonasDeLosaZonaIdZapatasCorridasPost: () => ({ mutateAsync: m.zapata, isPending: false }),
}));
vi.mock('@/api/generado/escaleras/escaleras', () => ({
  useAgregarEscaleraApiV1ZonasDeLosaZonaIdEscalerasPost: () => ({ mutateAsync: m.escalera, isPending: false }),
}));
vi.mock('@/app/queryClient', () => ({ queryClient: { invalidateQueries: vi.fn() } }));

import type { ZonaDeLosa } from '@/api/generado/modelo';
import { lineasDelNivel, LineasDeConstruir, useAgregarLineaConstruida, type LineaPorConstruir } from '@/cuantificador/LineasDeConstruir';
import type { TipoDeNivel } from '@/cuantificador/paletas';

const ZONAS = [
  { id: 'z1', nombre: 'Entrepiso 3.00', altura_libre_m: '3.000', espesor_m: '0.120' },
  { id: 'z2', nombre: 'Entrepiso 4.20', altura_libre_m: '4.200', espesor_m: '0.200' },
] as unknown as ZonaDeLosa[];
const PUNTOS = [{ trazo_id: 'pn1', cota_m: '-0.600', rotulo: 'Desplante CIM-1' }];

/** La paleta más lo que hace el plano al cerrar un trazo: guardarlo y marcarlo con lo que se está construyendo. */
function Arnes({ nivel, onError, onAviso }: { nivel: TipoDeNivel | null; onError: (m: string) => void; onAviso: (a: string) => void }) {
  const [colocando, setColocando] = useState<LineaPorConstruir | null>(null);
  const agregar = useAgregarLineaConstruida();
  return (
    <>
      <LineasDeConstruir nivel={nivel} zonas={ZONAS} puntos={PUNTOS} colocando={colocando} onColocar={setColocando} onError={onError} />
      <button
        type="button"
        onClick={() => {
          if (colocando) agregar(colocando, 't1').then(onAviso, (e: Error) => onError(e.message));
        }}
      >
        cerrar trazo
      </button>
    </>
  );
}

function pintar(nivel: TipoDeNivel | null = 'planta') {
  const onError = vi.fn();
  const onAviso = vi.fn();
  render(<Arnes nivel={nivel} onError={onError} onAviso={onAviso} />);
  return { onError, onAviso };
}

const herramienta = (nombre: string) => fireEvent.click(screen.getByRole('button', { name: `Herramienta ${nombre}` }));
const trazar = (objeto: string) => fireEvent.click(screen.getByRole('button', { name: `Trazar ${objeto}` }));
const cerrar = () => fireEvent.click(screen.getByRole('button', { name: 'cerrar trazo' }));

beforeEach(() => {
  for (const f of Object.values(m)) {
    f.mockReset();
    f.mockResolvedValue({});
  }
});

describe('Líneas con concepto en Construir', () => {
  it('la escalera: la línea da el recorrido y llega la losa elegida', async () => {
    const { onAviso } = pintar();
    herramienta('Escalera');
    fireEvent.change(screen.getByLabelText('Losa de la escalera'), { target: { value: 'z2' } });
    trazar('escalera');
    cerrar();
    await waitFor(() => expect(m.escalera).toHaveBeenCalledWith({ zonaId: 'z2', data: { trazo_id: 't1' } }));
    await waitFor(() => expect(onAviso).toHaveBeenCalledWith(expect.stringContaining('Escalera agregada a «Entrepiso 4.20»')));
  });

  it('el cimiento: exige la cota de desplante o un punto de nivel y manda la misma petición de siempre', async () => {
    const { onError, onAviso } = pintar('cimentacion');
    herramienta('Cimiento');
    trazar('cimiento');
    expect(onError).toHaveBeenCalledWith(expect.stringContaining('Teclea la cota de desplante'));
    cerrar();
    expect(m.cimiento).not.toHaveBeenCalled();
    fireEvent.change(screen.getByLabelText('Losa del cimiento'), { target: { value: 'z2' } });
    fireEvent.change(screen.getByLabelText('Cota de desplante del cimiento'), { target: { value: '-0.8' } });
    trazar('cimiento');
    cerrar();
    await waitFor(() => expect(m.cimiento).toHaveBeenCalledWith({ zonaId: 'z2', data: { trazo_id: 't1', cota_desplante_m: -0.8 } }));
    await waitFor(() => expect(onAviso).toHaveBeenCalledWith(expect.stringContaining('Cimiento agregado a «Entrepiso 4.20»')));
  });

  it('el desplante puede venir de un punto de nivel exterior y el error del servidor se avisa', async () => {
    m.cimiento.mockRejectedValue(new Error('Esa línea ya mide otro cimiento: se contaría dos veces.'));
    const { onError } = pintar();
    herramienta('Cimiento');
    fireEvent.change(screen.getByLabelText('Punto de nivel del cimiento'), { target: { value: 'pn1' } });
    trazar('cimiento');
    cerrar();
    await waitFor(() => expect(m.cimiento).toHaveBeenCalledWith({ zonaId: 'z1', data: { trazo_id: 't1', punto_nivel_id: 'pn1' } }));
    await waitFor(() => expect(onError).toHaveBeenCalledWith(expect.stringContaining('se contaría dos veces')));
  });

  it('el muro de concreto: el espesor es opcional (vacío = 12 cm) y va de 8 a 100 cm', async () => {
    const { onError, onAviso } = pintar();
    herramienta('Muro de concreto');
    fireEvent.change(screen.getByLabelText('Losa del muro de concreto'), { target: { value: 'z2' } });
    trazar('muro de concreto');
    cerrar();
    await waitFor(() => expect(m.muro).toHaveBeenCalledWith({ zonaId: 'z2', data: { trazo_id: 't1' } }));
    await waitFor(() => expect(onAviso).toHaveBeenCalledWith(expect.stringContaining('Muro de concreto agregado a «Entrepiso 4.20»')));
    // Con la herramienta ya activa, otro trazo sigue con lo mismo; para cambiar el espesor se termina y se vuelve a trazar.
    fireEvent.click(screen.getByRole('button', { name: 'Terminar muro de concreto' }));
    fireEvent.change(screen.getByLabelText('Espesor del muro de concreto'), { target: { value: '3' } });
    trazar('muro de concreto');
    expect(onError).toHaveBeenCalledWith(expect.stringContaining('de 8 a 100 cm'));
    fireEvent.change(screen.getByLabelText('Espesor del muro de concreto'), { target: { value: '20' } });
    trazar('muro de concreto');
    cerrar();
    await waitFor(() => expect(m.muro).toHaveBeenLastCalledWith({ zonaId: 'z2', data: { trazo_id: 't1', espesor_cm: 20 } }));
  });

  it('la zapata corrida: desplante o punto, ancho y peralte opcionales con sus límites', async () => {
    const { onError } = pintar();
    herramienta('Zapata corrida');
    trazar('zapata corrida');
    expect(onError).toHaveBeenCalledWith(expect.stringContaining('Teclea la cota de desplante'));
    fireEvent.change(screen.getByLabelText('Losa de la zapata corrida'), { target: { value: 'z2' } });
    fireEvent.change(screen.getByLabelText('Cota de desplante de la zapata corrida'), { target: { value: '-0.8' } });
    trazar('zapata corrida');
    cerrar();
    await waitFor(() => expect(m.zapata).toHaveBeenCalledWith({ zonaId: 'z2', data: { trazo_id: 't1', cota_desplante_m: -0.8 } }));
    fireEvent.click(screen.getByRole('button', { name: 'Terminar zapata corrida' }));
    fireEvent.change(screen.getByLabelText('Cota de desplante de la zapata corrida'), { target: { value: '' } });
    fireEvent.change(screen.getByLabelText('Punto de nivel de la zapata corrida'), { target: { value: 'pn1' } });
    fireEvent.change(screen.getByLabelText('Ancho de la zapata corrida'), { target: { value: '80' } });
    fireEvent.change(screen.getByLabelText('Peralte de la zapata corrida'), { target: { value: '25' } });
    trazar('zapata corrida');
    cerrar();
    await waitFor(() =>
      expect(m.zapata).toHaveBeenLastCalledWith({ zonaId: 'z2', data: { trazo_id: 't1', punto_nivel_id: 'pn1', ancho_cm: 80, peralte_cm: 25 } }),
    );
    fireEvent.click(screen.getByRole('button', { name: 'Terminar zapata corrida' }));
    fireEvent.change(screen.getByLabelText('Ancho de la zapata corrida'), { target: { value: '5' } });
    trazar('zapata corrida');
    expect(onError).toHaveBeenLastCalledWith(expect.stringContaining('de 20 a 300 cm'));
  });

  it('el error del servidor de una escalera (la línea ya da otra) se avisa', async () => {
    m.escalera.mockRejectedValue(new Error('Esa línea ya da el recorrido de otra escalera: se contaría dos veces.'));
    const { onError } = pintar();
    herramienta('Escalera');
    trazar('escalera');
    cerrar();
    await waitFor(() => expect(onError).toHaveBeenCalledWith(expect.stringContaining('se contaría dos veces')));
  });

  it('cada nivel ofrece lo que tiene sentido; una hoja sin nivel las ofrece todas', () => {
    expect(lineasDelNivel('cimentacion')).toEqual(['cimiento', 'zapata_corrida']);
    expect(lineasDelNivel('planta')).toEqual(['escalera', 'cimiento', 'zapata_corrida', 'muro_concreto']);
    expect(lineasDelNivel('azotea')).toEqual(['escalera', 'muro_concreto']);
    expect(lineasDelNivel(null)).toEqual(['escalera', 'cimiento', 'zapata_corrida', 'muro_concreto']);
  });

  it('sin losas en el plano no hay a qué agregarlas y no se ofrece nada', () => {
    render(<LineasDeConstruir nivel="planta" zonas={[]} puntos={[]} colocando={null} onColocar={vi.fn()} onError={vi.fn()} />);
    expect(screen.queryByTestId('lineas-de-construir')).not.toBeInTheDocument();
  });
});
