import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { fireEvent, render, screen } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';

import type { ArtefactoColocado } from '@/api/generado/modelo';
import { ColocadoElegido } from '@/cuantificador/artefactos/ColocadoElegido';

const elemento = (uid: string, nombre: string) => ({
  uid, nombre, regla: 'por_metro_de_perimetro', va: true, tipos: null, cara: null, conceptos: [{ concepto_id: `c-${uid}`, clave: uid, unidad: 'ml' }],
});
const cambiar = vi.fn().mockResolvedValue({});

vi.mock('@/api/generado/artefactos/artefactos', () => {
  const mutacion = () => ({ mutateAsync: cambiar, isPending: false });
  return {
    useVerArtefactoApiV1ArtefactosArtefactoIdGet: () => ({ data: { elementos: [elemento('u1', 'Boquilla'), elemento('u2', 'Marco')], tipos: [] } }),
    useCambiarArtefactoColocadoApiV1ArtefactosColocadosColocadoIdPut: mutacion,
    useActualizarArtefactosColocadosApiV1ObrasObraIdArtefactosRaizIdActualizarPost: mutacion,
    useQuitarArtefactoDelTrazoApiV1TrazosTrazoIdArtefactoDelete: mutacion,
    useQuitarArtefactoDelVanoApiV1VanosVanoIdArtefactoDelete: mutacion,
  };
});
vi.mock('@/api/generado/acabados-del-muro-por-capas/acabados-del-muro-por-capas', () => ({
  useCapasDelMuroApiV1TrazosTrazoIdMuroCapasGet: () => ({ data: { plantilla_id: null, lados: [] } }),
}));

describe('el artefacto de un vano elegido', () => {
  it('apagar dos elementos seguidos deja deshacer de uno en uno, y sin acabados dice de dónde sale la cara', async () => {
    const colocado = {
      id: 'p1', artefacto_id: 'a1', raiz_id: 'r1', nombre: 'Boquillas', version: 1, vano_id: 'v1', trazo_id: null, en_trazo: 't1', tipo: null, espacio_id: null,
      opciones: {}, caras: ['interior'], medidas: [], ya_contados: [], lineas: [], version_nueva: null,
    } as unknown as ArtefactoColocado;
    const cambios = vi.fn();
    render(
      <QueryClientProvider client={new QueryClient()}>
        <ColocadoElegido obraId="o1" colocado={colocado} puedeEditar onAviso={() => undefined} onCambioDelVano={cambios} onIrAlMuro={() => undefined} />
      </QueryClientProvider>,
    );
    expect(screen.getByText('Sale de las losas dibujadas.')).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Ir al muro' })).toBeNull();

    // La lista todavía no vuelve a leerse entre un cambio y otro: `colocado` sigue igual.
    fireEvent.click(screen.getByRole('checkbox', { name: /Boquilla/ }));
    await vi.waitFor(() => expect(cambios).toHaveBeenCalledTimes(1));
    fireEvent.click(screen.getByRole('checkbox', { name: /Marco/ }));
    await vi.waitFor(() => expect(cambios).toHaveBeenCalledTimes(2));
    expect(cambios.mock.calls[1]![0].opciones).toEqual({ u1: { va: false } });
    expect(cambios.mock.calls[1]![1].opciones).toEqual({ u1: { va: false }, u2: { va: false } });
  });
});
