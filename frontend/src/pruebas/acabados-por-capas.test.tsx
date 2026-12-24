/**
 * Acabados del muro por capas (A1e): la pila de cada cara en el artefacto, el catálogo, las tarjetas del muro, actualizar los muros de la hoja y
 * elegir la partida en Presupuesto. Los datos son completos, con la forma del contrato; aquí no se calcula nada de lo que mide el servidor.
 */

import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import type { CapaDeAcabado, CapaDeComposicion, CapasDeUnMuro, LadoDelMuroConCapas, RenglonDeCapaDelMuro } from '@/api/generado/modelo';

const m = vi.hoisted(() => ({
  catalogo: [] as unknown[],
  muro: undefined as unknown,
  hoja: undefined as unknown,
  partidas: undefined as unknown,
  buscados: [] as unknown[],
  rol: 'control_obra',
  semilla: vi.fn(),
  crear: vi.fn(),
  cambiar: vi.fn(),
  ajustar: vi.fn(),
  volver: vi.fn(),
  actualizar: vi.fn(),
  elegir: vi.fn(),
}));

function mutacion(f: unknown) {
  return () => ({ mutateAsync: f, isPending: false });
}

vi.mock('@/api/generado/acabados-del-muro-por-capas/acabados-del-muro-por-capas', () => ({
  getListarCapasApiV1CapasDeAcabadoGetQueryKey: () => ['capas'],
  getVerSemillaDeCapasApiV1SemillaDeCapasGetQueryKey: () => ['semilla'],
  getCapasDelMuroApiV1TrazosTrazoIdMuroCapasGetQueryKey: (id: string) => ['muro-capas', id],
  getPartidasDeCapaApiV1ObrasObraIdPartidasDeCapaGetQueryKey: (id: string) => ['partidas', id],
  getVerActualizacionDeLaHojaApiV1PlanosPlanoIdMuroPlantillasPlantillaIdActualizarGetQueryKey: () => ['hoja'],
  useListarCapasApiV1CapasDeAcabadoGet: () => ({ data: m.catalogo, isSuccess: true, isLoading: false, isError: false }),
  useCargarSemillaDeCapasApiV1SemillaDeCapasPost: mutacion(m.semilla),
  useCrearCapaApiV1CapasDeAcabadoPost: mutacion(m.crear),
  useCambiarCapaApiV1CapasDeAcabadoCapaIdPut: mutacion(m.cambiar),
  useCapasDelMuroApiV1TrazosTrazoIdMuroCapasGet: () => ({ data: m.muro, isError: false }),
  useAjustarCapasDelMuroApiV1TrazosTrazoIdMuroCapasPut: mutacion(m.ajustar),
  useVolverAlArtefactoApiV1TrazosTrazoIdMuroCapasDelete: mutacion(m.volver),
  useVerActualizacionDeLaHojaApiV1PlanosPlanoIdMuroPlantillasPlantillaIdActualizarGet: () => ({ data: m.hoja }),
  useActualizarLaHojaApiV1PlanosPlanoIdMuroPlantillasPlantillaIdActualizarPost: mutacion(m.actualizar),
  usePartidasDeCapaApiV1ObrasObraIdPartidasDeCapaGet: () => ({ data: m.partidas }),
  useElegirPartidaDeCapaApiV1ObrasObraIdPartidasDeCapaPut: mutacion(m.elegir),
}));
vi.mock('@/api/generado/niveles-de-obra/niveles-de-obra', () => ({
  useNivelesDeLaObraApiV1ObrasObraIdNivelesGet: () => ({ data: { niveles: [{ id: 'pb', descripcion: 'Planta baja' }] } }),
}));
vi.mock('@/api/generado/catalogo-guia/catalogo-guia', () => ({
  useBuscarConceptosApiV1CuantificadorCatalogoDeConceptosGet: () => ({ data: m.buscados, isSuccess: true }),
}));
vi.mock('@/api/generado/cuantificacion/cuantificacion', () => ({
  getEstadoDeCuantificacionApiV1ObrasObraIdCuantificacionGetQueryKey: () => ['estado'],
  getRastroDeArtefactosApiV1ObrasObraIdArtefactosRastroGetQueryKey: () => ['rastro'],
}));
vi.mock('@/app/queryClient', () => ({ queryClient: { invalidateQueries: vi.fn(), setQueryData: vi.fn() } }));
vi.mock('@/app/sesion', () => ({ useSesion: () => ({ sesion: { rol: m.rol } }) }));

