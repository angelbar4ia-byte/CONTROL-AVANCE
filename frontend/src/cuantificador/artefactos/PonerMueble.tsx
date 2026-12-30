/**
 * En el detalle de un punto ya dibujado: ponerle un mueble de instalación. Reemplaza a «medirlo como salida» en cuanto hay muebles validados; mientras no
 * haya ninguno se muestran los selectores de salida (`sinMuebles`), para no quedarse sin forma de medir el punto.
 */

import { useQueryClient } from '@tanstack/react-query';
import { useState, type ReactNode } from 'react';

import type { ErrorApi } from '@/api/cliente';
import { useListarArtefactosApiV1ArtefactosGet, usePonerArtefactoEnTrazoApiV1TrazosTrazoIdArtefactoPut } from '@/api/generado/artefactos/artefactos';

import { ES_DE_ARTEFACTOS } from './EditorDeArtefacto';
import { esDeInstalacion, porGrupo, sePuedePoner } from './instalaciones';
import { resumirAvisos } from './propuestas';

interface Props {
  readonly trazoId: string;
  readonly onCambio: (aviso: string) => void;
  readonly onError: (mensaje: string) => void;
  readonly sinMuebles: ReactNode;
}

export function PonerMueble({ trazoId, onCambio, onError, sinMuebles }: Props) {
  const qc = useQueryClient();
  const lista = useListarArtefactosApiV1ArtefactosGet();
  const poner = usePonerArtefactoEnTrazoApiV1TrazosTrazoIdArtefactoPut<ErrorApi>();
  const [elegido, setElegido] = useState('');
  const [tipo, setTipo] = useState('');
  const grupos = porGrupo((lista.data ?? []).filter((a) => esDeInstalacion(a) && sePuedePoner(a)));
  if (lista.isLoading) return null;
  if (grupos.length === 0) return <>{sinMuebles}</>;
  const mueble = grupos.flatMap((g) => g.muebles).find((a) => a.id === elegido) ?? null;

  async function ponerlo() {
    if (!mueble) return;
    try {
      const hecho = await poner.mutateAsync({
        trazoId,
        data: { artefacto_id: mueble.autorizacion.se_traza_con_id ?? mueble.id, ...(tipo ? { tipo } : {}) },
      });
      await qc.invalidateQueries({ predicate: (q) => ES_DE_ARTEFACTOS(q.queryKey) || JSON.stringify(q.queryKey).includes('trazos') });
      onCambio([`${mueble.nombre} puesto en este punto.`, ...resumirAvisos(hecho.aviso_de_recorrido ? [hecho.aviso_de_recorrido] : [])].join(' '));
    } catch (e) {
      onError(e instanceof Error ? e.message : 'No se pudo poner el mueble.');
    }
  }

  return (
    <div className="zonas-losa__trazo" data-testid="poner-un-mueble">
      <div className="opciones__titulo">Poner un mueble</div>
      <label className="mct__campo">
        Mueble
        <select
          className="input"
          aria-label="Mueble para este punto"
          value={elegido}
          onChange={(e) => {
            setElegido(e.target.value);
            setTipo('');
          }}
        >
          <option value="">Elige uno…</option>
          {grupos.map((g) => (
            <optgroup key={g.grupo} label={g.grupo}>
              {g.muebles.map((a) => (
                <option key={a.id} value={a.id}>
                  {a.nombre}
                </option>
              ))}
            </optgroup>
          ))}
        </select>
      </label>
      {mueble && mueble.tipos.length > 0 && (
        <label className="mct__campo">
          Tipo
          <select className="input" aria-label="Tipo del mueble para este punto" value={tipo || mueble.tipos[0]!.clave} onChange={(e) => setTipo(e.target.value)}>
            {mueble.tipos.map((t) => (
              <option key={t.clave} value={t.clave}>
                {t.nombre}
              </option>
            ))}
          </select>
        </label>
      )}
      <button type="button" className="btn btn--sm" disabled={!mueble || poner.isPending} onClick={() => void ponerlo()}>
        Poner el mueble
      </button>
    </div>
  );
}
