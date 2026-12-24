/**
 * «Actualizar los N de esta hoja» (A1e): junto al aviso de versión nueva de un muro, pasa de una vez todos los muros de la hoja que usan una
 * versión anterior del mismo artefacto. Antes de confirmar dice qué cambia. Solo aparece si hay más de uno.
 */

import { useState } from 'react';

import type { ErrorApi } from '@/api/cliente';
import {
  getVerActualizacionDeLaHojaApiV1PlanosPlanoIdMuroPlantillasPlantillaIdActualizarGetQueryKey,
  useActualizarLaHojaApiV1PlanosPlanoIdMuroPlantillasPlantillaIdActualizarPost,
  useVerActualizacionDeLaHojaApiV1PlanosPlanoIdMuroPlantillasPlantillaIdActualizarGet,
} from '@/api/generado/acabados-del-muro-por-capas/acabados-del-muro-por-capas';
import type { ActualizacionDeLaHoja, CapasDelArtefacto } from '@/api/generado/modelo';
import { queryClient } from '@/app/queryClient';

interface Props {
  readonly planoId: string;
  readonly plantillaId: string;
  readonly ocupado?: boolean;
  readonly onActualizada: (aviso: string) => void;
  readonly onError: (mensaje: string) => void;
}

const NOMBRE_DE_CAMPO = { tipo: 'Tipo', material: 'Material', ubicacion: 'Ubicación' } as const;

function capasEnTexto(capas: CapasDelArtefacto | null): string {
  if (!capas) return 'sin acabados';
  const de = (nombre: string, lista: CapasDelArtefacto['interior']) => `${nombre}: ${lista.map((c) => c.nombre).join(', ') || 'sin acabados'}`;
  return `${de('Interior', capas.interior)}. ${de('Fachada', capas.fachada)}`;
}

function LoQueCambia({ datos }: { readonly datos: ActualizacionDeLaHoja }) {
  return (
    <ul className="text-xs capas-muro__cambios" aria-label="Lo que cambia">
      <li>
        {datos.muros} muros pasan de la versión {datos.desde_versiones.join(', ')} a la {datos.hacia.version}.
      </li>
      {datos.cambia.map((c) => (
        <li key={`${c.campo}-${c.de}`}>
          {NOMBRE_DE_CAMPO[c.campo]}: {c.de} → {c.a}
        </li>
      ))}
      {datos.cambian_las_capas && (
        <>
          <li>Acabados antes: {capasEnTexto(datos.capas_antes)}.</li>
          <li>Acabados después: {capasEnTexto(datos.capas_despues)}.</li>
        </>
      )}
      <li>Lo que pusiste a mano en cada muro se conserva.</li>
      {datos.avisos.map((a) => (
        <li key={a} className="mct__aviso">
          {a}
        </li>
      ))}
    </ul>
  );
}

export function ActualizarLaHoja({ planoId, plantillaId, ocupado = false, onActualizada, onError }: Props) {
  const consulta = useVerActualizacionDeLaHojaApiV1PlanosPlanoIdMuroPlantillasPlantillaIdActualizarGet(planoId, plantillaId, {
    query: { refetchOnMount: 'always' },
  });
  const actualizar = useActualizarLaHojaApiV1PlanosPlanoIdMuroPlantillasPlantillaIdActualizarPost<ErrorApi>();
  const [confirmando, setConfirmando] = useState(false);
  const datos = consulta.data;
  if (!datos || datos.muros < 2) return null;

  async function confirmar() {
    try {
      const r = await actualizar.mutateAsync({ planoId, plantillaId });
      void queryClient.invalidateQueries({
        queryKey: getVerActualizacionDeLaHojaApiV1PlanosPlanoIdMuroPlantillasPlantillaIdActualizarGetQueryKey(planoId, plantillaId),
      });
      setConfirmando(false);
      onActualizada(`${r.actualizados} muros de la hoja pasan a la versión ${r.hacia.version}.`);
    } catch (e) {
      onError(e instanceof Error ? e.message : 'No se pudieron actualizar los muros de la hoja.');
    }
  }

  if (!confirmando) {
    return (
      <button type="button" className="btn btn--sm" disabled={ocupado} onClick={() => setConfirmando(true)}>
        Actualizar los {datos.muros} de esta hoja
      </button>
    );
  }
  return (
    <div className="capas-muro__confirmar" role="group" aria-label="Actualizar los muros de la hoja">
      <LoQueCambia datos={datos} />
      <div className="opciones__fila">
        <button type="button" className="btn btn--sm btn--primary" disabled={ocupado || actualizar.isPending} onClick={() => void confirmar()}>
          Confirmar
        </button>
        <button type="button" className="btn btn--ghost btn--sm" onClick={() => setConfirmando(false)}>
          Cancelar
        </button>
      </div>
    </div>
  );
}
