/**
 * Los acabados de un muro ya trazado (A1e): una tarjeta por cara que dice a qué da, con sus capas y sus m². Tocar o enfocar una tarjeta marca ese
 * lado en el plano. «Cambiar» fija a mano las capas de esa cara (o si es fachada o interior) y «Volver al artefacto» lo quita. Lo que mide y lo que
 * no cuenta lo decide el servidor; aquí solo se muestra.
 */

import { useEffect, useRef, useState } from 'react';

import type { ErrorApi } from '@/api/cliente';
import {
  getCapasDelMuroApiV1TrazosTrazoIdMuroCapasGetQueryKey,
  useAjustarCapasDelMuroApiV1TrazosTrazoIdMuroCapasPut,
  useCapasDelMuroApiV1TrazosTrazoIdMuroCapasGet,
  useListarCapasApiV1CapasDeAcabadoGet,
  useVolverAlArtefactoApiV1TrazosTrazoIdMuroCapasDelete,
} from '@/api/generado/acabados-del-muro-por-capas/acabados-del-muro-por-capas';
import type { AjustarCapasPeticion, CapaDeAcabado, CapasDeUnMuro, LadoDelMuroConCapas, RenglonDeCapaDelMuro } from '@/api/generado/modelo';
import { queryClient } from '@/app/queryClient';
import { fmtNum } from '@/lib/formato';

import { type CapaElegida, type CaraDeCapa, peticionDeCapa } from './elementos/capas';
import { CorteDeCapas } from './elementos/CorteDeCapas';
import { ListaDeCapas } from './elementos/ListaDeCapas';

export type LadoDeMuro = 'a' | 'b';

interface Props {
  readonly trazoId: string;
  readonly onCambio: (aviso: string) => void;
  /** Abre el artefacto del muro en la pestaña «Artefacto». */
  readonly onAbrirArtefacto?: (plantillaId: string) => void;
  /** El lado que se está mirando, para marcarlo en el plano; `null` = ninguno. */
  readonly onMarcar?: (lado: LadoDeMuro | null) => void;
  /** Abre «Presupuesto › Artefactos › Sin sumar», donde se elige la partida de un renglón en duda. */
  readonly onElegirPartida?: () => void;
}

const NOMBRE_DE_CARA: Readonly<Record<CaraDeCapa, string>> = { interior: 'Interior', fachada: 'Fachada' };

/** «Hacia Recámara 1», «Hacia PB +3.00 y la calle»; sin saber todavía a qué da, el lado del trazo. */
export function tituloDeLado(lado: LadoDelMuroConCapas): string {
  const nombres = [...new Set(lado.da_a.map((d) => d.nombre))];
  if (nombres.length === 0) return lado.lado === 'a' ? 'Cara izquierda del trazo' : 'Cara derecha del trazo';
  const ultimo = nombres.pop() as string;
  return `Hacia ${nombres.length > 0 ? `${nombres.join(', ')} y ${ultimo}` : ultimo}`;
}

/** Los renglones de un lado por capa (y por cara, cuando el lado tiene dos). */
function porCapa(renglones: readonly RenglonDeCapaDelMuro[]): RenglonDeCapaDelMuro[][] {
  const grupos = new Map<string, RenglonDeCapaDelMuro[]>();
  for (const r of renglones) {
    const llave = `${r.cara ?? ''}:${r.uid}`;
    grupos.set(llave, [...(grupos.get(llave) ?? []), r]);
  }
  return [...grupos.values()];
}

/** El servidor manda también las bandas a las que el muro no llega (cero m²): no se muestran. */
const conM2 = (renglones: readonly RenglonDeCapaDelMuro[]) => renglones.filter((r) => r.m2 == null || Number(r.m2) > 0);

/** Si el muro enseña sus tarjetas de acabados: ahí es donde se le cambia la cara a un lado. */
export const tieneAcabados = (datos: CapasDeUnMuro): boolean => datos.lados.some((l) => l.capas.length > 0 || Boolean(l.capas_elegidas) || Boolean(l.cara_elegida));

