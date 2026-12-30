/**
 * El editor del artefacto general: su ficha, lo que lleva (cada elemento es un concepto) y cómo cae en el presupuesto de la obra.
 *
 * Costos y Control de obra editan; solo Control de obra valida y fija la clave. El precio, la partida y el importe son del servidor y valen para lo
 * guardado: un elemento nuevo los enseña al guardar.
 */

import { useQueryClient } from '@tanstack/react-query';
import { Fragment, useEffect, useRef, useState } from 'react';

import type { ErrorApi } from '@/api/cliente';
import {
  useBorrarArtefactoApiV1ArtefactosArtefactoIdDelete,
  useCambiarArtefactoApiV1ArtefactosArtefactoIdPut,
  useCostosDeLosArtefactosApiV1ArtefactosCostosGet,
  useCrearArtefactoApiV1ArtefactosPost,
  useRevisarArtefactoApiV1ArtefactosArtefactoIdRevisionGet,
  useValidarArtefactoApiV1ArtefactosArtefactoIdValidacionPost,
  useVerArtefactoApiV1ArtefactosArtefactoIdGet,
  useVersionesDelArtefactoApiV1ArtefactosArtefactoIdVersionesGet,
} from '@/api/generado/artefactos/artefactos';
import {
  useListarFamiliasApiV1ArtefactoCatalogosFamiliasGet,
  useListarUnidadesApiV1ArtefactoCatalogosUnidadesGet,
} from '@/api/generado/catalogos-de-artefacto/catalogos-de-artefacto';
import type { CostoDeArtefacto } from '@/api/generado/modelo';
import { useSesion } from '@/app/sesion';
import { ErrorBanner } from '@/lib/ErrorBanner';
import { fmtMXN, fmtNum } from '@/lib/formato';

import { ElegirConceptoDelElemento } from './ElegirConceptoDelElemento';
import {
  type Borrador,
  BORRADOR_VACIO,
  borradorDe,
  claveDeTipo,
  type ConceptoDelBorrador,
  conForma,
  costoDelElemento,
  type ElementoDelBorrador,
  faltaParaGuardar,
  type Forma,
  GENERAL,
  GENERAL_NUEVO,
  idDelGeneral,
  NOMBRE_DE_LA_FORMA,
  NOMBRE_DE_LA_REGLA,
  peticionDe,
  type Regla,
  REGLAS_DE_LA_FORMA,
  cadaQue,
  contraElPresupuesto,
  loQueNoEsNormal,
  nombreDeElemento,
} from './reglas';

interface Props {
  /** `general:<id>` o `general:nuevo`. */
  readonly seleccion: string;
  readonly obraId: string;
  readonly onElegir: (seleccion: string | null) => void;
}

/** Lo que se invalida al escribir un artefacto: sus listas, sus costos y lo medido de la obra. */
export const ES_DE_ARTEFACTOS = (llave: readonly unknown[]): boolean => /artefactos|cuantificacion|donde-cuenta/.test(JSON.stringify(llave));