import { queryClient } from '@/app/queryClient';
import { ActualizarLaHoja } from '@/cuantificador/ActualizarLaHoja';
import { CapasDelMuro } from '@/cuantificador/CapasDelMuro';
import { capasDe, m2PorMetro, peticionDeCapas, primeraQueFalta, SIN_CAPAS } from '@/cuantificador/elementos/capas';
import { CapasDelArtefacto } from '@/cuantificador/elementos/CapasDelArtefacto';
import { CatalogoDeCapas } from '@/cuantificador/elementos/CatalogoDeCapas';
import { borradorVacio, cambio, peticionDe } from '@/cuantificador/elementos/plantillaDeMuro';
import { caraDelMuro } from '@/cuantificador/formas';
import { ElegirPartidaDeCapa, PartidasElegidas } from '@/cuantificador/panel-lateral/ElegirPartidaDeCapa';

/** «Partes: N suben» y «Revisar y enviar» usan esta consulta: se invalida por su prefijo. */
const DIFERENCIAS_DE_PARTES = { queryKey: ['/api/v1/obras/o/partes/diferencias'] };

const concepto = (cara: 'interior' | 'fachada', clave: string, desde = '0', hasta: string | null = null) => ({
  cara, clave, concepto_id: `id-${clave}`, desde_m: desde, hasta_m: hasta, descripcion: `Concepto ${clave}`, unidad: 'm2',
});
const capaDeCatalogo = (id: string, nombre: string, dibujo: CapaDeAcabado['dibujo'], conceptos: CapaDeAcabado['conceptos']): CapaDeAcabado => ({
  id, nombre, dibujo, sigue_bajo_azulejo: dibujo === 'repello', orden: 0, activa: true, conceptos,
});
const REPELLO = capaDeCatalogo('rep', 'Repello', 'repello', [
  concepto('interior', 'ALB-01010', '0', '3'), concepto('interior', 'ALB-01012', '3'),
  concepto('fachada', 'ALB-01210', '0', '3'), concepto('fachada', 'ALB-01212', '3'),
]);
const FINA = capaDeCatalogo('fin', 'Fina', 'fina', [concepto('interior', 'ACA-01010'), concepto('fachada', 'ACA-20011')]);
const TITAN = capaDeCatalogo('tit', 'Pintura Titan', 'pintura', [concepto('interior', 'ACA-03025'), concepto('fachada', 'ACA-03047')]);
const EXTERIOR = capaDeCatalogo('ext', 'Pintura exterior', 'pintura', [concepto('interior', 'ACA-03047'), concepto('fachada', 'ACA-03047')]);
const CHAPEO = capaDeCatalogo('cha', 'Chapeo de piedra', 'piedra', [concepto('fachada', 'ACA-05010')]);
const CATALOGO = [REPELLO, FINA, TITAN, EXTERIOR, CHAPEO];

/** Una capa ya guardada en un artefacto o un muro: la copia de la del catálogo para esa cara. */
const guardada = (capa: CapaDeAcabado, cara: 'interior' | 'fachada', uid: string) => ({
  uid, capa_id: capa.id, nombre: capa.nombre, dibujo: capa.dibujo, sigue_bajo_azulejo: capa.sigue_bajo_azulejo,
  conceptos: capa.conceptos.filter((c) => c.cara === cara).map((c) => ({ concepto_id: c.concepto_id, clave: c.clave, desde_m: c.desde_m ?? '0', hasta_m: c.hasta_m ?? null })),
});

const medida = (lado: 'a' | 'b', uid: string, clave: string, cantidad: string): CapaDeComposicion => ({
  lado, cara: 'interior', uid, nombre: 'Repello', concepto_clave: clave, unidad: 'm2', desde_m: '0', hasta_m: null, cantidad,
});