export function CapasDelMuro({ trazoId, onCambio, onAbrirArtefacto, onMarcar, onElegirPartida }: Props) {
  const consulta = useCapasDelMuroApiV1TrazosTrazoIdMuroCapasGet(trazoId, { query: { refetchOnMount: 'always' } });
  const catalogo = useListarCapasApiV1CapasDeAcabadoGet();
  const ajustar = useAjustarCapasDelMuroApiV1TrazosTrazoIdMuroCapasPut<ErrorApi>();
  const volver = useVolverAlArtefactoApiV1TrazosTrazoIdMuroCapasDelete<ErrorApi>();
  const [marcado, setMarcado] = useState<LadoDeMuro | null>(null);
  const [editando, setEditando] = useState<LadoDeMuro | null>(null);
  const [error, setError] = useState<{ lado: LadoDeMuro; mensaje: string } | null>(null);

  // Al dejar el muro, el plano deja de marcar.
  const marcar = useRef(onMarcar);
  marcar.current = onMarcar;
  useEffect(() => () => marcar.current?.(null), [trazoId]);

  const datos = consulta.data;
  if (consulta.isError)
    return (
      <p className="text-sm mct__error" role="alert">
        No se pudieron leer los acabados del muro.
      </p>
    );
  if (!datos || !datos.plantilla_id) return null;

  if (!tieneAcabados(datos)) {
    return (
      <div className="capas-muro" role="group" aria-label="Acabados del muro">
        <div className="opciones__titulo">Acabados</div>
        <p className="text-mute text-sm">Este artefacto no trae acabados.</p>
        {onAbrirArtefacto && (
          <button type="button" className="btn btn--sm" onClick={() => onAbrirArtefacto(datos.plantilla_id as string)}>
            Abrir el artefacto
          </button>
        )}
      </div>
    );
  }

  function ver(lado: LadoDeMuro) {
    setMarcado(lado);
    onMarcar?.(lado);
  }

  async function escribir(lado: LadoDeMuro, accion: () => Promise<CapasDeUnMuro>, aviso: string) {
    setError(null);
    ver(lado);
    try {
      const r = await accion();
      queryClient.setQueryData(getCapasDelMuroApiV1TrazosTrazoIdMuroCapasGetQueryKey(trazoId), r);
      onCambio(aviso);
    } catch (e) {
      setError({ lado, mensaje: e instanceof Error ? e.message : 'No se pudo cambiar el acabado.' });
    }
  }

  const fijar = (data: AjustarCapasPeticion, aviso: string) => escribir(data.lado, () => ajustar.mutateAsync({ trazoId, data }), aviso);
  const ocupado = ajustar.isPending || volver.isPending;

  return (
    <div className="capas-muro" role="group" aria-label="Acabados del muro">
      <div className="opciones__titulo">Acabados</div>
      {datos.avisos.map((a) => (
        <p key={a} className="text-xs mct__aviso" role="status">
          {a}
        </p>
      ))}
      {datos.lados.map((l) => (
        <Tarjeta
          key={l.lado}
          lado={l}
          catalogo={catalogo.data ?? []}
          marcado={marcado === l.lado}
          editando={editando === l.lado}
          ocupado={ocupado}
          error={error?.lado === l.lado ? error.mensaje : null}
          onVer={() => ver(l.lado)}
          onElegirPartida={onElegirPartida}
          onEditar={() => {
            setError(null);
            ver(l.lado);
            setEditando(editando === l.lado ? null : l.lado);
          }}
          onCapas={(capas) => void fijar({ lado: l.lado, capas: capas.map(peticionDeCapa) }, 'Acabados del muro.')}
          onCara={(cara) => void fijar({ lado: l.lado, cara }, `La cara es ${cara === 'fachada' ? 'fachada' : 'interior'}.`)}
          onVolver={() => void escribir(l.lado, () => volver.mutateAsync({ trazoId, params: { lado: l.lado } }), 'La cara vuelve a lo del artefacto.')}
        />
      ))}
    </div>
  );
}

