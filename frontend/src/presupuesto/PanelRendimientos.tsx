/**
 * Rendimientos de una obra: concepto por concepto y cuadrilla por cuadrilla
 * (§5.1, §7.3).
 *
 * ## Las dos caras que faltan son el punto
 *
 * El comparativo incluye lo **presupuestado y no ejecutado** —trabajo que no se
 * hizo— y lo **ejecutado sin presupuestar** —los extra-catálogo (§11.2)—. Son
 * los dos que explican por qué una obra costó lo que costó, y los dos que un
 * comparativo ingenuo dejaría fuera.
 *
 * ## Las cuadrillas no tienen contraparte presupuestada
 *
 * El presupuesto es por concepto y no reparte el trabajo entre cuadrillas. Lo
 * comparable es su `rendimiento` de catálogo, que es por jornada y en su unidad,
 * contra lo que produjeron por día con avance capturado.
 */

import { useState } from 'react';

import {
  usePresupuestoDeObraApiV1ObrasObraIdPresupuestoGet,
  useRendimientosDeObraApiV1ObrasObraIdRendimientosGet,
  useRendimientosPorCuadrillaApiV1ObrasObraIdRendimientosCuadrillasGet,
} from '@/api/generado/presupuesto/presupuesto';
import type {
  ActividadRespuesta,
  PresupuestoRespuesta,
  RendimientoPorConceptoRespuesta,
  RendimientoPorCuadrillaRespuesta,
  ResumenDeObraRespuesta,
} from '@/api/generado/modelo';
import type { ErrorApi } from '@/api/cliente';
import { useActividadesDeObraApiV1ObrasObraIdActividadesGet } from '@/api/generado/torre/torre';
import { useAbrirCuantificador } from '@/cuantificador/VentanaCuantificador';
import { ErrorBanner } from '@/lib/ErrorBanner';
import { Sheet } from '@/lib/Sheet';
import { fmtMXN, fmtNum } from '@/lib/formato';
import { PestanaPartidas } from './PestanaPartidas';
import { PestanaVersiones } from './PestanaVersiones';
import { etiquetaClasificacion, textoPorcentaje, tonoClasificacion } from './reglas';

const VISTAS = [
  ['conceptos', 'Por concepto'],
  ['cuadrillas', 'Por cuadrilla'],
  ['partidas', 'Partidas'],
  ['versiones', 'Versiones'],
] as const;
type Vista = (typeof VISTAS)[number][0];

interface Props {
  readonly obra: ResumenDeObraRespuesta;
  readonly puedeElegirVersion: boolean;
  readonly onVersionElegida: () => void;
  readonly onCerrar: () => void;
}