beforeEach(() => {
  m.catalogo = CATALOGO;
  m.rol = 'control_obra';
  m.muro = undefined;
  m.hoja = undefined;
  m.partidas = undefined;
  m.buscados = [];
  vi.mocked(queryClient.invalidateQueries).mockClear();
  for (const f of [m.semilla, m.crear, m.cambiar, m.ajustar, m.volver, m.actualizar, m.elegir]) f.mockReset();
});

describe('Las capas como datos', () => {
  it('lo guardado se manda tal cual y lo recién elegido solo dice de qué capa se copia; sin capas, null', () => {
    const vieja = guardada(REPELLO, 'interior', 'c1');
    const nueva = { ...guardada(FINA, 'interior', 'n1'), nueva: true };
    expect(peticionDeCapas({ interior: [vieja, nueva], fachada: [] })).toEqual({ interior: [vieja, { uid: 'n1', capa_id: 'fin' }], fachada: [] });
    expect(peticionDeCapas(SIN_CAPAS)).toBeNull();
    expect(capasDe(null)).toEqual(SIN_CAPAS);
  });

  it('entran al borrador de la plantilla y cambiarlas cuenta como cambio', () => {
    const b = { ...borradorVacio(), nombre: 'Muro' };
    const conCapas = { ...b, capas: { interior: [guardada(REPELLO, 'interior', 'c1')], fachada: [] } };
    const r = peticionDe(conCapas);
    expect('peticion' in r && r.peticion.capas?.interior?.[0]?.capa_id).toBe('rep');
    expect(cambio(conCapas, null)).toBe(true);
  });

  it('«+ Capa» agrega la primera que falta sin repetir un concepto, y los m² por metro salen de un solo lado', () => {
    const puestas = [guardada(REPELLO, 'fachada', 'c1'), guardada(FINA, 'fachada', 'c2'), guardada(TITAN, 'fachada', 'c3')];
    // «Pintura exterior» comparte concepto con la Titan: se brinca.
    expect(primeraQueFalta(CATALOGO, 'fachada', puestas)?.nombre).toBe('Chapeo de piedra');
    const medidas = [medida('a', 'c1', 'ALB-01010', '18'), medida('a', 'c1', 'ALB-01012', '7.2'), medida('b', 'c1', 'ALB-01010', '18'), medida('b', 'c1', 'ALB-01012', '7.2')];
    expect(m2PorMetro(medidas, 'interior', 'c1', 6)).toEqual([{ clave: 'ALB-01010', m2: 3 }, { clave: 'ALB-01012', m2: 1.2 }]);
    expect(m2PorMetro([], 'interior', 'c1', 6)).toBeNull();
  });

  it('la cara A queda a la izquierda del sentido de trazo, con el cuerpo donde diga la alineación', () => {
    // Trazado hacia la derecha (Y hacia abajo): la izquierda es arriba.
    const eje = [[0, 10], [10, 10]] as const;
    expect(caraDelMuro(eje, 2, 'centro', 'a')).toEqual([[0, 9], [10, 9]]);
    expect(caraDelMuro(eje, 2, 'centro', 'b')).toEqual([[0, 11], [10, 11]]);
    expect(caraDelMuro(eje, 2, 'izquierda', 'a')).toEqual([[0, 8], [10, 8]]);
    expect(caraDelMuro(eje, 2, 'derecha', 'b')).toEqual([[0, 12], [10, 12]]);
    // Trazado hacia abajo: la izquierda es la derecha de la pantalla.
    expect(caraDelMuro([[5, 0], [5, 10]], 2, 'centro', 'a')).toEqual([[6, 0], [6, 10]]);
  });
});

