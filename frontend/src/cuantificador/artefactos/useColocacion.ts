/** Colocar artefactos en el plano: cuál está activo («Trazando con»), cuántos se han puesto, y lo puesto en la hoja. */

import { useQueryClient } from '@tanstack/react-query';
import { useCallback, useEffect, useState } from 'react';

import type { ErrorApi } from '@/api/cliente';
import {
  useArtefactosDelPlanoApiV1PlanosPlanoIdArtefactosGet,
  useColocarArtefactosApiV1PlanosPlanoIdArtefactosPost,
  usePonerArtefactoEnVanoApiV1VanosVanoIdArtefactoPut,
} from '@/api/generado/artefactos/artefactos';
import type { Artefacto, ArtefactoColocado } from '@/api/generado/modelo';

import { ES_DE_ARTEFACTOS } from './EditorDeArtefacto';

export function useColocacion(planoId: string, onAviso: (aviso: string) => void) {
  const qc = useQueryClient();
  const [activo, setActivo] = useState<Artefacto | null>(null);
  const [puestos, setPuestos] = useState(0);
  const consulta = useArtefactosDelPlanoApiV1PlanosPlanoIdArtefactosGet(planoId, { query: { enabled: planoId !== '' } });
  const colocarLlamada = useColocarArtefactosApiV1PlanosPlanoIdArtefactosPost<ErrorApi>();
  const enVano = usePonerArtefactoEnVanoApiV1VanosVanoIdArtefactoPut<ErrorApi>();
  useEffect(() => setPuestos(0), [activo?.id]);

  const refrescar = useCallback(() => void qc.invalidateQueries({ predicate: (q) => ES_DE_ARTEFACTOS(q.queryKey) }), [qc]);

  const elegir = useCallback((a: Artefacto | null) => {
    setActivo(a);
    setPuestos(0);
  }, []);

  /** Un trazo con su artefacto, sin ventana. Devuelve lo puesto, o `null` si no se pudo. */
  async function colocar(geometriaWkt: string, versionPlano: number, con: Artefacto | null = activo): Promise<ArtefactoColocado | null> {
    if (!con) return null;
    try {
      const [hecho] = await colocarLlamada.mutateAsync({
        planoId,
        data: { artefacto_id: con.autorizacion.se_traza_con_id ?? con.id, version_plano: versionPlano, instancias: [{ geometria_wkt: geometriaWkt }] },
      });
      setPuestos((n) => n + 1);
      refrescar();
      return hecho ?? null;
    } catch (e) {
      onAviso(e instanceof Error ? e.message : 'No se pudo colocar el artefacto.');
      return null;
    }
  }

  async function ponerEnVano(vanoId: string): Promise<boolean> {
    if (!activo) return false;
    try {
      await enVano.mutateAsync({ vanoId, data: { artefacto_id: activo.autorizacion.se_traza_con_id ?? activo.id } });
      setPuestos((n) => n + 1);
      refrescar();
      return true;
    } catch (e) {
      onAviso(e instanceof Error ? e.message : 'No se pudo poner el artefacto.');
      return false;
    }
  }

  return { activo, puestos, elegir, colocar, ponerEnVano, colocados: consulta.data ?? [], refrescar, descontar: () => setPuestos((n) => Math.max(0, n - 1)) };
}
