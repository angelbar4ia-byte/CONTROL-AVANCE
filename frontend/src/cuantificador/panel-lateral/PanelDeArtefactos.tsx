/**
 * El panel de artefactos de «Presupuesto», en tres vistas: **Catálogo** (el de siempre, por defecto), **En la obra** (qué aporta cada artefacto) y
 * **Sin sumar** (lo trazado que se queda fuera, agrupado por motivo, con qué hacer). Solo lee: ninguna cantidad cambia desde aquí.
 */

import { useQueryClient } from '@tanstack/react-query';
import { useEffect, useRef, type ReactNode } from 'react';

import {
  getRastroDeArtefactosApiV1ObrasObraIdArtefactosRastroGetQueryKey,
  useEstadoDeCuantificacionApiV1ObrasObraIdCuantificacionGet,
  useRastroDeArtefactosApiV1ObrasObraIdArtefactosRastroGet,
} from '@/api/generado/cuantificacion/cuantificacion';
import { getListarSalidasEnOtraPartidaApiV1ObrasObraIdSalidasEnOtraPartidaGetQueryKey } from '@/api/generado/salidas-en-otra-partida/salidas-en-otra-partida';
import type { ArtefactoDelRastro, FilaSinSumar, RastroDeArtefactosRespuesta } from '@/api/generado/modelo';
import { fmtMXN, fmtNum } from '@/lib/formato';

import { ElegirPartidaDeCapa, PartidasElegidas } from './ElegirPartidaDeCapa';
import { agruparPorMotivo, type GrupoSinSumar } from './rastroDeArtefactos';
import { SalidasEnOtraPartida } from './SalidasEnOtraPartida';

export type VistaDeArtefactos = 'catalogo' | 'instalaciones' | 'obra' | 'sin_sumar';

/** Lo que el panel recuerda mientras se mira un muro en el plano (al elegirlo, el panel cede su lugar al detalle del trazo). */
export interface EstadoDelPanelDeArtefactos {
  readonly vista: VistaDeArtefactos;
  /** El artefacto abierto en «En la obra» (su raíz). */
  readonly abierto: string | null;
}

export const PANEL_DE_ARTEFACTOS_INICIAL: EstadoDelPanelDeArtefactos = { vista: 'catalogo', abierto: null };

interface Props {
  readonly obraId: string;
  readonly estado: EstadoDelPanelDeArtefactos;
  readonly onEstado: (estado: EstadoDelPanelDeArtefactos) => void;
  /** Elige el trazo en el plano, cambiando de hoja si está en otra. */
  readonly onUbicar: (planoId: string, trazoId: string) => void;
  /** El catálogo de artefactos, tal cual. */
  readonly catalogo: ReactNode;
  /** Las filas de «Sin sumar» mientras la lista está a la vista, para marcarlas en el plano; `null` al dejar de verse. */
  readonly onSinSumar?: (filas: readonly FilaSinSumar[] | null) => void;
  /** La paleta de muebles de instalación y sus juegos. */
  readonly instalaciones?: ReactNode;
}

export function PanelDeArtefactos({ obraId, estado, onEstado, onUbicar, catalogo, instalaciones, onSinSumar }: Props) {
  const consulta = useRastroDeArtefactosApiV1ObrasObraIdArtefactosRastroGet(obraId, { query: { refetchOnMount: 'always' } });
  // El rastro se vuelve a pedir cada vez que se vuelve a pedir lo medido de la obra: eso ya lo invalida todo lo que traza, borra o cambia.
  const medido = useEstadoDeCuantificacionApiV1ObrasObraIdCuantificacionGet(obraId);
  const queryClient = useQueryClient();
  const marca = useRef(medido.dataUpdatedAt);
  useEffect(() => {
    if (marca.current !== 0 && marca.current !== medido.dataUpdatedAt) {
      void queryClient.invalidateQueries({ queryKey: getRastroDeArtefactosApiV1ObrasObraIdArtefactosRastroGetQueryKey(obraId) });
      void queryClient.invalidateQueries({ queryKey: getListarSalidasEnOtraPartidaApiV1ObrasObraIdSalidasEnOtraPartidaGetQueryKey(obraId) });
    }
    marca.current = medido.dataUpdatedAt;
  }, [medido.dataUpdatedAt, obraId, queryClient]);

  const rastro = consulta.data;
  const aLaVista = estado.vista === 'sin_sumar' ? (rastro?.sin_sumar ?? null) : null;
  useEffect(() => {
    onSinSumar?.(aLaVista);
    return () => onSinSumar?.(null);
  }, [aLaVista, onSinSumar]);
  const vistas: readonly [VistaDeArtefactos, string][] = [
    ['catalogo', 'Catálogo'],
    ['instalaciones', 'Instalaciones'],
    ['obra', 'En la obra'],
    ['sin_sumar', rastro ? `Sin sumar (${rastro.sin_sumar.length})` : 'Sin sumar'],
  ];
  return (
    <div className="artefactos-panel">
      <div role="tablist" aria-label="Vistas de los artefactos" className="artefactos-panel__vistas">
        {vistas.map(([vista, texto]) => (
          <button
            key={vista}
            type="button"
            role="tab"
            aria-selected={estado.vista === vista}
            className={`btn btn--sm ${estado.vista === vista ? 'btn--primary' : ''}`}
            onClick={() => onEstado({ ...estado, vista })}
          >
            {texto}
          </button>
        ))}
      </div>
      {(estado.vista === 'obra' || estado.vista === 'sin_sumar') && <SalidasEnOtraPartida obraId={obraId} onUbicar={onUbicar} />}
      {estado.vista === 'catalogo' ? (
        catalogo
      ) : estado.vista === 'instalaciones' ? (
        instalaciones
      ) : consulta.isError ? (
        <p className="text-sm" role="alert">
          No se pudo calcular lo que hay en la obra.
        </p>
      ) : !rastro ? (
        <p className="text-mute text-sm">Calculando lo que hay en la obra…</p>
      ) : estado.vista === 'obra' ? (
        <EnLaObra rastro={rastro} abierto={estado.abierto} onAbrir={(abierto) => onEstado({ ...estado, abierto })} onUbicar={onUbicar} />
      ) : (
        <SinSumar obraId={obraId} filas={rastro.sin_sumar} onUbicar={onUbicar} />
      )}
    </div>
  );
}