describe('Artefacto › Acabados', () => {
  const capas = { interior: [guardada(REPELLO, 'interior', 'c1'), guardada(FINA, 'interior', 'c2')], fachada: [] };
  const pintar = (extra: Partial<Parameters<typeof CapasDelArtefacto>[0]> = {}) => {
    const onCambio = vi.fn();
    render(<CapasDelArtefacto capas={capas} ubicacion="interior" editable puedeEditarCatalogo onCambio={onCambio} medidas={[]} largoM={6} {...extra} />);
    return onCambio;
  };

  it('muestra cada cara con su corte, sus claves y «Sin medir todavía»; una cara sin capas lo dice', () => {
    pintar();
    const interior = screen.getByRole('region', { name: 'Interior' });
    expect(within(interior).getByRole('img', { name: 'Capas de interior: Repello, Fina' })).toBeInTheDocument();
    expect(interior).toHaveTextContent('ALB-01010, ALB-01012 · Sin medir todavía');
    expect(screen.getByRole('region', { name: 'Fachada' })).toHaveTextContent('Sin acabados');
    expect(interior).not.toHaveTextContent('0.00 m²');
  });

  it('dice dónde se usa cada lista; en la cara que la muestra no mide, solo las claves', () => {
    pintar({ capas: { interior: [guardada(REPELLO, 'interior', 'c1')], fachada: [guardada(FINA, 'fachada', 'c2')] }, medidas: [medida('a', 'c1', 'ALB-01010', '18')] });
    expect(screen.getByRole('region', { name: 'Interior' })).toHaveTextContent('En las caras que dan a un cuarto.');
    const fachada = screen.getByRole('region', { name: 'Fachada' });
    expect(fachada).toHaveTextContent('En las caras que dan a la calle.');
    expect(fachada).toHaveTextContent('ACA-20011');
    expect(fachada).not.toHaveTextContent(/Sin medir|no hay esta cara/);
  });

  it('con lo medido dice los m² por metro de cada banda, y en pretil la columna es «Hacia la azotea»', () => {
    pintar({ ubicacion: 'pretil', medidas: [medida('a', 'c1', 'ALB-01010', '18'), medida('a', 'c1', 'ALB-01012', '7.2')] });
    expect(screen.getByRole('region', { name: 'Hacia la azotea' })).toHaveTextContent('ALB-01010 3.00 m² · ALB-01012 1.20 m²');
  });

  it('sube, quita, agrega la que falta y no ofrece una capa que la cara ya tiene', () => {
    const onCambio = pintar();
    const selector = screen.getByRole('combobox', { name: 'Capa 1 de interior' });
    expect(within(selector).getAllByRole('option').map((o) => o.textContent)).toEqual(['Repello', 'Pintura Titan', 'Pintura exterior']);
    fireEvent.click(screen.getByRole('button', { name: 'Subir capa 2 de interior' }));
    expect(onCambio.mock.lastCall![0].interior.map((c: { nombre: string }) => c.nombre)).toEqual(['Fina', 'Repello']);
    fireEvent.click(screen.getByRole('button', { name: 'Quitar capa 1 de interior' }));
    expect(onCambio.mock.lastCall![0].interior.map((c: { nombre: string }) => c.nombre)).toEqual(['Fina']);
    fireEvent.click(screen.getByRole('button', { name: 'Agregar capa a interior' }));
    expect(onCambio.mock.lastCall![0].interior[2]).toMatchObject({ capa_id: 'tit', nueva: true });
    fireEvent.change(selector, { target: { value: 'tit' } });
    expect(onCambio.mock.lastCall![0].interior[0]).toMatchObject({ capa_id: 'tit', nueva: true });
  });

  it('muestra ahí mismo el motivo con que el servidor rechazó una capa, y en solo lectura no se edita', () => {
    pintar({ error: 'ACA-03047 ya está en la capa Pintura Titan de esta cara.', editable: false });
    expect(screen.getByRole('alert')).toHaveTextContent('ya está en la capa Pintura Titan');
    expect(screen.queryByRole('button', { name: /Agregar capa/ })).toBeNull();
    expect(screen.getByRole('combobox', { name: 'Capa 1 de interior' })).toBeDisabled();
  });
});

