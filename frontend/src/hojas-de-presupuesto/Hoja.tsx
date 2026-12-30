/**
 * La hoja de presupuesto (0225): partidas y conceptos con cantidad, precio e importe.
 *
 * El precio es el del catálogo cuando se tomó. Si el catálogo cambia, la hoja lo avisa y se actualiza con un clic; nunca sola. Lo que
 * no tiene precio se pide a Costos desde su renglón.
 */

import { useMutation, useQueryClient } from '@tanstack/react-query';
import { Download, X } from 'lucide-react';
import { useState } from 'react';
import { Link, useNavigate, useParams } from 'react-router-dom';

import type { ErrorApi } from '@/api/cliente';
import { useListarCatalogoGlobalApiV1CatalogoGlobalGet } from '@/api/generado/catalogo-global/catalogo-global';
import {
  agregarRenglonApiV1HojasDePresupuestoHojaIdRenglonesPost as agregar,
  cambiarHojaApiV1HojasDePresupuestoHojaIdPatch as cambiarHoja,
  cambiarRenglonApiV1HojasDePresupuestoHojaIdRenglonesRenglonIdPatch as cambiarRenglon,
  fijarSobrecostoApiV1HojasDePresupuestoHojaIdSobrecostoPut as fijarSobrecosto,
  crearHojaApiV1HojasDePresupuestoPost as crearHoja,
  moverRenglonApiV1HojasDePresupuestoHojaIdRenglonesRenglonIdMoverPost as mover,
  pedirPrecioDeRenglonApiV1HojasDePresupuestoHojaIdRenglonesRenglonIdSolicitudDePrecioPost as pedirPrecio,
  pedirPreciosQueFaltanApiV1HojasDePresupuestoHojaIdSolicitudesDePrecioPost as pedirLosQueFaltan,
  quitarRenglonApiV1HojasDePresupuestoHojaIdRenglonesRenglonIdDelete as quitar,
  tomarPreciosApiV1HojasDePresupuestoHojaIdPreciosPost as tomarPrecios,
  useVerHojaApiV1HojasDePresupuestoHojaIdGet,
} from '@/api/generado/hojas-de-presupuesto/hojas-de-presupuesto';
import type { AgregarRenglonPeticion, ConceptoGlobalRespuesta, HojaRespuesta, RenglonDeHojaRespuesta, SobrecostoPeticion } from '@/api/generado/modelo';
import { useSesion } from '@/app/sesion';
import { BuscarConcepto } from '@/catalogo-global/BuscarConcepto';
import { CampoQueGuarda } from '@/lib/CampoQueGuarda';
import { descargarCsv } from '@/lib/csv';
import { ErrorBanner } from '@/lib/ErrorBanner';
import { fmtMXN } from '@/lib/formato';
import { Cotizaciones } from './Cotizaciones';
import { EditarRenglon } from './EditarRenglon';
import { Explosion } from './Explosion';
import { ImprimirAnalisis } from './ImprimirAnalisis';
import { Indirectos } from './Indirectos';
import { ContraElMinimo, DesgloseDeVenta, EditorDeSobrecosto } from './PrecioDeVenta';
import { ProgramaDeLaHoja } from './Programa';
import { destinosDe, fmtCantidad, fmtPct, formaDeVenta, hojaACsv, leerCantidad, leerSobrecosto, nombreDe, puedeArmar, type Hacer } from './reglas';
import { Simulacion } from './Simulacion';

type Vista = 'costo' | 'venta' | 'indirectos' | 'insumos' | 'programa' | 'simular' | 'cotizaciones';
const VISTAS: readonly (readonly [Vista, string])[] = [
  ['costo', 'Costo directo'],
  ['venta', 'Precio de venta'],
  ['indirectos', 'Indirectos y financiamiento'],
  ['insumos', 'Explosión de insumos'],
  ['programa', 'Programa de suministros'],
  ['simular', '¿Qué pasa si…?'],
  ['cotizaciones', 'Cotizaciones'],
];

