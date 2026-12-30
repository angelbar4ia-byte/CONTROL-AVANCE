/**
 * Lo que además cuenta cada puerta o ventana del tipo que se está colocando (A3): el artefacto del tipo, con cuál de sus tipos (con o sin marco) se colocan
 * las siguientes, cargar «Boquillas y marco» y ponerlo en las que ya están.
 */

import type { ErrorApi } from '@/api/cliente';
import {
  useCargarBoquillasApiV1ArtefactosBoquillasYMarcoPost,
  useListarArtefactosApiV1ArtefactosGet,
  useVanosSinArtefactoApiV1ObrasObraIdVanosArtefactoGet,
} from '@/api/generado/artefactos/artefactos';
import type { VersionDeVanoRespuesta } from '@/api/generado/modelo';
import { useCambiarVersionApiV1VanosVersionVersionIdPatch } from '@/api/generado/vanos-catalogo/vanos-catalogo';
import { queryClient } from '@/app/queryClient';

import { ES_DE_ARTEFACTOS } from './artefactos/EditorDeArtefacto';

const CLAVE_DE_BOQUILLAS = 'VAN-01';

interface Props {
  readonly obraId: string;
  readonly version: VersionDeVanoRespuesta;
  readonly tipo: string;
  readonly onTipo: (tipo: string) => void;
  readonly puedeDefinir: boolean;
  /** Con el tipo elegido arriba. */
  readonly onPonerEnLosQueEstan: (tipo: string | null) => void;
  readonly onAviso: (texto: string) => void;
  readonly onError: (texto: string) => void;
}

const refrescar = () =>
  queryClient.invalidateQueries({ predicate: (q) => ES_DE_ARTEFACTOS(q.queryKey) || JSON.stringify(q.queryKey).includes('/vanos') });

export function LoQueLlevaElVano({ obraId, version, tipo, onTipo, puedeDefinir, onPonerEnLosQueEstan, onAviso, onError }: Props) {
  const artefactos = useListarArtefactosApiV1ArtefactosGet({ query: { refetchOnMount: 'always' } });
  const sinPonerlo = useVanosSinArtefactoApiV1ObrasObraIdVanosArtefactoGet(obraId, { query: { refetchOnMount: 'always' } });
  const cambiar = useCambiarVersionApiV1VanosVersionVersionIdPatch<ErrorApi>();
  const cargar = useCargarBoquillasApiV1ArtefactosBoquillasYMarcoPost<ErrorApi>();
  const suyo = version.artefacto;
  const deVano = (artefactos.data ?? []).filter((a) => a.forma === 'vano');
  const faltaCargar = artefactos.data !== undefined && !artefactos.data.some((a) => a.clave === CLAVE_DE_BOQUILLAS || a.clave_propuesta === CLAVE_DE_BOQUILLAS);
  const porPoner = sinPonerlo.data?.vanos.length ?? 0;
  const tipoElegido = suyo?.tipos.some((t) => t.clave === tipo) ? tipo : suyo?.tipos[0]?.clave;

  async function elegir(artefactoId: string | null) {
    try {
      await cambiar.mutateAsync({ versionId: version.id, data: { artefacto_id: artefactoId } });
      await refrescar();
      onAviso(artefactoId ? `Los vanos ${version.clave} que coloques llevan ese artefacto.` : `Los vanos ${version.clave} ya no llevan artefacto.`);
    } catch (err) {
      onError(err instanceof Error ? err.message : 'No se pudo cambiar el artefacto del tipo.');
    }
  }

  async function cargarBoquillas() {
    try {
      const r = await cargar.mutateAsync();
      await refrescar();
      const faltaron = r.omitidos.map((o) => (o.elemento ? `${o.elemento}: ${o.motivo}` : o.motivo)).join(' ');
      onAviso(
        r.creado
          ? `Se cargó «Boquillas y marco» en ${r.tipos_de_vano} tipos de vano. Falta que Control de obra lo valide. ${faltaron}`.trim()
          : faltaron || '«Boquillas y marco» ya estaba cargado.',
      );
    } catch (err) {
      onError(err instanceof Error ? err.message : 'No se pudieron cargar las boquillas y marcos.');
    }
  }

  return (
    <div className="col gap-4" role="group" aria-label="Lo que lleva el vano" data-testid="lo-que-lleva-el-vano">
      <div className="text-xs text-mute">
        Lleva: <strong>{suyo ? suyo.nombre : 'nada más'}</strong>
      </div>
      {puedeDefinir && deVano.length > 0 && (
        <select
          className="select"
          aria-label="Artefacto de este tipo de vano"
          value={deVano.find((a) => a.raiz_id === suyo?.raiz_id)?.id ?? ''}
          disabled={cambiar.isPending}
          onChange={(e) => void elegir(e.target.value || null)}
        >
          <option value="">Ninguno</option>
          {deVano.map((a) => (
            <option key={a.id} value={a.id}>
              {a.nombre}
            </option>
          ))}
        </select>
      )}
      {suyo && !suyo.puede_trazarse && (
        <p className="text-xs mct__aviso" role="status">
          {suyo.motivo} Mientras tanto se coloca sin él.
        </p>
      )}
      {suyo && suyo.tipos.length > 0 && (
        <div className="row" role="group" aria-label="Con qué marco" style={{ gap: 4, flexWrap: 'wrap' }}>
          {suyo.tipos.map((t) => (
            <button
              key={t.clave}
              type="button"
              className={tipoElegido === t.clave ? 'btn btn--sm btn--primary' : 'btn btn--sm'}
              aria-pressed={tipoElegido === t.clave}
              onClick={() => onTipo(t.clave)}
            >
              {t.nombre}
            </button>
          ))}
        </div>
      )}
      {puedeDefinir && faltaCargar && (
        <button type="button" className="btn btn--sm" disabled={cargar.isPending} onClick={() => void cargarBoquillas()}>
          Cargar boquillas y marcos
        </button>
      )}
      {puedeDefinir && porPoner > 0 && (
        <button type="button" className="btn btn--sm" onClick={() => onPonerEnLosQueEstan(tipoElegido ?? null)}>
          {porPoner === 1 ? 'Ponerlo en el vano que ya está' : `Ponerlo en los ${porPoner} vanos que ya están`}
        </button>
      )}
    </div>
  );
}