describe('Catálogo de capas', () => {
  it('vacío ofrece poner las de la casa y dice cuáles puso y cuáles no', async () => {
    m.catalogo = [];
    m.semilla.mockResolvedValue({
      agregadas: 1,
      capas: [{ nombre: 'Repello', estado: 'ya_esta' }, { nombre: 'Fina', estado: 'faltan_conceptos' }],
      avisos: ['«Fina» no se agrega: faltan en el catálogo ACA-01010.'],
    });
    render(<CatalogoDeCapas puedeEditar onCerrar={vi.fn()} />);
    fireEvent.click(screen.getByRole('button', { name: 'Poner las capas de la casa' }));
    await waitFor(() => expect(screen.getByRole('status')).toHaveTextContent('Se pusieron: Repello.'));
    expect(screen.getByRole('status')).toHaveTextContent('faltan en el catálogo ACA-01010');
  });

  it('lista los conceptos por cara y banda; quien no edita solo ve', () => {
    render(<CatalogoDeCapas puedeEditar={false} onCerrar={vi.fn()} />);
    expect(screen.getByRole('list', { name: 'Capas de acabado' })).toHaveTextContent('Interior: ALB-01010 (0 a 3 m), ALB-01012 (desde 3 m)');
    expect(screen.getAllByText('Sigue bajo azulejo')).toHaveLength(1);
    expect(screen.queryByRole('button', { name: /Editar|Nueva capa/ })).toBeNull();
  });

  it('da de alta una capa con un concepto del catálogo y su banda, y desactiva otra', async () => {
    m.buscados = [{ concepto_id: 'x1', clave: 'ACA-99', descripcion: 'Molde', unidad: 'm2' }];
    m.crear.mockResolvedValue({});
    m.cambiar.mockResolvedValue({});
    render(<CatalogoDeCapas puedeEditar onCerrar={vi.fn()} />);
    fireEvent.click(screen.getByRole('button', { name: 'Nueva capa' }));
    fireEvent.change(screen.getByLabelText('Nombre'), { target: { value: 'Estuco' } });
    fireEvent.click(screen.getByRole('button', { name: 'Agregar concepto de fachada' }));
    fireEvent.click(screen.getByRole('button', { name: /ACA-99/ }));
    fireEvent.change(screen.getByLabelText('Hasta de ACA-99 en fachada'), { target: { value: '3' } });
    fireEvent.click(screen.getByRole('button', { name: 'Guardar capa' }));
    await waitFor(() => expect(m.crear).toHaveBeenCalled());
    expect(m.crear.mock.calls[0]![0].data).toMatchObject({ nombre: 'Estuco', conceptos: [{ cara: 'fachada', concepto_id: 'x1', desde_m: 0, hasta_m: 3 }] });

    fireEvent.click(await screen.findByRole('button', { name: 'Editar Fina' }));
    fireEvent.click(screen.getByLabelText('Activa'));
    fireEvent.click(screen.getByRole('button', { name: 'Guardar capa' }));
    await waitFor(() => expect(m.cambiar).toHaveBeenCalled());
    expect(m.cambiar.mock.calls[0]![0]).toMatchObject({ capaId: 'fin', data: { activa: false } });
  });
});

const renglon = (extra: Partial<RenglonDeCapaDelMuro>): RenglonDeCapaDelMuro => ({
  uid: 'c1', nombre: 'Repello', dibujo: 'repello', cara: 'interior', concepto_id: 'id-ALB-01010', clave: 'ALB-01010', descripcion: '', unidad: 'm2',
  desde_m: '0', hasta_m: '3', m2: '18', partida_id: 'p', partida: 'ALBAÑILERÍAS PB', cuenta: true, motivo: null, ...extra,
});
const lado = (extra: Partial<LadoDelMuroConCapas>): LadoDelMuroConCapas => ({
  lado: 'a', cara: 'interior', cara_elegida: null, capas_elegidas: false, capas: [guardada(REPELLO, 'interior', 'c1')],
  da_a: [{ nombre: 'Recámara 1', cara: 'interior', desde_m: '0', hasta_m: '3' }], renglones: [renglon({})], ...extra,
});
const muro = (lados: LadoDelMuroConCapas[]): CapasDeUnMuro => ({ trazo_id: 't1', plantilla_id: 'v1', plantilla: 'Muro', lados, avisos: [] });

