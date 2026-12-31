/** La web se publica antes que el servidor: sin la ruta de las láminas, la ventana lo dice y no deja descargar. */

import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, screen } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';

const { m, vacio } = vi.hoisted(() => ({ m: { error: null as unknown }, vacio: () => ({ data: undefined, error: null, isLoading: false }) }));

vi.mock('@/api/generado/láminas-constructivas/láminas-constructivas', () => ({
  getVerLaminasApiV1PlanosPlanoIdLaminasGetQueryKey: () => ['laminas'],
  useVerLaminasApiV1PlanosPlanoIdLaminasGet: () => ({ ...vacio(), error: m.error }),
  useGuardarEjesApiV1PlanosPlanoIdEjesPut: () => ({ mutate: vi.fn(), isPending: false }),
  useFijarNorteApiV1PlanosPlanoIdNortePut: () => ({ mutate: vi.fn(), isPending: false }),
}));
vi.mock('@/api/generado/cuantificacion/cuantificacion', () => ({ useTrazosDePlanoApiV1PlanosPlanoIdTrazosGet: vacio, useVanosDelPlanoApiV1PlanosPlanoIdVanosGet: vacio }));
vi.mock('@/api/generado/artefactos/artefactos', () => ({ useArtefactosDelPlanoApiV1PlanosPlanoIdArtefactosGet: vacio }));
vi.mock('@/api/generado/artefacto-de-muros/artefacto-de-muros', () => ({ useListarPlantillasApiV1MuroPlantillasGet: vacio }));
vi.mock('@/cuantificador/laminas/motor', () => ({ fuentesDeLaVista: () => Promise.resolve(''), generarPdf: vi.fn() }));

import { ErrorApi } from '@/api/cliente';
import VentanaDeLaminas from '@/cuantificador/laminas/VentanaDeLaminas';
import { VISTA_NORMAL } from '@/cuantificador/vista';

const abre = (error: unknown) => {
  m.error = error;
  return render(
    <QueryClientProvider client={new QueryClient()}>
      <VentanaDeLaminas planoId="p" vista={VISTA_NORMAL} puedeEditar onCerrar={() => {}} />
    </QueryClientProvider>,
  );
};

describe('láminas con un servidor que aún no las tiene', () => {
  it('dice que falta actualizar el servidor y apaga la descarga', () => {
    abre(new ErrorApi('Not Found', 404));
    expect(screen.getByText('Las láminas todavía no están disponibles: falta actualizar el servidor.')).toBeTruthy();
    expect(screen.getByRole('button', { name: 'Descargar PDF' })).toHaveProperty('disabled', true);
    expect(screen.queryByRole('alert')).toBeNull();
  });

  it('otro 404 se dice con sus palabras', () => {
    abre(new ErrorApi('No existe el plano', 404));
    expect(screen.getByRole('alert').textContent).toContain('No existe el plano');
    expect(screen.queryByText(/falta actualizar el servidor/)).toBeNull();
  });
});
