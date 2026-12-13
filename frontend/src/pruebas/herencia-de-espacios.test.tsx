/**
 * Espacios por prototipo (0149) en pantalla: el panel de herencia de la obra (hereda / propio / no lo hereda), desvincular, volver a heredar y no heredar con la
 * confirmación que dice qué se pierde, los avisos y el espacio base del prototipo. Solo se pinta lo que responde el servidor; Control de obra escribe.
 */

import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';

const m = vi.hoisted(() => ({
  herencia: { current: undefined as unknown },
  avisos: { current: [] as unknown[] },
  bases: { current: [] as unknown[] },
  impacto: { current: undefined as unknown },
  desvincular: vi.fn(),
  volver: vi.fn(),
  noHeredar: vi.fn(),
  heredar: vi.fn(),
  marcar: vi.fn(),
  crearBase: vi.fn(),
  cambiarBase: vi.fn(),
  borrarBase: vi.fn(),
  actualizar: vi.fn(),
  publicar: vi.fn(),
  versionDeLaObra: { current: undefined as unknown },
  versiones: { current: undefined as unknown },
  sinPublicar: { current: undefined as unknown },
  mut: (f: unknown) => () => ({ mutateAsync: f, isPending: false }),
}));

vi.mock('@/api/generado/espacios-por-prototipo/espacios-por-prototipo', () => ({
  useHerenciaDeLaObraApiV1ObrasObraIdEspaciosHerenciaGet: () => ({ data: m.herencia.current }),
  useAvisosDeEspaciosApiV1ObrasObraIdEspaciosAvisosGet: () => ({ data: m.avisos.current }),
  useEspaciosDelPrototipoApiV1PrototiposPrototipoIdEspaciosGet: () => ({ data: m.bases.current }),
  useImpactoDeLaHerenciaApiV1EspaciosEspacioIdHerenciaImpactoGet: () => ({ data: m.impacto.current }),
  useDesvincularEspacioApiV1EspaciosEspacioIdDesvincularPost: m.mut(m.desvincular),
  useVolverAHeredarEspacioApiV1EspaciosEspacioIdVolverAHeredarPost: m.mut(m.volver),
  useNoHeredarEspacioApiV1EspaciosEspacioIdNoHeredarPost: m.mut(m.noHeredar),
  useHeredarEspacioBaseApiV1ObrasObraIdEspaciosHerenciaPlantillaIdHeredarPost: m.mut(m.heredar),
  useMarcarAvisosDeEspaciosApiV1ObrasObraIdEspaciosAvisosLeidosPost: m.mut(m.marcar),
  useCrearEspacioBaseApiV1PrototiposPrototipoIdEspaciosPost: m.mut(m.crearBase),
  useCambiarEspacioBaseApiV1EspaciosBasePlantillaIdPut: m.mut(m.cambiarBase),
  useBorrarEspacioBaseApiV1EspaciosBasePlantillaIdDelete: m.mut(m.borrarBase),
}));
vi.mock('@/api/generado/versiones-de-prototipo/versiones-de-prototipo', () => ({
  useVersionDeLaObraApiV1ObrasObraIdVersionDePrototipoGet: () => ({ data: m.versionDeLaObra.current }),
  useActualizarVersionDeLaObraApiV1ObrasObraIdVersionDePrototipoActualizarPost: m.mut(m.actualizar),
  useVersionesDelPrototipoApiV1PrototiposPrototipoIdVersionesGet: () => ({ data: m.versiones.current }),
  useDiferenciasDeVersionesApiV1PrototiposPrototipoIdVersionesDiferenciasGet: () => ({ data: m.sinPublicar.current }),
  usePublicarVersionApiV1PrototiposPrototipoIdVersionesPost: m.mut(m.publicar),
  useCotasDelPrototipoApiV1PrototiposPrototipoIdCotasGet: () => ({ data: [] }),
  useGuardarCotaDelPrototipoApiV1PrototiposPrototipoIdCotasNivelIdPut: m.mut(vi.fn()),
  useQuitarCotaDelPrototipoApiV1PrototiposPrototipoIdCotasNivelIdDelete: m.mut(vi.fn()),
}));
vi.mock('@/api/generado/catalogos/catalogos', () => ({ useListarNivelesApiV1NivelesGet: () => ({ data: [] }) }));
vi.mock('@/cuantificador/useTiposDeEspacio', () => ({ useTiposDeEspacio: () => undefined }));
vi.mock('@/app/queryClient', () => ({ queryClient: { invalidateQueries: vi.fn() } }));