describe('Panel del muro › Acabados', () => {
  const fachada = lado({
    lado: 'b', cara: 'fachada', cara_elegida: 'fachada', capas: [guardada(FINA, 'fachada', 'c2')],
    da_a: [{ nombre: 'la calle', cara: 'fachada', desde_m: '0', hasta_m: '3' }],
    renglones: [renglon({ uid: 'c2', nombre: 'Fina', cara: 'fachada', clave: 'ACA-20011', m2: null, partida: null, cuenta: false, motivo: 'Elige su partida' })],
  });

  it('una tarjeta por cara dice a qué da, con sus m² y por qué no cuenta; enfocarla marca ese lado', () => {
    m.muro = muro([lado({}), fachada]);
    const onMarcar = vi.fn();
    render(<CapasDelMuro trazoId="t1" onCambio={vi.fn()} onMarcar={onMarcar} />);
    const interior = screen.getByRole('region', { name: 'Hacia Recámara 1' });
    expect(interior).toHaveTextContent('18.00 m²');
    expect(interior).toHaveTextContent('ALBAÑILERÍAS PB');
    expect(interior).not.toHaveTextContent('Volver al artefacto');
    const calle = screen.getByRole('region', { name: 'Hacia la calle' });
    expect(calle).toHaveTextContent('Sin medir todavía');
    expect(calle).toHaveTextContent('No cuenta: Elige su partida');
    expect(calle).toHaveTextContent('Cambiada a mano.');
    fireEvent.focus(calle);
    expect(onMarcar).toHaveBeenLastCalledWith('b');
    expect(calle).toHaveAttribute('aria-current', 'true');
    fireEvent.click(interior);
    expect(onMarcar).toHaveBeenLastCalledWith('a');
  });

  it('no muestra las bandas a las que el muro no llega; una capa sin ninguna queda en cero', () => {
    m.muro = muro([
      lado({
        capas: [guardada(REPELLO, 'interior', 'c1'), guardada(FINA, 'interior', 'c2')],
        renglones: [
          renglon({}),
          renglon({ concepto_id: 'x', clave: 'ALB-01012', desde_m: '3', hasta_m: null, m2: '0', partida: null, cuenta: false, motivo: 'En este muro no hay m² en esa banda.' }),
          renglon({ uid: 'c2', nombre: 'Fina', concepto_id: 'y', clave: 'ACA-01010', m2: '0', partida: null, cuenta: false, motivo: 'En este muro no hay m² en esa banda.' }),
        ],
      }),
    ]);
    render(<CapasDelMuro trazoId="t1" onCambio={vi.fn()} />);
    const tarjeta = screen.getByRole('region', { name: 'Hacia Recámara 1' });
    expect(tarjeta).not.toHaveTextContent('ALB-01012');
    expect(tarjeta).not.toHaveTextContent('No cuenta');
    expect(tarjeta.querySelector('[data-capa="Fina"]')).toHaveTextContent('Fina0.00 m²');
  });

  it('el renglón en duda ofrece ir a elegir su partida en vez de listar las rutas', () => {
    m.muro = muro([lado({ renglones: [renglon({ cuenta: false, partida: null, motivo: 'ALB-01010 en Planta baja puede ir en: A, B.', motivo_clave: 'elige_su_partida' })] })]);
    const ir = vi.fn();
    render(<CapasDelMuro trazoId="t1" onCambio={vi.fn()} onElegirPartida={ir} />);
    expect(screen.queryByText(/puede ir en/)).toBeNull();
    fireEvent.click(screen.getByRole('button', { name: 'Elige su partida de ALB-01010' }));
    expect(ir).toHaveBeenCalled();
  });

  it('cambia las capas de una cara, la vuelve fachada y vuelve al artefacto', async () => {
    m.muro = muro([lado({}), fachada]);
    m.ajustar.mockResolvedValue(muro([lado({}), fachada]));
    m.volver.mockResolvedValue(muro([lado({})]));
    const onCambio = vi.fn();
    render(<CapasDelMuro trazoId="t1" onCambio={onCambio} />);
    fireEvent.click(screen.getByRole('button', { name: 'Cambiar las capas hacia Recámara 1' }));
    fireEvent.click(screen.getByRole('button', { name: 'Agregar capa a hacia Recámara 1' }));
    await waitFor(() => expect(m.ajustar).toHaveBeenCalledTimes(1));
    expect(m.ajustar.mock.calls[0]![0]).toEqual({
      trazoId: 't1',
      data: { lado: 'a', capas: [guardada(REPELLO, 'interior', 'c1'), { uid: 'n1', capa_id: 'fin' }] },
    });
    await waitFor(() => expect(onCambio).toHaveBeenCalled());
    const interior = screen.getByRole('region', { name: 'Hacia Recámara 1' });
    fireEvent.click(within(interior).getByRole('button', { name: 'Esta cara es fachada' }));
    await waitFor(() => expect(m.ajustar).toHaveBeenCalledTimes(2));
    expect(m.ajustar.mock.calls[1]![0]).toEqual({ trazoId: 't1', data: { lado: 'a', cara: 'fachada' } });
    fireEvent.click(screen.getByRole('button', { name: 'Volver al artefacto' }));
    await waitFor(() => expect(m.volver).toHaveBeenCalledWith({ trazoId: 't1', params: { lado: 'b' } }));
  });

  it('el rechazo del servidor se dice en la tarjeta que se está editando', async () => {
    m.muro = muro([lado({})]);
    m.ajustar.mockRejectedValue(new Error('La capa Fina ya está en esta cara.'));
    render(<CapasDelMuro trazoId="t1" onCambio={vi.fn()} />);
    fireEvent.click(screen.getByRole('button', { name: 'Esta cara es fachada' }));
    await waitFor(() => expect(within(screen.getByRole('region', { name: 'Hacia Recámara 1' })).getByRole('alert')).toHaveTextContent('ya está en esta cara'));
  });

  it('un artefacto sin capas lo dice y ofrece abrirlo; un muro sin artefacto no muestra el bloque', () => {
    m.muro = muro([lado({ capas: [], renglones: [] })]);
    const abrir = vi.fn();
    const { unmount } = render(<CapasDelMuro trazoId="t1" onCambio={vi.fn()} onAbrirArtefacto={abrir} />);
    expect(screen.getByText('Este artefacto no trae acabados.')).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'Abrir el artefacto' }));
    expect(abrir).toHaveBeenCalledWith('v1');
    unmount();
    m.muro = { ...muro([lado({})]), plantilla_id: null };
    render(<CapasDelMuro trazoId="t1" onCambio={vi.fn()} />);
    expect(screen.queryByRole('group', { name: 'Acabados del muro' })).toBeNull();
  });
});