export function PanelRendimientos({ obra, puedeElegirVersion, onVersionElegida, onCerrar }: Props) {
  const [vista, setVista] = useState<Vista>('conceptos');
  const con = obra.tiene_presupuesto !== false;

  const conceptos = useRendimientosDeObraApiV1ObrasObraIdRendimientosGet<
    RendimientoPorConceptoRespuesta[],
    ErrorApi
  >(obra.obra_id, undefined, { query: { enabled: vista === 'conceptos' } });

  const cuadrillas =
    useRendimientosPorCuadrillaApiV1ObrasObraIdRendimientosCuadrillasGet<
      RendimientoPorCuadrillaRespuesta[],
      ErrorApi
    >(obra.obra_id, { query: { enabled: vista === 'cuadrillas' } });

  const presupuesto = usePresupuestoDeObraApiV1ObrasObraIdPresupuestoGet<PresupuestoRespuesta, ErrorApi>(
    obra.obra_id,
    { query: { enabled: con && (vista === 'partidas' || vista === 'versiones') } },
  );

  return (
    <Sheet
      ancho={900}
      titulo={obra.obra_clave}
      subtitulo={`${obra.proyecto_clave} · ${obra.cluster_clave}`}
      onCerrar={onCerrar}
    >
      <div className="sheet__body col gap-12">
        {conceptos.error && <ErrorBanner mensaje={conceptos.error.message} />}
        {cuadrillas.error && <ErrorBanner mensaje={cuadrillas.error.message} />}

        {presupuesto.error && <ErrorBanner mensaje={presupuesto.error.message} />}

        <div className="row gap-12" style={{ flexWrap: 'wrap' }}>
          <Dato
            etiqueta={con ? `Presupuestado (versión ${obra.presupuesto_version})` : 'Presupuestado'}
            valor={con ? fmtMXN(obra.monto_presupuestado) : 'Sin presupuesto'}
          />
          {con && <Dato etiqueta="Previsto a su avance" valor={fmtMXN(obra.monto_al_avance)} />}
          <Dato etiqueta="Ejecutado" valor={fmtMXN(Number(obra.monto_ejecutado))} />
          {con && (
            <Dato
              etiqueta="Desviación"
              valor={
                fmtMXN(obra.desviacion_importe) +
                (obra.desviacion_pct == null ? '' : ` · ${textoPorcentaje(obra.desviacion_pct)}`)
              }
            />
          )}
        </div>
        <div className="row gap-12" style={{ flexWrap: 'wrap' }}>
          <Dato etiqueta="Destajo presupuestado" valor={oSinDato(obra.destajo_presupuestado)} />
          <Dato etiqueta="Destajo previsto a su avance" valor={oSinDato(obra.destajo_al_avance)} />
          <Dato etiqueta="Destajo validado en estimaciones" valor={fmtMXN(obra.destajo_validado ?? 0)} />
        </div>
        {(obra.actividades_sin_precio ?? 0) > 0 && (
          <p className="text-sm text-mute">
            {obra.actividades_sin_precio} actividades con avance no tienen precio: lo ejecutado está incompleto.
          </p>
        )}

        <div className="tabs" role="tablist">
          {VISTAS.map(([clave, etiqueta]) => (
            <button
              key={clave}
              type="button"
              role="tab"
              aria-selected={vista === clave}
              className={`tabs__tab ${vista === clave ? 'is-active' : ''}`}
              onClick={() => setVista(clave)}
            >
              {etiqueta}
            </button>
          ))}
        </div>

        {(vista === 'partidas' || vista === 'versiones') && !con && (
          <p className="text-sm text-mute">
            {obra.es_urba
              ? 'Una obra de urbanización no sale de un prototipo y no tiene presupuesto.'
              : 'El prototipo de esta obra todavía no tiene un presupuesto cargado.'}
          </p>
        )}
        {vista === 'partidas' && con && (
          <PestanaPartidas obraClave={obra.obra_clave} consulta={presupuesto} />
        )}
        {vista === 'versiones' && presupuesto.data && (
          <PestanaVersiones
            obraId={obra.obra_id}
            presupuesto={presupuesto.data}
            puedeElegir={puedeElegirVersion}
            onElegida={onVersionElegida}
          />
        )}

        {(vista === 'conceptos' || vista === 'cuadrillas') && (
          <div className="table-scroll" style={{ maxHeight: 420 }}>
            {vista === 'conceptos' ? (
              <TablaConceptos obraId={obra.obra_id} consulta={conceptos} />
            ) : (
              <TablaCuadrillas consulta={cuadrillas} />
            )}
          </div>
        )}
      </div>

      <div className="sheet__footer">
        <button type="button" className="btn" onClick={onCerrar}>
          Cerrar
        </button>
      </div>
    </Sheet>
  );
}

