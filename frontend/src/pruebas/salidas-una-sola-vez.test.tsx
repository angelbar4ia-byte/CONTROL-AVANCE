/**
 * Cada salida cuenta una sola vez (D1): el aviso de lo que dejó de contar, «Guardar sin partida», la lista de las que quedaron contando en otra partida y la pregunta
 * antes de enlazar algo que ya es salida. Las pantallas solo pintan lo que responde el servidor.
 */

import { QueryClientProvider } from '@tanstack/react-query';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import { queryClient } from '@/app/queryClient';

const m = vi.hoisted(() => ({
  registrar: vi.fn(),
  agregar: vi.fn(),
  quitar: vi.fn(),
  delPlano: vi.fn(),
  renglones: { current: [] as unknown[] },
  rol: { current: 'control_obra' },
}));

vi.mock('@/app/sesion', () => ({ useSesion: () => ({ sesion: { rol: m.rol.current } }) }));
vi.mock('@/api/generado/cuantificacion/cuantificacion', () => ({
  useRegistrarTrazoApiV1PlanosPlanoIdTrazosPost: () => ({ mutateAsync: m.registrar, isPending: false }),
}));
vi.mock('@/api/generado/instalaciones-hidrosanitarias/instalaciones-hidrosanitarias', () => ({
  useAgregarInstalacionApiV1ZonasDeLosaZonaIdInstalacionesHidrosanitariasPost: () => ({ mutateAsync: m.agregar, isPending: false }),
  useDefinicionDeLaInstalacionApiV1BibliotecaDeElementosInstalacionHidrosanitariaClaveGet: () => ({
    data: { diametros: ['1/2'], parametros_por_defecto: {}, aparatos: [{ clave: 'llave_nariz', nombre: 'Llave nariz', variantes: [] }] },
  }),
}));
vi.mock('@/api/generado/salidas-en-otra-partida/salidas-en-otra-partida', () => ({
  getListarSalidasEnOtraPartidaApiV1ObrasObraIdSalidasEnOtraPartidaGetQueryKey: (id: string) => ['salidas-dobles', id],
  useListarSalidasEnOtraPartidaApiV1ObrasObraIdSalidasEnOtraPartidaGet: () => ({ data: { renglones: m.renglones.current } }),
  useDejarDeContarAhiApiV1ObrasObraIdSalidasEnOtraPartidaDejarDeContarPost: () => ({ mutateAsync: m.quitar, isPending: false }),
  salidasDelPlanoApiV1PlanosPlanoIdSalidasGet: m.delPlano,
}));

import { AltaTrazo } from '@/cuantificador/AltaTrazo';
import { RecorridoDeTuberiaDeLaLinea, SalidaDeAparatoDelPunto } from '@/cuantificador/InstalacionesHidrosanitariasDelTrazo';
import { SalidasEnOtraPartida, tituloDeSalidas } from '@/cuantificador/panel-lateral/SalidasEnOtraPartida';
import { avisoDeLoQueDejo, confirmarSiYaEsSalida } from '@/cuantificador/salidas/unaSolaVez';

const VENTANA = { concepto: 'CAN-01 · Ventana', partida: 'CANCELERÍA PB', cantidad: 1 };
const ZONAS = [{ id: 'z1', nombre: 'Losa PB' }] as never;

beforeEach(() => {
  m.registrar.mockReset().mockResolvedValue({ trazo_id: 't1', enlace_ids: [], recalculos: [] });
  m.agregar.mockReset().mockResolvedValue({ autotrazo: null, dejo_de_contar: [VENTANA] });
  m.quitar.mockReset().mockResolvedValue({ dejo_de_contar: [VENTANA] });
  m.delPlano.mockReset().mockResolvedValue([{ trazo_id: 't1', que: 'Salida de contacto', medicion_id: null }]);
  m.rol.current = 'control_obra';
});

describe('el aviso de lo que dejó de contar', () => {
  it('al volver salida un punto se dice dónde dejó de contar', async () => {
    const onCambio = vi.fn();
    render(<SalidaDeAparatoDelPunto trazoId="t1" zonas={ZONAS} onCambio={onCambio} onError={vi.fn()} />);
    fireEvent.change(screen.getByLabelText(/Aparato/), { target: { value: 'llave_nariz' } });
    fireEvent.click(screen.getByRole('button', { name: /con este punto/ }));
    await waitFor(() => expect(onCambio).toHaveBeenCalledWith(expect.stringContaining('El punto dejó de contar en CAN-01 · Ventana (CANCELERÍA PB).')));
  });

  it('y el de una línea que se vuelve recorrido', async () => {
    const onCambio = vi.fn();
    render(<RecorridoDeTuberiaDeLaLinea trazoId="t1" zonas={ZONAS} onCambio={onCambio} onError={vi.fn()} />);
    fireEvent.click(screen.getByRole('button', { name: /con esta línea/ }));
    await waitFor(() => expect(onCambio).toHaveBeenCalledWith(expect.stringContaining('La línea dejó de contar en CAN-01 · Ventana (CANCELERÍA PB).')));
  });

  it('sin nada que dejar no dice nada, y una descripción larga se recorta', () => {
    expect(avisoDeLoQueDejo([], 'El punto')).toBe('');
    expect(avisoDeLoQueDejo([{ ...VENTANA, concepto: `IEC-1 · ${'muy larga '.repeat(20)}` }], 'El punto').length).toBeLessThan(120);
  });
});