describe('Actualizar los muros de la hoja', () => {
  const hoja = (muros: number) => ({
    plano_id: 'h', muros, trazos: [], desde_versiones: [1], cambia: [{ campo: 'material', de: 'block_hueco', a: 'tabique_rojo' }],
    cambian_las_capas: true, capas_antes: null, capas_despues: { interior: [guardada(REPELLO, 'interior', 'c1')], fachada: [] },
    hacia: { id: 'v2', nombre: 'Muro', version: 2, tipo: 'tabique' }, avisos: [],
  });

  it('con un solo muro no se ofrece', () => {
    m.hoja = hoja(1);
    const { container } = render(<ActualizarLaHoja planoId="h" plantillaId="v1" onActualizada={vi.fn()} onError={vi.fn()} />);
    expect(container).toBeEmptyDOMElement();
  });

  it('dice qué cambia antes de confirmar y luego los pasa todos', async () => {
    m.hoja = hoja(3);
    m.actualizar.mockResolvedValue({ actualizados: 3, hacia: { version: 2 } });
    const listo = vi.fn();
    render(<ActualizarLaHoja planoId="h" plantillaId="v1" onActualizada={listo} onError={vi.fn()} />);
    fireEvent.click(screen.getByRole('button', { name: 'Actualizar los 3 de esta hoja' }));
    const cambios = screen.getByRole('list', { name: 'Lo que cambia' });
    expect(cambios).toHaveTextContent('3 muros pasan de la versión 1 a la 2.');
    expect(cambios).toHaveTextContent('Material: block_hueco → tabique_rojo');
    expect(cambios).toHaveTextContent('Acabados después: Interior: Repello. Fachada: sin acabados.');
    expect(m.actualizar).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole('button', { name: 'Confirmar' }));
    await waitFor(() => expect(listo).toHaveBeenCalledWith('3 muros de la hoja pasan a la versión 2.'));
    expect(m.actualizar).toHaveBeenCalledWith({ planoId: 'h', plantillaId: 'v1' });
  });
});

