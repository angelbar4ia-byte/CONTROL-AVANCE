/**
 * Empezar un presupuesto con el catálogo de conceptos que mandó el cliente (0231).
 *
 * Se sube su Excel y se revisa a qué concepto nuestro corresponde cada uno: lo idéntico se liga solo y lo parecido lo decide una
 * persona. Nada se guarda hasta crear el presupuesto.
 */

import { useMutation } from '@tanstack/react-query';
import { useEffect, useMemo, useState } from 'react';
import { Link, Navigate, useLocation, useNavigate } from 'react-router-dom';

import type { ErrorApi } from '@/api/cliente';
import { useListarCatalogoGlobalApiV1CatalogoGlobalGet } from '@/api/generado/catalogo-global/catalogo-global';
import {
  crearHojaDelCatalogoDelClienteApiV1HojasDePresupuestoImportacionPost as crearConElCatalogo,
  revisarCatalogoDelClienteApiV1HojasDePresupuestoImportacionVistaPreviaPost as revisarCatalogo,
} from '@/api/generado/hojas-de-presupuesto/hojas-de-presupuesto';
import type {
  ConceptoGlobalRespuesta,
  CreadoRespuesta,
  FilaFueraRespuesta,
  RenglonDelClienteRespuesta,
  RevisionDeCatalogoRespuesta,
} from '@/api/generado/modelo';
import { useSesion } from '@/app/sesion';
import { BuscarConcepto } from '@/catalogo-global/BuscarConcepto';
import { sinPrecio } from '@/catalogo-global/reglas';
import { ErrorBanner } from '@/lib/ErrorBanner';
import { fmtMXN } from '@/lib/formato';
import { Sheet } from '@/lib/Sheet';
import { FilasVirtuales, useTablaVirtual } from '@/lib/tablaVirtual';
import { conQueEntra, estadoDeLoPedido, fmtCantidad, loQuePide, puedeArmar, RAZONES, type Decisiones, type EstadoDeLoPedido } from './reglas';

type Vista = 'todos' | EstadoDeLoPedido | 'no_entran';

const EXPLICA: Record<Vista, string> = {
  todos: 'Lo que no revises entra fuera de catálogo y sin precio; se puede ligar después, desde su renglón.',
  por_revisar: 'Se parecen a uno del catálogo, pero no dicen lo mismo. Confirma cuál es: un número distinto es otro precio.',
  ligado: 'Entran con el precio del catálogo y se le cotizan al cliente con su propia descripción.',
  fuera: 'Entran sin precio, para pedirlo a Costos. Se pueden ligar después, desde su renglón.',
  no_entran: 'Si falta algún concepto, corrígelo en el Excel y vuelve a elegirlo: lo que ya decidiste se conserva.',
};

/** Todas iguales, para que la tabla virtual no brinque: la clave y dos líneas de descripción. */
const ALTO_DE_FILA = 62;

const precioDe = (c: ConceptoGlobalRespuesta): string => (sinPrecio(c) ? 'Sin precio' : fmtMXN(c.precio_unitario));