function EnLaObra({
  rastro,
  abierto,
  onAbrir,
  onUbicar,
}: {
  readonly rastro: RastroDeArtefactosRespuesta;
  readonly abierto: string | null;
  readonly onAbrir: (raizId: string | null) => void;
  readonly onUbicar: Props['onUbicar'];
}) {
  const { resumen } = rastro;
  const conImportes = rastro.importes === 'visibles';
  return (
    <>
      {rastro.artefactos.length === 0 ? (
        <p className="text-mute text-sm">Todavía no hay muros trazados con un artefacto.</p>
      ) : (
        <ul className="artefactos-lista" aria-label="Artefactos en la obra">
          {rastro.artefactos.map((a) => (
            <Artefacto
              key={a.raiz_id}
              artefacto={a}
              conImportes={conImportes}
              abierto={abierto === a.raiz_id}
              onAlternar={() => onAbrir(abierto === a.raiz_id ? null : a.raiz_id)}
              onUbicar={onUbicar}
            />
          ))}
        </ul>
      )}
      {resumen.muros_sin_artefacto > 0 && (
        <p className="text-mute text-xs">
          {resumen.muros_sin_artefacto === 1 ? '1 muro trazado sin artefacto.' : `${resumen.muros_sin_artefacto} muros trazados sin artefacto.`}
        </p>
      )}
    </>
  );
}

function Artefacto({
  artefacto: a,
  conImportes,
  abierto,
  onAlternar,
  onUbicar,
}: {
  readonly artefacto: ArtefactoDelRastro;
  readonly conImportes: boolean;
  readonly abierto: boolean;
  readonly onAlternar: () => void;
  readonly onUbicar: Props['onUbicar'];
}) {
  return (
    <li data-testid="artefacto-en-la-obra" data-clave={a.clave ?? ''}>
      <button type="button" className="artefactos-lista__fila" aria-expanded={abierto} onClick={onAlternar}>
        <span className="artefactos-lista__nombre">
          {a.clave ? `${a.clave} · ` : ''}
          {a.nombre}
        </span>
        <span className="artefactos-lista__cifras text-xs">
          <span>{a.muros_total === 1 ? '1 muro' : `${a.muros_total} muros`}</span>
          <span>{fmtNum(a.m2)} m²</span>
          {conImportes && <span>{fmtMXN(a.importe)}</span>}
          {a.por_validar && <span className="badge badge--warn">Por validar</span>}
        </span>
      </button>
      {a.avisos.map((x) => (
        <p key={x} className="artefactos-lista__aviso text-xs">
          {x}
        </p>
      ))}
      {abierto && (
        <div className="artefactos-lista__detalle">
          <p className="text-mute text-xs">
            {fmtNum(a.metros)} m de muro
            {a.versiones.length > 0 && ` · ${a.versiones.map((v) => `v${v.version}: ${v.muros}`).join(', ')}`}
          </p>
          {a.conceptos.length === 0 ? (
            <p className="text-mute text-xs">Todavía no suma ningún concepto.</p>
          ) : (
            <ul className="artefactos-renglones" aria-label={`Conceptos que suma ${a.nombre}`}>
              {a.conceptos.map((c) => (
                <li key={`${c.concepto_id}-${c.unidad}`} data-concepto={c.clave} title={c.descripcion}>
                  <span className="artefactos-renglones__titulo">
                    <strong>{c.clave}</strong>
                    <span>
                      {fmtNum(c.cantidad)} {c.unidad}
                      {conImportes && ` · ${fmtMXN(c.importe)}`}
                    </span>
                  </span>
                  <span className="artefactos-renglones__descripcion">{c.descripcion}</span>
                  <span className="text-mute">{c.partidas.map((p) => p.nombre).join(' · ')}</span>
                </li>
              ))}
            </ul>
          )}
          {(a.capas?.length ?? 0) > 0 && (
            <>
            {/* Los mismos m² de arriba, repartidos por capa y cara: no se suman otra vez. */}
            <p className="text-mute text-xs">Acabados por capa</p>
            <ul className="artefactos-renglones" aria-label={`Acabados que suma ${a.nombre}`}>
              {a.capas!.map((c) => (
                <li key={`${c.cara}-${c.nombre}-${c.concepto_id}-${c.partida_id ?? ''}`} data-capa={c.nombre} data-concepto={c.clave}>
                  <span className="artefactos-renglones__titulo">
                    <strong>
                      {c.nombre} · {c.cara === 'fachada' ? 'Fachada' : 'Interior'}
                    </strong>
                    <span>{fmtNum(c.m2)} m²</span>
                  </span>
                  <span>{c.clave}</span>
                  <span className="text-mute">{c.partida ?? 'Sin partida'}</span>
                </li>
              ))}
            </ul>
            </>
          )}
          <ul className="artefactos-muros" aria-label={`Muros de ${a.nombre}`}>
            {a.muros.map((m) => (
              <li key={m.trazo_id}>
                <button type="button" className="btn btn--ghost btn--sm" onClick={() => onUbicar(m.plano_id, m.trazo_id)}>
                  <span>
                    {m.nombre} · {m.hoja}
                    {m.nivel ? ` · ${m.nivel}` : ''}
                  </span>
                  <span className="text-mute">
                    {m.metros === null ? 'sin escala' : `${fmtNum(m.metros)} m`}
                    {m.m2 !== null && ` · ${fmtNum(m.m2)} m²`}
                  </span>
                </button>
              </li>
            ))}
          </ul>
        </div>
      )}
    </li>
  );
}

