/**
 * Las salidas y los recorridos de la instalación eléctrica de una zona de losa, dentro del panel de zonas de la pestaña Trazos: salidas (SAL-ELE), recorridos de ducto (REC-DUC) y de
 * cableado (REC-CAB).
 *
 * - La **salida** es un punto del plano (contacto, apagador, luminaria, TV, acometida…): toma del catálogo vigente su salida con ducto (IEC-01xxx), su ranura en muro (IEC-02xxx), su cableado
 *   (IEC-10xxx) y su placa o luminaria, cada uno en la **partida** del árbol de su espacio (la etapa y el nivel los pone la partida). Su cálculo no depende de la escala.
 * - El **recorrido** es una línea del plano (ducto con tipo y diámetro, o cableado con calibre y conductores); su largo sale de la línea y de la escala (medición derivada). **Solo cuenta el
 *   exceso** sobre el ducto o el cable que ya trae cada salida conectada: el panel muestra la resta. Se paga con un concepto nuevo propuesto por ml (EJ-890…898); hasta que Control de obra
 *   lo autorice no se escribe en ninguna partida.
 * - **Precedencia (D-387/D-388)**: avisa si la cadena de cerramiento está en una etapa anterior a la ranura eléctrica en muro (la instalación va antes de la cadena).
 * - Una salida se conecta a un recorrido de ducto y a uno de cableado como máximo. Un punto o una línea mide una sola instalación. Solo Control de obra edita.
 *
 * No calcula nada: pinta lo que responde el servidor.
 */

import { useState } from 'react';

import type { ErrorApi } from '@/api/cliente';
import {
  useCalculoDeLasInstalacionesElectricasApiV1ZonasDeLosaZonaIdInstalacionesElectricasCalculoGet,
  useCambiarInstalacionElectricaApiV1InstalacionesElectricasDeZonaInstalacionIdPut,
  useDefinicionDeLaInstalacionElectricaApiV1BibliotecaDeElementosInstalacionElectricaClaveGet,
  useInstalacionesElectricasDeLaZonaApiV1ZonasDeLosaZonaIdInstalacionesElectricasGet,
  useProponerConceptosDeLasInstalacionesElectricasApiV1ZonasDeLosaZonaIdInstalacionesElectricasProponerConceptosPost,
  useQuitarInstalacionElectricaApiV1InstalacionesElectricasDeZonaInstalacionIdDelete,
} from '@/api/generado/instalaciones-electricas/instalaciones-electricas';
import type { Espacio, InstalacionElectricaDeLaZona, InstalacionElectricaDeLaZonaCalculada, ZonaDeLosa } from '@/api/generado/modelo';
import { queryClient } from '@/app/queryClient';

import { NOMBRE_DEL_ESTADO_DE_PARTIDA } from './espacios';
import { ArtefactoDeLaSalida } from './salidas/ArtefactoDeLaSalida';
import { CircuitoDeLaSalida } from './salidas/Circuitos';
import { RecorridoAutotrazado } from './salidas/RecorridoAutotrazado';

function mensaje(err: unknown, defecto: string): string {
  return err instanceof Error ? err.message : defecto;
}

function num(n: number | null | undefined, dec = 2): string {
  return n === null || n === undefined || !Number.isFinite(n)
    ? '—'
    : n.toLocaleString('es-MX', { minimumFractionDigits: dec, maximumFractionDigits: dec });
}

export const NOMBRE_DEL_ELEMENTO_ELECTRICO: Record<string, string> = {
  'SAL-ELE': 'Salida eléctrica',
  'REC-DUC': 'Recorrido de ducto',
  'REC-CAB': 'Recorrido de cableado',
};

export function refrescarInstalacionesElectricas() {
  // Las salidas y sus arcos cambian los circuitos de la hoja y sus líneas.
  for (const parte of ['/trazos', '/circuitos']) void queryClient.invalidateQueries({ predicate: (q) => JSON.stringify(q.queryKey).includes(parte) });
  void queryClient.invalidateQueries({ predicate: (q) => JSON.stringify(q.queryKey).includes('zonas-de-losa') });
  void queryClient.invalidateQueries({ predicate: (q) => JSON.stringify(q.queryKey).includes('/espacios') });
  void queryClient.invalidateQueries({ predicate: (q) => JSON.stringify(q.queryKey).includes('/cuantificacion') });
}