function Tarjeta({
  lado: l,
  catalogo,
  marcado,
  editando,
  ocupado,
  error,
  onVer,
  onEditar,
  onCapas,
  onCara,
  onVolver,
  onElegirPartida,
}: {
  readonly lado: LadoDelMuroConCapas;
  readonly catalogo: readonly CapaDeAcabado[];
  readonly marcado: boolean;
  readonly editando: boolean;
  readonly ocupado: boolean;
  readonly error: string | null;
  readonly onVer: () => void;
  readonly onEditar: () => void;
  readonly onCapas: (capas: CapaElegida[]) => void;
  readonly onCara: (cara: CaraDeCapa) => void;
  readonly onVolver: () => void;
  readonly onElegirPartida?: () => void;
}) {
  const titulo = tituloDeLado(l);
  const nombre = titulo.charAt(0).toLowerCase() + titulo.slice(1);
  const aMano = l.capas_elegidas || l.cara_elegida != null;
  const caraDeLaLista: CaraDeCapa = l.cara ?? l.renglones[0]?.cara ?? 'interior';
  const caras: readonly CaraDeCapa[] = (['fachada', 'interior'] as const).filter((c) => c !== l.cara);
  const grupos = porCapa(l.renglones);
  const conDosCaras = new Set(l.renglones.map((r) => r.cara)).size > 1;
  return (
    <section
      className={marcado ? 'capas-muro__tarjeta is-marcada' : 'capas-muro__tarjeta'}
      tabIndex={0}
      aria-label={titulo}
      aria-current={marcado ? 'true' : undefined}
      data-lado={l.lado}
      onFocus={onVer}
      onClick={onVer}
    >
      <div className="capas-muro__cabecera">
        <strong>{titulo}</strong>
        {l.cara && <span className="badge badge--outline">{NOMBRE_DE_CARA[l.cara]}</span>}
      </div>
      {l.da_a.length > 1 && (
        <p className="text-mute text-xs">
          {l.da_a.map((d) => `${d.nombre}: de ${fmtNum(d.desde_m)} a ${fmtNum(d.hasta_m)} m`).join(' · ')}
        </p>
      )}
      {aMano && <p className="text-xs capas-muro__a-mano">Cambiada a mano.</p>}
      {l.renglones.length === 0 && !editando && <p className="text-mute text-sm">Sin acabados</p>}
      {!editando && (
        <ol className="capas-muro__capas" aria-label={`Capas ${nombre}`}>
          {grupos.map((g) => (
            <li key={`${g[0]!.cara ?? ''}:${g[0]!.uid}`} data-capa={g[0]!.nombre}>
              <span>
                {g[0]!.nombre}
                {conDosCaras && g[0]!.cara ? ` (${NOMBRE_DE_CARA[g[0]!.cara].toLowerCase()})` : ''}
              </span>
              {conM2(g).map((r) => (
                <span key={r.concepto_id + r.desde_m} className="capas-muro__renglon" data-concepto={r.clave}>
                  <span className="mono">{r.clave}</span>
                  <span>{r.m2 == null ? 'Sin medir todavía' : `${fmtNum(r.m2)} m²`}</span>
                  {r.partida && <span className="text-mute">{r.partida}</span>}
                  {r.motivo_clave === 'elige_su_partida' && onElegirPartida ? (
                    <button type="button" className="btn btn--sm" aria-label={`Elige su partida de ${r.clave}`} onClick={onElegirPartida}>
                      Elige su partida
                    </button>
                  ) : (
                    !r.cuenta && r.motivo && <span className="mct__aviso">No cuenta: {r.motivo}</span>
                  )}
                </span>
              ))}
              {conM2(g).length === 0 && <span className="capas-muro__renglon">{fmtNum(0)} m²</span>}
            </li>
          ))}
        </ol>
      )}
      {editando && (
        <div className="capas-muro__edicion capas">
          <CorteDeCapas capas={l.capas} etiqueta={nombre} />
          <ListaDeCapas cara={caraDeLaLista} etiqueta={nombre} capas={l.capas} catalogo={catalogo} editable ocupado={ocupado} onCambio={onCapas} />
        </div>
      )}
      {error && (
        <p className="text-sm mct__error" role="alert">
          {error}
        </p>
      )}
      <div className="capas-muro__acciones">
        <button type="button" className="btn btn--sm" aria-label={editando ? `Cerrar la edición ${nombre}` : `Cambiar las capas ${nombre}`} aria-expanded={editando} onClick={onEditar}>
          {editando ? 'Listo' : 'Cambiar'}
        </button>
        {caras.map((c) => (
          <button key={c} type="button" className="btn btn--ghost btn--sm" disabled={ocupado} onClick={() => onCara(c)}>
            Esta cara es {c}
          </button>
        ))}
        {aMano && (
          <button type="button" className="btn btn--ghost btn--sm" disabled={ocupado} onClick={onVolver}>
            Volver al artefacto
          </button>
        )}
      </div>
    </section>
  );
}