export default function ImportarCatalogo() {
  const { sesion } = useSesion();
  const navegar = useNavigate();
  const inicial = useLocation().state as { nombre?: string; cliente?: string } | null;
  const [nombre, setNombre] = useState(inicial?.nombre ?? '');
  const [cliente, setCliente] = useState(inicial?.cliente ?? '');
  const [hojas, setHojas] = useState<readonly string[]>([]);
  const [decisiones, setDecisiones] = useState<Decisiones>(new Map());
  const [vista, setVista] = useState<Vista>('todos');
  const [abierto, setAbierto] = useState<RenglonDelClienteRespuesta | null>(null);
  const catalogo = useListarCatalogoGlobalApiV1CatalogoGlobalGet<ConceptoGlobalRespuesta[], ErrorApi>();
  const porId = useMemo(() => new Map((catalogo.data ?? []).map((c) => [c.concepto_id, c])), [catalogo.data]);

  const revision = useMutation<RevisionDeCatalogoRespuesta & { archivo: File }, ErrorApi, { archivo: File; hoja?: string }>({
    mutationFn: async ({ archivo, hoja }) => {
      // Una copia en memoria: aunque lo cambien en Excel mientras se revisa, se crea con lo que se revisó.
      const copia = new File([await archivo.arrayBuffer()], archivo.name, { type: archivo.type });
      return { ...(await revisarCatalogo({ archivo: copia as unknown as string, hoja })), archivo: copia };
    },
    onSuccess: (leido) => {
      setHojas(leido.hojas);
      setNombre((antes) => antes || leido.archivo.name.replace(/\.[^.]+$/, ''));
      setVista('todos');
    },
  });
  const leido = revision.data;
  const conceptos = useMemo(() => (leido?.renglones ?? []).filter((r) => r.tipo === 'concepto'), [leido]);
  const cuantos = useMemo(() => {
    const cuenta: Record<EstadoDeLoPedido, number> = { ligado: 0, por_revisar: 0, fuera: 0 };
    for (const r of conceptos) cuenta[estadoDeLoPedido(r, decisiones)] += 1;
    return cuenta;
  }, [conceptos, decisiones]);
  const visibles = useMemo(
    () => (vista === 'todos' ? (leido?.renglones ?? []) : conceptos.filter((r) => estadoDeLoPedido(r, decisiones) === vista)),
    [leido, conceptos, decisiones, vista],
  );
  const virtual = useTablaVirtual(visibles, { altoFila: ALTO_DE_FILA });
  const sinLeer = (leido?.fuera ?? []).filter((f) => f.es_error).length;

  const crear = useMutation<CreadoRespuesta, ErrorApi, RevisionDeCatalogoRespuesta & { archivo: File }>({
    mutationFn: ({ archivo, hoja }) =>
      crearConElCatalogo({
        archivo: archivo as unknown as string,
        hoja,
        nombre: nombre.trim(),
        cliente: cliente.trim() || null,
        elegidos: JSON.stringify(Object.fromEntries(conceptos.map((r) => [r.fila, conQueEntra(r, decisiones)]))),
      }),
    onSuccess: ({ id }) => navegar(`/hojas-de-presupuesto/${id}`, { replace: true }),
  });

  const hayTrabajo = decisiones.size > 0;
  useEffect(() => {
    if (!hayTrabajo) return;
    const avisar = (e: BeforeUnloadEvent) => e.preventDefault();
    window.addEventListener('beforeunload', avisar);
    return () => window.removeEventListener('beforeunload', avisar);
  }, [hayTrabajo]);

  if (!sesion) return null;
  if (!puedeArmar(sesion.rol)) return <Navigate to="/hojas-de-presupuesto" replace />;

  const decidir = (r: RenglonDelClienteRespuesta, conceptoId: string | null) => {
    setDecisiones((antes) => new Map(antes).set(loQuePide(r), conceptoId));
    setAbierto(null);
  };
  const vistas: readonly (readonly [Vista, string, number])[] = [
    ['todos', 'Todos', conceptos.length],
    ['por_revisar', 'Por revisar', cuantos.por_revisar],
    ['ligado', 'Ligados', cuantos.ligado],
    ['fuera', 'Fuera de catálogo', cuantos.fuera],
    ['no_entran', 'No entran', leido?.fuera.length ?? 0],
  ];

  return (
    <div className="page">
      <div className="page__header">
        <div className="page__titlewrap">
          <div className="page__eyebrow mono">
            <Link to="/hojas-de-presupuesto">Presupuestos a clientes</Link>
          </div>
          <h1 className="page__title">Con el catálogo del cliente</h1>
          <div className="page__subtitle">Sube el Excel que mandó y revisa a qué concepto del catálogo corresponde cada uno. Al cliente se le cotiza con sus palabras.</div>
        </div>
        <button type="button" className="btn btn--primary" disabled={!leido || conceptos.length === 0 || !nombre.trim() || crear.isPending} onClick={() => leido && crear.mutate(leido)}>
          {crear.isPending ? 'Creando…' : 'Crear presupuesto'}
        </button>
      </div>

      {[revision.error, catalogo.error, crear.error].map((error) => error && <ErrorBanner key={error.message} mensaje={error.message} />)}

      <section className="card mb-8" aria-label="Datos del presupuesto">
        <div className="card__body row gap-12" style={{ flexWrap: 'wrap', alignItems: 'flex-start' }}>
          <label className="field" style={{ flex: 1, minWidth: 220 }}>
            <span className="field__label">Excel del cliente</span>
            <input
              className="input"
              type="file"
              accept=".xlsx,.xlsm"
              // Vacío, volver a elegir el mismo archivo ya corregido también cuenta como un cambio.
              onClick={(e) => (e.currentTarget.value = '')}
              onChange={(e) => {
                const archivo = e.target.files?.[0];
                if (!archivo) return;
                setHojas([]);
                revision.mutate({ archivo });
              }}
            />
            <span className="field__hint">Hace falta un renglón de encabezados con Descripción, Unidad y Cantidad.</span>
          </label>
          {hojas.length > 1 && (
            <label className="field" style={{ minWidth: 180 }}>
              <span className="field__label">Hoja del Excel</span>
              <select
                className="select"
                disabled={revision.isPending}
                value={revision.variables?.hoja ?? leido?.hoja ?? ''}
                onChange={(e) => {
                  const archivo = leido?.archivo ?? revision.variables?.archivo;
                  if (archivo) revision.mutate({ archivo, hoja: e.target.value });
                }}
              >
                {hojas.map((h) => (
                  <option key={h}>{h}</option>
                ))}
              </select>
            </label>
          )}
          <label className="field" style={{ flex: 1, minWidth: 220 }}>
            <span className="field__label">Nombre</span>
            <input className="input" maxLength={500} value={nombre} onChange={(e) => setNombre(e.target.value)} />
          </label>
          <label className="field" style={{ flex: 1, minWidth: 220 }}>
            <span className="field__label">Cliente (opcional)</span>
            <input className="input" maxLength={500} value={cliente} onChange={(e) => setCliente(e.target.value)} />
          </label>
        </div>
      </section>

      {revision.isPending && (
        <p className="text-sm text-mute" role="status">
          Leyendo el archivo y buscando cada concepto en el catálogo…
        </p>
      )}
      {leido && (
        <>
          {sinLeer > 0 && (
            <div className="row gap-8 text-sm mb-8" role="alert">
              <span className="badge badge--danger">{sinLeer === 1 ? 'Un concepto no se pudo leer' : `${sinLeer} conceptos no se pudieron leer`}</span>
              <button type="button" className="btn btn--sm" onClick={() => setVista('no_entran')}>
                Ver por qué
              </button>
            </div>
          )}
          <div className="tabs mb-8" role="tablist">
            {vistas.map(([clave, etiqueta, n]) => (
              <button key={clave} type="button" role="tab" aria-selected={vista === clave} className={`tabs__tab ${vista === clave ? 'is-active' : ''}`} onClick={() => setVista(clave)}>
                {etiqueta} ({n})
              </button>
            ))}
          </div>
          <p className="text-xs text-mute mb-8">
            {EXPLICA[vista]}
            {vista === 'todos' && leido.trae_precios && ' El archivo trae precios y no se toman: los nuestros salen del catálogo.'}
          </p>
          {vista === 'no_entran' ? (
            <NoEntran filas={leido.fuera} />
          ) : (
            <div className="table-wrap">
              <div className="table-scroll" ref={virtual.ref} style={virtual.estilo}>
                <table className="table" style={{ tableLayout: 'fixed', minWidth: 860 }}>
                  <colgroup>
                    {[56, undefined, 96, 122, undefined, 156].map((width, i) => (
                      <col key={i} style={{ width }} />
                    ))}
                  </colgroup>
                  <thead>
                    <tr>
                      <th className="is-num">Fila</th>
                      <th>Lo que pide el cliente</th>
                      <th>Unidad</th>
                      <th className="is-num">Cantidad</th>
                      <th>En el catálogo</th>
                      <th className="cell-actions">Acciones</th>
                    </tr>
                  </thead>
                  <tbody>
                    {visibles.length === 0 && (
                      <tr>
                        <td colSpan={6} className="text-mute text-sm">
                          Ninguno.
                        </td>
                      </tr>
                    )}
                    <FilasVirtuales control={virtual}>
                      {(r) => (
                        <Fila key={r.fila} renglon={r} decisiones={decisiones} porId={porId} onDecidir={(conceptoId) => decidir(r, conceptoId)} onAbrir={() => setAbierto(r)} />
                      )}
                    </FilasVirtuales>
                  </tbody>
                </table>
              </div>
            </div>
          )}
        </>
      )}
      {abierto && (
        <Opciones
          key={abierto.fila}
          renglon={abierto}
          repetido={conceptos.filter((r) => loQuePide(r) === loQuePide(abierto)).length}
          porId={porId}
          onDecidir={(conceptoId) => decidir(abierto, conceptoId)}
          onCerrar={() => setAbierto(null)}
        />
      )}
    </div>
  );
}

