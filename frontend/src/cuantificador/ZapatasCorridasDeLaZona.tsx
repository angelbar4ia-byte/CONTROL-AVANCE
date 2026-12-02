/**
 * Las zapatas corridas de una zona de losa, dentro del panel de zonas de la pestaña Trazos: la zapata corrida (ZAP-CORRIDA) medida sobre una línea del plano con **ancho, peralte y
 * desplante** (cotas, relativas al piso terminado de PB = 0).
 *
 * - La longitud sale de la línea del plano y de la escala del plano (medición derivada). El desplante (el fondo de la zapata) se teclea o sale de un punto de nivel exterior del plano (si
 *   el punto cambia, la zapata cambia), igual que el cimiento; el terreno arranca en el piso de la zona salvo que se teclee. Concreto, acero y cimbra salen por geometría y la
 *   **excavación y el relleno de la zanja van incluidos en el elemento** (sin concepto aparte).
 * - Se paga con UN concepto nuevo propuesto (EJ-860, por metro): hasta que Control de obra lo autorice y esté en el catálogo se informa pero no se escribe en ninguna partida. Cada zapata
 *   dice en qué **espacio** está (0143) y su concepto en qué **partida** del árbol se mide o por qué no cuenta; la suma de los espacios es el total (sin doble conteo). Una línea mide un
 *   solo cimiento (zapata corrida o muro de cimentación). Solo Control de obra edita. Las zapatas se agregan desde el detalle de una línea del plano.
 *
 * No calcula nada: pinta lo que responde el servidor.
 */

import { useState } from 'react';

import type { ErrorApi } from '@/api/cliente';
import type { Espacio, ZapataCorridaDeLaZonaCalculada, ZapataCorridaDeLaZonaPeticion, ZonaDeLosa } from '@/api/generado/modelo';
import {
  useCalculoDeLasZapatasCorridasApiV1ZonasDeLosaZonaIdZapatasCorridasCalculoGet,
  useCambiarZapataCorridaApiV1ZapatasCorridasDeZonaZapataIdPut,
  useProponerConceptosDeLasZapatasCorridasApiV1ZonasDeLosaZonaIdZapatasCorridasProponerConceptosPost,
  useQuitarZapataCorridaApiV1ZapatasCorridasDeZonaZapataIdDelete,
} from '@/api/generado/zapatas-corridas/zapatas-corridas';
import { queryClient } from '@/app/queryClient';

import { cotaOpcional, type PuntoDeNivelDelPlano } from './CimientosDeLaZona';
import { NOMBRE_DEL_ESTADO_DE_PARTIDA } from './espacios';

function mensaje(err: unknown, defecto: string): string {
  return err instanceof Error ? err.message : defecto;
}

function num(n: number | null | undefined, dec = 2): string {
  return n === null || n === undefined || !Number.isFinite(n)
    ? '—'
    : n.toLocaleString('es-MX', { minimumFractionDigits: dec, maximumFractionDigits: dec });
}

const NOMBRE_DEL_ORIGEN_DE_COTA: Record<string, string> = {
  explicita: 'tecleada',
  punto_de_nivel: 'de un punto de nivel exterior',
  sin_cota: 'sin cota',
  piso_de_la_zona: 'del piso de la zona',
};

export function refrescarZapatasCorridas() {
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
  readonly puntos?: readonly PuntoDeNivelDelPlano[];
  readonly puedeEditar: boolean;
  readonly puedeProponer?: boolean;
  readonly espacios?: readonly Espacio[];
  readonly onCambio: (aviso: string) => void;
  readonly onError: (mensaje: string) => void;
}

export function ZapatasCorridasDeLaZona(p: Props) {
  const [abierta, setAbierta] = useState(false);
  return (
    <div className="zonas-losa__zapatas-corridas" data-testid="zapatas-corridas-de-la-zona" data-zona={p.zona.id}>
      <div className="row">
        <button type="button" className="btn btn--sm" aria-expanded={abierta} aria-label={`Zapatas corridas de ${p.zona.nombre}`} onClick={() => setAbierta((v) => !v)}>
          {abierta ? 'Ocultar las zapatas corridas' : 'Zapatas corridas'}
        </button>
        <span className="text-mute text-xs">Con excavación y relleno incluidos</span>
      </div>
      {abierta && <CuerpoDeLasZapatas {...p} />}
    </div>
  );
}

