/** Pantalla del precio por m² de la obra (S5): lo fijan Control y Costos; el resto lo lee. */

import { cleanup, fireEvent, render, screen } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

const m = vi.hoisted(() => ({
  rol: { current: 'control_obra' as string },
  dato: { current: undefined as unknown },
  fijar: vi.fn(),
  quitar: vi.fn(),
  org: { current: undefined as unknown },
  fijarOrg: vi.fn(),
}));

vi.mock('@/app/sesion', () => ({
  useSesion: () => ({ sesion: { usuarioId: 'yo', nombre: 'Ana', rol: m.rol.current } }),
}));
vi.mock('@/api/generado/precio-m2-de-la-obra/precio-m2-de-la-obra', () => ({
  useVerPrecioM2ApiV1ObrasObraIdPrecioM2Get: () => ({ data: m.dato.current, isLoading: false, refetch: vi.fn() }),
  useFijarPrecioM2ApiV1ObrasObraIdPrecioM2Put: () => ({ mutate: m.fijar, isPending: false }),
  useQuitarPrecioM2ApiV1ObrasObraIdPrecioM2Delete: () => ({ mutate: m.quitar, isPending: false }),
  useVerPrecioM2DeLaOrganizacionApiV1ConfiguracionPrecioM2DeLaOrganizacionGet: () => ({
    data: m.org.current,
    isLoading: false,
    refetch: vi.fn(),
  }),
  useFijarPrecioM2DeLaOrganizacionApiV1ConfiguracionPrecioM2DeLaOrganizacionPut: () => ({
    mutate: m.fijarOrg,
    isPending: false,
  }),
}));
vi.mock('@tanstack/react-query', async (importar) => ({
  ...(await importar<typeof import('@tanstack/react-query')>()),
  useQueryClient: () => ({ invalidateQueries: vi.fn() }),
}));

import { PrecioM2DeLaObra } from '@/solicitud-de-cambio/PrecioM2DeLaObra';
import { PrecioM2DeLaOrganizacion } from '@/solicitud-de-cambio/PrecioM2DeLaOrganizacion';

const PACTADO = {
  obra_id: 'o1', precio_m2: '15000.0000', origen: 'pactado', nota: 'Con el cliente', fijado_por: 'yo',
  fijado_por_nombre: 'Carlos Control', actualizado_en: '2026-12-01T18:00:00Z',
};
const ORGANIZACION = { obra_id: 'o1', precio_m2: '17000.0000', origen: 'organizacion', nota: null, fijado_por: null, actualizado_en: null };

beforeEach(() => {
  m.rol.current = 'control_obra';
  m.dato.current = ORGANIZACION;
  m.fijar.mockReset();
  m.quitar.mockReset();
  m.fijarOrg.mockReset();
  m.org.current = { precio_m2: '17000.0000', configurado: false, precio_de_lista: '17000.0000' };
});
afterEach(cleanup);

describe('PrecioM2DeLaObra', () => {
  it('dice de dónde sale el precio y no ofrece quitar lo que no está pactado', () => {
    render(<PrecioM2DeLaObra obraId="o1" />);
    expect(screen.getByTestId('origen-precio-m2')).toHaveTextContent('Configuración de la organización');
    expect(screen.getByTestId('precio-m2-vigente')).toHaveTextContent('17,000.00');
    expect(screen.queryByRole('button', { name: 'Quitar el pactado' })).toBeNull();
  });

  it('no deja fijar cero ni texto; con un importe válido manda dos decimales y la nota', () => {
    render(<PrecioM2DeLaObra obraId="o1" />);
    const boton = screen.getByRole('button', { name: 'Fijar precio' });
    const campo = screen.getByLabelText('Precio por m² con IVA (MXN)');
    expect(boton).toBeDisabled();
    fireEvent.change(campo, { target: { value: '0' } });
    expect(boton).toBeDisabled();
    expect(screen.getByRole('alert')).toHaveTextContent('mayor que cero');
    fireEvent.change(campo, { target: { value: '$15,000' } });
    expect(boton).toBeEnabled();
    fireEvent.change(screen.getByLabelText(/^Nota/), { target: { value: ' Con el cliente ' } });
    fireEvent.click(boton);
    expect(m.fijar).toHaveBeenCalledWith({ obraId: 'o1', data: { precio_m2: '15000.00', nota: 'Con el cliente' } });
  });

  it('con pactado muestra quién y cuándo, y permite quitarlo', () => {
    m.dato.current = PACTADO;
    render(<PrecioM2DeLaObra obraId="o1" />);
    expect(screen.getByTestId('origen-precio-m2')).toHaveTextContent('Pactado de la obra');
    expect(screen.getByTestId('quien-y-cuando')).toHaveTextContent('Lo fijaste tú');
    expect(screen.getByTestId('quien-y-cuando')).toHaveTextContent('Con el cliente');
    fireEvent.click(screen.getByRole('button', { name: 'Quitar el pactado' }));
    expect(m.quitar).toHaveBeenCalledWith({ obraId: 'o1' });
  });

  it('cotiza de ejemplo los m² escritos con el precio vigente', () => {
    m.dato.current = PACTADO;
    render(<PrecioM2DeLaObra obraId="o1" />);
    expect(screen.getByTestId('cotizacion-de-ejemplo')).toHaveTextContent('600,000.00');
    fireEvent.change(screen.getByLabelText('m² de ejemplo'), { target: { value: '10' } });
    expect(screen.getByTestId('cotizacion-de-ejemplo')).toHaveTextContent('150,000.00');
    fireEvent.change(screen.getByLabelText('m² de ejemplo'), { target: { value: '' } });
    expect(screen.getByTestId('cotizacion-de-ejemplo')).toHaveTextContent('Escribe los m²');
  });

  it('quien no fija lo ve de solo lectura', () => {
    m.rol.current = 'residente';
    render(<PrecioM2DeLaObra obraId="o1" />);
    expect(screen.getByTestId('precio-m2-solo-lectura')).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Fijar precio' })).toBeNull();
    expect(screen.getByTestId('precio-m2-vigente')).toBeInTheDocument();
  });
});