function Fila({
  renglon: r,
  decisiones,
  porId,
  onDecidir,
  onAbrir,
}: {
  readonly renglon: RenglonDelClienteRespuesta;
  readonly decisiones: Decisiones;
  readonly porId: ReadonlyMap<string, ConceptoGlobalRespuesta>;
  readonly onDecidir: (conceptoId: string | null) => void;
  readonly onAbrir: () => void;
}) {
  const margen = { paddingLeft: r.nivel * 16 };
  if (r.tipo === 'partida') {
    return (
      <tr style={{ height: ALTO_DE_FILA, verticalAlign: 'bottom' }}>
        <td className="is-num mono text-xs text-mute" style={{ verticalAlign: 'inherit' }}>
          {r.fila}
        </td>
        <td colSpan={5} className="text-sm" style={{ verticalAlign: 'inherit' }}>
          <div className="truncate" style={margen} title={r.descripcion}>
            {r.clave && <span className="mono text-mute">{r.clave} </span>}
            <strong>{r.descripcion}</strong>
          </div>
        </td>
      </tr>
    );
  }
  const estado = estadoDeLoPedido(r, decisiones);
  const elegido = conQueEntra(r, decisiones);
  const id = elegido ?? (estado === 'por_revisar' ? r.sugerencias[0] : undefined);
  const concepto = id === undefined ? undefined : porId.get(id);
  return (
    <tr style={{ height: ALTO_DE_FILA }} aria-label={`Fila ${r.fila}`}>
      <td className="is-num mono text-xs text-mute">{r.fila}</td>
      <td className="text-sm">
        <div style={margen}>
          <span className="mono text-xs text-mute">{r.clave ?? 'Sin clave'}</span>
          <div className="dos-lineas" title={r.descripcion}>
            {r.descripcion}
          </div>
        </div>
      </td>
      <td className="text-sm">
        {r.unidad}
        {r.unidades.length === 0 && <div className="text-xs text-mute">No la tenemos</div>}
      </td>
      <td className="is-num mono">{r.cantidad == null ? <span className="badge badge--warn">Sin cantidad</span> : fmtCantidad(r.cantidad)}</td>
      <td className="text-sm">
        {concepto ? (
          <div>
            <div className="truncate">
              {estado === 'por_revisar' && <span className="text-mute">¿Es </span>}
              <span className="mono">{concepto.clave}</span>
              {estado === 'por_revisar' && <span className="text-mute">?</span>}
              <span className="text-xs text-mute">
                {' '}
                · {precioDe(concepto)}
                {elegido !== null && r.razon && elegido === r.concepto_id && ` · ${RAZONES[r.razon]}`}
              </span>
            </div>
            <div className="text-xs text-mute dos-lineas" title={concepto.descripcion}>
              {concepto.descripcion}
            </div>
          </div>
        ) : (
          <span className="badge badge--outline">{id === undefined ? 'Fuera de catálogo' : 'Cargando…'}</span>
        )}
      </td>
      <td className="cell-actions">
        <span className="row gap-4" style={{ justifyContent: 'flex-end' }}>
          {estado === 'por_revisar' && concepto && (
            <button type="button" className="btn btn--sm btn--primary" aria-label={`La fila ${r.fila} es ${concepto.clave}`} onClick={() => onDecidir(concepto.concepto_id)}>
              Es este
            </button>
          )}
          <button type="button" className="btn btn--sm" aria-label={`${estado === 'por_revisar' ? 'Ver más opciones para' : 'Cambiar'} la fila ${r.fila}`} onClick={onAbrir}>
            {estado === 'por_revisar' ? 'Ver más' : 'Cambiar'}
          </button>
        </span>
      </td>
    </tr>
  );
}

