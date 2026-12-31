/**
 * Las salidas y los recorridos de la instalación hidrosanitaria de una zona de losa, dentro del panel de zonas de la pestaña Trazos: hidráulica (SAL-HID, REC-HID) y sanitaria
 * (SAL-SAN, REC-SAN) por separado.
 *
 * - La **salida** es un punto del plano por aparato: toma del catálogo vigente su salida (IHD-01xxx / ISN-01xxx), su ranura en muro y su mueble, cada uno en la **partida** del árbol de
 *   su espacio (la etapa y el nivel los pone la partida). Su cálculo no depende de la escala.
 * - El **recorrido** es una línea del plano con diámetro; su largo sale de la línea y de la escala (medición derivada). **Solo cuenta el exceso** sobre el tubo que ya trae cada salida
 *   conectada: la tarjeta muestra la resta. Se paga con un concepto nuevo propuesto por ml (EJ-870…878); hasta que Control de obra lo autorice no se escribe en ninguna partida.
 * - Una salida se conecta a un solo recorrido. Un punto o una línea mide una sola instalación. Solo Control de obra edita. Se agregan desde el detalle de un punto o una línea del plano.
 *
 * No calcula nada: pinta lo que responde el servidor.
 */

import { useEffect, useState } from 'react';

import type { ErrorApi } from '@/api/cliente';
import {
  useCalculoDeLasInstalacionesApiV1ZonasDeLosaZonaIdInstalacionesHidrosanitariasCalculoGet,
  useCambiarInstalacionApiV1InstalacionesHidrosanitariasDeZonaInstalacionIdPut,
  useDefinicionDeLaInstalacionApiV1BibliotecaDeElementosInstalacionHidrosanitariaClaveGet,
  useInstalacionesDeLaZonaApiV1ZonasDeLosaZonaIdInstalacionesHidrosanitariasGet,
  useProponerConceptosDeLasInstalacionesApiV1ZonasDeLosaZonaIdInstalacionesHidrosanitariasProponerConceptosPost,
  useQuitarInstalacionApiV1InstalacionesHidrosanitariasDeZonaInstalacionIdDelete,
} from '@/api/generado/instalaciones-hidrosanitarias/instalaciones-hidrosanitarias';
import type { Espacio, InstalacionDeLaZona, InstalacionDeLaZonaCalculada, ZonaDeLosa } from '@/api/generado/modelo';
import { queryClient } from '@/app/queryClient';

import { NOMBRE_DEL_ESTADO_DE_PARTIDA } from './espacios';
import { ArtefactoDeLaSalida } from './salidas/ArtefactoDeLaSalida';
import { RecorridoAutotrazado } from './salidas/RecorridoAutotrazado';

function mensaje(err: unknown, defecto: string): string {
  return err instanceof Error ? err.message : defecto;
}

function num(n: number | null | undefined, dec = 2): string {
  return n === null || n === undefined || !Number.isFinite(n)
    ? '—'
    : n.toLocaleString('es-MX', { minimumFractionDigits: dec, maximumFractionDigits: dec });
}

export const NOMBRE_DEL_ELEMENTO_HIDROSANITARIO: Record<string, string> = {
  'SAL-HID': 'Salida hidráulica',
  'SAL-SAN': 'Salida sanitaria',
  'REC-HID': 'Recorrido hidráulico',
  'REC-SAN': 'Recorrido sanitario',
};

