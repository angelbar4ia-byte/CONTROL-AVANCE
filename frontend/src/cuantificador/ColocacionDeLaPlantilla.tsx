/**
 * Lo que la plantilla del muro coloca en el plano y a qué conceptos alimenta (Ola 4C; M-4).
 *
 * Los castillos ubicados de la plantilla se colocan como instancias del elemento: suben la altura del muro (la del driver de la obra) menos su
 * arranque y restan de sus m². El concepto que paga cada parte lo eligen el nivel y el alto del castillo (2A) y el concepto que trae el
 * elemento. Si la partida no está en el árbol de la obra, avisa y no cuenta. Todo lo calcula y valida el servidor: aquí solo se pinta.
 */

import type { ErrorApi } from '@/api/cliente';
import {
  getColocacionDelMuroApiV1TrazosTrazoIdMuroPlantillaColocacionGetQueryKey,
  useColocacionDelMuroApiV1TrazosTrazoIdMuroPlantillaColocacionGet,
  useColocarPlantillaEnElMuroApiV1TrazosTrazoIdMuroPlantillaColocarPost,
  useFijarContextoDelMuroApiV1TrazosTrazoIdMuroContextoPut,
  useRetirarPlantillaDelMuroApiV1TrazosTrazoIdMuroPlantillaColocarDelete,
} from '@/api/generado/artefacto-de-muros/artefacto-de-muros';
import { useCapasDelArbolApiV1ObrasObraIdCapasDelArbolGet } from '@/api/generado/parametrico/parametrico';
import { queryClient } from '@/app/queryClient';
import { fmtNum } from '@/lib/formato';

interface Props {
  readonly trazoId: string;
  /** La obra del muro: con ella se ofrece fijar su nivel y su etapa (explícitos, 0154). */
  readonly obraId?: string;
  /** Cambió lo colocado: la pantalla recarga lo que depende de ello. */
  readonly onCambio: (aviso: string) => void;
  readonly onError: (mensaje: string) => void;
}

const NOMBRE_DE_REGLA = {
  separacion: 'cada separación y extremos',
  extremos: 'solo extremos',
  por_ml: 'por ml de muro',
  total: 'total del prototipo (por m² de muro)',
} as const;

/** Recarga lo que cambia al colocar o retirar: los vanos del muro, el plano, las cantidades y lo que toman los elementos. */
function recargar(trazoId: string) {
  void queryClient.invalidateQueries({ queryKey: getColocacionDelMuroApiV1TrazosTrazoIdMuroPlantillaColocacionGetQueryKey(trazoId) });
  void queryClient.invalidateQueries({
    predicate: (q) => /vanos|trazos|cuantificacion|elementos-parametricos|muro/.test(JSON.stringify(q.queryKey)),
  });
}