export function EditorDeArtefacto({ seleccion, obraId, onElegir }: Props) {
  const nuevo = seleccion === GENERAL_NUEVO;
  const id = nuevo ? '' : idDelGeneral(seleccion);
  const { sesion } = useSesion();
  const puedeEditar = sesion?.rol === 'control_obra' || sesion?.rol === 'costos';
  const esControl = sesion?.rol === 'control_obra';
  const qc = useQueryClient();
  const consulta = useVerArtefactoApiV1ArtefactosArtefactoIdGet(id, { query: { enabled: !nuevo } });
  const costos = useCostosDeLosArtefactosApiV1ArtefactosCostosGet({ obra_id: obraId || null });
  const versiones = useVersionesDelArtefactoApiV1ArtefactosArtefactoIdVersionesGet(id, { query: { enabled: !nuevo } });
  const revision = useRevisarArtefactoApiV1ArtefactosArtefactoIdRevisionGet(id, { query: { enabled: !nuevo } });
  const unidades = useListarUnidadesApiV1ArtefactoCatalogosUnidadesGet();
  const familias = useListarFamiliasApiV1ArtefactoCatalogosFamiliasGet();
  const crear = useCrearArtefactoApiV1ArtefactosPost<ErrorApi>();
  const cambiar = useCambiarArtefactoApiV1ArtefactosArtefactoIdPut<ErrorApi>();
  const validar = useValidarArtefactoApiV1ArtefactosArtefactoIdValidacionPost<ErrorApi>();
  const borrar = useBorrarArtefactoApiV1ArtefactosArtefactoIdDelete<ErrorApi>();
  const artefacto = nuevo ? undefined : consulta.data;

  const [borrador, setBorrador] = useState<Borrador>(BORRADOR_VACIO);
  const [sinGuardar, setSinGuardar] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [aviso, setAviso] = useState<string | null>(null);
  /** El elemento al que se le busca concepto: `null` es uno nuevo. */
  const [buscando, setBuscando] = useState<{ readonly llave: string | null } | null>(null);
  const [tipoNuevo, setTipoNuevo] = useState('');
  /** Los elementos con «Más» abierto. */
  const [abiertos, setAbiertos] = useState<ReadonlySet<string>>(new Set());
  const contador = useRef(0);
  const cargado = useRef<string | null>(null);

  useEffect(() => {
    if (nuevo) {
      if (cargado.current !== GENERAL_NUEVO) {
        cargado.current = GENERAL_NUEVO;
        setBorrador(BORRADOR_VACIO);
        setSinGuardar(false);
      }
      return;
    }
    if (artefacto && (cargado.current !== artefacto.id || !sinGuardar)) {
      cargado.current = artefacto.id;
      setBorrador(borradorDe(artefacto));
      setSinGuardar(false);
    }
  }, [artefacto, nuevo, sinGuardar]);
  useEffect(() => {
    setError(null);
    setAviso(null);
    setSinGuardar(false);
  }, [seleccion]);

  if (!nuevo && consulta.isError) return <ErrorBanner mensaje="No se pudo cargar el artefacto." />;
  if (!nuevo && !artefacto) return <p className="text-mute text-sm artefacto-general">Cargando el artefacto…</p>;

  const costo: CostoDeArtefacto | undefined = (costos.data ?? []).find((c) => c.artefacto_id === id);
  const poner = (cambios: Partial<Borrador>) => {
    setBorrador((b) => ({ ...b, ...cambios }));
    setSinGuardar(true);
    setAviso(null);
  };
  const ponerElemento = (llave: string, cambios: Partial<ElementoDelBorrador>) =>
    poner({ elementos: borrador.elementos.map((e) => (e.llave === llave ? { ...e, ...cambios } : e)) });
  const mover = (i: number, paso: -1 | 1) => {
    const lista = [...borrador.elementos];
    const [e] = lista.splice(i, 1);
    lista.splice(i + paso, 0, e as ElementoDelBorrador);
    poner({ elementos: lista });
  };

  function alElegirConcepto(c: ConceptoDelBorrador) {
    const llave = buscando?.llave ?? null;
    setBuscando(null);
    if (llave === null) {
      contador.current += 1;
      poner({
        elementos: [
          ...borrador.elementos,
          {
            uid: '',
            llave: `nuevo-${contador.current}`,
            nombre: nombreDeElemento(c.descripcion),
            regla: 'por_pieza',
            cantidad: '1',
            cada_m: '',
            con_extremos: false,
            lugar: 'su_nivel',
            va: true,
            tipos: null,
            servicio: null,
            lados: null,
            cara: null,
            conceptos: [c],
          },
        ],
      });
      return;
    }
    const elemento = borrador.elementos.find((e) => e.llave === llave);
    if (elemento && !elemento.conceptos.some((x) => x.concepto_id === c.concepto_id)) ponerElemento(llave, { conceptos: [...elemento.conceptos, c] });
  }

  async function guardar() {
    setError(null);
    const falta = faltaParaGuardar(borrador);
    if (falta) {
      setError(falta);
      return;
    }
    try {
      const data = peticionDe(borrador);
      const r = nuevo ? await crear.mutateAsync({ data }) : await cambiar.mutateAsync({ artefactoId: id, data });
      cargado.current = null;
      setSinGuardar(false);
      await qc.invalidateQueries({ predicate: (q) => ES_DE_ARTEFACTOS(q.queryKey) });
      setAviso(r.version_nueva ? `Se guardó como versión ${r.version}, por validar. Lo ya puesto en los planos conserva la anterior.` : 'Guardado.');
      if (r.id !== id) onElegir(`${GENERAL}${r.id}`);
    } catch (e) {
      setError(e instanceof Error ? e.message : 'No se pudo guardar.');
    }
  }

  async function hacerValido() {
    setError(null);
    try {
      const avisos = revision.data?.avisos ?? [];
      if (avisos.length > 0 && !window.confirm(`Antes de validar:\n${avisos.join('\n')}\n\n¿Validar de todos modos?`)) return;
      await validar.mutateAsync({ artefactoId: id, data: { aceptar_avisos: true } });
      await qc.invalidateQueries({ predicate: (q) => ES_DE_ARTEFACTOS(q.queryKey) });
    } catch (e) {
      setError(e instanceof Error ? e.message : 'No se pudo validar.');
    }
  }

  async function eliminar() {
    if (!window.confirm(`¿Borrar «${borrador.nombre}»?`)) return;
    try {
      await borrar.mutateAsync({ artefactoId: id });
      await qc.invalidateQueries({ predicate: (q) => ES_DE_ARTEFACTOS(q.queryKey) && !JSON.stringify(q.queryKey).includes(id) });
      onElegir(null);
    } catch (e) {
      setError(e instanceof Error ? e.message : 'No se pudo borrar.');
    }
  }

  const bloqueos = revision.data?.bloqueos ?? [];
  const reglas = REGLAS_DE_LA_FORMA[borrador.forma];
  const ponerCubre = (e: ElementoDelBorrador, conceptoId: string, cubre: string) =>
    ponerElemento(e.llave, { conceptos: e.conceptos.map((k) => (k.concepto_id === conceptoId ? { ...k, cubre_m: cubre } : k)) });
  const ocupado = crear.isPending || cambiar.isPending || validar.isPending;
  const comparado = obraId ? contraElPresupuesto(costo?.elementos ?? []) : null;
  const alternar = (llave: string) =>
    setAbiertos((a) => {
      const b = new Set(a);
      if (!b.delete(llave)) b.add(llave);
      return b;
    });

  return (
    <div className="artefacto-general" data-testid="editor-de-artefacto">
      <fieldset disabled={!puedeEditar} className="artefacto-general__ficha">
        <label className="artefacto-general__nombre">
          Nombre
          <input className="input" value={borrador.nombre} maxLength={80} onChange={(e) => poner({ nombre: e.target.value })} />
        </label>
        <label>
          Se traza con
          <select className="select"
            value={borrador.forma}
            disabled={(artefacto?.colocados ?? 0) > 0}
            onChange={(e) => {
              setBorrador((b) => conForma(b, e.target.value as Forma));
              setSinGuardar(true);
            }}
          >
            {(Object.keys(NOMBRE_DE_LA_FORMA) as Forma[]).map((f) => (
              <option key={f} value={f}>
                {NOMBRE_DE_LA_FORMA[f]}
              </option>
            ))}
          </select>
        </label>
        <label>
          Familia
          <select className="select" value={borrador.familia_id} onChange={(e) => poner({ familia_id: e.target.value })}>
            <option value="">Sin familia</option>
            {(familias.data ?? []).map((f) => (
              <option key={f.id} value={f.id}>
                {f.nombre}
              </option>
            ))}
          </select>
        </label>
        <label>
          Unidad
          <select className="select" value={borrador.unidad_id} onChange={(e) => poner({ unidad_id: e.target.value })}>
            <option value="">Sin unidad</option>
            {(unidades.data ?? []).map((u) => (
              <option key={u.id} value={u.id}>
                {u.clave}
              </option>
            ))}
          </select>
        </label>
        <label>
          Su rama del presupuesto
          <input className="input" value={borrador.rama} maxLength={160} placeholder="La de cada lugar" onChange={(e) => poner({ rama: e.target.value })} />
        </label>
        <label>
          Símbolo en el plano
          <input className="input" value={borrador.simbolo} maxLength={6} onChange={(e) => poner({ simbolo: e.target.value })} />
        </label>
        {esControl ? (
          <label>
            Clave
            <input className="input" value={borrador.clave} maxLength={40} onChange={(e) => poner({ clave: e.target.value })} />
          </label>
        ) : (
          <label>
            Clave propuesta
            <input className="input" value={borrador.clave_propuesta} maxLength={40} onChange={(e) => poner({ clave_propuesta: e.target.value })} />
          </label>
        )}
      </fieldset>

      <div className="artefacto-general__estado">
        {artefacto ? (
          <>
            <span className="badge badge--outline">Versión {artefacto.version}</span>
            <span className={artefacto.validacion === 'validada' ? 'badge badge--ok' : 'badge badge--warn'}>
              {artefacto.validacion === 'validada' ? 'Validado' : 'Por validar'}
            </span>
            {!artefacto.clave && <span className="badge badge--warn">Sin clave</span>}
            <span className="text-mute text-xs">{artefacto.colocados === 1 ? '1 puesto en planos' : `${artefacto.colocados} puestos en planos`}</span>
          </>
        ) : (
          <span className="badge badge--outline">Nuevo</span>
        )}
        {puedeEditar && (
          <button type="button" className="btn btn--primary" disabled={ocupado || (!sinGuardar && !nuevo)} onClick={() => void guardar()}>
            Guardar
          </button>
        )}
        {esControl && artefacto && artefacto.validacion !== 'validada' && (
          <button type="button" className="btn" disabled={ocupado || sinGuardar || bloqueos.length > 0} onClick={() => void hacerValido()}>
            Validar como Control de obra
          </button>
        )}
        {puedeEditar && artefacto && artefacto.colocados === 0 && (
          <button type="button" className="btn btn--ghost" onClick={() => void eliminar()}>
            Borrar
          </button>
        )}
      </div>
      {artefacto?.autorizacion.aviso && <p className="text-xs">{artefacto.autorizacion.aviso}</p>}
      {artefacto && artefacto.validacion !== 'validada' && bloqueos.length > 0 && (
        <ul className="artefacto-general__avisos" aria-label="Qué falta para validar">
          {bloqueos.map((b) => (
            <li key={b}>{b}</li>
          ))}
        </ul>
      )}
      {error && <ErrorBanner mensaje={error} />}
      {aviso && (
        <p className="text-sm" role="status">
          {aviso}
        </p>
      )}

      <section aria-label="Lo que lleva" className="artefacto-general__lleva">
        <h3>Lo que lleva</h3>
        {borrador.elementos.length === 0 ? (
          <p className="text-mute text-sm">Todavía no lleva nada.</p>
        ) : (
          <table className="table artefacto-general__tabla">
            <thead>
              <tr>
                <th>Elemento</th>
                <th>Cuánto</th>
                <th className="is-num">Precio</th>
                <th className="is-num">Importe</th>
              </tr>
            </thead>
            <tbody>
              {borrador.elementos.map((e, i) => {
                const c = costoDelElemento(costo?.elementos ?? [], e.uid);
                const unidad = e.conceptos[0]?.unidad ?? '';
                const abierto = abiertos.has(e.llave);
                return (
                  <Fragment key={e.llave}>
                    <tr data-testid="elemento-del-artefacto" data-clave={e.conceptos[0]?.clave} className={abierto ? 'is-abierto' : undefined}>
                      <td className="artefacto-general__que">
                        <input
                          className="input"
                          aria-label={`Nombre del elemento ${i + 1}`}
                          value={e.nombre}
                          maxLength={80}
                          disabled={!puedeEditar}
                          onChange={(x) => ponerElemento(e.llave, { nombre: x.target.value })}
                        />
                        <span className="artefacto-general__detalle">
                          <span className="mono text-xs text-mute" title={e.conceptos.map((k) => k.descripcion).join(' / ')}>
                            {e.conceptos[0]?.clave}
                          </span>
                          {loQueNoEsNormal(e, borrador.tipos).map((t) => (
                            <span key={t} className="badge badge--info">
                              {t}
                            </span>
                          ))}
                          <button type="button" className="btn btn--ghost btn--sm" aria-expanded={abierto} aria-label={`Más de ${e.nombre}`} onClick={() => alternar(e.llave)}>
                            {abierto ? 'Menos' : 'Más'}
                          </button>
                          {puedeEditar && (
                            <button
                              type="button"
                              className="btn btn--ghost btn--sm"
                              aria-label={`Quitar ${e.nombre}`}
                              onClick={() => poner({ elementos: borrador.elementos.filter((x) => x.llave !== e.llave) })}
                            >
                              Quitar
                            </button>
                          )}
                        </span>
                      </td>
                      <td data-l="Cuánto">
                        <fieldset className="artefacto-general__cuanto" disabled={!puedeEditar}>
                          <input
                            className="input artefacto-general__numero"
                            type="number"
                            min="0"
                            step="any"
                            inputMode="decimal"
                            aria-label={`Cuánto de ${e.nombre}`}
                            value={e.cantidad}
                            onChange={(x) => ponerElemento(e.llave, { cantidad: x.target.value })}
                          />
                          <span>{unidad}</span>
                          {reglas.length > 1 ? (
                            <select
                              className="select artefacto-general__regla"
                              aria-label={`Cómo se cuenta ${e.nombre}`}
                              value={e.regla}
                              onChange={(x) => {
                                const regla = x.target.value as Regla;
                                // De «la que cubra el largo» se cuenta una por línea: la cantidad es un entero.
                                ponerElemento(e.llave, regla === 'por_largo' ? { regla, cantidad: '1' } : { regla });
                              }}
                            >
                              {reglas.map((r) => (
                                <option key={r} value={r}>
                                  {NOMBRE_DE_LA_REGLA[r]}
                                </option>
                              ))}
                            </select>
                          ) : (
                            <span className="text-mute text-xs">{NOMBRE_DE_LA_REGLA[e.regla]}</span>
                          )}
                          {e.regla === 'uno_cada' && (
                            <>
                              <input
                                className="input artefacto-general__numero"
                                type="number"
                                min="0"
                                step="any"
                                aria-label={`Cada cuántos metros va ${e.nombre}`}
                                value={e.cada_m}
                                onChange={(x) => ponerElemento(e.llave, { cada_m: x.target.value })}
                              />
                              <span>m</span>
                            </>
                          )}
                        </fieldset>
                      </td>
                      <td className="is-num" data-l="Precio">
                        {c?.precio != null ? fmtMXN(c.precio) : <span className="text-mute text-xs">{e.uid === '' || sinGuardar ? 'Al guardar' : 'Sin precio'}</span>}
                      </td>
                      <td className="is-num" data-l="Importe">
                        <strong>{c?.importe != null ? fmtMXN(c.importe) : '—'}</strong>
                      </td>
                    </tr>
                    {e.regla === 'por_largo' && (
                      <tr className="artefacto-general__mas" data-testid="cubre-del-elemento">
                        <td colSpan={4}>
                          <fieldset disabled={!puedeEditar}>
                            <span className="artefacto-general__linea">
                              {e.conceptos.map((k) => (
                                <label key={k.concepto_id} className="artefacto-general__cubre" title={k.descripcion}>
                                  <span className="mono">{k.clave}</span> cubre
                                  <input
                                    className="input artefacto-general__numero"
                                    type="number"
                                    min="0"
                                    step="any"
                                    inputMode="decimal"
                                    aria-label={`Metros que cubre ${k.clave}`}
                                    value={k.cubre_m ?? ''}
                                    onChange={(x) => ponerCubre(e, k.concepto_id, x.target.value)}
                                  />
                                  m
                                </label>
                              ))}
                            </span>
                            <label className="artefacto-general__casilla">
                              <input type="checkbox" checked={e.recibe_recorridos === true} onChange={(x) => ponerElemento(e.llave, { recibe_recorridos: x.target.checked })} />
                              Los recorridos de las salidas llegan a esta línea
                            </label>
                          </fieldset>
                        </td>
                      </tr>
                    )}
                    {abierto && (
                      <tr className="artefacto-general__mas" data-testid="mas-del-elemento">
                        <td colSpan={4}>
                          <fieldset disabled={!puedeEditar}>
                            <span className="artefacto-general__linea">
                              Equivalentes:
                              {e.conceptos.map((k, n) => (
                                <span key={k.concepto_id} className="artefacto-general__clave" title={k.descripcion}>
                                  <span className="mono">{k.clave}</span>
                                  {n > 0 && puedeEditar && (
                                    <button
                                      type="button"
                                      className="btn btn--ghost btn--sm"
                                      aria-label={`Quitar el equivalente ${k.clave}`}
                                      onClick={() => ponerElemento(e.llave, { conceptos: e.conceptos.filter((y) => y.concepto_id !== k.concepto_id) })}
                                    >
                                      ×
                                    </button>
                                  )}
                                </span>
                              ))}
                              {puedeEditar && (
                                <button type="button" className="btn btn--sm" onClick={() => setBuscando({ llave: e.llave })}>
                                  Agregar equivalente
                                </button>
                              )}
                            </span>
                            {borrador.forma === 'vano' && (
                              <span className="artefacto-general__linea">
                                <label>
                                  Cara
                                  <select
                                    className="select"
                                    aria-label={`Cara de ${e.nombre}`}
                                    value={e.cara ?? ''}
                                    onChange={(x) => ponerElemento(e.llave, { cara: x.target.value === 'interior' || x.target.value === 'fachada' ? x.target.value : null })}
                                  >
                                    <option value="">Cualquiera</option>
                                    <option value="interior">Interior</option>
                                    <option value="fachada">Fachada</option>
                                  </select>
                                </label>
                                {e.regla === 'por_metro_de_perimetro' && (
                                  <label>
                                    Lados
                                    <select
                                      className="select"
                                      aria-label={`Lados de ${e.nombre}`}
                                      value={e.lados ?? ''}
                                      onChange={(x) => ponerElemento(e.llave, { lados: x.target.value === '3' ? 3 : x.target.value === '4' ? 4 : null })}
                                    >
                                      <option value="">Los del vano</option>
                                      <option value="3">3</option>
                                      <option value="4">4</option>
                                    </select>
                                  </label>
                                )}
                              </span>
                            )}
                            <span className="artefacto-general__linea">
                              <label className="artefacto-general__casilla">
                                <input
                                  type="checkbox"
                                  checked={e.lugar === 'donde_arranca'}
                                  onChange={(x) => ponerElemento(e.llave, { lugar: x.target.checked ? 'donde_arranca' : 'su_nivel' })}
                                />
                                Va en la losa donde se para
                              </label>
                              <label className="artefacto-general__casilla">
                                <input type="checkbox" checked={e.va} onChange={(x) => ponerElemento(e.llave, { va: x.target.checked })} />
                                Viene puesto
                              </label>
                              {e.regla === 'uno_cada' && borrador.forma === 'linea' && (
                                <label className="artefacto-general__casilla">
                                  <input type="checkbox" checked={e.con_extremos} onChange={(x) => ponerElemento(e.llave, { con_extremos: x.target.checked })} />
                                  Con los extremos
                                </label>
                              )}
                              {borrador.tipos.map((t) => (
                                <label key={t.clave} className="artefacto-general__casilla">
                                  <input
                                    type="checkbox"
                                    checked={e.tipos === null || e.tipos.includes(t.clave)}
                                    onChange={(x) => {
                                      const actuales = e.tipos ?? borrador.tipos.map((y) => y.clave);
                                      const siguientes = x.target.checked ? [...actuales, t.clave] : actuales.filter((y) => y !== t.clave);
                                      ponerElemento(e.llave, { tipos: siguientes.length === borrador.tipos.length ? null : siguientes });
                                    }}
                                  />
                                  En «{t.nombre}»
                                </label>
                              ))}
                              {puedeEditar && (
                                <>
                                  <button type="button" className="btn btn--sm" aria-label={`Subir ${e.nombre}`} disabled={i === 0} onClick={() => mover(i, -1)}>
                                    ↑
                                  </button>
                                  <button type="button" className="btn btn--sm" aria-label={`Bajar ${e.nombre}`} disabled={i === borrador.elementos.length - 1} onClick={() => mover(i, 1)}>
                                    ↓
                                  </button>
                                </>
                              )}
                            </span>
                          </fieldset>
                        </td>
                      </tr>
                    )}
                  </Fragment>
                );
              })}
            </tbody>
          </table>
        )}
        {puedeEditar && (
          <button type="button" className="btn" onClick={() => setBuscando({ llave: null })}>
            Agregar elemento…
          </button>
        )}
        {costo &&
          // Una puerta o ventana que distingue caras no cuesta lo mismo por dentro que en fachada: se dice de las dos, con cada tipo.
          ((costo.muestras?.length ?? 0) > 0 ? costo.muestras! : [{ ...costo, tipo: null }]).map((m) => (
            <p key={`${m.tipo}|${m.por}`} className="artefacto-general__total" data-testid="total-del-artefacto">
              <span>
                {m.tipo !== null && `${borrador.tipos.find((t) => t.clave === m.tipo)?.nombre ?? m.tipo} · `}
                {cadaQue(m.por)}
              </span>
              {!m.completo && <span className="badge badge--warn">Incompleto</span>}
              <strong>{m.costo === null ? 'Sin precio' : fmtMXN(m.costo)}</strong>
            </p>
          ))}
        <fieldset className="artefacto-general__tipos" disabled={!puedeEditar}>
          <span className="text-xs text-mute">Tipos (opcional)</span>
          {borrador.tipos.map((t) => (
            <button
              key={t.clave}
              type="button"
              className="chip"
              aria-label={`Quitar el tipo ${t.nombre}`}
              onClick={() => poner({ tipos: borrador.tipos.filter((x) => x.clave !== t.clave) })}
            >
              {t.nombre} ×
            </button>
          ))}
          <input className="input artefacto-general__tipo" aria-label="Nombre del tipo nuevo" value={tipoNuevo} maxLength={60} onChange={(e) => setTipoNuevo(e.target.value)} />
          <button
            type="button"
            className="btn btn--sm"
            disabled={claveDeTipo(tipoNuevo) === '' || borrador.tipos.some((t) => t.clave === claveDeTipo(tipoNuevo))}
            onClick={() => {
              poner({ tipos: [...borrador.tipos, { clave: claveDeTipo(tipoNuevo), nombre: tipoNuevo.trim() }] });
              setTipoNuevo('');
            }}
          >
            Agregar tipo
          </button>
        </fieldset>
      </section>

      <section aria-label="Así cae en tu presupuesto" className="artefacto-general__cae">
        <div className="artefacto-general__titulo">
          <h3>Así cae en tu presupuesto</h3>
          {comparado && (
            <span className="text-sm" data-testid="contra-el-presupuesto">
              {comparado.igual
                ? `Igual que tu presupuesto: ${fmtMXN(comparado.presupuesto)}`
                : `Tu presupuesto trae ${fmtMXN(comparado.presupuesto)} en estas partidas: ${
                    comparado.diferencia === 0 ? 'hay conceptos que no caen en él' : `${fmtMXN(Math.abs(comparado.diferencia))} ${comparado.diferencia > 0 ? 'de más' : 'de menos'}`
                  }`}
            </span>
          )}
        </div>
        {sinGuardar && <p className="text-mute text-xs">Es lo guardado: guarda para verlo con los cambios.</p>}
        {!costo || costo.elementos.length === 0 ? (
          <p className="text-mute text-sm">{nuevo ? 'Guarda el artefacto para ver dónde cae.' : 'Sin conceptos todavía.'}</p>
        ) : (
          <table className="table artefacto-general__tabla">
            <thead>
              <tr>
                <th>Concepto</th>
                <th>Partida</th>
                <th className="is-num">Cantidad</th>
                <th className="is-num">Importe</th>
              </tr>
            </thead>
            <tbody>
              {costo.elementos.map((e) => (
                <tr key={`${e.uid}-${e.concepto_id}`} data-testid="cae-en" data-clave={e.clave}>
                  <td>
                    <span className="mono">{e.clave}</span>
                    <span className="artefacto-general__desc text-xs text-mute" title={e.descripcion}>
                      {e.descripcion}
                      {e.va ? '' : ' · no viene puesto'}
                    </span>
                  </td>
                  <td data-l="Partida" className="text-xs">
                    {e.texto ? <span className="artefacto-general__no-suma">{e.texto}</span> : (e.partida ?? 'Elige una obra para ver su partida')}
                  </td>
                  <td className="is-num" data-l="Cantidad">
                    {fmtNum(e.cantidad)} {e.unidad}
                  </td>
                  <td className="is-num" data-l="Importe">
                    {e.importe === null ? '—' : fmtMXN(e.importe)}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
        {artefacto && (versiones.data?.length ?? 0) > 1 && (
          <>
            <h3>Versiones</h3>
            <ul aria-label="Versiones del artefacto">
              {(versiones.data ?? []).map((v) => (
                <li key={v.id} className="text-xs">
                  Versión {v.version} · {v.validacion === 'validada' ? `validada${v.validada_por_nombre ? ` por ${v.validada_por_nombre}` : ''}` : 'por validar'} ·{' '}
                  {v.colocados} puestos
                </li>
              ))}
            </ul>
          </>
        )}
      </section>

      {buscando && (
        <ElegirConceptoDelElemento
          obraId={obraId}
          titulo={buscando.llave === null ? 'Agregar elemento' : 'Agregar equivalente'}
          onElegir={alElegirConcepto}
          onCerrar={() => setBuscando(null)}
        />
      )}
    </div>
  );
}