describe('Presupuesto › Elige su partida', () => {
  const porElegir = {
    concepto_id: 'k', clave: 'ALB-01010', descripcion: 'Repellado', planta_id: 'pb', planta: 'Planta baja', fachada: false, m2: '246.6', muros: 31,
    opciones: [
      { nodo_id: 'n1', nombre: 'REPELLADO', ruta: ['PLANTA BAJA', 'ALBAÑILERÍAS'] },
      { nodo_id: 'n2', nombre: 'REPELLADO', ruta: ['PLANTA BAJA', 'CHIMENEA'] },
    ],
  };
  const pintar = () => render(<ElegirPartidaDeCapa obraId="o"><p>filas de siempre</p></ElegirPartidaDeCapa>);

  it('una fila por concepto con sus muros y las partidas con su ruta; al elegir se guarda para la obra', async () => {
    m.partidas = { obra_id: 'o', elegidas: [], por_elegir: [porElegir] };
    m.elegir.mockResolvedValue({ obra_id: 'o', elegidas: [], por_elegir: [] });
    pintar();
    const fila = screen.getByTestId('partida-por-elegir');
    expect(fila).toHaveTextContent('31 muros');
    expect(fila).toHaveTextContent('PLANTA BAJA › CHIMENEA');
    fireEvent.click(within(fila).getByRole('button', { name: /CHIMENEA/ }));
    await waitFor(() => expect(m.elegir).toHaveBeenCalledWith({ obraId: 'o', data: { concepto_id: 'k', planta_id: 'pb', fachada: false, nodo_id: 'n2' } }));
    await waitFor(() => expect(queryClient.invalidateQueries).toHaveBeenCalledWith(DIFERENCIAS_DE_PARTES));
  });

  const elegida = { concepto_id: 'k', clave: 'ALB-01010', planta_id: 'pb', fachada: false, nodo_id: 'n2', partida: 'REPELLADO DE CHIMENEA' };

  it('lo elegido se puede quitar; solo Costos y Control de obra lo ven', async () => {
    m.partidas = { obra_id: 'o', elegidas: [elegida], por_elegir: [] };
    m.elegir.mockResolvedValue({ obra_id: 'o', elegidas: [], por_elegir: [porElegir] });
    const { unmount } = render(<PartidasElegidas obraId="o" />);
    expect(screen.getByRole('list', { name: 'Partidas elegidas' })).toHaveTextContent('ALB-01010 · Planta baja → REPELLADO DE CHIMENEA');
    fireEvent.click(screen.getByRole('button', { name: 'Quitar la partida de ALB-01010 en Planta baja' }));
    await waitFor(() => expect(m.elegir).toHaveBeenCalledWith({ obraId: 'o', data: { concepto_id: 'k', planta_id: 'pb', fachada: false, nodo_id: null } }));
    await waitFor(() => expect(queryClient.invalidateQueries).toHaveBeenCalledWith(DIFERENCIAS_DE_PARTES));
    unmount();
    m.rol = 'residente';
    const { container } = render(<PartidasElegidas obraId="o" />);
    expect(container).toBeEmptyDOMElement();
  });

  it('quien no es Costos ni Control de obra no elige; sin opciones quedan las filas de siempre', () => {
    m.rol = 'residente';
    m.partidas = { obra_id: 'o', elegidas: [], por_elegir: [porElegir] };
    const { unmount } = pintar();
    expect(screen.getByRole('button', { name: /CHIMENEA/ })).toBeDisabled();
    unmount();
    m.partidas = { obra_id: 'o', elegidas: [], por_elegir: [] };
    pintar();
    expect(screen.getByText('filas de siempre')).toBeInTheDocument();
  });
});
