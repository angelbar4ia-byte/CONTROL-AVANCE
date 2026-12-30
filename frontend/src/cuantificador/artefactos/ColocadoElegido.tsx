/** El artefacto puesto en lo que está elegido: su tipo, cada elemento con su casilla y su equivalente, dónde cuenta, quitarlo y pasarlo a la versión nueva. */

import { useQueryClient } from '@tanstack/react-query';
import { useEffect, useState } from 'react';

import type { ErrorApi } from '@/api/cliente';
import { useCapasDelMuroApiV1TrazosTrazoIdMuroCapasGet } from '@/api/generado/acabados-del-muro-por-capas/acabados-del-muro-por-capas';
import {
  useActualizarArtefactosColocadosApiV1ObrasObraIdArtefactosRaizIdActualizarPost,
  useCambiarArtefactoColocadoApiV1ArtefactosColocadosColocadoIdPut,
  useQuitarArtefactoDelTrazoApiV1TrazosTrazoIdArtefactoDelete,
  useQuitarArtefactoDelVanoApiV1VanosVanoIdArtefactoDelete,
  useVerArtefactoApiV1ArtefactosArtefactoIdGet,
} from '@/api/generado/artefactos/artefactos';
import type { ArtefactoColocado, OpcionDeElemento } from '@/api/generado/modelo';
import { ErrorBanner } from '@/lib/ErrorBanner';

import { estadoDe, type EstadoDelArtefacto } from '../artefactosDelVano';
import { tieneAcabados } from '../CapasDelMuro';
import { DondeCuenta } from '../DondeCuenta';
import { ES_DE_ARTEFACTOS } from './EditorDeArtefacto';
import { LoQueCuentaLaLinea, SubidaDelTramo } from './LineaDelTramo';
import { metrosQueCubre } from './reglas';

interface Props {
  readonly obraId: string;
  readonly colocado: ArtefactoColocado;
  readonly puedeEditar: boolean;
  readonly onAviso: (aviso: string) => void;
  /** En una puerta o ventana: lo que cambió, para poder deshacerlo (`despues` nulo: se quitó). */
  readonly onCambioDelVano?: (antes: EstadoDelArtefacto, despues: EstadoDelArtefacto | null) => void;
  readonly onIrAlMuro?: () => void;
}

/** A qué dan las caras de un vano, dicho como se lee. */
const DA_A = (caras: readonly string[]): string => caras.map((c) => (c === 'fachada' ? 'fachada' : 'interior')).join(' y ');

/** Dónde se cambia la cara, si el muro lo permite desde su panel; si no, de dónde salió. */
function DeDondeSaleLaCara({ trazoId, onIrAlMuro }: { readonly trazoId: string; readonly onIrAlMuro: (() => void) | undefined }) {
  const capas = useCapasDelMuroApiV1TrazosTrazoIdMuroCapasGet(trazoId);
  if (!capas.data) return null;
  if (!capas.data.plantilla_id || !tieneAcabados(capas.data)) return <span className="text-mute text-xs">Sale de las losas dibujadas.</span>;
  return (
    <>
      <span className="text-mute text-xs">Si no es así, la cara se cambia en su muro.</span>
      {onIrAlMuro && (
        <button type="button" className="btn btn--sm" style={{ alignSelf: 'flex-start' }} onClick={onIrAlMuro}>
          Ir al muro
        </button>
      )}
    </>
  );
}

