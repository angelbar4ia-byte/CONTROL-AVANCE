/**
 * Marca el trazo elegido como un elemento paramétrico (D-604 §7): un punto es una pieza (castillo, zapata), una línea
 * son sus metros (trabe, cadena) y un área son sus m² (losa). El plano suma lo que llevan. En un castillo se pueden
 * fijar a mano los lados de cimbra (aislado 4, junto a un vano 3, en muro continuo 2). Sin botón de guardar.
 */

import type { ErrorApi } from '@/api/cliente';
import {
  useConceptosDelElementoApiV1ElementosParametricosElementoIdConceptosGet,
  getElementosDelPlanoApiV1PlanosPlanoIdElementosParametricosGetQueryKey,
  usePonerElementoEnTrazoApiV1TrazosTrazoIdElementoParametricoPut,
  useListarElementosParametricosApiV1ElementosParametricosGet,
  useElementosDelPlanoApiV1PlanosPlanoIdElementosParametricosGet,
} from '@/api/generado/elementos-parametricos/elementos-parametricos';
import { queryClient } from '@/app/queryClient';

import { ladosDeCimbra, tiposParaGeometria, type TipoParametrico } from './parametricos';

import { DondeCuenta } from './DondeCuenta';

interface Props {
  readonly obraId?: string;
  readonly planoId: string;
  readonly trazoId: string;
  readonly geometria: string;
  readonly onCambio: (aviso: string) => void;
  readonly onError: (mensaje: string) => void;
  /** «Ver el elemento»: abre el elemento en la pestaña Elementos. */
  readonly onVerElemento?: (elementoId: string) => void;
}

export function ElementoDelTrazo({ obraId, planoId, trazoId, geometria, onCambio, onError, onVerElemento }: Props) {
  const tipos = tiposParaGeometria(geometria);
  const catalogo = useListarElementosParametricosApiV1ElementosParametricosGet({ query: { enabled: tipos.length > 0 } });
  const delPlano = useElementosDelPlanoApiV1PlanosPlanoIdElementosParametricosGet(planoId, { query: { enabled: tipos.length > 0 } });
  const poner = usePonerElementoEnTrazoApiV1TrazosTrazoIdElementoParametricoPut<ErrorApi>();

  const posibles = (catalogo.data ?? []).filter((e) => tipos.includes(e.tipo as TipoParametrico));
  const actual = delPlano.data?.trazos.find((t) => t.trazo_id === trazoId);
  const elegido = posibles.find((e) => e.id === actual?.elemento_id);
  // Manera 3 (por elemento): el concepto con que se eligió trazarlo, si lo hubo.
  const delConcepto = useConceptosDelElementoApiV1ElementosParametricosElementoIdConceptosGet(elegido?.id ?? '', {
    query: { enabled: Boolean(elegido && actual?.concepto_guia_id) },
  });
  const conceptoGuia = (delConcepto.data ?? []).find((c) => c.concepto_id === actual?.concepto_guia_id);
  if (tipos.length === 0 || (posibles.length === 0 && !actual)) return null;

  async function cambiar(elementoId: string | null, lados: number | null) {
    try {
      await poner.mutateAsync({ trazoId, data: { elemento_id: elementoId, lados_cimbra: lados } });
      void queryClient.invalidateQueries({
        queryKey: getElementosDelPlanoApiV1PlanosPlanoIdElementosParametricosGetQueryKey(planoId),
      });
      onCambio(elementoId ? 'Trazo marcado como elemento: el plano suma su receta.' : 'Trazo sin elemento.');
    } catch (err) {
      onError(err instanceof Error ? err.message : 'No se pudo marcar el trazo.');
    }
  }

  const lados = elegido ? ladosDeCimbra(elegido.tipo as TipoParametrico) : [];
  return (
    <div className="row" role="group" aria-label="Elemento paramétrico del trazo" style={{ minWidth: 0, maxWidth: '100%', flexWrap: 'wrap' }}>
      <select
        className="select"
        style={{ minWidth: 0, maxWidth: '100%' }}
        aria-label="Elemento paramétrico"
        value={actual?.elemento_id ?? ''}
        disabled={poner.isPending}
        onChange={(e) => void cambiar(e.target.value || null, null)}
      >
        <option value="">Sin elemento</option>
        {posibles.map((e) => (
          <option key={e.id} value={e.id}>
            {e.clave} · {e.nombre}
          </option>
        ))}
      </select>
      {conceptoGuia && (
        <span className="text-xs text-mute" data-testid="concepto-del-trazo-por-elemento" title="Se trazó por elemento: el trazo quedó ligado a este concepto y a la partida elegida en Presupuesto">
          Concepto: <span className="mono">{conceptoGuia.clave}</span>
        </span>
      )}
      {elegido && obraId && <DondeCuenta obraId={obraId} cosaId={trazoId} version={`${elegido.id}:${actual?.lados_cimbra ?? ''}:${poner.isPending}`} />}
      {elegido && onVerElemento && (
        <button type="button" className="btn btn--sm" onClick={() => onVerElemento(elegido.id)}>
          Ver el elemento
        </button>
      )}
      {lados.length > 1 && elegido && (
        <select
          className="select"
          style={{ minWidth: 0, maxWidth: '100%' }}
          aria-label="Lados de cimbra"
          value={actual?.lados_cimbra ?? ''}
          disabled={poner.isPending}
          onChange={(e) => void cambiar(elegido.id, e.target.value ? Number(e.target.value) : null)}
        >
          <option value="">Cimbra: la del elemento</option>
          {lados.map((l) => (
            <option key={l} value={l}>
              {l} lados
            </option>
          ))}
        </select>
      )}
    </div>
  );
}
