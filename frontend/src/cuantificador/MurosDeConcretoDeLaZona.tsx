/**
 * Los muros de concreto de una zona de losa, dentro del panel de zonas de la pestaña Trazos: el muro de concreto armado (MUR-CONCRETO) medido sobre una línea del plano.
 *
 * - El largo y la altura salen de la línea del plano y de la cadena de alturas de los muros (trazo > zona de losa > plantilla > 3.00 m); los vanos restan (no el castillo). El
 *   espesor y la parrilla de varillas (número y separación, una o dos parrillas) se editan por muro.
 * - Se paga con DOS conceptos nuevos propuestos (EJ-850, concreto por m³, y EJ-851, acero con cimbra por m²): hasta que Control de obra los autorice y estén en el catálogo se informan
 *   pero no se escriben en ninguna partida. Cada muro dice en qué **espacio** está (0143) y su concepto en qué **partida** del árbol se mide o por qué no cuenta; la suma de los
 *   espacios es el total (sin doble conteo). Solo Control de obra edita. Los muros se agregan desde el detalle de una línea del plano.
 *
 * No calcula nada: pinta lo que responde el servidor.
 */

import { useState } from 'react';

import type { ErrorApi } from '@/api/cliente';
import type { Espacio, MuroDeConcretoDeLaZonaCalculado, MuroDeConcretoDeLaZonaPeticion, ZonaDeLosa } from '@/api/generado/modelo';
import {
  useCalculoDeLosMurosDeConcretoApiV1ZonasDeLosaZonaIdMurosDeConcretoCalculoGet,
  useCambiarMuroDeConcretoApiV1MurosDeConcretoDeZonaMuroIdPut,
  useProponerConceptosDeLosMurosDeConcretoApiV1ZonasDeLosaZonaIdMurosDeConcretoProponerConceptosPost,
  useQuitarMuroDeConcretoApiV1MurosDeConcretoDeZonaMuroIdDelete,
} from '@/api/generado/muros-de-concreto/muros-de-concreto';
import { queryClient } from '@/app/queryClient';

import { NOMBRE_DEL_ESTADO_DE_PARTIDA } from './espacios';

function mensaje(err: unknown, defecto: string): string {
  return err instanceof Error ? err.message : defecto;
}

function num(n: number | null | undefined, dec = 2): string {
  return n === null || n === undefined || !Number.isFinite(n)
    ? '—'
    : n.toLocaleString('es-MX', { minimumFractionDigits: dec, maximumFractionDigits: dec });
}

const unidadVisible = (u: string) => (u === 'm3' ? 'm³' : u === 'm2' ? 'm²' : u);

const NOMBRE_DEL_ORIGEN_DE_ALTURA: Record<string, string> = {
  trazo: 'del trazo',
  zona: 'de la zona de losa',
  artefacto: 'de la plantilla',
  herramienta: 'de la herramienta (3.00 m)',
};

export function refrescarMurosDeConcreto() {
  void queryClient.invalidateQueries({ predicate: (q) => JSON.stringify(q.queryKey).includes('zonas-de-losa') });
  void queryClient.invalidateQueries({ predicate: (q) => JSON.stringify(q.queryKey).includes('/espacios') });
  void queryClient.invalidateQueries({ predicate: (q) => JSON.stringify(q.queryKey).includes('/cuantificacion') });
}

/** Un número con rango: lo que no es un número válido se rechaza (`null`). */
function enRango(texto: string, minimo: number, maximo: number): number | null {
  const n = Number(texto.trim().replace(',', '.'));
  return texto.trim() !== '' && Number.isFinite(n) && n >= minimo && n <= maximo ? n : null;
}

interface Props {
  readonly zona: ZonaDeLosa;
  readonly puedeEditar: boolean;
  readonly puedeProponer?: boolean;
  readonly espacios?: readonly Espacio[];
  readonly onCambio: (aviso: string) => void;
  readonly onError: (mensaje: string) => void;
}