import { HerenciaDeEspacios } from '@/cuantificador/HerenciaDeEspacios';
import { areaTecleada, herenciaDe, resumenDeCasas, textoDeLaConfirmacion } from '@/cuantificador/herenciaDeEspacios';

const P = (nombre: string, estado: string, extra: Record<string, unknown> = {}) => ({
  plantilla_id: `p-${nombre}`, nombre, tipo: 'recamara', nivel_id: null, nivel_numero: null, area_m2: null, version: 1, ramas: 0, estado,
  desfasado: false, espacio_id: estado === 'omitido' || estado === 'sin_heredar' ? null : `e-${nombre}`, espacio_nombre: nombre, motivo_omitido: null, ...extra,
});

function pintar(puedeEditar = true) {
  const onCambio = vi.fn();
  const onError = vi.fn();
  render(<HerenciaDeEspacios obraId="o1" puedeEditar={puedeEditar} onCambio={onCambio} onError={onError} />);
  return { onCambio, onError };
}

beforeEach(() => {
  for (const f of [m.desvincular, m.volver, m.noHeredar, m.heredar, m.marcar, m.crearBase, m.cambiarBase, m.borrarBase, m.actualizar, m.publicar]) f.mockReset().mockResolvedValue({});
  m.borrarBase.mockResolvedValue({ hereda: 2, desvinculadas: 1 });
  m.herencia.current = {
    obra_id: 'o1', prototipo_id: 'pr', prototipo_clave: 'CAS-1', prototipo_nombre: 'Casa', arbol_propio: false, avisos_sin_leer: 0,
    plantillas: [P('Recámara 1', 'hereda'), P('Baño', 'desvinculado', { desfasado: true, version: 3 }), P('Sala', 'omitido'), P('Patio', 'sin_heredar')],
  };
  m.avisos.current = [];
  m.bases.current = [];
  m.impacto.current = undefined;
  m.versionDeLaObra.current = undefined;
  m.versiones.current = undefined;
  m.sinPublicar.current = undefined;
});

describe('helpers', () => {
  it('lee una herencia desconocida como propia', () => {
    expect(herenciaDe(undefined)).toBe('propio');
    expect(herenciaDe('hereda')).toBe('hereda');
    expect(herenciaDe('desvinculado')).toBe('desvinculado');
  });
  it('arma el texto de la confirmación', () => {
    expect(textoDeLaConfirmacion(['a'], ['b'])).toBe('Se pierde: a. Se conserva: b.');
    expect(textoDeLaConfirmacion([], [])).toContain('No se pierde nada');
  });
  it('valida los m² del espacio base', () => {
    expect(areaTecleada('')).toBeNull();
    expect(areaTecleada('12,5')).toBe('12.5');
    expect(areaTecleada('0')).toBeUndefined();
    expect(areaTecleada('abc')).toBeUndefined();
  });
  it('resume las casas', () => {
    expect(resumenDeCasas({ hereda: 1, desvinculadas: 2, omitidas: 0 })).toBe('1 casa lo hereda · 2 desvinculadas · 0 no lo quieren');
  });
});