function SinSumar({ obraId, filas, onUbicar }: { readonly obraId: string; readonly filas: readonly FilaSinSumar[]; readonly onUbicar: Props['onUbicar'] }) {
  if (filas.length === 0)
    return (
      <>
        <p className="text-mute text-sm">Todo lo trazado está sumando.</p>
        <PartidasElegidas obraId={obraId} />
      </>
    );
  const grupos = agruparPorMotivo(filas);
  return (
    <div className="sin-sumar">
      {grupos.map((g, i) => (
        // Con pocos renglones todo se ve de una vez; con muchos, solo el primer motivo abierto y los demás con su cuenta.
        <details key={g.motivo} open={filas.length <= 8 || i === 0 || g.motivo === 'elige_su_partida'} data-motivo={g.motivo}>
          <summary>
            <span>{g.titulo}</span>
            <span className="badge badge--warn">{g.filas.length}</span>
          </summary>
          <p className="sin-sumar__que-hacer text-xs">{g.queHacer}</p>
          {g.motivo === 'elige_su_partida' ? (
            <ElegirPartidaDeCapa obraId={obraId}>
              <Filas grupo={g} onUbicar={onUbicar} />
            </ElegirPartidaDeCapa>
          ) : (
            <Filas grupo={g} onUbicar={onUbicar} />
          )}
        </details>
      ))}
      <PartidasElegidas obraId={obraId} />
    </div>
  );
}

function Filas({ grupo: g, onUbicar }: { readonly grupo: GrupoSinSumar; readonly onUbicar: Props['onUbicar'] }) {
  return (
          <ul className="artefactos-renglones">
            {g.filas.map((f, n) => (
              <li key={`${f.origen_id ?? f.trazo_id ?? f.nombre}-${f.parte}-${f.concepto?.clave ?? ''}-${n}`} data-testid="fila-sin-sumar">
                <span className="artefactos-renglones__titulo">
                  <strong>
                    {f.nombre}
                    {f.hoja ? ` · ${f.hoja}` : ''}
                    {f.nivel ? ` · ${f.nivel}` : ''}
                  </strong>
                  {f.cantidad !== null && (
                    <span>
                      {fmtNum(f.cantidad)} {f.unidad}
                    </span>
                  )}
                </span>
                <span>
                  {f.parte}
                  {f.concepto?.clave ? ` · ${f.concepto.clave}` : ''}
                  {f.artefacto ? ` · ${f.artefacto.clave ?? f.artefacto.nombre}` : ''}
                </span>
                {f.concepto?.descripcion && <span className="artefactos-renglones__descripcion">{f.concepto.descripcion}</span>}
                {f.texto && <span className="text-mute">{f.texto}</span>}
                {f.plano_id !== null && f.trazo_id !== null && (
                  <button
                    type="button"
                    className="btn btn--ghost btn--sm artefactos-renglones__ver"
                    aria-label={`Ver en el plano ${f.nombre}`}
                    onClick={() => onUbicar(f.plano_id as string, f.trazo_id as string)}
                  >
                    Ver en el plano
                  </button>
                )}
              </li>
            ))}
          </ul>
  );
}