export function refrescarInstalaciones() {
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

export function InstalacionesHidrosanitariasDeLaZona(p: Props) {
  const [abierta, setAbierta] = useState(false);
  return (
    <div className="zonas-losa__instalaciones" data-testid="instalaciones-hidrosanitarias-de-la-zona" data-zona={p.zona.id}>
      <div className="row">
        <button type="button" className="btn btn--sm" aria-expanded={abierta} aria-label={`Instalación hidrosanitaria de ${p.zona.nombre}`} onClick={() => setAbierta((v) => !v)}>
          {abierta ? 'Ocultar la instalación hidrosanitaria' : 'Instalación hidrosanitaria'}
        </button>
        <span className="text-mute text-xs">Salidas por aparato y recorridos con exceso</span>
      </div>
      {abierta && <CuerpoDeLasInstalaciones {...p} />}
    </div>
  );
}

function CuerpoDeLasInstalaciones({ zona, puedeEditar, puedeProponer = false, espacios = [], onCambio, onError }: Props) {
  const consulta = useCalculoDeLasInstalacionesApiV1ZonasDeLosaZonaIdInstalacionesHidrosanitariasCalculoGet(zona.id, { query: { retry: false } });
  const lista = useInstalacionesDeLaZonaApiV1ZonasDeLosaZonaIdInstalacionesHidrosanitariasGet(zona.id);
  const proponer = useProponerConceptosDeLasInstalacionesApiV1ZonasDeLosaZonaIdInstalacionesHidrosanitariasProponerConceptosPost<ErrorApi>();
  const c = consulta.data;
  const filas = lista.data ?? [];

  async function proponerConceptos() {
    try {
      const r = await proponer.mutateAsync({ zonaId: zona.id });
      refrescarInstalaciones();
      onCambio(r.creadas.length > 0 ? 'Conceptos de tubería propuestos: los autoriza Control de obra.' : 'Los conceptos de tubería ya estaban propuestos.');
    } catch (err) {
      onError(mensaje(err, 'No se pudieron proponer los conceptos de tubería.'));
    }
  }

  return (
    <div className="zonas-losa__cuerpo" data-testid="cuerpo-de-las-instalaciones">
      {consulta.isLoading && <p className="text-mute text-xs">Calculando la instalación hidrosanitaria…</p>}
      {consulta.isError && (
        <p className="text-xs" role="alert">
          {mensaje(consulta.error, 'No se pudo calcular la instalación hidrosanitaria de la losa.')}
        </p>
      )}
      {c && c.instalaciones.length === 0 && (
        <p className="text-mute text-xs">La losa no tiene salidas ni recorridos. Elige un punto del plano (una salida) o una línea (un recorrido) y úsalos como instalación hidráulica o sanitaria.</p>
      )}
      {c?.advertencias.map((a) => (
        <p key={a} className="text-xs" role="alert">
          {a}
        </p>
      ))}
      {/* La fila arranca su formulario con lo guardado: hasta que la lista llega no se pinta (si no, guardar borraría las conexiones). */}
      {c && lista.data && c.instalaciones.map((e, i) => (
        <FilaDeLaInstalacion key={`${e.id}-${filas.some((f) => f.id === e.id) ? 'con' : 'sin'}`} e={e} fila={filas.find((f) => f.id === e.id)} todas={filas} numero={i + 1} puedeEditar={puedeEditar} espacios={espacios} onCambio={onCambio} onError={onError} />
      ))}
      {c && c.instalaciones.length > 0 && (
        <>
          <p className="text-sm" data-testid="instalaciones-resumen">
            Total: {c.totales.salidas} salidas · {c.totales.recorridos} recorridos · medido {num(c.totales.medido_m)} m − tubo de las salidas {num(c.totales.resta_m)} m = exceso{' '}
            {num(c.totales.exceso_m)} m
            {c.totales.conceptos.length > 0 && ' · '}
            {c.totales.conceptos.map((k) => `${k.concepto.clave} ${num(k.cantidad, 2)} ${k.unidad}`).join(' · ')}
          </p>
          {c.totales.conceptos.some((k) => k.concepto.provisional && (k.propuesta === null || k.propuesta === undefined)) && puedeProponer && (
            <button type="button" className="btn btn--sm" aria-label="Proponer los conceptos de tubería" disabled={proponer.isPending} onClick={() => void proponerConceptos()}>
              Proponer los conceptos nuevos de tubería
            </button>
          )}
        </>
      )}
      {c && c.por_espacio.length > 0 && (
        <div className="mct__tabla-caja">
          <table className="table" aria-label="Lo que paga la instalación de cada espacio">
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

function FilaDeLaInstalacion({
  e, fila, todas, numero, puedeEditar, espacios = [], onCambio, onError,
}: {
  readonly e: InstalacionDeLaZonaCalculada;
  readonly fila: InstalacionDeLaZona | undefined;
  readonly todas: readonly InstalacionDeLaZona[];
  readonly numero: number;
  readonly puedeEditar: boolean;
  readonly espacios?: readonly Espacio[];
  readonly onCambio: (aviso: string) => void;
  readonly onError: (mensaje: string) => void;
}) {
  const cambiar = useCambiarInstalacionApiV1InstalacionesHidrosanitariasDeZonaInstalacionIdPut<ErrorApi>();
  const quitar = useQuitarInstalacionApiV1InstalacionesHidrosanitariasDeZonaInstalacionIdDelete<ErrorApi>();
  const ficha = useDefinicionDeLaInstalacionApiV1BibliotecaDeElementosInstalacionHidrosanitariaClaveGet(e.elemento_clave).data;
  const esSalida = e.elemento_clave.startsWith('SAL-');
  const r = e.calculo;
  const [aparato, setAparato] = useState(fila?.aparato ?? '');
  const [variante, setVariante] = useState(fila?.variante ?? '');
  const [ranura, setRanura] = useState(fila?.con_ranura ?? true);
  const [mueble, setMueble] = useState(fila?.con_mueble ?? false);
  const [diametro, setDiametro] = useState(fila?.diametro ?? '');
  // El servidor cambia el diámetro de un recorrido automático cuando su salida cambia de tubo: el formulario lo sigue.
  useEffect(() => setDiametro(fila?.diametro ?? ''), [fila?.diametro]);
  const [agua, setAgua] = useState(fila?.servicio_de_agua ?? '');
  const [subida, setSubida] = useState(String(fila?.subida_m ?? 0));
  const [conectadas, setConectadas] = useState<readonly string[]>(fila?.salidas_conectadas ?? []);
  const nombre = `${NOMBRE_DEL_ELEMENTO_HIDROSANITARIO[e.elemento_clave] ?? e.elemento_clave} ${numero}`;
  const aparatoDeFicha = ficha?.aparatos.find((a) => a.clave === aparato);
  const salidasPosibles = todas.filter((s) => s.elemento_clave === `SAL-${e.elemento_clave.slice(4)}`);

  function datos(extra: { espacio_id?: string | null } = {}) {
    if (esSalida) {
      if (aparato === '') return null;
      return {
        elemento_clave: e.elemento_clave, trazo_id: e.trazo_id, aparato, ...(variante === '' ? {} : { variante }), con_ranura: ranura && aparatoDeFicha?.ranura !== null,
        con_mueble: mueble && aparatoDeFicha?.mueble !== null, ...extra,
      };
    }
    const s = Number(subida.trim().replace(',', '.'));
    if (!Number.isFinite(s) || s < 0 || s > 30) return null;
    return {
      elemento_clave: e.elemento_clave, trazo_id: e.trazo_id, ...(diametro === '' ? {} : { diametro }), ...(agua === '' ? {} : { servicio_de_agua: agua as 'fria' | 'caliente' }),
      subida_m: s, salidas_conectadas: [...conectadas], ...extra,
    };
  }

  async function guardar(extra: { espacio_id?: string | null } = {}, aviso = `${nombre} actualizada.`) {
    const d = datos(extra);
    if (d === null) {
      onError(esSalida ? 'Elige el aparato de la salida.' : 'La subida va de 0 a 30 m.');
      return;
    }
    try {
      await cambiar.mutateAsync({ instalacionId: e.id, data: d as never });
      refrescarInstalaciones();
      onCambio(aviso);
    } catch (err) {
      onError(mensaje(err, 'No se pudo cambiar la instalación.'));
    }
  }

  async function quitarla() {
    try {
      await quitar.mutateAsync({ instalacionId: e.id });
      refrescarInstalaciones();
      onCambio(`${nombre} quitada de la losa.`);
    } catch (err) {
      onError(mensaje(err, 'No se pudo quitar la instalación.'));
    }
  }

  return (
    <div className="mct__bloque" data-instalacion-de-la-zona={e.id} data-elemento={e.elemento_clave} data-con-error={e.error ? 'si' : 'no'} aria-label={nombre}>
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
      {!esSalida && fila && fila.salidas_conectadas.length > 0 && (
        <RecorridoAutotrazado recorridoId={e.id} trazado={fila.trazado} nombre={nombre} puedeEditar={puedeEditar} onCambio={onCambio} onError={onError} />
      )}
      {e.error && (
        <p className="text-sm" role="alert" data-testid="instalacion-error">
          {e.error}
        </p>
      )}
      {r && r.forma === 'salida' && (
        <p className="text-sm" data-testid="salida-resumen">
          {r.aparato?.nombre} · {r.salida?.clave} · trae {num(r.tubo_incluido_m)} m de tubo ·{' '}
          {r.conceptos.map((k) => `${k.parte} ${k.concepto.clave} (${num(k.cantidad, 0)} ${k.unidad})`).join(' · ')}
        </p>
      )}
      {r && r.forma === 'recorrido' && (
        <p className="text-sm" data-testid="recorrido-resumen">
          Medido {num(r.medido_m)} m ({num(r.largo_de_la_linea_m)} de la línea + {num(r.subida_m)} de subida) − tubo de {r.restas?.length ?? 0} salidas conectadas {num(r.resta_m)} m = exceso{' '}
          {num(r.exceso_m)} ml {r.suma === false ? '(no suma)' : ''}
        </p>
      )}
      {r && r.forma === 'recorrido' && (r.restas?.length ?? 0) > 0 && (
        <ul className="text-xs text-mute" aria-label={`Tubo que ya traen las salidas conectadas de ${nombre}`}>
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
              Aparato
              <select className="input" aria-label={`Aparato de ${nombre}`} disabled={!puedeEditar} value={aparato} onChange={(x) => { setAparato(x.target.value); setVariante(''); }}>
                {ficha?.aparatos.map((a) => (
                  <option key={a.clave} value={a.clave}>
                    {a.nombre}
                  </option>
                ))}
              </select>
            </label>
            {(aparatoDeFicha?.variantes.length ?? 0) > (fila ? 0 : 1) && (
              <label className="mct__campo">
                Variante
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
            <label className="mct__campo">
              <span>
                <input type="checkbox" aria-label={`Ranura de ${nombre}`} disabled={!puedeEditar || aparatoDeFicha?.ranura === null} checked={ranura && aparatoDeFicha?.ranura !== null} onChange={(x) => setRanura(x.target.checked)} /> Ranura y conexión en muro
              </span>
            </label>
            <label className="mct__campo">
              <span>
                <input type="checkbox" aria-label={`Mueble de ${nombre}`} disabled={!puedeEditar || aparatoDeFicha?.mueble === null} checked={mueble && aparatoDeFicha?.mueble !== null} onChange={(x) => setMueble(x.target.checked)} /> Mueble
              </span>
            </label>
          </>
        ) : (
          <>
            <label className="mct__campo">
              Diámetro (pulgadas)
              <select className="input" aria-label={`Diámetro de ${nombre}`} disabled={!puedeEditar} value={diametro || r?.parametros.diametro || ''} onChange={(x) => setDiametro(x.target.value)}>
                {ficha?.diametros.map((d) => (
                  <option key={d} value={d}>
                    {d}″
                  </option>
                ))}
              </select>
            </label>
            {e.elemento_clave === 'REC-HID' && (
              <label className="mct__campo">
                Servicio
                <select className="input" aria-label={`Servicio de ${nombre}`} disabled={!puedeEditar} value={agua} onChange={(x) => setAgua(x.target.value)}>
                  <option value="">Sin indicar</option>
                  <option value="fria">Agua fría</option>
                  <option value="caliente">Agua caliente</option>
                </select>
              </label>
            )}
            <label className="mct__campo">
              Subida a Planta Alta (m)
              <input className="input" inputMode="decimal" aria-label={`Subida de ${nombre}`} disabled={!puedeEditar} value={subida} onChange={(x) => setSubida(x.target.value)} />
            </label>
            <fieldset className="mct__campo" aria-label={`Salidas que alimenta ${nombre}`}>
              <legend className="text-xs">Salidas que alimenta (su tubo se resta)</legend>
              {salidasPosibles.length === 0 && <span className="text-mute text-xs">No hay salidas de esta instalación en la losa.</span>}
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
