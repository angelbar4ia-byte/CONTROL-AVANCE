/**
 * Las cotas por nivel del prototipo (0185, fase 4.2) en pantalla: lista de lo guardado, alta de un nivel del catálogo, guardar con las reglas del engrane del nivel
 * y quitar. Solo Control de obra escribe. Se pinta lo que responde el servidor.
 */

import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';

const m = vi.hoisted(() => ({
  cotas: { current: undefined as unknown },
  niveles: { current: [] as unknown[] },
  guardar: vi.fn(),
  quitar: vi.fn(),
}));

vi.mock('@/api/generado/versiones-de-prototipo/versiones-de-prototipo', () => ({
  useCotasDelPrototipoApiV1PrototiposPrototipoIdCotasGet: () => ({ data: m.cotas.current }),
  useGuardarCotaDelPrototipoApiV1PrototiposPrototipoIdCotasNivelIdPut: () => ({ mutateAsync: m.guardar, isPending: false }),
  useQuitarCotaDelPrototipoApiV1PrototiposPrototipoIdCotasNivelIdDelete: () => ({ mutateAsync: m.quitar, isPending: false }),
}));
vi.mock('@/api/generado/catalogos/catalogos', () => ({ useListarNivelesApiV1NivelesGet: () => ({ data: m.niveles.current }) }));
vi.mock('@/app/queryClient', () => ({ queryClient: { invalidateQueries: vi.fn() } }));

import { borradorDeLaCota, CotasDelPrototipo } from '@/cuantificador/CotasDelPrototipo';

const COTA = (clave: string, extra: Record<string, unknown> = {}) => ({
  nivel_id: `n-${clave}`, clave, descripcion: `Nivel ${clave}`, numero_de_nivel: 1, tipo: 'planta', cota_piso_m: '0.000', altura_entrepiso_m: '3.000', espesor_losa_m: '0.120',
  altura_libre_m: '2.880', ...extra,
});

function pintar(puedeEditar = true) {
  const onCambio = vi.fn();
  const onError = vi.fn();
  render(<CotasDelPrototipo prototipoId="p1" puedeEditar={puedeEditar} onCambio={onCambio} onError={onError} />);
  return { onCambio, onError };
}

beforeEach(() => {
  m.cotas.current = [COTA('PB')];
  m.niveles.current = [
    { id: 'n-PB', clave: 'PB', descripcion: 'Planta baja', numero_de_nivel: 1 },
    { id: 'n-PA', clave: 'PA', descripcion: 'Planta alta', numero_de_nivel: 2 },
  ];
  m.guardar.mockReset().mockResolvedValue([]);
  m.quitar.mockReset().mockResolvedValue([]);
});

describe('borrador de la cota', () => {
  it('toma lo guardado, sin ceros de más; sin cota parte de una planta (o cimentación si el catálogo lo numera 0)', () => {
    const b = borradorDeLaCota({ id: 'n', clave: 'PB' }, COTA('PB') as never);
    expect(b).toMatchObject({ tipo: 'planta', cotaPiso: '0', alturaEntrepiso: '3', espesorLosa: '0.12' });
    expect(borradorDeLaCota({ id: 'c', clave: 'CIM', numero_de_nivel: 0 }, null).tipo).toBe('cimentacion');
    expect(borradorDeLaCota({ id: 'x', clave: 'PA', numero_de_nivel: 2 }, null)).toMatchObject({ tipo: 'planta', numero: '2', cotaPiso: '' });
  });
});