function TablaConceptos({
  obraId,
  consulta,
}: {
  readonly obraId: string;
  readonly consulta: { isLoading: boolean; data?: RendimientoPorConceptoRespuesta[] };
}) {
  const filas = consulta.data ?? [];
  // «Medir» abre la ventana del cuantificador sobre la actividad del renglón: comprobar una
  // cantidad dudosa sin salir del presupuesto (escenario 2, paso 4). Informa; no corrige.
  const abrirCuantificador = useAbrirCuantificador();
  const actividades = useActividadesDeObraApiV1ObrasObraIdActividadesGet<ActividadRespuesta[], ErrorApi>(
    obraId,
    undefined,
    { query: { enabled: filas.length > 0 } },
  );
  const actividadesDe = (conceptoId: string | null | undefined) =>
    conceptoId ? (actividades.data ?? []).filter((a) => a.concepto_id === conceptoId) : [];
  return (
    <table className="table">
      <thead>
        <tr>
          <th>Concepto</th>
          <th className="is-num">Presupuestado</th>
          <th className="is-num" title="Lo que el presupuesto preveía para el avance que lleva el concepto">
            Previsto
          </th>
          <th className="is-num">Ejecutado</th>
          <th className="is-num">Desviación</th>
          <th>Estado</th>
          <th className="cell-actions">Comprobar</th>
        </tr>
      </thead>
      <tbody>
        {consulta.isLoading ? (
          <tr>
            <td colSpan={7}>
              <div className="text-mute text-sm" style={{ padding: '16px 0' }}>
                Cargando…
              </div>
            </td>
          </tr>
        ) : filas.length === 0 ? (
          <tr>
            <td colSpan={7}>
              <div className="text-mute text-sm" style={{ padding: '16px 0' }}>
                Sin presupuesto ni actividades que comparar.
              </div>
            </td>
          </tr>
        ) : (
          filas.map((fila, indice) => (
            <tr key={fila.concepto_id ?? `sin-concepto-${indice}`}>
              <td className="is-key">
                <div className="col gap-2" style={{ alignItems: 'flex-start' }}>
                  <span>
                    {fila.concepto_descripcion ??
                      (fila.extra ? 'Trabajo extra-catálogo' : 'Sin concepto')}
                  </span>
                  {fila.concepto_clave && (
                    <span className="text-xs text-mute mono">{fila.concepto_clave}</span>
                  )}
                </div>
              </td>
              <td className="is-num mono">
                {fmtMXN(Number(fila.importe_presupuestado))}
                <div className="text-xs text-mute">
                  {fmtNum(Number(fila.cantidad_presupuestada))} {fila.unidad_clave ?? ''}
                </div>
              </td>
              <td className="is-num mono">{fmtMXN(fila.importe_al_avance)}</td>
              <td className="is-num mono">
                {fmtMXN(Number(fila.importe_ejecutado))}
                <div className="text-xs text-mute">
                  {fmtNum(Number(fila.cantidad_ejecutada))} {fila.unidad_clave ?? ''}
                </div>
              </td>
              <td className="is-num mono">
                {fmtMXN(Number(fila.desviacion_importe))}
                {fila.desviacion_pct != null && (
                  <div className="text-xs text-mute">{textoPorcentaje(fila.desviacion_pct)}</div>
                )}
              </td>
              <td>
                <span className={`badge badge--${tonoClasificacion(fila.clasificacion)}`}>
                  {etiquetaClasificacion(fila.clasificacion)}
                </span>
              </td>
              <td className="cell-actions">
                <Medir
                  clave={fila.concepto_clave ?? ''}
                  actividades={actividadesDe(fila.concepto_id)}
                  onMedir={(actividadId) => abrirCuantificador({ obraId, actividadId })}
                />
              </td>
            </tr>
          ))
        )}
      </tbody>
    </table>
  );
}