describe('«Guardar sin partida»', () => {
  function pintar(herramienta: 'punto' | 'poligono') {
    const puntos = herramienta === 'punto' ? ([[1, 1]] as const) : ([[0, 0], [1, 0], [1, 1]] as const);
    render(
      <AltaTrazo planoId="p1" versionPlano={1} herramienta={herramienta} puntos={puntos} actividades={[]} nodosDePrototipo={null} onCerrar={vi.fn()} onGuardado={vi.fn()} />,
    );
  }

  it('un punto se guarda sin ningún enlace', async () => {
    pintar('punto');
    fireEvent.click(screen.getByRole('button', { name: 'Guardar sin partida' }));
    await waitFor(() => expect(m.registrar).toHaveBeenCalled());
    expect(m.registrar.mock.calls[0]?.[0].data.enlaces).toEqual([]);
  });

  it('«Guardar trazo» sigue pidiendo la partida', () => {
    pintar('punto');
    fireEvent.click(screen.getByRole('button', { name: 'Guardar trazo' }));
    expect(screen.getByText(/Cada enlace necesita un destino/)).toBeTruthy();
    expect(m.registrar).not.toHaveBeenCalled();
  });

  it('un polígono no lo ofrece', () => {
    pintar('poligono');
    expect(screen.queryByRole('button', { name: 'Guardar sin partida' })).toBeNull();
  });
});

describe('las que también cuentan en otra partida', () => {
  const renglon = (n: number, partida: string, que = 'Salida de contacto') => ({
    enlace_id: `e${n}`, salida_id: `s${n}`, trazo_id: `t${n}`, plano_id: 'p1', hoja: 'PB', que, concepto: 'CAN-01 · Ventana', partida, cantidad: 1,
  });
  const pintar = () =>
    render(
      <QueryClientProvider client={queryClient}>
        <SalidasEnOtraPartida obraId="o1" onUbicar={vi.fn()} />
      </QueryClientProvider>,
    );

  it('dice cuántas son, cuáles y quita una o todas', async () => {
    m.renglones.current = [renglon(1, 'CANCELERÍA PB'), renglon(2, 'INSTALACIONES CIM')];
    pintar();
    expect(screen.getByText('2 salidas también cuentan en otra partida')).toBeTruthy();
    expect(screen.getByText('CAN-01 · Ventana (INSTALACIONES CIM)')).toBeTruthy();
    fireEvent.click(screen.getAllByRole('button', { name: 'Dejar de contar ahí' })[1] as HTMLElement);
    await waitFor(() => expect(m.quitar).toHaveBeenCalledWith({ obraId: 'o1', data: { enlace_ids: ['e2'] } }));
    fireEvent.click(screen.getByRole('button', { name: 'Dejar de contar ahí en todas' }));
    await waitFor(() => expect(m.quitar).toHaveBeenLastCalledWith({ obraId: 'o1', data: { enlace_ids: ['e1', 'e2'] } }));
  });

  it('quien no quita enlaces solo las ve, y sin ninguna no sale nada', () => {
    m.rol.current = 'direccion';
    m.renglones.current = [renglon(1, 'CANCELERÍA PB')];
    const vista = pintar();
    expect(screen.queryByRole('button', { name: /Dejar de contar/ })).toBeNull();
    vista.unmount();
    m.renglones.current = [];
    pintar();
    expect(screen.queryByTestId('salidas-en-otra-partida')).toBeNull();
  });

  it('el título distingue una, varias y recorridos', () => {
    expect(tituloDeSalidas([renglon(1, 'A'), renglon(1, 'B')])).toBe('1 salida también cuenta en otra partida');
    expect(tituloDeSalidas([renglon(1, 'A'), renglon(2, 'B', 'Recorrido de ducto')])).toBe('2 salidas y recorridos también cuentan en otra partida');
  });
});

describe('enlazar algo que ya es salida', () => {
  it('pregunta antes y respeta la respuesta', async () => {
    const pregunta = vi.spyOn(window, 'confirm').mockReturnValue(false);
    expect(await confirmarSiYaEsSalida('p1', (s) => s.trazo_id === 't1')).toBe(false);
    expect(pregunta).toHaveBeenCalledWith('Este punto ya cuenta como salida de contacto. Si lo enlazas, cuenta también aquí.');
    pregunta.mockRestore();
  });

  it('lo que no es salida se enlaza sin preguntar', async () => {
    const pregunta = vi.spyOn(window, 'confirm');
    expect(await confirmarSiYaEsSalida('p1', (s) => s.trazo_id === 'otro')).toBe(true);
    expect(pregunta).not.toHaveBeenCalled();
    pregunta.mockRestore();
  });
});
