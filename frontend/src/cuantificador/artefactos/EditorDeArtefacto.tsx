/**
 * El editor del artefacto general: su ficha, lo que lleva (cada elemento es un concepto) y cómo cae en el presupuesto de la obra.
 *
 * Costos y Control de obra editan; solo Control de obra valida y fija la clave. El precio, la partida y el importe son del servidor y valen para lo
 * guardado: un elemento nuevo los enseña al guardar.
 */

import { useQueryClient } from '@tanstack/react-query';
import { useEffect, useRef, useState } from 'react';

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
            nombre: c.descripcion.slice(0, 80),
            regla: 'por_pieza',
            cantidad: '1',
            cada_m: '',
            con_extremos: false,
            lugar: 'su_nivel',
            va: true,
            tipos: null,
            servicio: null,
            lados: null,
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
      setAviso('Validado.');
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
  const ocupado = crear.isPending || cambiar.isPending || validar.isPending;

  return (
    <div className="artefacto-general" data-testid="editor-de-artefacto">
      <fieldset disabled={!puedeEditar} className="artefacto-general__ficha">
        <label className="artefacto-general__nombre">
          Nombre
          <input value={borrador.nombre} maxLength={80} onChange={(e) => poner({ nombre: e.target.value })} />
        </label>
        <label>
          Se traza con
          <select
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
          <select value={borrador.familia_id} onChange={(e) => poner({ familia_id: e.target.value })}>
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
          <select value={borrador.unidad_id} onChange={(e) => poner({ unidad_id: e.target.value })}>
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
          <input value={borrador.rama} maxLength={160} placeholder="La de cada lugar" onChange={(e) => poner({ rama: e.target.value })} />
        </label>
        <label>
          Símbolo en el plano
          <input value={borrador.simbolo} maxLength={6} onChange={(e) => poner({ simbolo: e.target.value })} />
        </label>
        {esControl ? (
          <label>
            Clave
            <input value={borrador.clave} maxLength={40} onChange={(e) => poner({ clave: e.target.value })} />
          </label>
        ) : (
          <label>
            Clave propuesta
            <input value={borrador.clave_propuesta} maxLength={40} onChange={(e) => poner({ clave_propuesta: e.target.value })} />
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

      <div className="artefacto-general__dos">
        <section aria-label="Lo que lleva" className="artefacto-general__lleva">
          <h3>Lo que lleva</h3>
          {borrador.elementos.length === 0 && <p className="text-mute text-sm">Todavía no lleva nada.</p>}
          <ul className="artefacto-general__elementos">
            {borrador.elementos.map((e, i) => {
              const c = costoDelElemento(costo?.elementos ?? [], e.uid);
              const unidad = e.conceptos[0]?.unidad ?? '';
              return (
                <li key={e.llave} data-testid="elemento-del-artefacto" data-clave={e.conceptos[0]?.clave}>
                  <div className="artefacto-general__que">
                    <input aria-label={`Nombre del elemento ${i + 1}`} value={e.nombre} maxLength={80} disabled={!puedeEditar} onChange={(x) => ponerElemento(e.llave, { nombre: x.target.value })} />
                    <span className="text-xs text-mute">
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
                        <button type="button" className="btn btn--ghost btn--sm" onClick={() => setBuscando({ llave: e.llave })}>
                          Agregar equivalente
                        </button>
                      )}
                    </span>
                  </div>
                  <fieldset className="artefacto-general__cuanto" disabled={!puedeEditar}>
                    <input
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
                      <select aria-label={`Cómo se cuenta ${e.nombre}`} value={e.regla} onChange={(x) => ponerElemento(e.llave, { regla: x.target.value as Regla })}>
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
                          type="number"
                          min="0"
                          step="any"
                          aria-label={`Cada cuántos metros va ${e.nombre}`}
                          value={e.cada_m}
                          onChange={(x) => ponerElemento(e.llave, { cada_m: x.target.value })}
                        />
                        <span>m</span>
                        {borrador.forma === 'linea' && (
                          <label className="artefacto-general__casilla">
                            <input type="checkbox" checked={e.con_extremos} onChange={(x) => ponerElemento(e.llave, { con_extremos: x.target.checked })} />
                            Con los extremos
                          </label>
                        )}
                      </>
                    )}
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
                        En {t.nombre}
                      </label>
                    ))}
                  </fieldset>
                  <div className="artefacto-general__dinero">
                    <span className="text-mute text-xs">{c?.precio != null ? `${fmtMXN(c.precio)} por ${c.unidad}` : e.uid === '' || sinGuardar ? 'Guarda para ver su precio' : 'Sin precio'}</span>
                    <strong>{c?.importe != null ? fmtMXN(c.importe) : '—'}</strong>
                    {puedeEditar && (
                      <span className="artefacto-general__orden">
                        <button type="button" className="btn btn--ghost btn--sm" aria-label={`Subir ${e.nombre}`} disabled={i === 0} onClick={() => mover(i, -1)}>
                          ↑
                        </button>
                        <button
                          type="button"
                          className="btn btn--ghost btn--sm"
                          aria-label={`Bajar ${e.nombre}`}
                          disabled={i === borrador.elementos.length - 1}
                          onClick={() => mover(i, 1)}
                        >
                          ↓
                        </button>
                        <button
                          type="button"
                          className="btn btn--ghost btn--sm"
                          aria-label={`Quitar ${e.nombre}`}
                          onClick={() => poner({ elementos: borrador.elementos.filter((x) => x.llave !== e.llave) })}
                        >
                          Quitar
                        </button>
                      </span>
                    )}
                  </div>
                </li>
              );
            })}
          </ul>
          {puedeEditar && (
            <button type="button" className="btn" onClick={() => setBuscando({ llave: null })}>
              Agregar elemento…
            </button>
          )}
          {costo && (
            <p className="artefacto-general__total" data-testid="total-del-artefacto">
              <span>Cada uno, {costo.por}</span>
              <strong>{costo.costo === null ? 'Sin precio' : fmtMXN(costo.costo)}</strong>
              {!costo.completo && <span className="badge badge--warn">Incompleto</span>}
            </p>
          )}
          <fieldset className="artefacto-general__tipos" disabled={!puedeEditar}>
            <legend>Tipos (opcional)</legend>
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
            <input aria-label="Nombre del tipo nuevo" value={tipoNuevo} maxLength={60} onChange={(e) => setTipoNuevo(e.target.value)} />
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
          <h3>Así cae en tu presupuesto</h3>
          {sinGuardar && <p className="text-mute text-xs">Es lo guardado: guarda para verlo con los cambios.</p>}
          {!costo || costo.elementos.length === 0 ? (
            <p className="text-mute text-sm">{nuevo ? 'Guarda el artefacto para ver dónde cae.' : 'Sin conceptos todavía.'}</p>
          ) : (
            <ul>
              {costo.elementos.map((e) => (
                <li key={`${e.uid}-${e.concepto_id}`} data-testid="cae-en" data-clave={e.clave}>
                  <span>
                    <span className="mono">{e.clave}</span> {e.descripcion}
                  </span>
                  {e.texto ? (
                    <span className="artefacto-general__no-suma">{e.texto}</span>
                  ) : (
                    <span className="text-mute text-xs">{e.partida ?? 'Elige una obra para ver su partida'}</span>
                  )}
                  <span className="text-xs">
                    {fmtNum(e.cantidad)} {e.unidad}
                    {e.importe === null ? '' : ` · ${fmtMXN(e.importe)}`}
                    {e.va ? '' : ' · no viene puesto'}
                  </span>
                </li>
              ))}
            </ul>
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
      </div>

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