describe('HerenciaDeEspacios', () => {
  it('muestra «hereda de prototipo / propio» por espacio y el cambio del prototipo en la desvinculada', () => {
    pintar();
    const f = (n: string) => document.querySelector(`[data-testid="espacio-del-prototipo"][data-espacio="${n}"]`)!;
    expect(f('Recámara 1')).toHaveTextContent('Hereda del prototipo');
    expect(f('Baño')).toHaveTextContent('Propio (desvinculado)');
    expect(f('Baño')).toHaveTextContent('El prototipo cambió (v3)');
    expect(f('Sala')).toHaveTextContent('Esta casa no lo hereda');
    expect(f('Patio')).toHaveTextContent('Aún sin heredar');
  });

  it('no pinta nada si la obra no tiene prototipo', () => {
    m.herencia.current = { obra_id: 'o1', prototipo_id: null, plantillas: [], avisos_sin_leer: 0 };
    const { container } = render(<HerenciaDeEspacios obraId="o1" puedeEditar onCambio={vi.fn()} onError={vi.fn()} />);
    expect(container).toBeEmptyDOMElement();
  });

  it('desvincular no pide confirmación (no se pierde nada)', async () => {
    const { onCambio } = pintar();
    fireEvent.click(screen.getByRole('button', { name: 'Desvincular Recámara 1' }));
    await waitFor(() => expect(m.desvincular).toHaveBeenCalledWith({ espacioId: 'e-Recámara 1' }));
    expect(onCambio).toHaveBeenCalled();
  });

  it('volver a heredar avisa qué se pierde y solo corre al confirmar', async () => {
    m.impacto.current = { accion: 'volver_a_heredar', destructivo: true, pierde: ['los m² vuelven a los del prototipo'], conserva: ['se conservan los 2 muro(s)'], muros: 2, losas: 0, elementos: 0 };
    pintar();
    fireEvent.click(screen.getByRole('button', { name: 'Volver a heredar Baño' }));
    const dialogo = screen.getByTestId('confirmar-herencia');
    expect(dialogo).toHaveAttribute('data-destructivo', 'si');
    expect(within(dialogo).getByTestId('que-se-pierde')).toHaveTextContent('los m² vuelven a los del prototipo');
    expect(m.volver).not.toHaveBeenCalled();
    fireEvent.click(within(dialogo).getByRole('button', { name: 'Confirmar: volver a heredar' }));
    await waitFor(() => expect(m.volver).toHaveBeenCalledWith({ espacioId: 'e-Baño', data: { confirmar: true } }));
  });

  it('cancelar la confirmación no hace nada', () => {
    m.impacto.current = { accion: 'no_heredar', destructivo: true, pierde: ['x'], conserva: [], muros: 1, losas: 0, elementos: 0 };
    pintar();
    fireEvent.click(screen.getByRole('button', { name: 'No heredar Recámara 1' }));
    fireEvent.click(screen.getByRole('button', { name: 'Cancelar' }));
    expect(screen.queryByTestId('confirmar-herencia')).toBeNull();
    expect(m.noHeredar).not.toHaveBeenCalled();
  });

  it('no heredar crea un espacio nuevo en su lugar si se escribe su nombre', async () => {
    m.impacto.current = { accion: 'no_heredar', destructivo: true, pierde: ['1 muro(s) quedan sin espacio'], conserva: [], muros: 1, losas: 0, elementos: 0 };
    pintar();
    fireEvent.click(screen.getByRole('button', { name: 'No heredar Recámara 1' }));
    fireEvent.change(screen.getByLabelText('Nombre del espacio nuevo'), { target: { value: ' Recámara grande ' } });
    fireEvent.click(screen.getByRole('button', { name: 'Confirmar: no heredar' }));
    await waitFor(() =>
      expect(m.noHeredar).toHaveBeenCalledWith({ espacioId: 'e-Recámara 1', data: { confirmar: true, nuevo: { nombre: 'Recámara grande' } } }),
    );
  });

  it('una plantilla omitida o sin heredar se hereda con un botón', async () => {
    pintar();
    fireEvent.click(screen.getByRole('button', { name: 'Heredar Sala' }));
    await waitFor(() => expect(m.heredar).toHaveBeenCalledWith({ obraId: 'o1', plantillaId: 'p-Sala' }));
  });

  it('quien no es Control de obra solo lee', () => {
    pintar(false);
    expect(screen.queryByRole('button', { name: /Desvincular|Volver a heredar|No heredar|Heredar /i })).toBeNull();
    expect(screen.queryByRole('button', { name: 'Agregar espacio base' })).toBeNull();
  });

  it('muestra los avisos y los marca como leídos', async () => {
    m.avisos.current = [{ id: 'a1', tipo: 'actualizado', mensaje: 'El espacio «Baño» se actualizó con el prototipo (versión 2).' }];
    pintar();
    expect(screen.getByTestId('avisos-de-herencia')).toHaveTextContent('se actualizó con el prototipo');
    fireEvent.click(screen.getByRole('button', { name: 'Marcar avisos como leídos' }));
    await waitFor(() => expect(m.marcar).toHaveBeenCalledWith({ obraId: 'o1', data: {} }));
  });

  it('Control de obra crea el espacio base del prototipo', async () => {
    m.crearBase.mockResolvedValue({ propagacion: null });
    const { onCambio } = pintar();
    fireEvent.click(screen.getByRole('button', { name: 'Agregar espacio base' }));
    fireEvent.change(screen.getByLabelText('Nombre del espacio base'), { target: { value: ' Cocina ' } });
    fireEvent.change(screen.getByLabelText('m² del espacio base'), { target: { value: '9,5' } });
    fireEvent.click(screen.getByRole('button', { name: 'Guardar espacio base' }));
    await waitFor(() => expect(m.crearBase).toHaveBeenCalledWith({ prototipoId: 'pr', data: { nombre: 'Cocina', tipo: 'recamara', area_m2: '9.5' } }));
    expect(onCambio).toHaveBeenCalledWith(expect.stringContaining('como borrador'));
  });

  it('rechaza unos m² que no valen sin llamar al servidor', () => {
    const { onError } = pintar();
    fireEvent.click(screen.getByRole('button', { name: 'Agregar espacio base' }));
    fireEvent.change(screen.getByLabelText('Nombre del espacio base'), { target: { value: 'Cocina' } });
    fireEvent.change(screen.getByLabelText('m² del espacio base'), { target: { value: '-3' } });
    fireEvent.click(screen.getByRole('button', { name: 'Guardar espacio base' }));
    expect(onError).toHaveBeenCalledWith('Los m² van de más de 0 a 100000.');
    expect(m.crearBase).not.toHaveBeenCalled();
  });

  it('borrar el espacio base pide confirmar y dice que las casas lo conservan', async () => {
    m.bases.current = [{ id: 'b1', nombre: 'Cocina', tipo: 'cocina', version: 2, hereda: 2, desvinculadas: 1, omitidas: 0, area_m2: null }];
    pintar();
    expect(screen.getByTestId('espacio-base')).toHaveTextContent('2 casas lo heredan · 1 desvinculada');
    fireEvent.click(screen.getByRole('button', { name: 'Borrar el espacio base Cocina' }));
    expect(screen.getByTestId('confirmar-borrar-base')).toHaveTextContent('lo conservan como espacio propio');
    expect(m.borrarBase).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole('button', { name: 'Confirmar: borrar el espacio base' }));
    await waitFor(() => expect(m.borrarBase).toHaveBeenCalledWith({ plantillaId: 'b1' }));
  });
});

