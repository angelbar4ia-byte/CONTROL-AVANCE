/**
 * Quitar el arranque fijo a toda la obra o a un frente de una sola vez: a quién se le ofrece,
 * a quiénes alcanza y qué se ve antes de confirmar. Las reglas están en el servidor.
 */

import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import type { ArranquesQuitadosRespuesta, SucesoraDeEdicionRespuesta } from '@/api/generado/modelo';
import type { Rol } from '@/shell/navegacion';

const m = vi.hoisted(() => ({ rol: 'control_obra' as Rol, peticion: vi.fn() }));
vi.mock('@/app/sesion', () => ({ useSesion: () => ({ sesion: { rol: m.rol } }) }));
vi.mock('@/api/cliente', async (original) => ({
  ...(await original<object>()),
  peticion: m.peticion,
}));

import { cuantasPorSoltar, type FilaGantt } from '@/programacion/filas';
import Programacion from '@/programacion/Programacion';

const actividad = (
  id: string,
  descripcion: string,
  frente_id: string | null,
  cambios: Record<string, unknown> = {},
) => ({
  id,
  descripcion,
  frente_id,
  frente_de_etapa_id: frente_id,
  etapa_descripcion: null,
  nivel_descripcion: 'PLANTA BAJA',
  duracion_dias: '2',
  inicio_dias: '4.0',
  dependencias: [],
  tramos: [],
  contratista: null,
  fecha_inicio: '2026-03-02',
  fecha_termino: '2026-03-04',
  avance_pct: '0',
  estatus: 'pendiente',
  holgura: '0',
  desfase: '0',
  ...cambios,
});

const ACTIVIDADES = [
  actividad('a1', 'Castillos', 'f-est'),
  actividad('a2', 'Losa', 'f-est'),
  actividad('a3', 'Muro', 'f-alb', { contratista: 'Muros del Norte' }),
  actividad('a4', 'Aplanado', 'f-alb', { avance_pct: '10' }),
  actividad('a5', 'Zoclo', 'f-alb', { inicio_dias: null }),
  actividad('a6', 'Limpieza', null),
];

const mueve = (
  actividad_id: string,
  motivo: SucesoraDeEdicionRespuesta['motivo'] = null,
): SucesoraDeEdicionRespuesta => ({
  actividad_id,
  inicio_anterior: '2026-03-02',
  inicio_nuevo: '2026-03-05',
  termino_anterior: '2026-03-04',
  termino_nuevo: '2026-03-07',
  motivo,
  cuadrillas: 1,
  cuadrillas_sugeridas: null,
});

let obra: Record<string, unknown>;
let respuesta: ArranquesQuitadosRespuesta;
let alQuitar: () => Promise<unknown>;

beforeEach(() => {
  m.rol = 'control_obra';
  obra = { id: 'o1', clave: 'CASA 01', estatus: 'iniciada', fecha_inicio: '2026-03-02' };
  respuesta = { sueltas: ['a1', 'a2'], conservan: [], afectadas: [mueve('a2')] };
  alQuitar = () => Promise.resolve(respuesta);
  m.peticion.mockReset().mockImplementation(({ url }: { url: string }) => {
    if (url.endsWith('/arranques-fijos/quitar')) return alQuitar();
    if (url.endsWith('/arranques-fijos/previa')) return Promise.resolve(respuesta);
    if (url.endsWith('/obras')) return Promise.resolve([obra]);
    if (url.endsWith('/programa')) return Promise.resolve({ versiones: [], actividades: ACTIVIDADES });
    if (url.endsWith('/ruta-critica'))
      return Promise.resolve({
        fecha_corte: '2026-03-02',
        calendario: { dias_habiles: [1, 2, 3, 4, 5, 6] },
        actividades: ACTIVIDADES.map(({ id, ...a }) => ({ ...a, actividad_id: id })),
      });
    if (url.endsWith('/frentes'))
      return Promise.resolve([
        { id: 'f-est', clave: 'EST', nombre: 'Estructura', orden: 1 },
        { id: 'f-alb', clave: 'ALB', nombre: 'Albañilería', orden: 2 },
      ]);
    return Promise.resolve([]);
  });
});

