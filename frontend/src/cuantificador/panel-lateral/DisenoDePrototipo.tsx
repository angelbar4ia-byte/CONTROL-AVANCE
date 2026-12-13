/**
 * Escenario 5 (fase 4.3): cómo va el diseño de prototipo de la obra. Si la obra no es de diseño no pinta nada.
 * Muestra el destino, qué sustituyó ya lo medido (heredado contra aceptado), los avisos de lo ambiguo y, cuando todas las partes
 * están autorizadas, el botón para publicar (solo Control de obra).
 */

import { useState } from 'react';

import type { ErrorApi } from '@/api/cliente';
import { claveDeIdempotencia } from '@/api/cliente';
import type { DisenoRespuesta } from '@/api/generado/modelo';
import {
  usePublicarDisenoDePrototipoApiV1ObrasObraIdDisenoPublicarPost,
  useVerDisenoDePrototipoApiV1ObrasObraIdDisenoGet,
} from '@/api/generado/prototipo-nuevo-desde-una-obra/prototipo-nuevo-desde-una-obra';
import { useSesion } from '@/app/sesion';
import { invalidarLoDeLaObra } from '@/partes/AceptacionDeLasPartes';
import { ErrorBanner } from '@/lib/ErrorBanner';

interface Props {
  readonly obraId: string;
}

export function DisenoDePrototipo({ obraId }: Props) {
  const { sesion } = useSesion();
  const [error, setError] = useState<string | null>(null);
  const [idem] = useState(claveDeIdempotencia);
  const consulta = useVerDisenoDePrototipoApiV1ObrasObraIdDisenoGet<DisenoRespuesta, ErrorApi>(obraId, {
    query: { enabled: obraId !== '' },
  });
  const publicar = usePublicarDisenoDePrototipoApiV1ObrasObraIdDisenoPublicarPost<ErrorApi>({
    mutation: {
      onError: (e) => setError(e.message),
      onSuccess: () => invalidarLoDeLaObra(obraId),
    },
    request: { headers: { 'Idempotency-Key': idem } },
  });
  const d = consulta.data;
  if (!d?.es_diseno) return null;

  const publicado = d.estado === 'publicado';
  const destino = d.destino === 'nuevo' ? `un prototipo nuevo ${d.clave_nuevo ?? ''} · ${d.nombre_nuevo ?? ''}` : `una versión nueva de ${d.origen_clave ?? ''}`;
  const s = d.sustitucion;
  const puede = sesion?.rol === 'control_obra';

  return (
    <section aria-label="Diseño de prototipo" data-testid="diseno-de-prototipo" style={{ padding: '4px 8px 8px' }}>
      <div className="estacion__subtitulo" style={{ margin: '4px 0' }}>
        Diseño de prototipo
      </div>
      <p className="text-sm" style={{ margin: 0 }}>
        Parte de {d.origen_clave} (versión {d.origen_version}) y termina en {destino}.
      </p>
      {publicado ? (
        <p className="text-sm" data-testid="diseno-publicado" style={{ margin: '4px 0' }}>
          Publicado como {d.publicado_clave} versión {d.publicado_version}.
        </p>
      ) : (
        <>
          {s && (
            <p className="text-xs text-mute" data-testid="diseno-sustitucion" style={{ margin: '4px 0' }}>
              {s.sustituidos} de {s.renglones} renglones sustituidos por lo medido ({s.suben} suben, {s.bajan} bajan, {s.iguales} iguales); {s.heredados}{' '}
              siguen heredados.
            </p>
          )}
          {(d.diferencias ?? []).length > 0 && (
            <ul className="text-xs" style={{ margin: '4px 0', paddingLeft: 16 }}>
              {(d.diferencias ?? []).map((x) => (
                <li key={x.actividad_id}>
                  {x.descripcion}: {x.heredada} → {x.aceptada}
                </li>
              ))}
            </ul>
          )}
          {(d.avisos ?? []).map((a) => (
            <p key={a} className="text-xs" role="status" style={{ margin: '2px 0' }}>
              {a}
            </p>
          ))}
          <p className="text-xs text-mute" data-testid="diseno-motivo" style={{ margin: '4px 0' }}>
            {d.puede_publicar ? 'Todas las partes están autorizadas.' : (d.motivo ?? 'Faltan partes por autorizar.')}
          </p>
          {error && <ErrorBanner mensaje={error} />}
          {puede && (
            <button
              type="button"
              className="btn btn--sm btn--primary"
              disabled={!d.puede_publicar || publicar.isPending}
              onClick={() => {
                setError(null);
                publicar.mutate({ obraId, data: {} });
              }}
            >
              Publicar el prototipo
            </button>
          )}
        </>
      )}
    </section>
  );
}
