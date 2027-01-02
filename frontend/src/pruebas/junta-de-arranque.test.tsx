/**
 * La junta de arranque en el panel de la obra: qué se ve antes de declararla, qué queda
 * después y que nada de lo que ya estaba en pantalla se quede con las fechas de antes.
 */

import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { useState } from 'react';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import { ErrorApi } from '@/api/cliente';
import type {
  FechaConservadaRespuesta,
  ObraRespuesta,
  ProgramaRecorridoRespuesta,
} from '@/api/generado/modelo';
import type { Rol } from '@/shell/navegacion';

const m = vi.hoisted(() => ({ peticion: vi.fn() }));
vi.mock('@/api/cliente', async (original) => ({
  ...(await original<object>()),
  peticion: m.peticion,
}));
vi.mock('@/app/sesion', () => ({ useSesion: () => ({ sesion: { rol: 'control_obra' } }) }));

import { PanelObra } from '@/proyectos/PanelObra';

const PENDIENTE: ObraRespuesta = {
  id: 'o1',
  cluster_id: 'c1',
  prototipo_id: 'p1',
  clave: 'CASA 01',
  residente_id: null,
  estatus: 'pendiente',
  fecha_inicio: '2031-03-03',
  fecha_fin: null,
  avance_pct: '0',
  m2: null,
  es_urba: false,
};

const conservada = (cambios: Partial<FechaConservadaRespuesta> = {}): FechaConservadaRespuesta => ({
  actividad_id: 'a1',
  descripcion: 'Muro',
  nivel_descripcion: 'PLANTA BAJA',
  etapa_descripcion: 'Albañilería',
  contratista: 'Muros del Norte',
  motivo: 'asignada',
  fecha_inicio: '2031-03-12',
  fecha_termino: '2031-03-14',
  inicio_con_la_obra: '2031-03-18',
  termino_con_la_obra: '2031-03-20',
  antes_de_la_junta: false,
  ...cambios,
});

const recorrido = (cambios: Partial<ProgramaRecorridoRespuesta> = {}): ProgramaRecorridoRespuesta => ({
  arranque_anterior: '2031-03-03',
  dias: 5,
  recorridas: 12,
  conservan: [],
  esperan: 0,
  ...cambios,
});

/** Lo que tiene el servidor. */
let guardada: ObraRespuesta;
let previa: (fecha: string) => Promise<ProgramaRecorridoRespuesta>;
let alDeclarar: (fecha: string) => Promise<ProgramaRecorridoRespuesta>;

beforeEach(() => {
  guardada = PENDIENTE;
  previa = () => Promise.resolve(recorrido());
  alDeclarar = (fecha) => previa(fecha);
  m.peticion
    .mockReset()
    .mockImplementation(
      async ({ url, method, data }: { url: string; method: string; data: { fecha: string } }) => {
        if (url.endsWith('/iniciar/previa')) return previa(data.fecha);
        if (url.endsWith('/iniciar')) {
          const programa = await alDeclarar(data.fecha);
          guardada = { ...guardada, estatus: 'iniciada', fecha_inicio: data.fecha };
          return { ...guardada, programa };
        }
        if (method === 'PATCH') return (guardada = { ...guardada, ...data });
        if (url.endsWith('/arranque'))
          return { todo_validado: true, candado_asignar: false, total: 3, sin_autorizar: [] };
        if (url.endsWith('/arbol')) return { partidas: 3, forma_de_arranque: null };
        return [];
      },
    );
});

const cliente = () => new QueryClient({ defaultOptions: { queries: { retry: false } } });

function abrir({ rol = 'control_obra' as Rol, consultas = cliente() } = {}) {
  /** Como la pantalla de obras: tras cada cambio se vuelve a pedir la obra. */
  function Pantalla() {
    const [obra, setObra] = useState(guardada);
    return (
      <PanelObra
        obra={obra}
        rol={rol}
        onCerrar={() => {}}
        onCambiada={() => setObra(guardada)}
      />
    );
  }
  render(
    <QueryClientProvider client={consultas}>
      <Pantalla />
    </QueryClientProvider>,
  );
}