async function abrir(rol: Rol = 'control_obra') {
  m.rol = rol;
  render(
    <QueryClientProvider
      client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}
    >
      <MemoryRouter initialEntries={['/ruta-critica']}>
        <Programacion />
      </MemoryRouter>
    </QueryClientProvider>,
  );
  await screen.findByRole('heading', { level: 3, name: /^EST/ });
}
const ofrecidos = () =>
  screen.queryAllByRole('button', { name: /^Quitar arranque fijo/ }).map((b) => b.textContent);
const abrirEn = (frente: RegExp) =>
  fireEvent.click(
    within(screen.getByRole('heading', { level: 3, name: frente })).getByRole('button', {
      name: /^Quitar arranque fijo/,
    }),
  );
const abrirTodaLaObra = () =>
  fireEvent.click(screen.getByRole('button', { name: 'Quitar arranque fijo (3)' }));
const pedidos = (ruta: 'previa' | 'quitar') =>
  m.peticion.mock.calls
    .map(([p]) => p as { url: string; data: unknown })
    .filter((p) => p.url.endsWith(`/arranques-fijos/${ruta}`))
    .map((p) => p.data);

describe('quitar varios arranques fijos', () => {
  it('se cuentan las que pueden moverse solas: ni las asignadas ni las que ya empezaron', () => {
    const fija = { arranqueFijo: true, contratista: null, avancePct: 0 } as FilaGantt;
    expect(
      cuantasPorSoltar([
        fija,
        { ...fija, arranqueFijo: false },
        { ...fija, contratista: 'Muros del Norte' },
        { ...fija, avancePct: 10 },
        // Mientras no se sabe si alguien la tiene, no se cuenta.
        { ...fija, contratista: undefined },
      ]),
    ).toBe(1);
  });

  it('se ofrece para la obra y para cada frente que tenga, aunque un filtro lo esconda', async () => {
    await abrir();
    expect(ofrecidos()).toEqual([
      'Quitar arranque fijo (3)',
      'Quitar arranque fijo (2)',
      'Quitar arranque fijo (1)',
    ]);
    fireEvent.change(screen.getByLabelText('Buscar actividad por descripción'), {
      target: { value: 'losa' },
    });
    expect(ofrecidos()).toEqual(['Quitar arranque fijo (3)', 'Quitar arranque fijo (2)']);
  });

  it.each<Rol>(['residente', 'super_intendente'])('al %s no se le ofrece', async (rol) => {
    await abrir(rol);
    expect(ofrecidos()).toEqual([]);
  });

  it('el frente dice qué cambia antes de quitar nada, y después avisa', async () => {
    await abrir();
    abrirEn(/^EST/);
    const caja = screen.getByRole('dialog', { name: 'Quitar arranque fijo · EST · Estructura' });
    const confirmar = await within(caja).findByRole('button', { name: 'Quitar a 2 actividades' });
    expect(within(caja).getByLabelText('Cambian de fecha').textContent).toBe(
      'Cambian de fecha (1)Losa · PLANTA BAJAInicio 02 mar 26 → 05 mar 26 · Término 04 mar 26 → 07 mar 26',
    );
    expect(pedidos('quitar')).toEqual([]);
    fireEvent.click(confirmar);
    expect(
      await screen.findByText(
        'Arranque fijo quitado a 2 actividades; cambió de fecha 1 actividad',
      ),
    ).toBeTruthy();
    expect(screen.queryByRole('dialog')).toBeNull();
    expect(pedidos('previa')).toEqual([{ frente_id: 'f-est' }]);
    expect(pedidos('quitar')).toEqual([{ frente_id: 'f-est' }]);
  });

  it('toda la obra y las que no tienen frente se piden cada una a su manera', async () => {
    await abrir();
    abrirTodaLaObra();
    await screen.findByRole('button', { name: 'Quitar a 2 actividades' });
    fireEvent.click(screen.getByRole('button', { name: 'Cancelar' }));
    abrirEn(/^Sin frente/);
    await screen.findByRole('button', { name: 'Quitar a 2 actividades' });
    expect(pedidos('previa')).toEqual([{}, { sin_frente: true }]);
    expect(pedidos('quitar')).toEqual([]);
  });

  it('dice cuáles lo conservan y cuáles no se mueven, y por qué', async () => {
    respuesta = {
      sueltas: ['a1'],
      conservan: [
        { actividad_id: 'a3', motivo: 'asignada' },
        { actividad_id: 'a4', motivo: 'iniciada' },
      ],
      afectadas: [mueve('a3', 'asignada')],
    };
    await abrir();
    abrirTodaLaObra();
    const conservan = await screen.findByLabelText('Lo conservan');
    expect(conservan.textContent).toContain('Lo conservan (2)');
    expect(conservan.textContent).toContain(
      'Asignadas a un contratista (1). Sus fechas cambian con una reprogramación.Muro · PLANTA BAJA',
    );
    expect(conservan.textContent).toContain('Ya empezaron (1). Aplanado · PLANTA BAJA');
    const quietas = screen.getByLabelText('No se mueven, aunque el cambio las empuja');
    expect(quietas.textContent).toContain('el cambio la empujaría al 05 mar 26');
    expect(screen.getByText('Ninguna cambia de fecha.')).toBeTruthy();
    expect(screen.getByRole('button', { name: 'Quitar a 1 actividad' })).toBeTruthy();
  });

  it('si a ninguna se le puede quitar, dice por qué y no hay nada que confirmar', async () => {
    obra = { ...obra, estatus: 'pendiente', fecha_inicio: null };
    respuesta = {
      sueltas: [],
      conservan: [{ actividad_id: 'a1', motivo: 'sin_fecha_de_arranque' }],
      afectadas: [],
    };
    await abrir();
    abrirTodaLaObra();
    expect(await screen.findByText('Por ahora no se le puede quitar a ninguna.')).toBeTruthy();
    expect(screen.getByLabelText('Lo conservan').textContent).toContain('junta de arranque');
    expect(screen.queryByText('La obra no ha arrancado')).toBeNull();
    expect(screen.queryByRole('button', { name: /^Quitar a \d/ })).toBeNull();
  });

  it.each([
    ['pendiente', true],
    ['iniciada', false],
  ])('con la obra %s, avisa que su día ya no se recorre con la junta: %s', async (estatus, avisa) => {
    obra = { ...obra, estatus };
    await abrir();
    abrirTodaLaObra();
    await screen.findByRole('button', { name: /^Quitar a \d/ });
    expect(screen.queryByText('La obra no ha arrancado') !== null).toBe(avisa);
  });

  it('un error no cierra la ventana, y el segundo intento es el mismo pedido', async () => {
    alQuitar = () => Promise.reject(new Error('Se cayó la red'));
    await abrir();
    abrirTodaLaObra();
    fireEvent.click(await screen.findByRole('button', { name: /^Quitar a \d/ }));
    expect(await screen.findByText('Se cayó la red')).toBeTruthy();
    alQuitar = () => Promise.resolve(respuesta);
    fireEvent.click(screen.getByRole('button', { name: /^Quitar a \d/ }));
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull());
    const claves = m.peticion.mock.calls
      .filter(([p]) => (p as { url: string }).url.endsWith('/quitar'))
      .map(([p, opciones]) => {
        const { headers } = opciones as { headers: (c: unknown) => Record<string, string> };
        return headers(p)['Idempotency-Key'];
      });
    expect(claves).toHaveLength(2);
    expect(new Set(claves).size).toBe(1);
  });
});