export default function Hoja() {
  const { hojaId = '' } = useParams();
  const { sesion } = useSesion();
  const navegar = useNavigate();
  const queryClient = useQueryClient();
  const [aviso, setAviso] = useState<string | null>(null);
  const [abierto, setAbierto] = useState<string | null>(null);
  const [vista, setVista] = useState<Vista>('costo');
  const [ajustando, setAjustando] = useState(false);
  const [imprimiendo, setImprimiendo] = useState(false);
  const [cerradas, setCerradas] = useState<ReadonlySet<string>>(new Set());
  const consulta = useVerHojaApiV1HojasDePresupuestoHojaIdGet<HojaRespuesta, ErrorApi>(hojaId);
  const catalogo = useListarCatalogoGlobalApiV1CatalogoGlobalGet<ConceptoGlobalRespuesta[], ErrorApi>();
  // Aparte de la mutación, que solo recuerda la última: al capturar de corrido, el error de una llega cuando ya se hace otra.
  const [error, setError] = useState<string | null>(null);
  const accion = useMutation<unknown, ErrorApi, { cambio: () => Promise<unknown>; aviso?: string }>({
    mutationFn: ({ cambio }) => cambio(),
    onMutate: () => {
      setAviso(null);
      setError(null);
    },
    onError: (e) => setError(e.message),
    // Una acción puede contar lo que hizo: devuelve el texto.
    onSuccess: (hecho, { aviso: texto }) => setAviso(texto ?? (typeof hecho === 'string' ? hecho : null)),
    onSettled: () => queryClient.invalidateQueries({ predicate: (q) => /hojas-de-presupuesto|solicitudes-de-precio/.test(String(q.queryKey[0])) }),
  });

  if (!sesion) return null;
  const hoja = consulta.data;
  if (!hoja) {
    return (
      <div className="page">
        {consulta.error ? <ErrorBanner mensaje={consulta.error.message} /> : <div className="text-mute text-sm">Cargando…</div>}
        <Link to="/hojas-de-presupuesto">Ver todos los presupuestos</Link>
      </div>
    );
  }
  const arma = puedeArmar(sesion.rol);
  const edita = arma && !hoja.archivada_en;
  const autoriza = sesion.rol === 'control_obra';
  const guardado = leerSobrecosto(formaDeVenta(hoja.venta));
  const hacer: Hacer = (cambio, aviso) =>
    accion.mutateAsync({ cambio, aviso }).then(
      () => true,
      () => false,
    );
  const guardarSobrecosto = (peticion: SobrecostoPeticion, texto: string) =>
    hacer(async () => {
      await fijarSobrecosto(hoja.id, peticion);
      setAjustando(false);
    }, texto);
  const alternar = (partidaId: string) => {
    const otras = new Set(cerradas);
    if (!otras.delete(partidaId)) otras.add(partidaId);
    setCerradas(otras);
  };
  const ocultos = new Set<string>();
  const visibles = hoja.renglones.filter((r) => {
    const oculto = r.parent_id != null && (cerradas.has(r.parent_id) || ocultos.has(r.parent_id));
    if (oculto) ocultos.add(r.id);
    return !oculto;
  });
  const renglonAbierto = hoja.renglones.find((r) => r.id === abierto);
  const diferencia = Number(hoja.al_actualizar) - Number(hoja.total);

  return (
    <div className="page">
      <div className="page__header">
        <div className="page__titlewrap">
          <div className="page__eyebrow mono">
            <Link to="/hojas-de-presupuesto">Presupuestos a clientes</Link> · {hoja.folio}
          </div>
          <h1 className="page__title">{hoja.nombre}</h1>
          <div className="page__subtitle">
            {hoja.cliente ?? 'Sin cliente'} · {hoja.origen ? `Cantidades de ${hoja.origen}` : 'Desde cero'}
          </div>
        </div>
        <div className="row gap-8">
          <button
            type="button"
            className="btn btn--sm"
            disabled={hoja.renglones.length === 0}
            onClick={() => descargarCsv(`${hoja.folio}${vista === 'venta' ? '-venta' : ''}.csv`, hojaACsv(hoja, vista === 'venta'))}
          >
            <Download size={14} aria-hidden /> Exportar CSV
          </button>
          <button type="button" className="btn btn--sm" disabled={hoja.conceptos === 0} onClick={() => setImprimiendo(true)}>
            <Download size={14} aria-hidden /> Análisis de precios
          </button>
          {arma && (
            <>
              <button
                type="button"
                className="btn btn--sm"
                disabled={accion.isPending}
                onClick={() =>
                  hacer(async () => {
                    const { id } = await crearHoja({ nombre: `${hoja.nombre} (copia)`, cliente: hoja.cliente, copiar_de: hoja.id });
                    navegar(`/hojas-de-presupuesto/${id}`);
                  })
                }
              >
                Duplicar
              </button>
              <button
                type="button"
                className="btn btn--sm btn--ghost"
                disabled={accion.isPending}
                onClick={() => hacer(() => cambiarHoja(hoja.id, { archivada: !hoja.archivada_en }))}
              >
                {hoja.archivada_en ? 'Sacar del archivo' : 'Archivar'}
              </button>
            </>
          )}
        </div>
      </div>

      {hoja.archivada_en && <p className="text-sm text-mute">Está archivado: se consulta, no se cambia.</p>}
      {error && (
        <div className="aviso-pegado">
          <ErrorBanner mensaje={error} />
        </div>
      )}
      {aviso && (
        <div className="aviso-pegado aviso-pegado--hecho text-sm">
          <span role="status">{aviso}</span>
          <button type="button" className="btn btn--ghost btn--sm" aria-label="Ocultar el aviso" onClick={() => setAviso(null)}>
            <X size={14} aria-hidden />
          </button>
        </div>
      )}

      <div className="row gap-12 mb-8" style={{ flexWrap: 'wrap', alignItems: 'center' }}>
        <div className="card" style={{ minWidth: 180 }}>
          <div className="card__body col gap-2">
            <span className="text-xs text-mute">Total a costo directo</span>
            <strong className="mono" data-testid="total-de-la-hoja">
              {fmtMXN(hoja.total)}
            </strong>
          </div>
        </div>
        <div className="card" style={{ minWidth: 180 }}>
          <div className="card__body col gap-2">
            <span className="text-xs text-mute">Precio de venta ({fmtPct(hoja.venta.sobrecosto_pct)} sobre el costo)</span>
            <strong className="mono" data-testid="venta-de-la-hoja">
              {fmtMXN(hoja.total_venta)}
            </strong>
          </div>
        </div>
        {hoja.sin_precio > 0 && (
          <span className="row gap-8 text-sm">
            <span className="badge badge--danger">{hoja.sin_precio} sin precio</span> Los totales no los incluyen.
            {edita && hoja.por_pedir > 0 && (
              <button
                type="button"
                className="btn btn--sm"
                disabled={accion.isPending}
                onClick={() =>
                  hacer(async () => {
                    const { pedidos } = await pedirLosQueFaltan(hoja.id, {});
                    return pedidos === 1 ? 'Se pidió un precio a Costos.' : `Se pidieron ${pedidos} precios a Costos.`;
                  })
                }
              >
                {hoja.por_pedir === 1 ? 'Pedir el que falta' : `Pedir los ${hoja.por_pedir} que faltan`}
              </button>
            )}
          </span>
        )}
        {hoja.bajo_el_minimo && vista !== 'venta' && <span className="badge badge--danger">Bajo el mínimo de sobrecosto</span>}
        {hoja.por_actualizar > 0 && (
          <span className="row gap-8 text-sm" style={{ alignItems: 'center' }}>
            <span className="badge badge--warn">{hoja.por_actualizar} con otro precio en el catálogo</span>
            {edita && (
              <button
                type="button"
                className="btn btn--sm"
                disabled={accion.isPending}
                onClick={() => hacer(() => tomarPrecios(hoja.id, {}), 'Precios actualizados con el catálogo.')}
              >
                Actualizar precios ({diferencia >= 0 ? '+' : '−'}
                {fmtMXN(Math.abs(diferencia))})
              </button>
            )}
          </span>
        )}
      </div>

      <div className="tabs mb-8" role="tablist">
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

      {vista === 'indirectos' && (
        <Indirectos
          hoja={hoja}
          rol={sesion.rol}
          edita={edita}
          ocupado={accion.isPending}
          hacer={hacer}
          onUsar={(peticion) => void guardarSobrecosto(peticion, 'Se guardó el sobrecosto.')}
        />
      )}
      {vista === 'insumos' && <Explosion hoja={hoja} />}
      {vista === 'programa' && <ProgramaDeLaHoja hoja={hoja} visibles={visibles} cerradas={cerradas} onAlternar={alternar} edita={edita} hacer={hacer} />}
      {vista === 'simular' && <Simulacion hoja={hoja} />}
      {vista === 'cotizaciones' && <Cotizaciones hoja={hoja} rol={sesion.rol} />}
      {vista === 'venta' && (
        <section className="card mb-8" aria-label="Sobrecosto">
          <div className="card__body col gap-8" style={{ maxWidth: 660 }}>
            <DesgloseDeVenta costo={hoja.total} venta={hoja.total_venta} desglose={hoja.venta} />
            <ContraElMinimo hoja={hoja} />
            {edita && (
              <div className="row gap-8" style={{ flexWrap: 'wrap' }}>
                {hoja.bajo_el_minimo && autoriza && typeof guardado !== 'string' && (
                  <button
                    type="button"
                    className="btn btn--sm btn--primary"
                    disabled={accion.isPending}
                    onClick={() => guardarSobrecosto(guardado, 'Autorizaste este sobrecosto para el presupuesto.')}
                  >
                    Autorizar este sobrecosto
                  </button>
                )}
                <button type="button" className="btn btn--sm" onClick={() => setAjustando(true)}>
                  Cambiar el sobrecosto
                </button>
              </div>
            )}
          </div>
        </section>
      )}

      {(vista === 'costo' || vista === 'venta') && (
        <>
          {edita && vista === 'costo' && (
            <Agregar
              renglones={hoja.renglones}
              catalogo={catalogo.data ?? []}
              ocupado={accion.isPending}
              onAgregar={(p) => hacer(() => agregar(hoja.id, p))}
            />
          )}

          <div className="table-wrap">
            <div className="table-scroll">
              <table className="table">
                <thead>
                  <tr>
                    <th>Nº</th>
                    <th className="cell-larga">Concepto</th>
                    <th>Unidad</th>
                    <th className="is-num">Cantidad</th>
                    <th className="is-num">Precio unitario</th>
                    <th className="is-num">Importe</th>
                    <th className="cell-actions">Acciones</th>
                  </tr>
                </thead>
                <tbody>
                  {visibles.length === 0 && (
                    <tr>
                      <td colSpan={7} className="text-mute text-sm">
                        La hoja está vacía. {edita && 'Agrega una partida o un concepto.'}
                      </td>
                    </tr>
                  )}
                  {visibles.map((r) => (
                    <Fila
                      key={r.id}
                      renglon={r}
                      aVenta={vista === 'venta'}
                      edita={edita}
                      ocupado={accion.isPending}
                      cerrada={cerradas.has(r.id)}
                      onAlternar={() => alternar(r.id)}
                      onCantidad={(cantidad) => hacer(() => cambiarRenglon(hoja.id, r.id, { cantidad }))}
                      onMover={(direccion) => hacer(() => mover(hoja.id, r.id, { direccion }))}
                      onPedir={() => hacer(() => pedirPrecio(hoja.id, r.id, {}), `Se pidió a Costos el precio de ${nombreDe(r)}.`)}
                      onAbrir={() => setAbierto(r.id)}
                    />
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        </>
      )}

      {imprimiendo && <ImprimirAnalisis hoja={hoja} onCerrar={() => setImprimiendo(false)} />}
      {ajustando && (
        <EditorDeSobrecosto
          hoja={hoja}
          autoriza={autoriza}
          ocupado={accion.isPending}
          error={error}
          onGuardar={(peticion) => guardarSobrecosto(peticion, 'Se guardó el sobrecosto.')}
          onCerrar={() => {
            setError(null);
            setAjustando(false);
          }}
        />
      )}
      {renglonAbierto && (
        <EditarRenglon
          key={renglonAbierto.id}
          hojaId={hoja.id}
          renglon={renglonAbierto}
          renglones={hoja.renglones}
          catalogo={catalogo.data ?? []}
          edita={edita}
          ocupado={accion.isPending}
          onGuardar={(cambios) => {
            hacer(() => cambiarRenglon(hoja.id, renglonAbierto.id, cambios));
            setAbierto(null);
          }}
          onQuitar={() => {
            hacer(() => quitar(hoja.id, renglonAbierto.id));
            setAbierto(null);
          }}
          onCerrar={() => setAbierto(null)}
        />
      )}
    </div>
  );
}

function Fila({
  renglon: r,
  aVenta,
  edita,
  ocupado,
  cerrada,
  onAlternar,
  onCantidad,
  onMover,
  onPedir,
  onAbrir,
}: {
  readonly renglon: RenglonDeHojaRespuesta;
  readonly aVenta: boolean;
  readonly edita: boolean;
  readonly ocupado: boolean;
  readonly cerrada: boolean;
  readonly onAlternar: () => void;
  readonly onCantidad: (cantidad: string) => Promise<boolean>;
  readonly onMover: (direccion: 'arriba' | 'abajo') => void;
  readonly onPedir: () => void;
  readonly onAbrir: () => void;
}) {
  const partida = r.tipo === 'partida';
  const nombre = nombreDe(r);
  // Sin ligar, su descripción ya es la del cliente.
  const delCliente = [r.clave_cliente, r.concepto_id && r.descripcion_cliente].filter(Boolean).join(' · ');
  const precio = aVenta ? r.precio_venta : r.precio_unitario;
  const importe = aVenta ? r.importe_venta : r.importe;
  return (
    <tr aria-label={`${r.numero} ${nombre}`}>
      <td className="mono text-sm">{r.numero}</td>
      <td className="text-sm cell-larga">
        <div style={{ paddingLeft: r.nivel * 16 }}>
          {partida ? (
            <button type="button" className="btn btn--ghost btn--sm" style={{ maxWidth: '100%' }} aria-expanded={!cerrada} title={r.descripcion} onClick={onAlternar}>
              {cerrada ? '▸' : '▾'} {r.clave_cliente && <span className="mono text-mute">{r.clave_cliente}</span>} <strong className="truncate">{r.descripcion}</strong>
            </button>
          ) : (
            <>
              <span className="mono">{r.clave ?? 'Fuera de catálogo'}</span>
              {r.version != null && (
                <span className="text-xs text-mute">
                  {' '}
                  · v{r.version}
                  {r.version_fija ? ' elegida' : ''}
                </span>
              )}
              <div className="text-xs text-mute truncate" title={r.descripcion}>
                {r.descripcion}
              </div>
              {delCliente && (
                <div className="text-xs truncate" title={delCliente}>
                  Cliente: {delCliente}
                </div>
              )}
              {r.rechazo && <div className="text-xs">Rechazado: {r.rechazo}</div>}
            </>
          )}
        </div>
      </td>
      <td className="text-sm">{r.unidad ?? ''}</td>
      <td className="is-num mono">
        {partida ? (
          ''
        ) : edita ? (
          <CampoQueGuarda
            className="input mono"
            style={{ width: 110, textAlign: 'right' }}
            inputMode="decimal"
            aria-label={`Cantidad de ${nombre}`}
            title="Hasta seis decimales"
            valor={String(Number(r.cantidad ?? 0))}
            leer={(texto) => leerCantidad(texto) ?? undefined}
            onGuardar={(cantidad) => onCantidad(cantidad!)}
          />
        ) : (
          fmtCantidad(r.cantidad)
        )}
      </td>
      <td className="is-num mono">
        {partida ? (
          ''
        ) : precio == null ? (
          <span className="badge badge--danger">Sin precio</span>
        ) : (
          <>
            {fmtMXN(precio)}
            {!aVenta && r.cambio_de_precio && <div className="text-xs text-mute">hoy {fmtMXN(r.catalogo_precio)}</div>}
          </>
        )}
      </td>
      <td className="is-num mono">{importe == null ? '—' : partida ? <strong>{fmtMXN(importe)}</strong> : fmtMXN(importe)}</td>
      <td className="cell-actions">
        <span className="row gap-4" style={{ justifyContent: 'flex-end' }}>
          {!partida &&
            r.precio_unitario == null &&
            (r.cambio_de_precio ? (
              <span className="text-xs">Ya hay precio</span>
            ) : r.solicitud_id ? (
              <span className="badge badge--info">Pedido</span>
            ) : (
              edita && (
                <button type="button" className="btn btn--sm" disabled={ocupado} aria-label={r.rechazo ? `Pedir otra vez el precio de ${nombre}` : `Pedir precio de ${nombre}`} onClick={onPedir}>
                  {r.rechazo ? 'Pedir otra vez' : 'Pedir precio'}
                </button>
              )
            ))}
          {edita && (
            <>
              <button
                type="button"
                className="btn btn--ghost btn--sm"
                disabled={ocupado}
                aria-label={`Subir ${nombre}`}
                onClick={() => onMover('arriba')}
              >
                ↑
              </button>
              <button
                type="button"
                className="btn btn--ghost btn--sm"
                disabled={ocupado}
                aria-label={`Bajar ${nombre}`}
                onClick={() => onMover('abajo')}
              >
                ↓
              </button>
            </>
          )}
          <button type="button" className="btn btn--sm" aria-label={`Abrir ${nombre}`} onClick={onAbrir}>
            Abrir
          </button>
        </span>
      </td>
    </tr>
  );
}

function Agregar({
  renglones,
  catalogo,
  ocupado,
  onAgregar,
}: {
  readonly renglones: readonly RenglonDeHojaRespuesta[];
  readonly catalogo: readonly ConceptoGlobalRespuesta[];
  readonly ocupado: boolean;
  readonly onAgregar: (peticion: AgregarRenglonPeticion) => void;
}) {
  const [que, setQue] = useState<'concepto' | 'partida' | 'fuera'>('concepto');
  const [en, setEn] = useState('');
  const [descripcion, setDescripcion] = useState('');
  const [unidad, setUnidad] = useState('');
  const partidas = destinosDe(renglones, null);
  const parent_id = partidas.some((p) => p.id === en) ? en : null;
  const listo = descripcion.trim() !== '' && (que === 'partida' || unidad.trim() !== '');

  return (
    <section className="card mb-8" aria-label="Agregar a la hoja">
      <div className="card__body row gap-8" style={{ flexWrap: 'wrap', alignItems: 'flex-start' }}>
        <select
          className="select"
          style={{ width: 'auto' }}
          aria-label="Qué agregar"
          value={que}
          onChange={(e) => setQue(e.target.value as typeof que)}
        >
          <option value="concepto">Concepto del catálogo</option>
          <option value="partida">Partida</option>
          <option value="fuera">Concepto que no está en el catálogo</option>
        </select>
        <select
          className="select"
          style={{ width: 'auto', maxWidth: 260 }}
          aria-label="Dentro de"
          value={parent_id ?? ''}
          onChange={(e) => setEn(e.target.value)}
        >
          <option value="">En la raíz</option>
          {partidas.map((p) => (
            <option key={p.id} value={p.id}>
              {p.numero} {p.descripcion}
            </option>
          ))}
        </select>
        {que === 'concepto' ? (
          <div style={{ flex: 1, minWidth: 260 }}>
            <BuscarConcepto
              catalogo={catalogo}
              etiqueta="Agregar un concepto del catálogo"
              ocupado={ocupado}
              onElegir={(c) => onAgregar({ tipo: 'concepto', parent_id, concepto_id: c.concepto_id })}
            />
          </div>
        ) : (
          <form
            className="row gap-8"
            style={{ flex: 1, minWidth: 260 }}
            onSubmit={(e) => {
              e.preventDefault();
              if (!listo) return;
              onAgregar({
                tipo: que === 'partida' ? 'partida' : 'concepto',
                parent_id,
                descripcion: descripcion.trim(),
                unidad: que === 'fuera' ? unidad.trim() : null,
              });
              setDescripcion('');
              setUnidad('');
            }}
          >
            <input
              className="input"
              style={{ flex: 1 }}
              aria-label={que === 'partida' ? 'Nombre de la partida' : 'Descripción del concepto'}
              placeholder={que === 'partida' ? 'Nombre de la partida' : 'Qué es'}
              value={descripcion}
              onChange={(e) => setDescripcion(e.target.value)}
            />
            {que === 'fuera' && (
              <input
                className="input"
                style={{ width: 90 }}
                maxLength={40}
                aria-label="Unidad"
                placeholder="Unidad"
                value={unidad}
                onChange={(e) => setUnidad(e.target.value)}
              />
            )}
            <button type="submit" className="btn" disabled={!listo || ocupado}>
              Agregar
            </button>
          </form>
        )}
      </div>
    </section>
  );
}