export function ColocadoElegido({ obraId, colocado, puedeEditar, onAviso, onCambioDelVano, onIrAlMuro }: Props) {
  const qc = useQueryClient();
  const ficha = useVerArtefactoApiV1ArtefactosArtefactoIdGet(colocado.artefacto_id);
  const cambiar = useCambiarArtefactoColocadoApiV1ArtefactosColocadosColocadoIdPut<ErrorApi>();
  const quitarDelTrazo = useQuitarArtefactoDelTrazoApiV1TrazosTrazoIdArtefactoDelete<ErrorApi>();
  const quitarDelVano = useQuitarArtefactoDelVanoApiV1VanosVanoIdArtefactoDelete<ErrorApi>();
  const actualizar = useActualizarArtefactosColocadosApiV1ObrasObraIdArtefactosRaizIdActualizarPost<ErrorApi>();
  const [error, setError] = useState<string | null>(null);
  const ocupado = cambiar.isPending || actualizar.isPending || quitarDelTrazo.isPending || quitarDelVano.isPending;

  async function hacer(accion: () => Promise<unknown>, aviso: string, despues?: Partial<EstadoDelArtefacto> | null) {
    setError(null);
    try {
      // Lo de pantalla, no lo que se leyó: mientras se vuelve a leer, `colocado` todavía no trae el cambio anterior.
      const antes = { ...estadoDe(colocado), opciones };
      await accion();
      if (colocado.vano_id !== null && despues !== undefined) onCambioDelVano?.(antes, despues === null ? null : { ...antes, ...despues });
      await qc.invalidateQueries({ predicate: (q) => ES_DE_ARTEFACTOS(q.queryKey) });
      onAviso(aviso);
    } catch (e) {
      setElegidas(null);
      setError(e instanceof Error ? e.message : 'No se pudo.');
    }
  }

  /** El símbolo gira al momento; si el servidor no lo guarda, vuelve a como estaba. */
  function girar() {
    const giro = (Number(colocado.giro_grados ?? 0) + 90) % 360;
    qc.setQueriesData<unknown>({ predicate: (q) => ES_DE_ARTEFACTOS(q.queryKey) }, (datos: unknown) =>
      Array.isArray(datos) ? (datos as { id?: string }[]).map((x) => (x.id === colocado.id ? { ...x, giro_grados: giro } : x)) : datos,
    );
    return hacer(
      () =>
        cambiar.mutateAsync({ colocadoId: colocado.id, data: { giro_grados: giro } }).catch(async (e: unknown) => {
          await qc.invalidateQueries({ predicate: (q) => ES_DE_ARTEFACTOS(q.queryKey) });
          throw e;
        }),
      'Símbolo girado.',
    );
  }

  // Lo recién marcado se ve de una vez, mientras el servidor contesta y la lista se vuelve a pedir.
  const [elegidas, setElegidas] = useState<Record<string, OpcionDeElemento> | null>(null);
  useEffect(() => setElegidas(null), [colocado.id, colocado.opciones]);
  const opciones = elegidas ?? colocado.opciones;
  const conOpcion = (uid: string, cambio: OpcionDeElemento) => {
    const siguientes: Record<string, OpcionDeElemento> = { ...opciones, [uid]: { ...opciones[uid], ...cambio } };
    setElegidas(siguientes);
    return hacer(() => cambiar.mutateAsync({ colocadoId: colocado.id, data: { opciones: siguientes } }), 'Cambiado.', { opciones: siguientes });
  };
  const cosa = colocado.vano_id ?? colocado.trazo_id ?? colocado.en_trazo;
  const enVano = colocado.vano_id !== null;
  const caras = colocado.caras ?? null;
  // Lo que no le toca al vano por su cara no se lista.
  const elementos = (ficha.data?.elementos ?? []).filter((e) => !enVano || !e.cara || !caras || caras.includes(e.cara));
  const medidaDe = new Map((colocado.medidas ?? []).map((m) => [m.uid, m]));
  const esTramoDeLinea = (ficha.data?.elementos ?? []).some((e) => e.regla === 'por_largo');

  return (
    <section className="artefacto-colocado" aria-label="Artefacto colocado" data-testid="artefacto-colocado">
      <h3 style={{ margin: 0 }}>{enVano ? `Lleva: ${colocado.nombre}` : colocado.nombre}</h3>
      <span className="text-mute text-xs">
        Artefacto · versión {colocado.version}
      </span>
      {enVano && caras && (
        <div className="col gap-4" data-testid="caras-del-vano">
          <span className="text-sm">
            Da a: <strong>{DA_A(caras)}</strong>
          </span>
          <DeDondeSaleLaCara trazoId={colocado.en_trazo} onIrAlMuro={onIrAlMuro} />
        </div>
      )}
      {ficha.data && ficha.data.tipos.length > 0 && (
        <label className="text-sm">
          Tipo
          <select
            className="select"
            value={colocado.tipo ?? ''}
            disabled={!puedeEditar || ocupado}
            onChange={(e) =>
              void hacer(() => cambiar.mutateAsync({ colocadoId: colocado.id, data: { tipo: e.target.value } }), 'Tipo cambiado.', { tipo: e.target.value })
            }
          >
            {ficha.data.tipos.map((t) => (
              <option key={t.clave} value={t.clave}>
                {t.nombre}
              </option>
            ))}
          </select>
        </label>
      )}
      {error && <ErrorBanner mensaje={error} />}
      {(colocado.lineas ?? []).map((l) => (
        <LoQueCuentaLaLinea key={l.uid} linea={l} />
      ))}
      {esTramoDeLinea && (
        <SubidaDelTramo
          key={`${colocado.id}-${colocado.subida_m ?? 0}`}
          subida={colocado.subida_m ?? 0}
          disabled={!puedeEditar || ocupado}
          onCambiar={(subida_m) => void hacer(() => cambiar.mutateAsync({ colocadoId: colocado.id, data: { subida_m } }), 'Subida guardada.')}
        />
      )}
      {!ficha.data && <p className="text-mute text-xs">Cargando lo que lleva…</p>}
      <ul aria-label="Elementos de este artefacto">
        {elementos.map((e) => {
          const deSuTipo = !e.tipos || colocado.tipo === null || e.tipos.includes(colocado.tipo);
          const va = opciones[e.uid]?.va ?? (e.va && deSuTipo);
          return (
            <li key={e.uid}>
              <label className="artefacto-general__casilla">
                <input type="checkbox" checked={va} disabled={!puedeEditar || ocupado} onChange={(x) => void conOpcion(e.uid, { va: x.target.checked })} />
                <span>
                  {e.nombre} {e.regla !== 'por_largo' && <span className="mono text-xs text-mute">{medidaDe.get(e.uid)?.clave ?? e.conceptos[0]?.clave}</span>}
                  {enVano && medidaDe.has(e.uid) && (
                    <strong className="mono text-xs">
                      {' '}
                      · {Number(medidaDe.get(e.uid)?.cantidad).toFixed(2)} {medidaDe.get(e.uid)?.unidad}
                    </strong>
                  )}
                </span>
              </label>
              {colocado.ya_contados?.[e.uid] && <span className="text-xs text-mute">No suma aquí: {colocado.ya_contados[e.uid]}</span>}
              {e.regla === 'por_largo' && (
                <select
                  className="select"
                  aria-label={`Cuál se cuenta en ${e.nombre}`}
                  value={opciones[e.uid]?.concepto_id ?? ''}
                  disabled={!puedeEditar || ocupado || !va}
                  onChange={(x) => void conOpcion(e.uid, { concepto_id: x.target.value || null })}
                >
                  <option value="">La que cubra el largo</option>
                  {[...e.conceptos]
                    .sort((a, b) => Number(a.cubre_m) - Number(b.cubre_m))
                    .map((c) => (
                      <option key={c.concepto_id} value={c.concepto_id}>
                        {metrosQueCubre(c.cubre_m ?? 0)} m · {c.clave}
                      </option>
                    ))}
                </select>
              )}
              {e.regla !== 'por_largo' && e.conceptos.length > 1 && (
                <select
                  className="select"
                  aria-label={`Equivalente de ${e.nombre}`}
                  value={opciones[e.uid]?.concepto_id ?? ''}
                  disabled={!puedeEditar || ocupado || !va}
                  onChange={(x) => void conOpcion(e.uid, { concepto_id: x.target.value || null })}
                >
                  <option value="">La de tu presupuesto</option>
                  {e.conceptos.map((c) => (
                    <option key={c.concepto_id} value={c.concepto_id}>
                      {c.etiqueta ?? c.descripcion} ({c.clave})
                    </option>
                  ))}
                </select>
              )}
            </li>
          );
        })}
      </ul>
      {/* En una puerta o ventana lo dice su panel, una sola vez. */}
      {!enVano && <DondeCuenta obraId={obraId} cosaId={cosa} />}
      {puedeEditar && (
        <div className="row" style={{ gap: 8, flexWrap: 'wrap' }}>
          {colocado.vano_id === null && ficha.data?.forma === 'punto' && (
            <button
              type="button"
              className="btn"
              disabled={ocupado}
              onClick={() => void girar()}
            >
              Girar símbolo
            </button>
          )}
          {colocado.version_para_actualizar !== null && (
            <button
              type="button"
              className="btn btn--primary"
              disabled={ocupado}
              onClick={() =>
                void hacer(() => actualizar.mutateAsync({ obraId, raizId: colocado.raiz_id }), 'Lo puesto pasó a la versión nueva.')
              }
            >
              Usar la versión nueva
            </button>
          )}
          <button
            type="button"
            className="btn"
            disabled={ocupado}
            onClick={() =>
              void hacer(
                () =>
                  colocado.vano_id !== null
                    ? quitarDelVano.mutateAsync({ vanoId: colocado.vano_id })
                    : quitarDelTrazo.mutateAsync({ trazoId: colocado.en_trazo }),
                'Artefacto quitado; lo dibujado se queda.',
                null,
              )
            }
          >
            Quitar artefacto
          </button>
        </div>
      )}
    </section>
  );
}