const poner = (fecha: string) =>
  fireEvent.change(screen.getByLabelText('Fecha de la junta'), { target: { value: fecha } });
const boton = () =>
  screen.queryByRole<HTMLButtonElement>('button', { name: 'Declarar junta de arranque' });
const pedidas = (fin: string) =>
  m.peticion.mock.calls
    .map(([p]) => p as { url: string; data: { fecha: string } })
    .filter((p) => p.url.endsWith(fin))
    .map((p) => p.data.fecha);

describe('la junta de arranque', () => {
  it('dice cuánto se recorre el programa antes de declararla', async () => {
    abrir();
    poner('2031-03-10');
    expect(
      await screen.findByText(
        'El arranque planeado es el 03 mar 31: el programa se recorre 5 días hábiles más tarde y cambian de fecha 12 actividades.',
      ),
    ).toBeTruthy();
    expect(screen.queryByLabelText('Conservan su fecha')).toBeNull();
    expect(pedidas('/iniciar')).toEqual([]);
  });

  it('dice cuáles conservan su fecha, la que les tocaría y cuáles quedan antes de la junta', async () => {
    previa = () =>
      Promise.resolve(
        recorrido({
          conservan: [
            conservada({ antes_de_la_junta: true }),
            conservada({
              actividad_id: 'a2',
              descripcion: 'Losa',
              etapa_descripcion: null,
              contratista: null,
              motivo: 'iniciada',
              fecha_inicio: null,
              inicio_con_la_obra: null,
            }),
          ],
          esperan: 4,
        }),
      );
    abrir();
    const conservan = await screen.findByLabelText('Conservan su fecha');
    expect(conservan.textContent).toBe(
      'Conservan su fecha (2)1 antes de la junta' +
        'Asignadas a un contratista (1). Sus fechas cambian con una reprogramación.' +
        'Muro · PLANTA BAJA · AlbañileríaMuros del Norte' +
        'Inicio 12 mar 31; le tocaría el 18 mar 31 Antes de la junta' +
        'Ya empezaron (1). Losa · PLANTA BAJATérmino 14 mar 31; le tocaría el 20 mar 31' +
        'Las que van detrás de ellas (4) se recorren cuando esas se reprogramen.',
    );
  });

  it('se calcula con la fecha completa, y mientras tanto no se puede declarar', async () => {
    abrir();
    await waitFor(() => expect(boton()?.disabled).toBe(false));
    const alAbrir = pedidas('/previa').length;
    let responder: (r: ProgramaRecorridoRespuesta) => void = () => {};
    previa = () => new Promise((resolve) => (responder = resolve));
    // Lo que entrega el campo mientras se teclea el año.
    for (const aMedias of ['', '0002-03-10', '0020-03-10', '0203-03-10']) {
      poner(aMedias);
      expect(boton()?.disabled).toBe(true);
    }
    expect(pedidas('/previa')).toHaveLength(alAbrir);
    poner('2031-03-10');
    expect(screen.getByText('Calculando qué se mueve…')).toBeTruthy();
    expect(boton()?.disabled).toBe(true);
    await waitFor(() => expect(pedidas('/previa').slice(alAbrir)).toEqual(['2031-03-10']));
    responder(recorrido({ dias: 0, recorridas: 0 }));
    expect(await screen.findByText('El programa queda igual.')).toBeTruthy();
    expect(boton()?.disabled).toBe(false);
  });

  it('al declararla dice qué pasó, y guardar otro dato no regresa el inicio planeado', async () => {
    previa = () => Promise.resolve(recorrido({ conservan: [conservada()] }));
    abrir();
    poner('2031-03-10');
    await waitFor(() => expect(boton()?.disabled).toBe(false));
    fireEvent.click(boton()!);
    const quedo = await screen.findByRole('region', { name: 'El programa arranca con la obra' });
    expect(quedo.textContent).toContain(
      'El arranque planeado era el 03 mar 31: el programa se recorrió 5 días hábiles más tarde y cambiaron de fecha 12 actividades.',
    );
    expect(within(quedo).getByLabelText('Conservan su fecha').textContent).toContain('Muro');
    expect(pedidas('/iniciar')).toEqual(['2031-03-10']);
    expect(screen.queryByRole('heading', { name: 'Junta de arranque' })).toBeNull();
    expect(screen.getByText('Iniciada')).toBeTruthy();

    expect(screen.getByLabelText<HTMLInputElement>('Inicio').value).toBe('2031-03-10');
    const guardar = screen.getByRole<HTMLButtonElement>('button', { name: 'Guardar cambios' });
    expect(guardar.disabled).toBe(true);
    fireEvent.change(screen.getByLabelText('Clave'), { target: { value: 'CASA 02' } });
    fireEvent.click(guardar);
    await waitFor(() => expect(guardada.clave).toBe('CASA 02'));
    expect(guardada.fecha_inicio).toBe('2031-03-10');
  });

  it('si el programa no se movió, solo cambia el estatus', async () => {
    previa = () => Promise.resolve(recorrido({ arranque_anterior: null, dias: 0, recorridas: 0 }));
    abrir();
    expect(await screen.findByText(/^La obra no tiene fecha de inicio/)).toBeTruthy();
    fireEvent.click(boton()!);
    expect(await screen.findByText('Iniciada')).toBeTruthy();
    expect(boton()).toBeNull();
    expect(screen.queryByText('El programa arranca con la obra')).toBeNull();
  });

  it('las demás pantallas vuelven a pedir sus fechas', async () => {
    const consultas = cliente();
    const programa = ['/api/v1/obras/o1/programa'];
    consultas.setQueryData(programa, { actividades: [] });
    abrir({ consultas });
    await waitFor(() => expect(boton()?.disabled).toBe(false));
    const calculadas = pedidas('/previa').length;
    fireEvent.click(boton()!);
    await screen.findByText('Iniciada');
    expect(consultas.getQueryState(programa)?.isInvalidated).toBe(true);
    // La previa no: con la obra iniciada el servidor la rechaza.
    expect(pedidas('/previa')).toHaveLength(calculadas);
  });

  it('se vuelve a calcular si antes se cambia el inicio de la obra', async () => {
    abrir();
    await screen.findByText(/5 días hábiles/);
    previa = () => Promise.resolve(recorrido({ arranque_anterior: '2031-03-05', dias: 3 }));
    fireEvent.change(screen.getByLabelText('Inicio'), { target: { value: '2031-03-05' } });
    fireEvent.click(screen.getByRole('button', { name: 'Guardar cambios' }));
    expect(await screen.findByText(/^El arranque planeado es el 05 mar 31: .* 3 días/)).toBeTruthy();
  });

  it('si la fecha no se puede, lo dice sin declarar nada y deja poner otra', async () => {
    const rechazar = () =>
      Promise.reject(new ErrorApi('La junta no puede ser después del fin de la obra.', 422));
    previa = rechazar;
    abrir();
    expect((await screen.findByRole('alert')).textContent).toContain('después del fin de la obra');
    fireEvent.click(boton()!);
    await waitFor(() => expect(pedidas('/iniciar')).toHaveLength(1));
    expect(await screen.findByRole('alert')).toBeTruthy();
    expect(screen.getByText('Pendiente')).toBeTruthy();

    previa = () => Promise.resolve(recorrido());
    poner('2031-03-10');
    expect(await screen.findByText(/5 días hábiles más tarde/)).toBeTruthy();
    expect(screen.queryByRole('alert')).toBeNull();
  });

  it('a quien no la declara no se le calcula nada', async () => {
    abrir({ rol: 'supervisor' });
    expect(await screen.findByText('Partidas')).toBeTruthy();
    expect(screen.queryByText('Junta de arranque')).toBeNull();
    expect(pedidas('/previa')).toEqual([]);
  });
});
