/**
 * El paramétrico de muro (F-22, D-645): cómo se construye el muro y qué capas de acabado lleva, con Sí/No por cara.
 *
 * - **Confinado**: con cadenas y castillos aún sin ubicar; para algo rápido.
 * - **Con cadena**: los castillos ya se conocen y se colocan; restan de los m² del muro.
 * - **Tabique**: sin cadenas ni castillos.
 *
 * Pretil y barda ya no son tipos: son la **ubicación** del muro, y el sillar es su **material** (0133). El muro puede elegir una
 * **plantilla** del Artefacto (tipo, material, ubicación y los elementos que lleva).
 *
 * Acabado: obra gris, obra blanca y pintura, interior y fachada. El revestimiento no es una capa aquí: es un concepto del
 * catálogo con su largo y su altura. Solo clasifica: no cambia lo que mide el muro.
 */

import { castillosDelMuro, resumenDeCastillos, type CastilloParaMostrar } from './castillosDeLaRed';
import { avisoDeAutorizacion, type DatosDeAutorizacion, sePuedeTrazar, textoDeOpcion, versionParaTrazar } from './autorizacionDelArtefacto';
import type { ErrorApi } from '@/api/cliente';
import type { ClasificacionDeMuroPeticion } from '@/api/generado/modelo';
import {
  useCatalogoDelArtefactoApiV1MuroArtefactoCatalogoGet,
  useElegirPlantillaDelTrazoApiV1TrazosTrazoIdMuroPlantillaPut,
  getVersionVigenteDeLaPlantillaApiV1TrazosTrazoIdMuroPlantillaVigenteGetQueryKey,
  useListarPlantillasApiV1MuroPlantillasGet,
  useVersionVigenteDeLaPlantillaApiV1TrazosTrazoIdMuroPlantillaVigenteGet,
} from '@/api/generado/artefacto-de-muros/artefacto-de-muros';
import {
  getVerClasificacionDeMuroApiV1TrazosTrazoIdMuroClasificacionGetQueryKey,
  useFijarClasificacionDeMuroApiV1TrazosTrazoIdMuroClasificacionPut,
  useVerClasificacionDeMuroApiV1TrazosTrazoIdMuroClasificacionGet,
} from '@/api/generado/cuantificacion/cuantificacion';
import { queryClient } from '@/app/queryClient';

import { descriptorDelArtefacto, nombreCompletoDelArtefacto } from './elementos/nombreDelArtefacto';
import { CambioDePlantilla } from './CambioDePlantilla';
import { ColocacionDeLaPlantilla } from './ColocacionDeLaPlantilla';
import { useState } from 'react';

export type TipoDeMuro = 'confinado' | 'con_cadena' | 'tabique';
export type Acabado = Record<'interior' | 'fachada', Record<'gris' | 'blanca' | 'pintura', boolean>>;

export const TIPOS_DE_MURO: readonly { clave: TipoDeMuro; nombre: string; ayuda: string }[] = [
  { clave: 'confinado', nombre: 'Confinado', ayuda: 'Sin plano estructural: la plantilla propone (estima) los castillos por regla; no se colocan en el plano.' },
  { clave: 'con_cadena', nombre: 'Con cadena', ayuda: 'Con plano estructural («muros y cadena»): los castillos reales se siembran uno por uno, cada uno de su tipo K, y restan de los m² del muro.' },
  { clave: 'tabique', nombre: 'Tabique', ayuda: 'Sin cadenas ni castillos.' },
];

const CAPAS = [
  ['gris', 'Obra gris'],
  ['blanca', 'Obra blanca'],
  ['pintura', 'Pintura'],
] as const;
const CARAS = [
  ['interior', 'Interior'],
  ['fachada', 'Fachada'],
] as const;

/** Nace con obra gris, obra blanca y pintura en Sí en las dos caras. */
export function acabadoPorDefecto(): Acabado {
  return {
    interior: { gris: true, blanca: true, pintura: true },
    fachada: { gris: true, blanca: true, pintura: true },
  };
}

