/**
 * El catálogo de artefactos de la pestaña «Presupuesto» (panel derecho): clave, descripción, unidad y familia, con el mismo patrón del listado de
 * elementos. Elegir uno es la manera 4 «por artefacto»: queda como el artefacto activo («Trazando con»), identifica el nivel de la hoja donde se
 * traza y los conceptos que cuantifica en él (se ven debajo, con su partida en el presupuesto), y el trazo suma por los aportes del dominio.
 * La clave la captura quien crea el artefacto: uno sin clave se dice «Sin clave», no se inventa.
 */

import { useState } from 'react';

import {
  useAlcanceDelArtefactoApiV1MuroPlantillasPlantillaIdAlcanceGet,
  useCatalogoDelArtefactoApiV1MuroArtefactoCatalogoGet,
  useCostosDeLasPlantillasApiV1MuroPlantillasCostosGet,
  useListarPlantillasApiV1MuroPlantillasGet,
} from '@/api/generado/artefacto-de-muros/artefacto-de-muros';
import { useCostosDeLosArtefactosApiV1ArtefactosCostosGet, useListarArtefactosApiV1ArtefactosGet } from '@/api/generado/artefactos/artefactos';
import type { Artefacto, ConceptoDelAlcance, CostoDePlantillaDeMuro, PlantillaDeMuro } from '@/api/generado/modelo';
import { useSesion } from '@/app/sesion';
import { fmtMXN, fmtNum } from '@/lib/formato';

import { RenglonGeneral } from '../artefactos/GeneralesDelPresupuesto';

import { faltantesDelCosto } from '../elementos/ComposicionDelArtefacto';
import { avisoDeAutorizacion, sePuedeTrazar, versionParaTrazar } from '../autorizacionDelArtefacto';
import { descriptorDelArtefacto } from '../elementos/nombreDelArtefacto';

interface Props {
  readonly elegida: string | null;
  readonly onElegir: (plantilla: PlantillaDeMuro) => void;
  /** Abre el artefacto en la pestaña «Artefacto»: ahí Control de obra lo valida y le pone clave. */
  readonly onAbrir?: (plantillaId: string) => void;
  /** La hoja de plano donde se traza: de ella sale el nivel que identifica el artefacto. */
  readonly planoId: string;
  /** El artefacto general con el que se está trazando, y al elegir otro. */
  readonly generalElegido?: string | null;
  readonly obraId?: string;
  readonly onElegirGeneral?: (artefacto: Artefacto) => void;
}

/** El costo por m² de un artefacto, en la segunda línea de su renglón (el panel es angosto: no lleva columna). */
function CostoDelRenglon({ costo }: { readonly costo: CostoDePlantillaDeMuro }) {
  return (
    <span style={{ display: 'flex', flexWrap: 'wrap', gap: 4, alignItems: 'center', marginTop: 2 }} data-testid="costo-del-artefacto">
      <span className="text-xs">{costo.costo_m2 != null ? `${fmtMXN(costo.costo_m2)} por m²` : 'Sin costo'}</span>
      {!costo.completo && (
        <span className="badge badge--warn" title={faltantesDelCosto(costo) || costo.avisos.join(' ')}>
          Incompleto
        </span>
      )}
    </span>
  );
}

/** Por qué un concepto del alcance no sumará todavía, en palabras; `null` si cuenta. */
export function motivoDeQueNoCuenta(c: Pick<ConceptoDelAlcance, 'estado'>): string | null {
  switch (c.estado) {
    case 'cuenta':
      return null;
    case 'falta_partida':
      return 'Falta su partida en el presupuesto';
    case 'propuesto':
      return 'Concepto en solicitud';
    case 'unidad_no_admitida':
      return 'Unidad no admitida';
    default:
      return null;
  }
}