/** Si el concepto está en varios niveles o etapas se elige cuál: medir el primero sería adivinar. */
function Medir({
  clave,
  actividades,
  onMedir,
}: {
  readonly clave: string;
  readonly actividades: readonly ActividadRespuesta[];
  readonly onMedir: (actividadId: string) => void;
}) {
  const [unica] = actividades;
  if (unica === undefined) return null;
  const titulo = 'Medir este renglón sobre el plano y compararlo con la cantidad cargada';
  if (actividades.length === 1) {
    return (
      <button
        type="button"
        className="btn btn--sm"
        title={titulo}
        aria-label={`Medir ${clave}`}
        onClick={() => onMedir(unica.id)}
      >
        Medir
      </button>
    );
  }
  return (
    <select
      className="select"
      style={{ width: 96 }}
      title={titulo}
      aria-label={`Medir ${clave}`}
      value=""
      onChange={(e) => onMedir(e.target.value)}
    >
      <option value="" disabled>
        Medir…
      </option>
      {actividades.map((a) => (
        <option key={a.id} value={a.id}>
          {[a.nivel_descripcion ?? 'Sin nivel', a.etapa_descripcion ?? a.descripcion ?? 'Sin etapa'].join(' · ')}
          {a.extra ? ' (extra)' : ''}
        </option>
      ))}
    </select>
  );
}

function TablaCuadrillas({
  consulta,
}: {
  readonly consulta: { isLoading: boolean; data?: RendimientoPorCuadrillaRespuesta[] };
}) {
  const filas = consulta.data ?? [];
  return (
    <table className="table">
      <thead>
        <tr>
          <th>Cuadrilla</th>
          <th>Contratista</th>
          <th className="is-num">Actividades</th>
          <th className="is-num">A pagar por su avance</th>
          <th className="is-num">Rendimiento por día</th>
        </tr>
      </thead>
      <tbody>
        {consulta.isLoading ? (
          <tr>
            <td colSpan={5}>
              <div className="text-mute text-sm" style={{ padding: '16px 0' }}>
                Cargando…
              </div>
            </td>
          </tr>
        ) : filas.length === 0 ? (
          <tr>
            <td colSpan={5}>
              <div className="text-mute text-sm" style={{ padding: '16px 0' }}>
                Ninguna actividad de esta obra tiene cuadrilla asignada.
              </div>
            </td>
          </tr>
        ) : (
          filas.map((fila) => (
            <tr key={fila.cuadrilla_id}>
              <td className="is-key">{fila.cuadrilla_nombre}</td>
              <td className="text-sm">{fila.contratista_nombre ?? '—'}</td>
              <td className="is-num mono">
                {fila.concluidas} / {fila.actividades}
              </td>
              <td className="is-num mono">
                {fmtMXN(Number(fila.importe_ejecutado ?? 0))}
              </td>
              <td className="is-num mono">
                <RendimientoPorDia fila={fila} />
              </td>
            </tr>
          ))
        )}
      </tbody>
    </table>
  );
}

function RendimientoPorDia({ fila }: { readonly fila: RendimientoPorCuadrillaRespuesta }) {
  const unidad = fila.unidad_clave ?? '';
  if (!fila.unidad_clave) return <span className="text-mute">Sin unidad en el catálogo</span>;
  const esperado =
    fila.rendimiento_esperado == null
      ? 'sin rendimiento de catálogo'
      : `esperado ${fmtNum(fila.rendimiento_esperado)}`;
  return (
    <>
      {fila.rendimiento_diario == null ? (
        <span className="text-mute">Sin avance en {unidad}</span>
      ) : (
        `${fmtNum(fila.rendimiento_diario)} ${unidad}`
      )}
      <div className="text-xs text-mute">
        {esperado}
        {fila.rendimiento_diario != null &&
          ` · ${fila.dias_con_avance} ${fila.dias_con_avance === 1 ? 'día' : 'días'} con avance`}
      </div>
    </>
  );
}

/** Un importe que puede no existir: sin presupuesto, o sin actividades con precio de destajo. */
function oSinDato(valor: string | null | undefined): string {
  return valor == null ? 'Sin dato' : fmtMXN(valor);
}

function Dato({ etiqueta, valor }: { readonly etiqueta: string; readonly valor: string }) {
  return (
    <div className="col gap-2">
      <span className="text-xs text-mute">{etiqueta}</span>
      <span className="mono is-key">{valor}</span>
    </div>
  );
}