export function MurosDeConcretoDeLaZona(p: Props) {
  const [abierta, setAbierta] = useState(false);
  return (
    <div className="zonas-losa__muros-de-concreto" data-testid="muros-de-concreto-de-la-zona" data-zona={p.zona.id}>
      <div className="row">
        <button type="button" className="btn btn--sm" aria-expanded={abierta} aria-label={`Muros de concreto de ${p.zona.nombre}`} onClick={() => setAbierta((v) => !v)}>
          {abierta ? 'Ocultar los muros de concreto' : 'Muros de concreto'}
        </button>
        <span className="text-mute text-xs">Concreto y acero con cimbra</span>
      </div>
      {abierta && <CuerpoDeLosMurosDeConcreto {...p} />}
    </div>
  );
}

function CuerpoDeLosMurosDeConcreto({ zona, puedeEditar, puedeProponer = false, espacios = [], onCambio, onError }: Props) {
  const consulta = useCalculoDeLosMurosDeConcretoApiV1ZonasDeLosaZonaIdMurosDeConcretoCalculoGet(zona.id, { query: { retry: false } });
  const proponer = useProponerConceptosDeLosMurosDeConcretoApiV1ZonasDeLosaZonaIdMurosDeConcretoProponerConceptosPost<ErrorApi>();
  const c = consulta.data;

  async function proponerConceptos() {
    try {
      const r = await proponer.mutateAsync({ zonaId: zona.id });
      refrescarMurosDeConcreto();
      onCambio(r.creadas.length > 0 ? 'Conceptos EJ-850 y EJ-851 propuestos: los autoriza Control de obra.' : 'Los conceptos del muro de concreto ya estaban propuestos.');
    } catch (err) {
      onError(mensaje(err, 'No se pudieron proponer los conceptos del muro de concreto.'));
    }
  }

  return (
    <div className="zonas-losa__cuerpo" data-testid="cuerpo-de-los-muros-de-concreto">
      {consulta.isLoading && <p className="text-mute text-xs">Calculando los muros de concreto…</p>}
      {consulta.isError && (
        <p className="text-xs" role="alert">
          {mensaje(consulta.error, 'No se pudo calcular los muros de concreto de la zona.')}
        </p>
      )}
      {c && c.muros.length === 0 && <p className="text-mute text-xs">La zona no tiene muros de concreto. Elige una línea del plano y úsala como muro de concreto.</p>}
      {c?.advertencias.map((a) => (
        <p key={a} className="text-xs" role="alert">
          {a}
        </p>
      ))}
      {c?.muros.map((e, i) => (
        <FilaDelMuroDeConcreto key={e.id} e={e} numero={i + 1} puedeEditar={puedeEditar} espacios={espacios} onCambio={onCambio} onError={onError} />
      ))}
      {c && c.muros.length > 0 && (
        <>
          <p className="text-sm" data-testid="muros-de-concreto-resumen">
            Total: {num(c.totales.longitud_m)} m · {num(c.totales.area_neta_m2)} m² netos · {num(c.totales.volumen_m3, 3)} m³
            {c.totales.conceptos.length > 0 && ' · '}
            {c.totales.conceptos.map((k) => `${k.concepto.clave} ${num(k.cantidad, 3)} ${unidadVisible(k.unidad)}`).join(' · ')}
          </p>
          {c.totales.conceptos.some((k) => k.propuesta === null || k.propuesta === undefined) && puedeProponer && (
            <button type="button" className="btn btn--sm" aria-label="Proponer los conceptos del muro de concreto" disabled={proponer.isPending} onClick={() => void proponerConceptos()}>
              Proponer los conceptos nuevos (EJ-850 y EJ-851)
            </button>
          )}
        </>
      )}
      {c && c.por_espacio.length > 0 && (
        <div className="mct__tabla-caja">
          <table className="table" aria-label="Lo que paga el muro de concreto de cada espacio">
            <thead>
              <tr>
                <th>Espacio</th>
                <th>Concepto</th>
                <th>Cantidad</th>
                <th>Partida</th>
              </tr>
            </thead>
            <tbody>
              {c.por_espacio.flatMap((g) =>
                g.conceptos.map((k) => (
                  <tr key={`${g.espacio_id ?? 'sin'}-${k.concepto.clave}`} data-espacio={g.espacio_nombre ?? 'sin espacio'} data-concepto={k.concepto.clave} data-estado-de-partida={k.resolucion?.estado ?? ''}>
                    <td>{g.espacio_nombre ?? 'sin espacio'}</td>
                    <td className="mono">{k.concepto.clave}</td>
                    <td className="mono">
                      {num(k.cantidad, 3)} {unidadVisible(k.unidad)}
                    </td>
                    <td>
                      {k.resolucion?.cuenta ? (
                        <span className="badge badge--ok">{k.resolucion.partida_nombre ?? 'partida del árbol'}</span>
                      ) : (
                        <span className="badge badge--warn" title={k.resolucion?.aviso ?? undefined}>
                          {NOMBRE_DEL_ESTADO_DE_PARTIDA[k.resolucion?.estado ?? ''] ?? 'sin resolver'}
                        </span>
                      )}
                    </td>
                  </tr>
                )),
              )}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}

function FilaDelMuroDeConcreto({
  e, numero, puedeEditar, espacios = [], onCambio, onError,
}: {
  readonly e: MuroDeConcretoDeLaZonaCalculado;
  readonly numero: number;
  readonly puedeEditar: boolean;
  readonly espacios?: readonly Espacio[];
  readonly onCambio: (aviso: string) => void;
  readonly onError: (mensaje: string) => void;
}) {
  const cambiar = useCambiarMuroDeConcretoApiV1MurosDeConcretoDeZonaMuroIdPut<ErrorApi>();
  const quitar = useQuitarMuroDeConcretoApiV1MurosDeConcretoDeZonaMuroIdDelete<ErrorApi>();
  const r = e.calculo;
  const [espesor, setEspesor] = useState(String(r?.parametros.espesor_cm ?? 12));
  const [parrillas, setParrillas] = useState(String(r?.parametros.parrillas ?? 1));
  const [varV, setVarV] = useState(String(r?.parametros.varilla_vertical ?? 3));
  const [sepV, setSepV] = useState(String(r?.parametros.separacion_vertical_cm ?? 20));
  const [varH, setVarH] = useState(String(r?.parametros.varilla_horizontal ?? 3));
  const [sepH, setSepH] = useState(String(r?.parametros.separacion_horizontal_cm ?? 20));

  function datos(extra: { espacio_id?: string | null } = {}): MuroDeConcretoDeLaZonaPeticion | null {
    const es = enRango(espesor, 8, 100);
    const sv = enRango(sepV, 5, 60);
    const sh = enRango(sepH, 5, 60);
    if (es === null || sv === null || sh === null) return null;
    return {
      trazo_id: e.trazo_id,
      espesor_cm: es,
      parrillas: parrillas === '2' ? 2 : 1,
      varilla_vertical: Number(varV),
      separacion_vertical_cm: sv,
      varilla_horizontal: Number(varH),
      separacion_horizontal_cm: sh,
      ...extra,
    };
  }

  async function guardar(extra: { espacio_id?: string | null } = {}, aviso = `Muro de concreto ${numero} actualizado.`) {
    const d = datos(extra);
    if (d === null) {
      onError('El espesor va de 8 a 100 cm y las separaciones de 5 a 60 cm.');
      return;
    }
    try {
      await cambiar.mutateAsync({ muroId: e.id, data: d });
      refrescarMurosDeConcreto();
      onCambio(aviso);
    } catch (err) {
      onError(mensaje(err, 'No se pudo cambiar el muro de concreto.'));
    }
  }

  async function quitarMuro() {
    try {
      await quitar.mutateAsync({ muroId: e.id });
      refrescarMurosDeConcreto();
      onCambio(`Muro de concreto ${numero} quitado de la zona.`);
    } catch (err) {
      onError(mensaje(err, 'No se pudo quitar el muro de concreto.'));
    }
  }

  return (
    <div className="mct__bloque" data-muro-de-concreto-de-la-zona={e.id} data-con-error={e.error ? 'si' : 'no'} aria-label={`Muro de concreto ${numero}`}>
      <div className="row" style={{ gap: 6, flexWrap: 'wrap', alignItems: 'center' }}>
        <strong>Muro de concreto {numero}</strong>
        {r?.conceptos.map((k) => (
          <span key={k.concepto.clave} className={k.propuesta?.estado === 'autorizada' ? 'badge badge--ok' : 'badge badge--warn'} title={k.concepto.descripcion}>
            {k.concepto.clave} · {k.propuesta ? (k.propuesta.estado === 'autorizada' ? 'autorizado' : 'propuesto, pendiente') : 'sin proponer'}
          </span>
        ))}
      </div>
      {e.error && (
        <p className="text-sm" role="alert" data-testid="muro-de-concreto-error">
          {e.error}
        </p>
      )}
      {r && (
        <p className="text-sm" data-testid="muro-de-concreto-de-la-zona-resumen">
          {num(r.longitud_m)} m de largo × {num(r.altura_minima_m)}
          {r.altura_maxima_m !== r.altura_minima_m ? ` a ${num(r.altura_maxima_m)}` : ''} m de alto (
          {[...new Set(e.origen_de_altura.map((t) => NOMBRE_DEL_ORIGEN_DE_ALTURA[t.origen_de_altura] ?? t.origen_de_altura))].join(', ')}) · {num(r.area_bruta_m2)} m² − {num(r.vanos_m2)} m² de vanos ={' '}
          {num(r.area_neta_m2)} m² netos · {num(r.volumen_m3, 3)} m³ de concreto · {num(r.acero.metros, 1)} m de varilla · {num(r.cimbra_m2)} m² de cimbra
        </p>
      )}
      <div className="row" style={{ gap: 8, flexWrap: 'wrap' }}>
        <label className="mct__campo">
          Espesor (cm)
          <input className="input" inputMode="decimal" aria-label={`Espesor del muro de concreto ${numero}`} disabled={!puedeEditar} value={espesor} onChange={(x) => setEspesor(x.target.value)} />
        </label>
        <label className="mct__campo">
          Parrillas
          <select className="input" aria-label={`Parrillas del muro de concreto ${numero}`} disabled={!puedeEditar} value={parrillas} onChange={(x) => setParrillas(x.target.value)}>
            <option value="1">1 (centrada)</option>
            <option value="2">2 (una por cara)</option>
          </select>
        </label>
        <label className="mct__campo">
          Varilla vertical
          <select className="input" aria-label={`Varilla vertical del muro de concreto ${numero}`} disabled={!puedeEditar} value={varV} onChange={(x) => setVarV(x.target.value)}>
            {[3, 4, 5, 6].map((n) => (
              <option key={n} value={n}>
                no. {n}
              </option>
            ))}
          </select>
        </label>
        <label className="mct__campo">
          Separación vertical (cm)
          <input className="input" inputMode="decimal" aria-label={`Separación vertical del muro de concreto ${numero}`} disabled={!puedeEditar} value={sepV} onChange={(x) => setSepV(x.target.value)} />
        </label>
        <label className="mct__campo">
          Varilla horizontal
          <select className="input" aria-label={`Varilla horizontal del muro de concreto ${numero}`} disabled={!puedeEditar} value={varH} onChange={(x) => setVarH(x.target.value)}>
            {[3, 4, 5, 6].map((n) => (
              <option key={n} value={n}>
                no. {n}
              </option>
            ))}
          </select>
        </label>
        <label className="mct__campo">
          Separación horizontal (cm)
          <input className="input" inputMode="decimal" aria-label={`Separación horizontal del muro de concreto ${numero}`} disabled={!puedeEditar} value={sepH} onChange={(x) => setSepH(x.target.value)} />
        </label>
        <label className="mct__campo">
          Espacio
          <select
            className="input"
            aria-label={`Espacio del muro de concreto ${numero}`}
            disabled={!puedeEditar || cambiar.isPending}
            value={e.espacio_id ?? ''}
            onChange={(x) => void guardar({ espacio_id: x.target.value || null }, x.target.value ? `Muro de concreto ${numero} asignado a su espacio.` : `Muro de concreto ${numero} sin espacio.`)}
          >
            <option value="">Sin espacio</option>
            {espacios.map((x) => (
              <option key={x.id} value={x.id}>
                {x.nombre}
              </option>
            ))}
          </select>
        </label>
      </div>
      {puedeEditar && (
        <div className="row" style={{ gap: 6 }}>
          <button type="button" className="btn btn--sm" aria-label={`Guardar el muro de concreto ${numero}`} disabled={cambiar.isPending} onClick={() => void guardar()}>
            Guardar el muro de concreto
          </button>
          <button type="button" className="btn btn--sm" aria-label={`Quitar el muro de concreto ${numero}`} disabled={quitar.isPending} onClick={() => void quitarMuro()}>
            Quitar
          </button>
        </div>
      )}
      {r?.advertencias.map((a) => (
        <p key={a} className="text-mute text-xs">
          {a}
        </p>
      ))}
    </div>
  );
}