function Opciones({
  renglon: r,
  repetido,
  porId,
  onDecidir,
  onCerrar,
}: {
  readonly renglon: RenglonDelClienteRespuesta;
  readonly repetido: number;
  readonly porId: ReadonlyMap<string, ConceptoGlobalRespuesta>;
  readonly onDecidir: (conceptoId: string | null) => void;
  readonly onCerrar: () => void;
}) {
  const enSuUnidad = useMemo(() => [...porId.values()].filter((c) => c.unidad != null && r.unidades.includes(c.unidad)), [porId, r.unidades]);
  const parecidos = r.sugerencias.flatMap((id) => porId.get(id) ?? []);
  return (
    <Sheet titulo={r.clave ?? `Fila ${r.fila}`} subtitulo={`Fila ${r.fila} · ${r.cantidad == null ? 'sin cantidad' : fmtCantidad(r.cantidad)} ${r.unidad}`} ancho={620} onCerrar={onCerrar}>
      <div className="sheet__body col gap-12">
        <div className="text-sm">{r.descripcion}</div>
        {repetido > 1 && <div className="text-xs text-mute">Está en {repetido} filas con el mismo texto: lo que elijas vale para todas.</div>}
        {r.unidades.length === 0 ? (
          <div className="text-sm">
            El catálogo no tiene la unidad «{r.unidad}», así que no hay con qué ligarlo. Entra fuera de catálogo y se puede ligar cuando se dé de alta.
          </div>
        ) : (
          <>
            {parecidos.length > 0 && (
              <section className="col gap-8" aria-label="Los que se parecen">
                <span className="field__label">Los que se parecen</span>
                {parecidos.map((c) => (
                  <div key={c.concepto_id} className="card card__body row gap-12" style={{ justifyContent: 'space-between', alignItems: 'flex-start' }}>
                    <div className="text-sm">
                      <span className="mono">{c.clave}</span>
                      <span className="text-xs text-mute">
                        {' '}
                        · {c.unidad} · {precioDe(c)}
                      </span>
                      <div>{c.descripcion}</div>
                    </div>
                    <button type="button" className="btn btn--sm" aria-label={`Es ${c.clave}`} onClick={() => onDecidir(c.concepto_id)}>
                      Es este
                    </button>
                  </div>
                ))}
              </section>
            )}
            <section className="col gap-4" aria-label="Buscar otro">
              <span className="field__label">Buscar en el catálogo, entre los que se miden en {r.unidades.join(' o ')}</span>
              <BuscarConcepto catalogo={enSuUnidad} etiqueta="Buscar en el catálogo" onElegir={(c) => onDecidir(c.concepto_id)} />
            </section>
            <button type="button" className="btn btn--sm" style={{ alignSelf: 'flex-start' }} onClick={() => onDecidir(null)}>
              No está en el catálogo
            </button>
          </>
        )}
      </div>
    </Sheet>
  );
}

function NoEntran({ filas }: { readonly filas: readonly FilaFueraRespuesta[] }) {
  // Primero lo que sí era un concepto; el orden del Excel se conserva dentro de cada grupo.
  const ordenadas = [...filas].sort((a, b) => Number(b.es_error) - Number(a.es_error));
  return (
    <div className="table-wrap">
      <div className="table-scroll">
        <table className="table">
          <thead>
            <tr>
              <th className="is-num">Fila</th>
              <th>Qué dice</th>
              <th>Por qué no entra</th>
            </tr>
          </thead>
          <tbody>
            {ordenadas.length === 0 && (
              <tr>
                <td colSpan={3} className="text-mute text-sm">
                  Entran todas.
                </td>
              </tr>
            )}
            {ordenadas.map((f) => (
              <tr key={f.fila}>
                <td className="is-num mono text-xs text-mute">{f.fila}</td>
                <td className="text-sm">
                  <div className="truncate" style={{ maxWidth: 560 }} title={f.texto}>
                    {f.texto || 'Vacía'}
                  </div>
                </td>
                <td className="text-sm">{f.es_error ? <span className="badge badge--danger">{f.motivo}</span> : f.motivo}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}