function AlcanceDelArtefacto({ plantillaId, planoId }: { readonly plantillaId: string; readonly planoId: string }) {
  const consulta = useAlcanceDelArtefactoApiV1MuroPlantillasPlantillaIdAlcanceGet(plantillaId, { plano_id: planoId }, { query: { enabled: planoId !== '' } });
  if (consulta.isLoading) return <p className="text-mute text-xs">Viendo qué cuantifica…</p>;
  if (consulta.isError || !consulta.data)
    return (
      <p className="text-xs" role="alert">
        No se pudo ver qué cuantifica este artefacto.
      </p>
    );
  const a = consulta.data;
  return (
    <section className="alcance-artefacto" aria-label="Qué cuantifica el artefacto" data-testid="alcance-del-artefacto">
      <h4 className="alcance-artefacto__titulo" data-testid="titulo-del-alcance">
        {a.clave ?? 'Sin clave'} · {a.nombre}
      </h4>
      <p className="text-xs" data-testid="nivel-del-artefacto">
        Planta de la hoja: {a.nivel ? <strong>{a.nivel.descripcion}</strong> : <span className="badge badge--warn">sin planta</span>}
      </p>
      {a.conceptos.length === 0 ? (
        <p className="text-mute text-xs">Este artefacto aún no cuantifica ningún concepto.</p>
      ) : (
        <table className="tabla-artefactos tabla-alcance" aria-label="Conceptos que cuantifica el artefacto" data-testid="conceptos-del-artefacto">
          <thead>
            <tr>
              <th scope="col">Clave</th>
              <th scope="col">Descripción</th>
              <th scope="col">Unidad</th>
              <th scope="col">Estado</th>
            </tr>
          </thead>
          <tbody>
            {a.conceptos.map((c) => (
              <tr key={c.clave} data-concepto={c.clave} data-estado={c.estado}>
                <td>{c.clave}</td>
                <td>
                  {c.descripcion || '—'}
                  {c.elemento && <span className="text-mute text-xs"> · {c.elemento}</span>}
                </td>
                <td>{c.unidad || '—'}</td>
                <td>
                  <span className={c.estado === 'cuenta' ? 'badge badge--ok' : 'badge badge--warn'}>{motivoDeQueNoCuenta(c) ?? 'Cuenta'}</span>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      {a.avisos.map((x) => (
        <p key={x} className="text-mute text-xs">
          {x}
        </p>
      ))}
    </section>
  );
}

/** Una sola lista con los dos tipos de artefacto (muro y general), por nombre, con su costo por unidad y una búsqueda. */
export function ArtefactosDelPresupuesto({ elegida, onElegir, onAbrir, planoId, generalElegido = null, onElegirGeneral, obraId = '' }: Props) {
  const [busca, setBusca] = useState('');
  const consulta = useListarPlantillasApiV1MuroPlantillasGet();
  const catalogo = useCatalogoDelArtefactoApiV1MuroArtefactoCatalogoGet();
  const { sesion } = useSesion();
  // El servidor es quien manda (a los demás roles les responde 403); aquí solo se evita pedir lo que se va a negar.
  const vePrecios = sesion?.rol === 'control_obra' || sesion?.rol === 'costos' || sesion?.rol === 'super_intendente';
  const costos = useCostosDeLasPlantillasApiV1MuroPlantillasCostosGet(planoId === '' ? undefined : { plano_id: planoId }, {
    query: { enabled: vePrecios, refetchOnMount: 'always' },
  });
  const generales = useListarArtefactosApiV1ArtefactosGet({ query: { enabled: onElegirGeneral !== undefined } });
  const costosGenerales = useCostosDeLosArtefactosApiV1ArtefactosCostosGet(
    { obra_id: obraId || null },
    { query: { enabled: vePrecios && onElegirGeneral !== undefined, refetchOnMount: 'always' } },
  );
  if (consulta.isLoading) return <p className="text-mute text-sm">Cargando los artefactos…</p>;
  if (consulta.isError)
    return (
      <p className="text-sm" role="alert">
        No se pudieron cargar los artefactos.
      </p>
    );
  const plantillas = consulta.data ?? [];
  const otros = onElegirGeneral ? (generales.data ?? []) : [];
  if (plantillas.length === 0 && otros.length === 0) return <p className="text-mute text-sm">Aún no hay artefactos.</p>;
  const buscado = busca.trim().toLocaleLowerCase('es');
  const coincide = (...textos: (string | null | undefined)[]) => buscado === '' || textos.some((t) => t?.toLocaleLowerCase('es').includes(buscado));
  const filas = [
    ...plantillas.filter((p) => coincide(p.nombre, p.clave, p.familia)).map((p) => ({ nombre: p.nombre, muro: p, general: null })),
    ...otros.filter((a) => coincide(a.nombre, a.clave, a.familia)).map((a) => ({ nombre: a.nombre, muro: null, general: a })),
  ].sort((a, b) => a.nombre.localeCompare(b.nombre, 'es'));
  const elegidaVigente = elegida !== null && plantillas.some((p) => versionParaTrazar(p).id === elegida || p.id === elegida);
  return (
    <>
      <input className="input artefacto-campo" type="search" aria-label="Buscar en los artefactos" placeholder="Buscar artefacto…" value={busca} onChange={(e) => setBusca(e.target.value)} />
      {generales.isError && (
        <p className="text-sm" role="alert">
          No se pudieron cargar los demás artefactos.
        </p>
      )}
      {filas.length === 0 && <p className="text-mute text-sm">Ningún artefacto coincide.</p>}
      <table className="tabla-artefactos" aria-label="Artefactos" data-testid="listado-de-artefactos">
        <thead>
          <tr>
            <th scope="col">Clave</th>
            <th scope="col">Descripción</th>
            <th scope="col">Unidad</th>
            <th scope="col">Familia</th>
          </tr>
        </thead>
        <tbody>
          {filas.map(({ muro: p, general }) => {
            if (general) {
              const costo = vePrecios ? costosGenerales.data?.find((c) => c.artefacto_id === general.id) : undefined;
              return (
                <RenglonGeneral key={general.id} artefacto={general} costo={costo} elegido={generalElegido === general.id} onElegir={onElegirGeneral!} onAbrir={onAbrir} />
              );
            }
            const trazable = sePuedeTrazar(p);
            const con = versionParaTrazar(p);
            const aviso = avisoDeAutorizacion(p);
            return (
              <tr
                key={p.id}
                className={elegida === con.id ? 'is-active' : undefined}
                data-clave={p.clave ?? ''}
                data-autorizado={trazable}
                style={trazable ? undefined : { opacity: 0.6 }}
              >
                <td className={p.clave ? undefined : 'text-mute'} data-testid="clave-del-artefacto">
                  {p.clave ?? '—'}
                </td>
                <td>
                  <button
                    type="button"
                    className="btn btn--ghost btn--sm"
                    style={{ display: 'block', width: '100%', minWidth: 0, textAlign: 'left', height: 'auto', padding: 0, whiteSpace: 'normal' }}
                    aria-pressed={elegida === con.id}
                    aria-disabled={!trazable}
                    disabled={!trazable}
                    aria-label={trazable ? `Trazar con el artefacto ${p.nombre} v${con.version}` : `El artefacto ${p.nombre} v${p.version} no se puede trazar todavía`}
                    onClick={() => onElegir({ ...p, id: con.id, version: con.version })}
                  >
                    {p.nombre}
                    <span style={{ display: 'flex', flexWrap: 'wrap', gap: 4, alignItems: 'center', marginTop: 2 }}>
                      <span className="text-mute text-xs">v{trazable ? con.version : p.version}</span>
                      <span className={trazable ? 'badge badge--ok' : 'badge badge--warn'}>{trazable ? 'autorizado' : 'sin autorizar'}</span>
                      {trazable && con.version !== p.version && <span className="badge badge--info">v{p.version} en revisión</span>}
                      {!p.clave && <span className="badge">Sin clave</span>}
                    </span>
                  </button>
                  <span className="text-mute text-xs">{descriptorDelArtefacto(p, (c) => catalogo.data?.materiales.find((m) => m.clave === c)?.nombre)}</span>
                  {aviso && !trazable && (
                    <span className="text-xs mct__aviso" data-testid="aviso-de-autorizacion" style={{ display: 'block' }}>
                      {aviso}
                    </span>
                  )}
                  {!trazable && onAbrir && (
                    <button type="button" className="btn btn--ghost btn--sm" data-testid="abrir-artefacto-sin-autorizar" onClick={() => onAbrir(p.id)}>
                      Abrir el artefacto
                    </button>
                  )}
                  {(() => {
                    const costo = vePrecios ? costos.data?.plantillas.find((x) => x.plantilla_id === p.id) : undefined;
                    return costo ? <CostoDelRenglon costo={costo} /> : null;
                  })()}
                </td>
                <td className={p.unidad ? undefined : 'text-mute'}>{p.unidad ?? '—'}</td>
                <td className={p.familia ? 'text-xs' : 'text-mute text-xs'}>{p.familia ?? '—'}</td>
              </tr>
            );
          })}
        </tbody>
      </table>
      {vePrecios && costos.data && (
        <p className="text-mute text-xs" data-testid="muro-de-muestra-del-costo">
          Costo por m² con un muro de muestra de {fmtNum(costos.data.largo_m)} m × la altura base del artefacto (3 m si no la tiene), {costos.data.nivel ? `planta ${costos.data.nivel}` : 'sin planta'}. P.U. sin desglose de IVA.
        </p>
      )}
      {elegidaVigente && <AlcanceDelArtefacto plantillaId={elegida} planoId={planoId} />}
    </>
  );
}