interface Props {
  readonly zona: ZonaDeLosa;
  readonly puedeEditar: boolean;
  readonly puedeProponer?: boolean;
  readonly espacios?: readonly Espacio[];
  readonly onCambio: (aviso: string) => void;
  readonly onError: (mensaje: string) => void;
}

export function InstalacionesElectricasDeLaZona(p: Props) {
  const [abierta, setAbierta] = useState(false);
  return (
    <div className="zonas-losa__instalaciones" data-testid="instalaciones-electricas-de-la-zona" data-zona={p.zona.id}>
      <div className="row">
        <button type="button" className="btn btn--sm" aria-expanded={abierta} aria-label={`Instalación eléctrica de ${p.zona.nombre}`} onClick={() => setAbierta((v) => !v)}>
          {abierta ? 'Ocultar la instalación eléctrica' : 'Instalación eléctrica'}
        </button>
        <span className="text-mute text-xs">Salidas, ducto y cableado con exceso</span>
      </div>
      {abierta && <CuerpoDeLasInstalacionesElectricas {...p} />}
    </div>
  );
}

function CuerpoDeLasInstalacionesElectricas({ zona, puedeEditar, puedeProponer = false, espacios = [], onCambio, onError }: Props) {
  const consulta = useCalculoDeLasInstalacionesElectricasApiV1ZonasDeLosaZonaIdInstalacionesElectricasCalculoGet(zona.id, { query: { retry: false } });
  const lista = useInstalacionesElectricasDeLaZonaApiV1ZonasDeLosaZonaIdInstalacionesElectricasGet(zona.id);
  const proponer = useProponerConceptosDeLasInstalacionesElectricasApiV1ZonasDeLosaZonaIdInstalacionesElectricasProponerConceptosPost<ErrorApi>();
  const c = consulta.data;
  const filas = lista.data ?? [];

  async function proponerConceptos() {
    try {
      const r = await proponer.mutateAsync({ zonaId: zona.id });
      refrescarInstalacionesElectricas();
      onCambio(r.creadas.length > 0 ? 'Conceptos de ducto y cableado propuestos: los autoriza Control de obra.' : 'Los conceptos de ducto y cableado ya estaban propuestos.');
    } catch (err) {
      onError(mensaje(err, 'No se pudieron proponer los conceptos de ducto y cableado.'));
    }
  }

  return (
    <div className="zonas-losa__cuerpo" data-testid="cuerpo-de-las-instalaciones-electricas">
      {consulta.isLoading && <p className="text-mute text-xs">Calculando la instalación eléctrica…</p>}
      {consulta.isError && (
        <p className="text-xs" role="alert">
          {mensaje(consulta.error, 'No se pudo calcular la instalación eléctrica de la losa.')}
        </p>
      )}
      {c && c.instalaciones.length === 0 && (
        <p className="text-mute text-xs">La losa no tiene salidas ni recorridos. Elige un punto del plano (una salida) o una línea (un recorrido) y úsalos como instalación eléctrica.</p>
      )}
      {c && c.precedencias.length > 0 && (
        <div role="alert" className="text-xs" data-testid="precedencias-de-muro" aria-label="Precedencia de la instalación eléctrica en muro">
          <strong>La instalación eléctrica en muro va antes de la cadena de cerramiento (D-387/D-388):</strong>
          <ul>
            {c.precedencias.map((x) => (
              <li key={`${x.espacio_id ?? 'sin'}-${x.ranura}-${x.cadena}`} data-cadena={x.cadena} data-ranura={x.ranura}>
                {x.texto}
              </li>
            ))}
          </ul>
        </div>
      )}
      {c?.advertencias
        .filter((a) => !c.precedencias.some((x) => x.texto === a))
        .map((a) => (
          <p key={a} className="text-xs" role="alert">
            {a}
          </p>
        ))}
      {/* La fila arranca su formulario con lo guardado: hasta que la lista llega no se pinta (si no, guardar borraría las conexiones). */}
      {c &&
        lista.data &&
        c.instalaciones.map((e, i) => (
          <FilaDeLaInstalacionElectrica
            key={`${e.id}-${filas.some((f) => f.id === e.id) ? 'con' : 'sin'}`}
            e={e}
            fila={filas.find((f) => f.id === e.id)}
            todas={filas}
            numero={i + 1}
            planoId={zona.plano_id ?? ''}
            puedeEditar={puedeEditar}
            espacios={espacios}
            onCambio={onCambio}
            onError={onError}
          />
        ))}
      {c && c.instalaciones.length > 0 && (
        <>
          <p className="text-sm" data-testid="instalaciones-electricas-resumen">
            Total: {c.totales.salidas} salidas · {c.totales.recorridos} recorridos · ducto: medido {num(c.totales.ducto.medido_m)} m − lo que traen las salidas {num(c.totales.ducto.resta_m)} m =
            exceso {num(c.totales.ducto.exceso_m)} m · cable: medido {num(c.totales.cable.medido_m)} m − {num(c.totales.cable.resta_m)} m = exceso {num(c.totales.cable.exceso_m)} m
            {c.totales.conceptos.length > 0 && ' · '}
            {c.totales.conceptos.map((k) => `${k.concepto.clave} ${num(k.cantidad, 2)} ${k.unidad}`).join(' · ')}
          </p>
          {c.totales.conceptos.some((k) => k.concepto.provisional && (k.propuesta === null || k.propuesta === undefined)) && puedeProponer && (
            <button type="button" className="btn btn--sm" aria-label="Proponer los conceptos de ducto y cableado" disabled={proponer.isPending} onClick={() => void proponerConceptos()}>
              Proponer los conceptos nuevos de ducto y cableado (EJ-890…898)
            </button>
          )}
        </>
      )}
      {c && c.por_espacio.length > 0 && (
        <div className="mct__tabla-caja">
          <table className="table" aria-label="Lo que paga la instalación eléctrica de cada espacio">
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

function FilaDeLaInstalacionElectrica({
  e, fila, todas, numero, planoId, puedeEditar, espacios = [], onCambio, onError,
}: {
  readonly e: InstalacionElectricaDeLaZonaCalculada;
  readonly fila: InstalacionElectricaDeLaZona | undefined;
  readonly todas: readonly InstalacionElectricaDeLaZona[];
  readonly numero: number;
  readonly planoId: string;
  readonly puedeEditar: boolean;
  readonly espacios?: readonly Espacio[];
  readonly onCambio: (aviso: string) => void;
  readonly onError: (mensaje: string) => void;
}) {
  const cambiar = useCambiarInstalacionElectricaApiV1InstalacionesElectricasDeZonaInstalacionIdPut<ErrorApi>();
  const quitar = useQuitarInstalacionElectricaApiV1InstalacionesElectricasDeZonaInstalacionIdDelete<ErrorApi>();
  const ficha = useDefinicionDeLaInstalacionElectricaApiV1BibliotecaDeElementosInstalacionElectricaClaveGet(e.elemento_clave).data;
  const esSalida = e.elemento_clave === 'SAL-ELE';
  const esCable = e.elemento_clave === 'REC-CAB';
  const r = e.calculo;
  const [aparato, setAparato] = useState(fila?.aparato ?? '');
  const [variante, setVariante] = useState(fila?.variante ?? '');
  const [tipo, setTipo] = useState(fila?.tipo ?? '');
  const [ranura, setRanura] = useState(fila?.con_ranura ?? true);
  const [cableado, setCableado] = useState(fila?.con_cableado ?? true);
  const [mecanismo, setMecanismo] = useState(fila?.con_mecanismo ?? true);
  const [tipoDeDucto, setTipoDeDucto] = useState(fila?.tipo_de_ducto ?? '');
  const [diametro, setDiametro] = useState(fila?.diametro ?? '');
  const [calibre, setCalibre] = useState(fila?.calibre ?? '');
  const [conductores, setConductores] = useState(String(fila?.conductores ?? 2));
  const [subida, setSubida] = useState(String(fila?.subida_m ?? 0));
  const [conectadas, setConectadas] = useState<readonly string[]>(fila?.salidas_conectadas ?? []);
  const nombre = `${NOMBRE_DEL_ELEMENTO_ELECTRICO[e.elemento_clave] ?? e.elemento_clave} ${numero}`;
  const aparatoDeFicha = ficha?.aparatos.find((a) => a.clave === aparato);
  const tipoDeFicha = aparatoDeFicha?.tipos.find((t) => t.clave === (tipo || aparatoDeFicha.tipos[0]?.clave));
  const salidasPosibles = todas.filter((s) => s.elemento_clave === 'SAL-ELE');
  const diametros = ficha?.tipos_de_ducto.find((t) => t.clave === (tipoDeDucto || 'poliducto'))?.diametros ?? [];

  function datos(extra: { espacio_id?: string | null } = {}) {
    if (esSalida) {
      if (aparato === '') return null;
      return {
        elemento_clave: e.elemento_clave, trazo_id: e.trazo_id, aparato, ...(variante === '' ? {} : { variante }), ...(tipo === '' ? {} : { tipo }),
        con_ranura: ranura && aparatoDeFicha?.ranura !== null, con_cableado: cableado && tipoDeFicha?.cableado !== null, con_mecanismo: mecanismo && tipoDeFicha?.mecanismo !== null, ...extra,
      };
    }
    const s = Number(subida.trim().replace(',', '.'));
    if (!Number.isFinite(s) || s < 0 || s > 30) return null;
    const n = Number(conductores.trim());
    if (esCable && !(Number.isInteger(n) && n >= 1 && n <= 6)) return null;
    return {
      elemento_clave: e.elemento_clave, trazo_id: e.trazo_id,
      ...(esCable ? { ...(calibre === '' ? {} : { calibre }), conductores: n } : { ...(tipoDeDucto === '' ? {} : { tipo_de_ducto: tipoDeDucto }), ...(diametro === '' ? {} : { diametro }) }),
      subida_m: s, salidas_conectadas: [...conectadas], ...extra,
    };
  }

  async function guardar(extra: { espacio_id?: string | null } = {}, aviso = `${nombre} actualizada.`) {
    const d = datos(extra);
    if (d === null) {
      onError(esSalida ? 'Elige la salida eléctrica.' : esCable ? 'La subida va de 0 a 30 m y los conductores de 1 a 6.' : 'La subida va de 0 a 30 m.');
      return;
    }
    try {
      await cambiar.mutateAsync({ instalacionId: e.id, data: d as never });
      refrescarInstalacionesElectricas();
      onCambio(aviso);
    } catch (err) {
      onError(mensaje(err, 'No se pudo cambiar la instalación.'));
    }
  }

  async function quitarla() {
    try {
      await quitar.mutateAsync({ instalacionId: e.id });
      refrescarInstalacionesElectricas();
      onCambio(`${nombre} quitada de la losa.`);
    } catch (err) {
      onError(mensaje(err, 'No se pudo quitar la instalación.'));
    }
  }

  return (
    <div className="mct__bloque" data-instalacion-electrica-de-la-zona={e.id} data-elemento={e.elemento_clave} data-con-error={e.error ? 'si' : 'no'} aria-label={nombre}>
      <div className="row" style={{ gap: 6, flexWrap: 'wrap', alignItems: 'center' }}>
        <strong>{nombre}</strong>
        {e.longitud_m !== null && e.longitud_m !== undefined && <span className="badge badge--outline">línea del plano: {num(e.longitud_m)} m</span>}
        {r?.conceptos.map((k) => (
          <span key={`${k.parte}-${k.concepto.clave}`} className={k.concepto.provisional ? 'badge badge--warn' : 'badge badge--ok'} title={k.concepto.descripcion}>
            {k.concepto.clave}
            {k.concepto.provisional ? ` · ${k.propuesta ? (k.propuesta.estado === 'autorizada' ? 'autorizado' : 'propuesto, pendiente') : 'sin proponer'}` : ''}
          </span>
        ))}
      </div>
      <ArtefactoDeLaSalida artefacto={r?.artefacto} />
      {esSalida && planoId !== '' && <CircuitoDeLaSalida planoId={planoId} salidaId={e.id} puedeEditar={puedeEditar} onCambio={onCambio} onError={onError} />}
      {!esSalida && fila && fila.salidas_conectadas.length > 0 && (
        <RecorridoAutotrazado
          recorridoId={e.id}
          trazado={fila.trazado}
          nombre={nombre}
          enArco={!todas.some((s) => fila.salidas_conectadas.includes(s.id) && (s.aparato === 'acometida' || s.aparato === 'paneles_solares'))}
          puedeEditar={puedeEditar}
          onCambio={onCambio}
          onError={onError}
        />
      )}
      {e.error && (
        <p className="text-sm" role="alert" data-testid="instalacion-electrica-error">
          {e.error}
        </p>
      )}
      {r && r.forma === 'salida' && (
        <p className="text-sm" data-testid="salida-electrica-resumen">
          {r.aparato?.nombre} · {r.salida?.clave} · trae {num(r.tubo_incluido_m)} m de ducto y {num(r.cable_incluido_m)} m de cable ·{' '}
          {r.conceptos.map((k) => `${k.parte} ${k.concepto.clave} (${num(k.cantidad, 0)} ${k.unidad})`).join(' · ')}
        </p>
      )}
      {r && r.forma === 'recorrido' && (
        <p className="text-sm" data-testid="recorrido-electrico-resumen">
          Medido {num(r.medido_m)} m{esCable ? ` de conductor (${num(r.trayecto_m)} m × ${r.conductores ?? 1})` : ` (${num(r.largo_de_la_linea_m)} de la línea + ${num(r.subida_m)} de subida)`} − {esCable ? 'cable' : 'ducto'} de{' '}
          {r.restas?.length ?? 0} salidas conectadas {num(r.resta_m)} m = exceso {num(r.exceso_m)} ml {r.suma === false ? '(no suma)' : ''}
        </p>
      )}
      {r && r.forma === 'recorrido' && (r.restas?.length ?? 0) > 0 && (
        <ul className="text-xs text-mute" aria-label={`Lo que ya traen las salidas conectadas de ${nombre}`}>
          {r.restas?.map((x) => (
            <li key={x.salida_id}>
              {x.aparato} {x.concepto ?? ''}: −{num(x.tubo_m)} m
            </li>
          ))}
        </ul>
      )}
      <div className="row" style={{ gap: 8, flexWrap: 'wrap' }}>
        {esSalida ? (
          <>
            <label className="mct__campo">
              Salida
              <select className="input" aria-label={`Aparato de ${nombre}`} disabled={!puedeEditar} value={aparato} onChange={(x) => { setAparato(x.target.value); setVariante(''); setTipo(''); }}>
                {ficha?.aparatos.map((a) => (
                  <option key={a.clave} value={a.clave}>
                    {a.nombre}
                  </option>
                ))}
              </select>
            </label>
            {(aparatoDeFicha?.variantes.length ?? 0) > (fila ? 0 : 1) && (
              <label className="mct__campo">
                Ducto
                <select className="input" aria-label={`Variante de ${nombre}`} disabled={!puedeEditar} value={variante || (fila ? (aparatoDeFicha?.variantes[0]?.clave ?? '') : '')} onChange={(x) => setVariante(x.target.value)}>
                  {!fila && <option value="">La de tu presupuesto</option>}
                  {aparatoDeFicha?.variantes.map((v) => (
                    <option key={v.clave} value={v.clave}>
                      {v.clave} · {v.etiqueta}
                    </option>
                  ))}
                </select>
              </label>
            )}
            {(aparatoDeFicha?.tipos.length ?? 0) > 1 && (
              <label className="mct__campo">
                Tipo
                <select className="input" aria-label={`Tipo de ${nombre}`} disabled={!puedeEditar} value={tipo || aparatoDeFicha?.tipos[0]?.clave || ''} onChange={(x) => setTipo(x.target.value)}>
                  {aparatoDeFicha?.tipos.map((t) => (
                    <option key={t.clave} value={t.clave}>
                      {t.etiqueta}
                    </option>
                  ))}
                </select>
              </label>
            )}
            <label className="mct__campo">
              <span>
                <input type="checkbox" aria-label={`Ranura de ${nombre}`} disabled={!puedeEditar || aparatoDeFicha?.ranura === null} checked={ranura && aparatoDeFicha?.ranura !== null} onChange={(x) => setRanura(x.target.checked)} /> Ranura en muro
              </span>
            </label>
            <label className="mct__campo">
              <span>
                <input type="checkbox" aria-label={`Cableado de ${nombre}`} disabled={!puedeEditar || tipoDeFicha?.cableado === null} checked={cableado && tipoDeFicha?.cableado !== null} onChange={(x) => setCableado(x.target.checked)} /> Cableado
              </span>
            </label>
            <label className="mct__campo">
              <span>
                <input type="checkbox" aria-label={`Mecanismo de ${nombre}`} disabled={!puedeEditar || tipoDeFicha?.mecanismo === null} checked={mecanismo && tipoDeFicha?.mecanismo !== null} onChange={(x) => setMecanismo(x.target.checked)} /> Placa o luminaria
              </span>
            </label>
          </>
        ) : (
          <>
            {esCable ? (
              <>
                <label className="mct__campo">
                  Calibre
                  <select className="input" aria-label={`Calibre de ${nombre}`} disabled={!puedeEditar} value={calibre || r?.parametros.calibre || ''} onChange={(x) => setCalibre(x.target.value)}>
                    {ficha?.calibres.map((k) => (
                      <option key={k} value={k}>
                        {k}
                      </option>
                    ))}
                  </select>
                </label>
                <label className="mct__campo">
                  Conductores
                  <input className="input" inputMode="numeric" aria-label={`Conductores de ${nombre}`} disabled={!puedeEditar} value={conductores} onChange={(x) => setConductores(x.target.value)} />
                </label>
              </>
            ) : (
              <>
                <label className="mct__campo">
                  Tipo de ducto
                  <select className="input" aria-label={`Tipo de ducto de ${nombre}`} disabled={!puedeEditar} value={tipoDeDucto || r?.parametros.tipo_de_ducto || 'poliducto'} onChange={(x) => { setTipoDeDucto(x.target.value); setDiametro(''); }}>
                    <option value="poliducto">Poliducto reforzado</option>
                    <option value="poliflex">Poliflex</option>
                  </select>
                </label>
                <label className="mct__campo">
                  Diámetro (pulgadas)
                  <select className="input" aria-label={`Diámetro de ${nombre}`} disabled={!puedeEditar} value={diametro || r?.parametros.diametro || ''} onChange={(x) => setDiametro(x.target.value)}>
                    {diametros.map((d) => (
                      <option key={d} value={d}>
                        {d}″
                      </option>
                    ))}
                  </select>
                </label>
              </>
            )}
            <label className="mct__campo">
              Subida a Planta Alta (m)
              <input className="input" inputMode="decimal" aria-label={`Subida de ${nombre}`} disabled={!puedeEditar} value={subida} onChange={(x) => setSubida(x.target.value)} />
            </label>
            <fieldset className="mct__campo" aria-label={`Salidas que alimenta ${nombre}`}>
              <legend className="text-xs">Salidas que alimenta (su {esCable ? 'cable' : 'ducto'} se resta)</legend>
              {salidasPosibles.length === 0 && <span className="text-mute text-xs">No hay salidas eléctricas en la losa.</span>}
              {salidasPosibles.map((s) => (
                <label key={s.id} className="text-xs">
                  <input
                    type="checkbox"
                    aria-label={`Conectar ${s.aparato ?? 'salida'} ${s.id.slice(0, 4)} a ${nombre}`}
                    disabled={!puedeEditar}
                    checked={conectadas.includes(s.id)}
                    onChange={(x) => setConectadas((prev) => (x.target.checked ? [...prev, s.id] : prev.filter((i) => i !== s.id)))}
                  />{' '}
                  {s.aparato}
                </label>
              ))}
            </fieldset>
          </>
        )}
        <label className="mct__campo">
          Espacio
          <select
            className="input"
            aria-label={`Espacio de ${nombre}`}
            disabled={!puedeEditar || cambiar.isPending}
            value={e.espacio_id ?? ''}
            onChange={(x) => void guardar({ espacio_id: x.target.value || null }, x.target.value ? `${nombre} asignada a su espacio.` : `${nombre} sin espacio.`)}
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
          <button type="button" className="btn btn--sm" aria-label={`Guardar ${nombre}`} disabled={cambiar.isPending} onClick={() => void guardar()}>
            Guardar
          </button>
          <button type="button" className="btn btn--sm" aria-label={`Quitar ${nombre}`} disabled={quitar.isPending} onClick={() => void quitarla()}>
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