function CuerpoDeLasZapatas({ zona, puntos = [], puedeEditar, puedeProponer = false, espacios = [], onCambio, onError }: Props) {
  const consulta = useCalculoDeLasZapatasCorridasApiV1ZonasDeLosaZonaIdZapatasCorridasCalculoGet(zona.id, { query: { retry: false } });
  const proponer = useProponerConceptosDeLasZapatasCorridasApiV1ZonasDeLosaZonaIdZapatasCorridasProponerConceptosPost<ErrorApi>();
  const c = consulta.data;

  async function proponerConcepto() {
    try {
      const r = await proponer.mutateAsync({ zonaId: zona.id });
      refrescarZapatasCorridas();
      onCambio(r.creadas.length > 0 ? 'Concepto EJ-860 propuesto: lo autoriza Control de obra.' : 'El concepto de la zapata corrida ya estaba propuesto.');
    } catch (err) {
      onError(mensaje(err, 'No se pudo proponer el concepto de la zapata corrida.'));
    }
  }

  return (
    <div className="zonas-losa__cuerpo" data-testid="cuerpo-de-las-zapatas-corridas">
      {consulta.isLoading && <p className="text-mute text-xs">Calculando las zapatas corridas…</p>}
      {consulta.isError && (
        <p className="text-xs" role="alert">
          {mensaje(consulta.error, 'No se pudo calcular las zapatas corridas de la zona.')}
        </p>
      )}
      {c && c.zapatas.length === 0 && <p className="text-mute text-xs">La zona no tiene zapatas corridas. Elige una línea del plano y úsala como zapata corrida con su cota de desplante.</p>}
      {c?.advertencias.map((a) => (
        <p key={a} className="text-xs" role="alert">
          {a}
        </p>
      ))}
      {c?.zapatas.map((e, i) => (
        <FilaDeLaZapata key={e.id} e={e} numero={i + 1} puntos={puntos} puedeEditar={puedeEditar} espacios={espacios} onCambio={onCambio} onError={onError} />
      ))}
      {c && c.zapatas.length > 0 && (
        <>
          <p className="text-sm" data-testid="zapatas-corridas-resumen">
            Total: {num(c.totales.longitud_m)} m · concreto {num(c.totales.concreto_m3, 3)} m³ · excavación {num(c.totales.excavacion_m3, 3)} m³ · relleno {num(c.totales.relleno_m3, 3)} m³
            {c.totales.conceptos.length > 0 && ' · '}
            {c.totales.conceptos.map((k) => `${k.concepto.clave} ${num(k.cantidad, 2)} ${k.unidad}`).join(' · ')}
          </p>
          {c.totales.conceptos.some((k) => k.propuesta === null || k.propuesta === undefined) && puedeProponer && (
            <button type="button" className="btn btn--sm" aria-label="Proponer el concepto de la zapata corrida" disabled={proponer.isPending} onClick={() => void proponerConcepto()}>
              Proponer el concepto nuevo (EJ-860)
            </button>
          )}
        </>
      )}
      {c && c.por_espacio.length > 0 && (
        <div className="mct__tabla-caja">
          <table className="table" aria-label="Lo que paga la zapata corrida de cada espacio">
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
                      {num(k.cantidad, 2)} {k.unidad}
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

function FilaDeLaZapata({
  e, numero, puntos, puedeEditar, espacios = [], onCambio, onError,
}: {
  readonly e: ZapataCorridaDeLaZonaCalculada;
  readonly numero: number;
  readonly puntos: readonly PuntoDeNivelDelPlano[];
  readonly puedeEditar: boolean;
  readonly espacios?: readonly Espacio[];
  readonly onCambio: (aviso: string) => void;
  readonly onError: (mensaje: string) => void;
}) {
  const cambiar = useCambiarZapataCorridaApiV1ZapatasCorridasDeZonaZapataIdPut<ErrorApi>();
  const quitar = useQuitarZapataCorridaApiV1ZapatasCorridasDeZonaZapataIdDelete<ErrorApi>();
  const r = e.calculo;
  const p = r?.parametros;
  // Lo que está vacío sale del punto de nivel o de la zona: solo se manda lo que se tecleó.
  const [desplante, setDesplante] = useState(e.origen_de_cotas.desplante === 'explicita' && r ? String(r.cotas.desplante_m) : '');
  const [terreno, setTerreno] = useState(e.origen_de_cotas.terreno === 'explicita' && r ? String(r.cotas.terreno_m) : '');
  const [punto, setPunto] = useState(e.punto_nivel_id ?? '');
  const [ancho, setAncho] = useState(String(p?.ancho_cm ?? 60));
  const [peralte, setPeralte] = useState(String(p?.peralte_cm ?? 20));
  const [holgura, setHolgura] = useState(String(p?.holgura_zanja_cm ?? 20));
  const [encima, setEncima] = useState(String(p?.ancho_de_lo_que_desplanta_cm ?? 0));
  const [varT, setVarT] = useState(String(p?.varilla_transversal ?? 3));
  const [sepT, setSepT] = useState(String(p?.separacion_transversal_cm ?? 15));
  const [varL, setVarL] = useState(String(p?.varilla_longitudinal ?? 3));
  const [sepL, setSepL] = useState(String(p?.separacion_longitudinal_cm ?? 15));
  const [recubrimiento, setRecubrimiento] = useState(String(p?.recubrimiento_cm ?? 5));

  function datos(extra: { espacio_id?: string | null } = {}): ZapataCorridaDeLaZonaPeticion | null {
    const d = cotaOpcional(desplante);
    const t = cotaOpcional(terreno);
    const an = enRango(ancho, 20, 300);
    const pe = enRango(peralte, 10, 100);
    const ho = enRango(holgura, 0, 100);
    const en = enRango(encima, 0, 100);
    const st = enRango(sepT, 5, 60);
    const sl = enRango(sepL, 5, 60);
    const re = enRango(recubrimiento, 2, 15);
    if (d === null || t === null || an === null || pe === null || ho === null || en === null || st === null || sl === null || re === null) return null;
    return {
      trazo_id: e.trazo_id,
      ...(d === undefined ? {} : { cota_desplante_m: d }),
      ...(punto ? { punto_nivel_id: punto } : {}),
      ...(t === undefined ? {} : { cota_terreno_m: t }),
      ancho_cm: an,
      peralte_cm: pe,
      holgura_zanja_cm: ho,
      ancho_de_lo_que_desplanta_cm: en,
      varilla_transversal: Number(varT),
      separacion_transversal_cm: st,
      varilla_longitudinal: Number(varL),
      separacion_longitudinal_cm: sl,
      recubrimiento_cm: re,
      ...extra,
    };
  }

  async function guardar(extra: { espacio_id?: string | null } = {}, aviso = `Zapata corrida ${numero} actualizada.`) {
    const d = datos(extra);
    if (d === null) {
      onError('Revisa los valores de la zapata: cotas numéricas, ancho de 20 a 300 cm, peralte de 10 a 100 cm, separaciones de 5 a 60 cm.');
      return;
    }
    try {
      await cambiar.mutateAsync({ zapataId: e.id, data: d });
      refrescarZapatasCorridas();
      onCambio(aviso);
    } catch (err) {
      onError(mensaje(err, 'No se pudo cambiar la zapata corrida.'));
    }
  }

  async function quitarZapata() {
    try {
      await quitar.mutateAsync({ zapataId: e.id });
      refrescarZapatasCorridas();
      onCambio(`Zapata corrida ${numero} quitada de la zona.`);
    } catch (err) {
      onError(mensaje(err, 'No se pudo quitar la zapata corrida.'));
    }
  }

  const campo = (etiqueta: string, valor: string, poner: (v: string) => void, nombre: string, extra: { placeholder?: string } = {}) => (
    <label className="mct__campo">
      {etiqueta}
      <input className="input" inputMode="decimal" aria-label={`${nombre} ${numero}`} disabled={!puedeEditar} value={valor} onChange={(x) => poner(x.target.value)} {...extra} />
    </label>
  );
  const varillas = (valor: string, poner: (v: string) => void, nombre: string) => (
    <select className="input" aria-label={`${nombre} ${numero}`} disabled={!puedeEditar} value={valor} onChange={(x) => poner(x.target.value)}>
      {[3, 4, 5, 6].map((n) => (
        <option key={n} value={n}>
          no. {n}
        </option>
      ))}
    </select>
  );

  return (
    <div className="mct__bloque" data-zapata-corrida-de-la-zona={e.id} data-con-error={e.error ? 'si' : 'no'} aria-label={`Zapata corrida ${numero}`}>
      <div className="row" style={{ gap: 6, flexWrap: 'wrap', alignItems: 'center' }}>
        <strong>Zapata corrida {numero}</strong>
        <span className="badge badge--outline">longitud de una línea del plano: {num(e.longitud_m)} m</span>
        {r?.conceptos.map((k) => (
          <span key={k.concepto.clave} className={k.propuesta?.estado === 'autorizada' ? 'badge badge--ok' : 'badge badge--warn'} title={k.concepto.descripcion}>
            {k.concepto.clave} · {k.propuesta ? (k.propuesta.estado === 'autorizada' ? 'autorizado' : 'propuesto, pendiente') : 'sin proponer'}
          </span>
        ))}
      </div>
      {e.error && (
        <p className="text-sm" role="alert" data-testid="zapata-corrida-error">
          {e.error}
        </p>
      )}
      {r && (
        <p className="text-sm" data-testid="zapata-corrida-de-la-zona-resumen">
          Desplante {num(r.cotas.desplante_m)} m ({NOMBRE_DEL_ORIGEN_DE_COTA[e.origen_de_cotas.desplante]}) · terreno {num(r.cotas.terreno_m)} m ({NOMBRE_DEL_ORIGEN_DE_COTA[e.origen_de_cotas.terreno]}) ·
          zanja de {num(r.seccion.ancho_de_la_zanja_m * 100, 0)} cm por {num(r.cotas.profundidad_m)} m · sección {num(r.seccion.ancho_m * 100, 0)} × {num(r.seccion.peralte_m * 100, 0)} cm ·{' '}
          {num(r.volumenes.concreto_m3, 3)} m³ de concreto · {num(r.volumenes.excavacion_m3, 3)} m³ de excavación · {num(r.volumenes.relleno_m3, 3)} m³ de relleno ·{' '}
          {num(r.acero.metros, 1)} m de varilla · {num(r.volumenes.cimbra_m2)} m² de cimbra
        </p>
      )}
      <div className="row" style={{ gap: 8, flexWrap: 'wrap' }}>
        {campo('Cota de desplante (m)', desplante, setDesplante, 'Cota de desplante de la zapata corrida', { placeholder: 'la del punto de nivel' })}
        <label className="mct__campo">
          Punto de nivel del desplante
          <select className="input" aria-label={`Punto de nivel de la zapata corrida ${numero}`} disabled={!puedeEditar} value={punto} onChange={(x) => setPunto(x.target.value)}>
            <option value="">Ninguno</option>
            {puntos.map((n) => (
              <option key={n.trazo_id} value={n.trazo_id}>
                {n.rotulo ?? 'Sin rótulo'} ({num(Number(n.cota_m))} m)
              </option>
            ))}
          </select>
        </label>
        {campo('Cota del terreno (m)', terreno, setTerreno, 'Cota del terreno de la zapata corrida', { placeholder: 'el piso de la zona' })}
        {campo('Ancho (cm)', ancho, setAncho, 'Ancho de la zapata corrida')}
        {campo('Peralte (cm)', peralte, setPeralte, 'Peralte de la zapata corrida')}
        {campo('Holgura de la zanja (cm)', holgura, setHolgura, 'Holgura de la zanja de la zapata corrida')}
        {campo('Lo que desplanta encima (cm)', encima, setEncima, 'Ancho de lo que desplanta sobre la zapata corrida')}
        <label className="mct__campo">
          Varilla transversal
          {varillas(varT, setVarT, 'Varilla transversal de la zapata corrida')}
        </label>
        {campo('Separación transversal (cm)', sepT, setSepT, 'Separación transversal de la zapata corrida')}
        <label className="mct__campo">
          Varilla longitudinal
          {varillas(varL, setVarL, 'Varilla longitudinal de la zapata corrida')}
        </label>
        {campo('Separación longitudinal (cm)', sepL, setSepL, 'Separación longitudinal de la zapata corrida')}
        {campo('Recubrimiento (cm)', recubrimiento, setRecubrimiento, 'Recubrimiento de la zapata corrida')}
        <label className="mct__campo">
          Espacio
          <select
            className="input"
            aria-label={`Espacio de la zapata corrida ${numero}`}
            disabled={!puedeEditar || cambiar.isPending}
            value={e.espacio_id ?? ''}
            onChange={(x) => void guardar({ espacio_id: x.target.value || null }, x.target.value ? `Zapata corrida ${numero} asignada a su espacio.` : `Zapata corrida ${numero} sin espacio.`)}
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
          <button type="button" className="btn btn--sm" aria-label={`Guardar la zapata corrida ${numero}`} disabled={cambiar.isPending} onClick={() => void guardar()}>
            Guardar la zapata corrida
          </button>
          <button type="button" className="btn btn--sm" aria-label={`Quitar la zapata corrida ${numero}`} disabled={quitar.isPending} onClick={() => void quitarZapata()}>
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