describe('versiones de prototipo', () => {
  const V = (numero: number, etiqueta: string, extra: Record<string, unknown> = {}) => ({ id: `v${numero}`, numero, etiqueta, nota: null, obras: 1, ...extra });
  const RESUMEN = {
    partidas_nuevas: 2, partidas_quitadas: 0, cantidades_que_suben: 1, cantidades_que_bajan: 0, otros_cambios_del_arbol: 0,
    espacios_nuevos: 1, espacios_quitados: 0, espacios_cambiados: 0, niveles_con_cambio: 0, hay_cambios: true,
  };

  it('una casa en la vigente muestra su versión y no ofrece actualizar', () => {
    m.versionDeLaObra.current = { desfasada: false, versiones_atras: 0, version: V(2, '1.1'), vigente: V(2, '1.1'), diferencias: null, resumen: null };
    pintar();
    expect(screen.getByTestId('version-de-la-obra-etiqueta')).toHaveTextContent('1.1');
    expect(screen.queryByTestId('version-nueva-disponible')).toBeNull();
    expect(screen.queryByRole('button', { name: /Actualizar a la versión/ })).toBeNull();
  });

  it('una casa atrasada avisa, muestra diferencias y se actualiza a mano, nunca sola', async () => {
    m.versionDeLaObra.current = {
      desfasada: true, versiones_atras: 1, version: V(1, '1.0'), vigente: V(2, '1.1'), resumen: RESUMEN,
      diferencias: { nodos: [{ ruta: 'a', nombre: 'Muro', clave: 'M', tipo: 'concepto', antes: '10', ahora: '12', cambio: 'cantidad' }], espacios: [], niveles: [] },
    };
    m.actualizar.mockResolvedValue({ efecto: { creados: 1, actualizados: 0, omitidos: 0 } });
    const { onCambio } = pintar();
    expect(screen.getByTestId('version-nueva-disponible')).toHaveTextContent('1.1');
    expect(screen.getByTestId('resumen-de-diferencias')).toHaveTextContent('2 partidas nuevas');
    expect(m.actualizar).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole('button', { name: 'Ver diferencias' }));
    expect(screen.getByTestId('diferencias-de-la-obra')).toHaveTextContent('Muro: cantidad (10 → 12)');
    fireEvent.click(screen.getByRole('button', { name: 'Actualizar a la versión 1.1' }));
    await waitFor(() => expect(m.actualizar).toHaveBeenCalledWith({ obraId: 'o1', data: { numero: null } }));
    expect(onCambio).toHaveBeenCalledWith(expect.stringContaining('1.1'));
  });

  it('quien no es Control de obra ve el aviso pero no puede actualizar', () => {
    m.versionDeLaObra.current = { desfasada: true, versiones_atras: 1, version: V(1, '1.0'), vigente: V(2, '1.1'), resumen: RESUMEN, diferencias: { nodos: [], espacios: [], niveles: [] } };
    pintar(false);
    expect(screen.getByTestId('version-nueva-disponible')).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /Actualizar a la versión/ })).toBeNull();
  });

  it('Control de obra publica una versión con nota cuando hay cambios sin publicar', async () => {
    m.versiones.current = { versiones: [V(1, '1.0')], vigente: V(1, '1.0'), hay_cambios_sin_publicar: true };
    m.sinPublicar.current = { resumen: RESUMEN };
    m.publicar.mockResolvedValue({ etiqueta: '1.1' });
    const { onCambio } = pintar();
    expect(screen.getByTestId('cambios-sin-publicar')).toHaveTextContent('Sin publicar: 2 partidas nuevas');
    fireEvent.change(screen.getByLabelText('Nota de la versión'), { target: { value: ' con cocina ' } });
    fireEvent.click(screen.getByRole('button', { name: 'Publicar versión nueva' }));
    await waitFor(() => expect(m.publicar).toHaveBeenCalledWith({ prototipoId: 'pr', data: { nota: 'con cocina' } }));
    expect(onCambio).toHaveBeenCalledWith(expect.stringContaining('1.1'));
  });

  it('sin cambios sin publicar no se ofrece publicar', () => {
    m.versiones.current = { versiones: [V(1, '1.0')], vigente: V(1, '1.0'), hay_cambios_sin_publicar: false };
    pintar();
    expect(screen.getByTestId('cambios-sin-publicar')).toHaveTextContent('No hay cambios sin publicar');
    expect(screen.queryByRole('button', { name: 'Publicar versión nueva' })).toBeNull();
  });
});