describe('PrecioM2DeLaObra · quién lo fijó', () => {
  it('muestra el nombre de quien lo fijó cuando no fuiste tú', () => {
    m.dato.current = { ...PACTADO, fijado_por: 'otro' };
    render(<PrecioM2DeLaObra obraId="o1" />);
    expect(screen.getByTestId('quien-y-cuando')).toHaveTextContent('Lo fijó Carlos Control');
  });

  it('sin nombre resuelto usa el respaldo «otra persona de Control o Costos»', () => {
    m.dato.current = { ...PACTADO, fijado_por: 'otro', fijado_por_nombre: null };
    render(<PrecioM2DeLaObra obraId="o1" />);
    expect(screen.getByTestId('quien-y-cuando')).toHaveTextContent('Lo fijó otra persona de Control o Costos');
  });

  it('super intendente y supervisor lo ven solo de lectura, con el nombre', () => {
    for (const rol of ['super_intendente', 'supervisor']) {
      cleanup();
      m.rol.current = rol;
      m.dato.current = { ...PACTADO, fijado_por: 'otro' };
      render(<PrecioM2DeLaObra obraId="o1" />);
      expect(screen.getByTestId('precio-m2-solo-lectura')).toBeInTheDocument();
      expect(screen.queryByRole('button', { name: 'Fijar precio' })).toBeNull();
      expect(screen.queryByRole('button', { name: 'Cambiar precio' })).toBeNull();
      expect(screen.queryByRole('button', { name: 'Quitar el pactado' })).toBeNull();
      expect(screen.getByTestId('quien-y-cuando')).toHaveTextContent('Lo fijó Carlos Control');
    }
  });
});

describe('PrecioM2DeLaOrganizacion', () => {
  it('dice que rige el valor por defecto mientras nadie lo configure', () => {
    render(<PrecioM2DeLaOrganizacion />);
    expect(screen.getByTestId('valor-de-la-organizacion')).toHaveTextContent('17,000.00');
    expect(screen.getByTestId('estado-del-valor-de-la-organizacion')).toHaveTextContent('Valor por defecto');
  });

  it('no deja guardar cero, texto ni más de dos decimales; con un importe válido manda dos decimales', () => {
    render(<PrecioM2DeLaOrganizacion />);
    const boton = screen.getByRole('button', { name: 'Guardar valor de la organización' });
    const campo = screen.getByLabelText('Precio por m² de la organización, con IVA (MXN)');
    expect(boton).toBeDisabled();
    for (const malo of ['0', 'abc', '15000.555']) {
      fireEvent.change(campo, { target: { value: malo } });
      expect(boton).toBeDisabled();
    }
    expect(screen.getByRole('alert')).toHaveTextContent('mayor que cero');
    fireEvent.change(campo, { target: { value: '$16,200.5' } });
    expect(boton).toBeEnabled();
    fireEvent.click(boton);
    expect(m.fijarOrg).toHaveBeenCalledWith({ data: { precio_m2: '16200.50' } });
  });

  it('con valor configurado lo dice', () => {
    m.org.current = { precio_m2: '16200.5000', configurado: true, precio_de_lista: '17000.0000' };
    render(<PrecioM2DeLaOrganizacion />);
    expect(screen.getByTestId('valor-de-la-organizacion')).toHaveTextContent('16,200.50');
    expect(screen.getByTestId('estado-del-valor-de-la-organizacion')).toHaveTextContent('Configurado');
  });
});