interface Props {
  readonly tipo: TipoDeMuro | null;
  readonly acabado: Acabado;
  readonly onTipo: (tipo: TipoDeMuro | null) => void;
  readonly onAcabado: (acabado: Acabado) => void;
  readonly ocupado?: boolean;
  /** Al TRAZAR un muro: la plantilla con que nace (se elige, y sus castillos ubicados se colocan al guardarlo). Sin esto no se ofrece. */
  readonly plantillas?: readonly (DatosDeAutorizacion & { readonly nombre: string })[];
  /** Abre el artefacto en la pestaña «Artefacto» (ahí Control de obra lo valida y le pone clave). */
  readonly onAbrirArtefacto?: (plantillaId: string) => void;
  readonly plantillaId?: string | null;
  readonly onPlantilla?: (id: string | null) => void;
  /** El nivel y la etapa EXPLÍCITOS del muro nuevo (0154): con una plantilla, de ellos depende la mampostería y el concepto de cada parte. */
  readonly niveles?: readonly { readonly id: string; readonly descripcion: string }[];
  readonly etapas?: readonly { readonly id: string; readonly descripcion: string }[];
  readonly nivelId?: string | null;
  readonly etapaId?: string | null;
  readonly onNivel?: (id: string | null) => void;
  readonly onEtapa?: (id: string | null) => void;
}