describe('cotas por nivel del prototipo', () => {
  it('lista las cotas guardadas y calcula la altura libre al teclear', () => {
    pintar();
    const fila = screen.getByTestId('cota-del-prototipo');
    expect(fila).toHaveAttribute('data-nivel', 'PB');
    expect(within(fila).getByLabelText('Altura de entrepiso (m) del nivel PB')).toHaveValue('3');
    expect(within(fila).getByTestId('altura-libre-del-prototipo')).toHaveTextContent('2.88 m');
    fireEvent.change(within(fila).getByLabelText('Espesor de la losa (m) del nivel PB'), { target: { value: '0.2' } });
    expect(within(fila).getByTestId('altura-libre-del-prototipo')).toHaveTextContent('2.8 m');
  });

  it('guarda las cotas con la petición del engrane y avisa que llegan con la próxima versión', async () => {
    const { onCambio } = pintar();
    const fila = screen.getByTestId('cota-del-prototipo');
    fireEvent.change(within(fila).getByLabelText('Cota del piso (m) del nivel PB'), { target: { value: '0.15' } });
    fireEvent.click(within(fila).getByRole('button', { name: 'Guardar cotas del nivel PB' }));
    await waitFor(() => expect(m.guardar).toHaveBeenCalledTimes(1));
    expect(m.guardar).toHaveBeenCalledWith({
      prototipoId: 'p1', nivelId: 'n-PB', data: { tipo: 'planta', cota_piso_m: 0.15, altura_entrepiso_m: 3, espesor_losa_m: 0.12 },
    });
    await waitFor(() => expect(onCambio).toHaveBeenCalledWith(expect.stringContaining('próxima versión')));
  });

  it('no manda lo que el servidor va a rechazar: espesor mayor o igual al entrepiso', async () => {
    pintar();
    const fila = screen.getByTestId('cota-del-prototipo');
    fireEvent.change(within(fila).getByLabelText('Espesor de la losa (m) del nivel PB'), { target: { value: '3' } });
    fireEvent.click(within(fila).getByRole('button', { name: 'Guardar cotas del nivel PB' }));
    expect(await within(fila).findByRole('alert')).toHaveTextContent('menor que la altura de entrepiso');
    expect(m.guardar).not.toHaveBeenCalled();
  });

  it('muestra el error del servidor en la fila y lo avisa', async () => {
    m.guardar.mockRejectedValue(new Error('La cimentación es el nivel 0.'));
    const { onError } = pintar();
    fireEvent.click(screen.getByRole('button', { name: 'Guardar cotas del nivel PB' }));
    expect(await screen.findByRole('alert')).toHaveTextContent('La cimentación es el nivel 0.');
    expect(onError).toHaveBeenCalledWith('La cimentación es el nivel 0.');
  });

  it('agrega un nivel del catálogo que aún no tiene cotas y lo guarda', async () => {
    pintar();
    fireEvent.change(screen.getByLabelText('Nivel por agregar a las cotas del prototipo'), { target: { value: 'n-PA' } });
    fireEvent.click(screen.getByRole('button', { name: 'Agregar nivel' }));
    const fila = screen.getAllByTestId('cota-del-prototipo').find((f) => f.getAttribute('data-nivel') === 'PA')!;
    expect(fila).toHaveAttribute('data-guardada', 'no');
    fireEvent.change(within(fila).getByLabelText('Altura de entrepiso (m) del nivel PA'), { target: { value: '2.7' } });
    fireEvent.click(within(fila).getByRole('button', { name: 'Guardar cotas del nivel PA' }));
    await waitFor(() => expect(m.guardar).toHaveBeenCalledWith({ prototipoId: 'p1', nivelId: 'n-PA', data: { tipo: 'planta', cota_piso_m: null, altura_entrepiso_m: 2.7, espesor_losa_m: null } }));
  });

  it('quita las cotas de un nivel', async () => {
    const { onCambio } = pintar();
    fireEvent.click(screen.getByRole('button', { name: 'Quitar cotas del nivel PB' }));
    await waitFor(() => expect(m.quitar).toHaveBeenCalledWith({ prototipoId: 'p1', nivelId: 'n-PB' }));
    await waitFor(() => expect(onCambio).toHaveBeenCalledWith(expect.stringContaining('las versiones ya publicadas las conservan')));
  });

  it('quien no es Control de obra solo lee: sin botones ni campos habilitados', () => {
    pintar(false);
    expect(screen.queryByRole('button', { name: /Guardar cotas/ })).toBeNull();
    expect(screen.queryByRole('button', { name: 'Agregar nivel' })).toBeNull();
    expect(screen.getByLabelText('Cota del piso (m) del nivel PB')).toBeDisabled();
    expect(screen.getByTestId('cotas-del-prototipo')).toHaveTextContent('Solo Control de obra las cambia');
  });

  it('sin cotas lo dice, y espera la respuesta del servidor para pintar', () => {
    m.cotas.current = [];
    pintar();
    expect(screen.getByText('Este prototipo aún no tiene cotas por nivel.')).toBeInTheDocument();
  });
});