export function ColocacionDeLaPlantilla({ trazoId, obraId, onCambio, onError }: Props) {
  const consulta = useColocacionDelMuroApiV1TrazosTrazoIdMuroPlantillaColocacionGet<unknown>(trazoId, { query: { retry: false } });
  const colocar = useColocarPlantillaEnElMuroApiV1TrazosTrazoIdMuroPlantillaColocarPost<ErrorApi>();
  const retirar = useRetirarPlantillaDelMuroApiV1TrazosTrazoIdMuroPlantillaColocarDelete<ErrorApi>();
  const fijarContexto = useFijarContextoDelMuroApiV1TrazosTrazoIdMuroContextoPut<ErrorApi>();
  const capas = useCapasDelArbolApiV1ObrasObraIdCapasDelArbolGet(obraId ?? '', { query: { enabled: Boolean(obraId) } });
  const d = consulta.data as import('@/api/generado/modelo').ColocacionDelMuroRespuesta | undefined;
  if (consulta.isLoading) return <p className="text-mute text-xs">Leyendo lo que coloca la plantilla…</p>;
  if (!d) return null;

  // Un muro de la red lleva sus castillos en la planta (los pone el artefacto): aquí no se colocan ni se estiman, solo se dicen.
  const enLaRed = d.castillos_de_la_red != null;
  const enLaPlanta = new Map((d.castillos_de_la_red ?? []).map((c) => [c.ref, c.piezas]));
  const ocupado = colocar.isPending || retirar.isPending;
  const hayQueColocar = d.elementos.some((e) => e.se_coloca);
  const noCuentan = d.elementos.flatMap((e) => e.conceptos.filter((c) => !c.cuenta).map((c) => ({ ...c, uid: e.uid })));
  const sinConcepto = d.elementos.filter((e) => e.conceptos.length === 0 && (e.clase === 'cadena' ? Number(e.metros) > 0 : Number(e.piezas_contadas) > 0));
  const hayColocados = d.elementos.some((e) => e.colocados > 0);

  async function ponerEnElPlano() {
    try {
      const r = await colocar.mutateAsync({ trazoId });
      recargar(trazoId);
      onCambio(`Plantilla colocada: ${r.colocados} castillo${r.colocados === 1 ? '' : 's'} en el plano.`);
    } catch (err) {
      onError(err instanceof Error ? err.message : 'No se pudo colocar la plantilla.');
    }
  }

  async function fijarNivelOEtapa(cambio: { nivel_id?: string; etapa_id?: string }) {
    try {
      const r = await fijarContexto.mutateAsync({ trazoId, data: cambio });
      recargar(trazoId);
      // Si el muro pasó a otro nivel de piso a techo, se dice qué pasó con su altura (se midió, trae alto a mano o lo cubre una losa).
      onCambio(r.aviso_de_altura ?? 'Nivel y etapa del muro fijados: se rehicieron las tomas de la obra.');
    } catch (err) {
      onError(err instanceof Error ? err.message : 'No se pudo fijar el nivel del muro.');
    }
  }

  async function quitarDelPlano() {
    try {
      const r = await retirar.mutateAsync({ trazoId });
      recargar(trazoId);
      onCambio(`Se retiró lo que colocó la plantilla (${r.retirados}).`);
    } catch (err) {
      onError(err instanceof Error ? err.message : 'No se pudo retirar lo colocado.');
    }
  }

  return (
    <div className="colocacion-plantilla" role="region" aria-label="Elementos de la plantilla">
      <div className="opciones__titulo">Elementos de la plantilla</div>
      <p className="text-mute text-xs" data-testid="contexto-de-colocacion">
        {fmtNum(d.largo_m)} m de largo · {fmtNum(d.altura_m)} m de alto
        {d.nivel !== null && d.nivel !== undefined ? ` · nivel ${d.nivel}` : ''}
      </p>
      {obraId && (capas.data?.niveles?.length ?? 0) > 0 && (
        <div className="opciones__fila" role="group" aria-label="Nivel y etapa del muro">
          <label className="mct__campo">
            Nivel del muro
            <select
              className="input"
              aria-label="Nivel del muro"
              value={d.nivel_inferido ? '' : (d.nivel_id ?? '')}
              disabled={fijarContexto.isPending}
              onChange={(e) => e.target.value && void fijarNivelOEtapa({ nivel_id: e.target.value })}
            >
              <option value="">{d.nivel_inferido ? 'Inferido de su primer enlace' : 'Sin nivel'}</option>
              {capas.data?.niveles.map((n) => (
                <option key={n.id} value={n.id}>
                  {n.descripcion}
                </option>
              ))}
            </select>
          </label>
          <label className="mct__campo">
            Etapa del muro
            <select
              className="input"
              aria-label="Etapa del muro"
              value={d.etapa_inferida ? '' : (d.etapa_id ?? '')}
              disabled={fijarContexto.isPending}
              onChange={(e) => e.target.value && void fijarNivelOEtapa({ etapa_id: e.target.value })}
            >
              <option value="">{d.etapa_inferida ? 'Inferida de su primer enlace' : 'Sin etapa'}</option>
              {capas.data?.etapas.map((n) => (
                <option key={n.id} value={n.id}>
                  {n.descripcion}
                </option>
              ))}
            </select>
          </label>
        </div>
      )}
      {!enLaRed && Number(d.descuento_castillos_m2) > 0 && (
        <p className="text-mute text-xs" data-testid="descuento-de-castillos">
          Los castillos estimados restan {fmtNum(d.descuento_castillos_m2)} m² de la mampostería (muro neto).
        </p>
      )}
      <p className="text-mute text-xs" data-testid="area-de-la-plantilla" data-area={d.area_usada}>
        Área para la regla «total»: {d.area_usada === 'neto' ? 'neta' : 'bruta'} · {fmtNum(d.area_neta_m2)} m²
        {d.area_usada === 'neto'
          ? ` (${fmtNum(d.area_bruta_m2)} m² brutos − ${fmtNum(d.vanos_m2)} m² de vanos ya colocados)`
          : ' (sin vanos colocados: igual al bruto)'}
      </p>
      {(noCuentan.length > 0 || sinConcepto.length > 0) && (
        <div className="mct__advertencias" role="status" data-testid="esto-no-cuenta">
          <strong>Esto no cuenta</strong>
          <ul style={{ margin: 0, paddingLeft: 16 }}>
            {noCuentan.map((c) => (
              <li key={`${c.uid}-${c.ranura}-${c.clave}`} data-concepto={c.clave}>
                <span className="mono">{c.clave}</span> de {c.uid}: {c.aviso ?? c.estado}
              </li>
            ))}
            {sinConcepto.map((e) => (
              <li key={`sin-${e.uid}`} data-elemento-sin-concepto={e.uid}>
                <span className="mono">{e.uid}</span>: ningún concepto del catálogo lo paga en este nivel y ubicación.
              </li>
            ))}
          </ul>
        </div>
      )}
      <ul className="colocacion-plantilla__lista">
        {d.elementos.map((e) => (
          <li key={e.uid} data-elemento={e.uid}>
            <div>
              <b className="mono">{e.ref}</b>{' '}
              {e.clase === 'castillo' && enLaRed
                ? `· ${enLaPlanta.get(e.ref) ?? 0} en la planta`
                : e.clase === 'castillo'
                  ? `· ${e.modo === 'ubicado' ? e.piezas : fmtNum(e.piezas_contadas)} pza × ${fmtNum(e.alto_m)} m · ${e.modo === 'ubicado' ? `colocados ${e.colocados} de ${e.piezas}` : 'estimados (no se colocan)'}`
                  : `· ${fmtNum(e.metros)} ml (el largo del muro)`}
              {e.regla && e.modo !== 'ubicado' && <span className="text-mute text-xs" data-testid={`regla-de-${e.uid}`}> · {NOMBRE_DE_REGLA[e.regla]}</span>}
            </div>
            {!enLaRed && e.clase === 'castillo' && e.modo !== 'ubicado' && Number(e.piezas_sembradas) > 0 && (
              <div className="text-xs" data-testid={`sembrados-de-${e.uid}`}>
                estimados {fmtNum(e.piezas_estimadas)}, sembrados {fmtNum(e.piezas_sembradas)}, contados {fmtNum(e.piezas_contadas)}
              </div>
            )}
            {e.origen && <div className="text-mute text-xs mono">{e.origen}</div>}
            {e.conceptos.length > 0 && (
              <ul className="colocacion-plantilla__conceptos">
                {e.conceptos.map((c) => (
                  <li key={`${c.ranura}-${c.clave}`} data-concepto={c.clave} data-cuenta={c.cuenta ? 'si' : 'no'}>
                    <span className="mono">{c.clave}</span> · {fmtNum(c.cantidad)} {c.unidad}
                    {c.cuenta ? ' · cuenta' : ` · no cuenta: ${c.aviso ?? c.estado}`}
                  </li>
                ))}
              </ul>
            )}
          </li>
        ))}
      </ul>
      {d.avisos.map((a) => (
        <p key={a} className="text-xs mct__aviso" role="status">
          {a}
        </p>
      ))}
      {enLaRed && (
        <p className="text-mute text-xs" data-testid="castillos-en-la-planta">
          Los castillos de este muro están en la planta: elige el muro con «Seleccionar» para moverlos, cambiarles el tipo, quitarlos o agregar otros.
        </p>
      )}
      {!enLaRed && d.tipo === 'con_cadena' && (
        <p className="text-mute text-xs" data-testid="aviso-de-castillos-a-mano">
          En «muros y cadena» los castillos reales se siembran uno por uno con la herramienta de vanos (Castillo), eligiendo su tipo K del catálogo.
        </p>
      )}
      <div className="opciones__fila">
        {!enLaRed && (
          <button type="button" className="btn btn--sm" disabled={ocupado || !hayQueColocar} onClick={() => void ponerEnElPlano()}>
            Colocar los elementos de la plantilla
          </button>
        )}
        {hayColocados && (
          <button type="button" className="btn btn--ghost btn--sm" disabled={ocupado} onClick={() => void quitarDelPlano()}>
            Retirar lo colocado
          </button>
        )}
      </div>
    </div>
  );
}