export function ClasificacionDeMuro({
  tipo, acabado, onTipo, onAcabado, ocupado = false, plantillas, plantillaId = null, onPlantilla, onAbrirArtefacto, niveles, etapas, nivelId = null, etapaId = null, onNivel, onEtapa,
}: Props) {
  const ayuda = TIPOS_DE_MURO.find((t) => t.clave === tipo)?.ayuda;
  return (
    <div className="clasificacion-muro">
      <div className="opciones__titulo">Tipo de muro</div>
      <div className="opciones__fila" role="group" aria-label="Tipo de muro">
        {TIPOS_DE_MURO.map((t) => (
          <button
            key={t.clave}
            type="button"
            className={tipo === t.clave ? 'chip is-active' : 'chip'}
            aria-pressed={tipo === t.clave}
            disabled={ocupado}
            title={t.ayuda}
            onClick={() => onTipo(tipo === t.clave ? null : t.clave)}
          >
            {t.nombre}
          </button>
        ))}
      </div>
      {ayuda && <p className="text-mute text-xs">{ayuda}</p>}
      {tipo && plantillas && onPlantilla && (
        <label className="mct__campo">
          Plantilla de muro
          <select
            className="input"
            aria-label="Plantilla del muro nuevo"
            value={plantillaId ?? ''}
            disabled={ocupado}
            onChange={(e) => onPlantilla(e.target.value || null)}
          >
            <option value="">Sin plantilla</option>
            {plantillas.map((p) => (
              <option key={p.id} value={versionParaTrazar(p).id} disabled={!sePuedeTrazar(p)}>
                {textoDeOpcion(p)}
              </option>
            ))}
          </select>
        </label>
      )}
      {tipo && plantillas && onPlantilla && <AvisosDeAutorizacion plantillas={plantillas} elegida={plantillaId} onAbrir={onAbrirArtefacto} />}
      {tipo && plantillaId && niveles && onNivel && (
        <>
          <label className="mct__campo">
            Planta del muro
            <select className="input" aria-label="Planta del muro nuevo" value={nivelId ?? ''} disabled={ocupado} onChange={(e) => onNivel(e.target.value || null)}>
              <option value="">Sin planta (la de la hoja o la de la actividad)</option>
              {niveles.map((n) => (
                <option key={n.id} value={n.id}>
                  {n.descripcion}
                </option>
              ))}
            </select>
          </label>
          {etapas && onEtapa && (
            <label className="mct__campo">
              Etapa del muro
              <select className="input" aria-label="Etapa del muro nuevo" value={etapaId ?? ''} disabled={ocupado} onChange={(e) => onEtapa(e.target.value || null)}>
                <option value="">Sin etapa</option>
                {etapas.map((n) => (
                  <option key={n.id} value={n.id}>
                    {n.descripcion}
                  </option>
                ))}
              </select>
            </label>
          )}
          <p className="text-mute text-xs">
            Con plantilla y sin elegir actividad, el muro enlaza solo su mampostería (por material y nivel) midiendo por el eje.
          </p>
        </>
      )}
      {tipo && (
        <>
          <div className="opciones__titulo">Acabado</div>
          <table className="clasificacion-muro__acabado" aria-label="Acabado del muro por capa y cara">
            <thead>
              <tr>
                <th />
                {CARAS.map(([cara, nombre]) => (
                  <th key={cara}>{nombre}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {CAPAS.map(([capa, nombre]) => (
                <tr key={capa}>
                  <th scope="row">{nombre}</th>
                  {CARAS.map(([cara, nombreCara]) => (
                    <td key={cara}>
                      <input
                        type="checkbox"
                        aria-label={`${nombre}, ${nombreCara.toLowerCase()}`}
                        checked={acabado[cara][capa]}
                        disabled={ocupado}
                        onChange={(e) => onAcabado({ ...acabado, [cara]: { ...acabado[cara], [capa]: e.target.checked } })}
                      />
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
          <p className="text-mute text-xs">El revestimiento es un concepto del catálogo con su largo y su altura, no una capa.</p>
        </>
      )}
    </div>
  );
}

/**
 * Lo que no se puede trazar todavía (D-661), a la vista y no escondido: cada artefacto sin autorizar aparece tenue con lo que le falta y un acceso para abrirlo; y si el elegido
 * se traza con una versión anterior porque la vigente está en revisión, lo dice («Se traza con la v2; la v3 está en revisión»).
 */
function AvisosDeAutorizacion({
  plantillas, elegida, onAbrir,
}: {
  readonly plantillas: readonly (DatosDeAutorizacion & { readonly nombre: string })[];
  readonly elegida: string | null;
  readonly onAbrir?: ((plantillaId: string) => void) | undefined;
}) {
  const sinAutorizar = plantillas.filter((p) => !sePuedeTrazar(p));
  const enRevision = plantillas.find((p) => sePuedeTrazar(p) && versionParaTrazar(p).id === elegida && p.autorizacion?.en_revision);
  if (sinAutorizar.length === 0 && !enRevision) return null;
  return (
    <div data-testid="avisos-de-autorizacion" style={{ display: 'grid', gap: 4 }}>
      {enRevision && (
        <p className="text-xs mct__aviso" role="status">
          {avisoDeAutorizacion(enRevision)}
        </p>
      )}
      {sinAutorizar.length > 0 && (
        <ul className="text-xs" style={{ listStyle: 'none', margin: 0, padding: 0, display: 'grid', gap: 2, opacity: 0.7 }} aria-label="Artefactos que aún no se pueden trazar">
          {sinAutorizar.map((p) => (
            <li key={p.id} className="row" style={{ gap: 6, flexWrap: 'wrap' }}>
              <span>
                {p.nombre} · v{p.version}: {avisoDeAutorizacion(p)}
              </span>
              {onAbrir && (
                <button type="button" className="btn btn--ghost btn--sm" onClick={() => onAbrir(p.id)}>
                  Abrir el artefacto
                </button>
              )}
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

/** En el detalle de un muro ya trazado: lee su clasificación y cambia el tipo, el material, la ubicación, la plantilla o una capa al momento. */
export function ClasificacionDelMuro({
  trazoId,
  onCambio,
  onError,
  onEliminarTrazo,
  obraId,
  onAbrirArtefacto,
  castillos,
}: {
  readonly trazoId: string;
  /** La obra del muro: con ella se ofrecen su nivel y su etapa (los del árbol de la obra) en lo que coloca la plantilla. */
  readonly obraId?: string;
  readonly onCambio: (aviso: string) => void;
  readonly onError: (mensaje: string) => void;
  /** La otra salida de «hay una versión nueva» (C4): borrar el trazo (pide confirmar y se puede deshacer). */
  readonly onEliminarTrazo?: () => void;
  /** Abre la plantilla del muro en la pestaña «Artefacto». */
  readonly onAbrirArtefacto?: (plantillaId: string) => void;
  /** Los castillos de la hoja de la red: el muro resume los que carga («4 castillos: 3 del artefacto, 1 cambiado»). */
  readonly castillos?: readonly CastilloParaMostrar[];
}) {
  const consulta = useVerClasificacionDeMuroApiV1TrazosTrazoIdMuroClasificacionGet(trazoId);
  const catalogo = useCatalogoDelArtefactoApiV1MuroArtefactoCatalogoGet();
  const plantillas = useListarPlantillasApiV1MuroPlantillasGet();
  // C4: el muro ya medido conserva la versión que eligió; si la plantilla cambió después, se ofrece pasarlo a la vigente.
  const vigente = useVersionVigenteDeLaPlantillaApiV1TrazosTrazoIdMuroPlantillaVigenteGet(trazoId);
  const fijar = useFijarClasificacionDeMuroApiV1TrazosTrazoIdMuroClasificacionPut<ErrorApi>();
  const elegir = useElegirPlantillaDelTrazoApiV1TrazosTrazoIdMuroPlantillaPut<ErrorApi>();
  // Cambiar una plantilla por otra pide ver antes qué cambia (la elección inicial y desligarla siguen siendo inmediatas).
  const [haciaId, setHaciaId] = useState<string | null>(null);
  const tipo = (consulta.data?.tipo ?? null) as TipoDeMuro | null;
  const material = consulta.data?.material ?? '';
  const ubicacion = consulta.data?.ubicacion ?? '';
  const plantillaId = consulta.data?.plantilla_id ?? '';
  const acabado = (consulta.data?.acabado as Acabado | null | undefined) ?? acabadoPorDefecto();
  const plantilla = (plantillas.data ?? []).find((p) => p.id === plantillaId || versionParaTrazar(p).id === plantillaId);
  const castillosDeEsteMuro = castillosDelMuro(castillos ?? [], trazoId);

  function refrescar() {
    void queryClient.invalidateQueries({
      queryKey: getVerClasificacionDeMuroApiV1TrazosTrazoIdMuroClasificacionGetQueryKey(trazoId),
    });
    void queryClient.invalidateQueries({
      queryKey: getVersionVigenteDeLaPlantillaApiV1TrazosTrazoIdMuroPlantillaVigenteGetQueryKey(trazoId),
    });
  }

  const versionNueva = vigente.data?.hay_version_nueva === true ? vigente.data : null;

  async function guardar(cambios: { tipo?: TipoDeMuro | null; material?: string; ubicacion?: string; acabado?: Acabado }, aviso: string) {
    const nuevoTipo = cambios.tipo === undefined ? tipo : cambios.tipo;
    try {
      await fijar.mutateAsync({
        trazoId,
        data: {
          tipo: nuevoTipo,
          material: nuevoTipo ? (cambios.material ?? material) || null : null,
          ubicacion: nuevoTipo ? (((cambios.ubicacion ?? ubicacion) || null) as ClasificacionDeMuroPeticion['ubicacion']) : null,
          acabado: nuevoTipo ? (cambios.acabado ?? acabado) : null,
        },
      });
      refrescar();
      onCambio(aviso);
    } catch (err) {
      onError(err instanceof Error ? err.message : 'No se pudo clasificar el muro.');
    }
  }

  async function elegirPlantilla(id: string) {
    if (plantillaId && id && id !== plantillaId) {
      setHaciaId(id);
      return;
    }
    setHaciaId(null);
    try {
      await elegir.mutateAsync({ trazoId, data: { plantilla_id: id || null } });
      refrescar();
      onCambio(id ? 'Plantilla de muro elegida.' : 'Muro sin plantilla.');
    } catch (err) {
      onError(err instanceof Error ? err.message : 'No se pudo elegir la plantilla.');
    }
  }

  const ocupado = fijar.isPending || elegir.isPending || consulta.isLoading;
  return (
    <>
      <ClasificacionDeMuro
        tipo={tipo}
        acabado={acabado}
        ocupado={ocupado}
        onTipo={(t) => void guardar({ tipo: t }, t ? `Muro ${TIPOS_DE_MURO.find((x) => x.clave === t)?.nombre.toLowerCase()}.` : 'Muro sin tipo.')}
        onAcabado={(a) => void guardar({ acabado: a }, 'Acabado del muro.')}
      />
      {consulta.data?.tipo_por_confirmar && (
        <p className="text-xs mct__aviso" role="status">
          Este muro era «sillar»: se dejó confinado por prudencia. Confirma si es confinado o tabique.
        </p>
      )}
      {tipo && (
        <div className="clasificacion-muro__artefacto">
          <label className="mct__campo">
            Material del muro
            <select
              className="input"
              aria-label="Material del muro"
              value={material}
              disabled={ocupado}
              onChange={(e) => void guardar({ material: e.target.value }, 'Material del muro.')}
            >
              <option value="">Sin material</option>
              {(catalogo.data?.materiales ?? []).map((m) => (
                <option key={m.clave} value={m.clave}>
                  {m.nombre}
                  {m.concepto == null ? ' · sin concepto en el catálogo' : ''}
                </option>
              ))}
            </select>
          </label>
          <label className="mct__campo">
            Ubicación del muro
            <select
              className="input"
              aria-label="Ubicación del muro"
              value={ubicacion}
              disabled={ocupado}
              onChange={(e) => void guardar({ ubicacion: e.target.value }, 'Ubicación del muro.')}
            >
              <option value="">Sin ubicación</option>
              {(catalogo.data?.ubicaciones ?? []).map((u) => (
                <option key={u.clave} value={u.clave}>
                  {u.nombre}
                </option>
              ))}
            </select>
          </label>
          <label className="mct__campo">
            Plantilla de muro
            <select
              className="input"
              aria-label="Plantilla de muro"
              value={haciaId ?? plantillaId}
              disabled={ocupado}
              onChange={(e) => void elegirPlantilla(e.target.value)}
            >
              <option value="">Sin plantilla</option>
              {(plantillas.data ?? []).map((p) => (
                <option key={p.id} value={versionParaTrazar(p).id} disabled={!sePuedeTrazar(p) && versionParaTrazar(p).id !== plantillaId}>
                  {textoDeOpcion(p)}
                </option>
              ))}
              {plantillaId && !plantilla && <option value={plantillaId}>Una versión anterior</option>}
            </select>
          </label>
          {plantilla && (
            <div className="colocacion-plantilla" role="group" aria-label="Artefacto del muro" data-testid="artefacto-del-trazo">
              <div className="opciones__titulo">Artefacto</div>
              <p className="text-sm" style={{ margin: 0 }}>
                <strong data-testid="nombre-del-artefacto-del-trazo">{nombreCompletoDelArtefacto(plantilla)}</strong>
              </p>
              <p className="text-mute text-xs" style={{ margin: 0 }}>
                {descriptorDelArtefacto(plantilla, (c) => catalogo.data?.materiales.find((m) => m.clave === c)?.nombre)}
              </p>
              {onAbrirArtefacto && (
                <button type="button" className="btn btn--ghost btn--sm" onClick={() => onAbrirArtefacto(plantillaId)}>
                  Abrir en Artefacto
                </button>
              )}
            </div>
          )}
          {castillosDeEsteMuro.length > 0 && (
            <p className="text-xs" data-testid="resumen-de-castillos-del-muro">
              {resumenDeCastillos(castillosDeEsteMuro)}
            </p>
          )}
          {plantilla && !sePuedeTrazar(plantilla) && (
            <p className="text-xs mct__aviso" role="status" data-testid="muro-con-artefacto-sin-autorizar">
              Este muro se trazó con un artefacto sin autorizar: se conserva y suma, pero ya no se traza con él. {avisoDeAutorizacion(plantilla)}
            </p>
          )}
          <AvisosDeAutorizacion plantillas={plantillas.data ?? []} elegida={plantillaId} onAbrir={onAbrirArtefacto} />
          {versionNueva?.actual && versionNueva.vigente && (
            <div className="colocacion-plantilla" role="region" aria-label="Hay una versión nueva de la plantilla" data-testid="version-nueva-de-plantilla">
              <p className="text-xs mct__aviso" role="status">
                Este muro usa la versión {versionNueva.actual.version} de «{versionNueva.actual.nombre}»; la vigente es la versión{' '}
                {versionNueva.vigente.version}. Conserva la que eligió hasta que la actualices.
              </p>
              <div className="opciones__fila">
                <button
                  type="button"
                  className="btn btn--sm btn--primary"
                  disabled={ocupado}
                  onClick={() => setHaciaId((versionNueva.vigente as { id: string }).id)}
                >
                  Actualizar a la versión vigente
                </button>
                {onEliminarTrazo && (
                  <button type="button" className="btn btn--ghost btn--sm" disabled={ocupado} onClick={onEliminarTrazo}>
                    Eliminar el trazo
                  </button>
                )}
              </div>
            </div>
          )}
          {haciaId && (
            <CambioDePlantilla
              key={haciaId}
              trazoId={trazoId}
              haciaId={haciaId}
              onCancelar={() => setHaciaId(null)}
              onCambiado={(aviso) => {
                setHaciaId(null);
                refrescar();
                onCambio(aviso);
              }}
              onError={onError}
            />
          )}
          {plantillaId && <ColocacionDeLaPlantilla key={plantillaId} trazoId={trazoId} obraId={obraId} onCambio={onCambio} onError={onError} />}
        </div>
      )}
    </>
  );
}
