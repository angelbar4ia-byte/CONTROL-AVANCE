/**
 * Solicitud de cambio (SOV de obra) — el residente pide, Control de obra decide
 * (D-557 a D-559, D-660).
 *
 * Un cambio en obra se pide con un desglose (SOV): varias líneas, de tipos
 * mezclados, bajo un mismo motivo. El residente lo captura **tecleado**; Control
 * de obra lo ve en su bandeja con el detalle por línea y lo autoriza o lo
 * rechaza. Sin plano todavía: eso es la fase S2.
 *
 * ## Autorizar aplica el efecto de siempre
 *
 * Al autorizar, el servidor abre un control de cambio por tipo de línea y los
 * resuelve con el mismo caso de uso del control de cambio: sube el techo
 * autorizado de una actividad, da de alta lo nuevo, o sustituye. **La cantidad
 * del proyecto no se toca.** Control captura la causa (una de las nueve), el
 * impacto y la orden de cambio.
 *
 * ## Control decide cada línea (S2.5)
 *
 * Al resolver, Control autoriza o rechaza **cada línea**: rechazar pide su motivo y
 * autorizar un trabajo fuera de catálogo pide el precio que fija Control (el estimado
 * del residente es solo referencia). Solo lo autorizado abre control de cambio; la
 * solicitud queda autorizada, rechazada o parcial según lo que salga de sus líneas. El
 * residente ve el estatus de cada línea y el motivo de cada rechazo.
 *
 * En la bandeja, cada línea trae el aviso de su parte ya aceptada (convive, no reabre) y
 * «Ver en el plano» abre el Cuantificador con las marcas de esa línea, solo lectura.
 *
 * ## Lo que no se inventa
 *
 * Un trabajo fuera de catálogo se pide con descripción y unidad; nadie escribe
 * claves ni conceptos. Control de obra lo da de alta al autorizar.
 */

import { useMemo, useState, type ReactNode } from 'react';
import { useQueryClient } from '@tanstack/react-query';
import { Link } from 'react-router-dom';

import { useActividadesDeObraApiV1ObrasObraIdActividadesGet } from '@/api/generado/torre/torre';
import { useListarObrasApiV1ObrasGet } from '@/api/generado/obras/obras';
import {
  useCatalogoParaSolicitarApiV1SolicitudesCambioCatalogoGet,
  useLineasDeLaSolicitudApiV1SolicitudesCambioSolicitudIdLineasGet,
  useListarSolicitudesDeCambioApiV1SolicitudesCambioGet,
  useResolverSolicitudDeCambioApiV1SolicitudesCambioSolicitudIdResolverPost,
  useSolicitarCambioDeObraApiV1ObrasObraIdSolicitudesCambioPost,
} from '@/api/generado/solicitudes-cambio/solicitudes-cambio';
import { useDiferenciaDeLaSolicitudApiV1SolicitudesCambioSolicitudIdDiferenciaGet } from '@/api/generado/solicitud-en-plano/solicitud-en-plano';
import type {
  ActividadRespuesta,
  LineaDeSolicitudRespuesta,
  SolicitudEnPlanoRespuesta,
  SolicitudRespuesta,
} from '@/api/generado/modelo';
import type { ErrorApi } from '@/api/cliente';
import { useSesion } from '@/app/sesion';
import type { Rol } from '@/shell/navegacion';
import { useClavesPorRecurso } from '@/lib/idempotencia';
import { ErrorBanner } from '@/lib/ErrorBanner';
import { Modal } from '@/lib/Modal';
import { SelectorObra } from '@/lib/SelectorObra';
import { fmtFecha, fmtMXN, fmtNum } from '@/lib/formato';
import { EntregaAlErp } from './EntregaAlErp';
import { EnlaceAlPrecioM2 } from './EnlaceAlPrecioM2';
import { puedeEntregar } from './entregaAlErp';
import { IngenieriaParaCompras } from './IngenieriaParaCompras';
import {
  autorizacionCompleta,
  CAUSAS,
  cuerpoDeDecisiones,
  DECISION_INICIAL,
  decisionCompleta,
  direccionDelPlano,
  direccionParaCuantificarAmpliacion,
  TIPOS_DE_AMPLIACION,
  estatusResultante,
  etiquetaCausa,
  etiquetaEstatusDeLinea,
  etiquetaEstatusSolicitud,
  etiquetaTipoDeLinea,
  lineaCompleta,
  lineaParaEnviar,
  lineaVacia,
  puedeRecalcularIngenieria,
  puedeResolverSolicitud,
  puedeVerIngenieria,
  pideElPrecio,
  puedeSolicitar,
  tieneIngenieria,
  solicitudCompleta,
  tonoEstatusDeLinea,
  tonoEstatusSolicitud,
  TIPOS_DE_LINEA,
  type DecisionForm,
  type FormularioLinea,
  type TipoDeLinea,
} from './reglas';

const TAB_ENTREGA = 'entrega-erp';

const TABS: readonly { readonly valor: string; readonly etiqueta: string }[] = [
  { valor: 'solicitada', etiqueta: 'Por resolver' },
  { valor: 'autorizada', etiqueta: 'Autorizadas' },
  { valor: 'parcial', etiqueta: 'Parciales' },
  { valor: 'rechazada', etiqueta: 'Rechazadas' },
  { valor: 'todas', etiqueta: 'Todas' },
];

type Dialogo =
  | { readonly tipo: 'autorizar'; readonly solicitud: SolicitudRespuesta }
  | { readonly tipo: 'rechazar'; readonly solicitud: SolicitudRespuesta }
  | null;

export default function SolicitudesDeCambio() {
  const { sesion } = useSesion();
  const idempotente = useClavesPorRecurso();

  // Al que no resuelve, lo ya resuelto se le desaparecía: su lista abre con todas.
  // Se deriva y no se fija al montar: al recargar, la sesión llega después.
  const [elegida, setTab] = useState<string | null>(null);
  const tab = elegida ?? (sesion && puedeResolverSolicitud(sesion.rol) ? 'solicitada' : 'todas');
  const [abierta, setAbierta] = useState<string | null>(null);
  const [dialogo, setDialogo] = useState<Dialogo>(null);
  const [nueva, setNueva] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [aviso, setAviso] = useState<string | null>(null);

  const consulta = useListarSolicitudesDeCambioApiV1SolicitudesCambioGet<
    SolicitudRespuesta[],
    ErrorApi
  >(
    { estatus: tab === 'todas' || tab === TAB_ENTREGA ? undefined : tab },
    { query: { enabled: tab !== TAB_ENTREGA } },
  );
  const obrasQ = useListarObrasApiV1ObrasGet();
  const clienteDeConsultas = useQueryClient();
  const claveDeObra = useMemo(
    () => new Map((obrasQ.data ?? []).map((o) => [o.id, o.clave])),
    [obrasQ.data],
  );

  const resolver = useResolverSolicitudDeCambioApiV1SolicitudesCambioSolicitudIdResolverPost<ErrorApi>({
    mutation: {
      onSuccess: (efecto) => {
        setError(null);
        setDialogo(null);
        setAviso(
          efecto.estatus === 'parcial'
            ? `Solicitud parcial: ${efecto.lineas_autorizadas} línea(s) autorizada(s) ya se aplicaron en la obra y ${efecto.lineas_rechazadas} se rechazaron con su motivo.`
            : efecto.estatus === 'autorizada'
              ? 'Solicitud autorizada: el cambio ya se aplicó en la obra.'
              : 'Solicitud rechazada: el residente ve el motivo.',
        );
        void consulta.refetch();
        // Las líneas ya vistas quedaron viejas: ahora traen su estatus y, en una ampliación, lo que se creó.
        void clienteDeConsultas.invalidateQueries({
          predicate: (q) => String(q.queryKey[0] ?? '').startsWith('/api/v1/solicitudes-cambio/'),
        });
      },
      onError: (err) => setError(err.message),
    },
    ...idempotente,
  });

  if (!sesion) return null;
  const resuelve = puedeResolverSolicitud(sesion.rol);
  const solicita = puedeSolicitar(sesion.rol);
  const solicitudes = consulta.data ?? [];
  const entrega = puedeEntregar(sesion.rol);
  const tabs = entrega ? [...TABS, { valor: TAB_ENTREGA, etiqueta: 'Entrega al ERP' }] : TABS;

  return (
    <div className="page">
      <div className="page__header">
        <div className="page__titlewrap">
          <div className="page__eyebrow mono">{resuelve ? 'Control de obra' : 'Mi trabajo'}</div>
          <h1 className="page__title">Solicitud de cambio</h1>
          <div className="page__subtitle">
            El desglose de lo que hace falta cambiar en la obra (SOV): más
            cantidad, partidas del catálogo que faltaban, trabajo fuera de
            catálogo o una sustitución. El residente lo pide; Control de obra lo
            autoriza con causa, impacto y orden de cambio, y al autorizar se
            aplica en la obra. El proyecto no cambia hasta entonces.
          </div>
        </div>
        {solicita && (
          <div className="page__actions">
            <button type="button" className="btn btn--primary" onClick={() => setNueva(true)}>
              Nueva solicitud
            </button>
          </div>
        )}
      </div>

      {consulta.error && <ErrorBanner mensaje={consulta.error.message} />}
      {error && <ErrorBanner mensaje={error} />}
      {aviso && (
        <div className="mb-8" role="status">
          <span className="badge badge--ok">Listo</span> {aviso}
        </div>
      )}

      <div className="tabs mb-8" role="tablist" aria-label="Solicitudes de cambio">
        {tabs.map((t) => (
          <button
            key={t.valor}
            type="button"
            role="tab"
            aria-selected={tab === t.valor}
            className={`tabs__tab${tab === t.valor ? ' is-active' : ''}`}
            onClick={() => setTab(t.valor)}
          >
            {t.etiqueta}
          </button>
        ))}
      </div>

      {tab === TAB_ENTREGA ? (
        <EntregaAlErp />
      ) : consulta.isLoading ? (
        <div className="text-mute text-sm" style={{ padding: 24 }}>
          Cargando…
        </div>
      ) : solicitudes.length === 0 ? (
        <div className="empty">
          <div className="empty-title">Nada en esta pestaña</div>
          <div className="empty-sub">
            {tab === 'solicitada'
              ? resuelve
                ? 'No hay solicitudes esperando resolución.'
                : 'No tienes solicitudes por resolver.'
              : 'Cambia de pestaña para ver otras.'}
          </div>
        </div>
      ) : (
        <div className="table-wrap">
          <div className="table-scroll">
            <table className="table" style={{ minWidth: 'max-content' }}>
              <thead>
                <tr>
                  <th style={{ minWidth: 30 }} />
                  <th style={{ minWidth: 90 }}>Obra</th>
                  <th style={{ minWidth: 300 }}>Motivo</th>
                  <th className="is-num" style={{ minWidth: 80 }}>
                    Líneas
                  </th>
                  <th style={{ minWidth: 180 }}>Causa</th>
                  <th style={{ minWidth: 110 }}>Pedida</th>
                  <th style={{ minWidth: 120 }}>Estatus</th>
                  <th style={{ minWidth: 140 }}>Orden de cambio</th>
                  {resuelve && <th className="cell-actions" style={{ minWidth: 200 }} />}
                </tr>
              </thead>
              <tbody>
                {solicitudes.map((s) => (
                  <FilaSolicitud
                    key={s.id}
                    solicitud={s}
                    obra={claveDeObra.get(s.obra_id) ?? '—'}
                    abierta={abierta === s.id}
                    resuelve={resuelve}
                    rol={sesion.rol}
                    onAlternar={() => setAbierta(abierta === s.id ? null : s.id)}
                    onAutorizar={() => setDialogo({ tipo: 'autorizar', solicitud: s })}
                    onRechazar={() => setDialogo({ tipo: 'rechazar', solicitud: s })}
                  />
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {nueva && (
        <NuevaSolicitud
          onCerrar={() => setNueva(false)}
          onEnviada={() => {
            setNueva(false);
            setError(null);
            setAviso('Solicitud enviada a Control de obra.');
            setTab('solicitada');
            void consulta.refetch();
          }}
          onError={setError}
        />
      )}

      {dialogo?.tipo === 'autorizar' && (
        <DialogoAutorizar
          solicitud={dialogo.solicitud}
          guardando={resolver.isPending}
          onCerrar={() => setDialogo(null)}
          onConfirmar={(datos) =>
            resolver.mutate({
              solicitudId: dialogo.solicitud.id,
              data: { autorizada: true, ...datos },
            })
          }
        />
      )}

      {dialogo?.tipo === 'rechazar' && (
        <DialogoRechazar
          solicitud={dialogo.solicitud}
          guardando={resolver.isPending}
          onCerrar={() => setDialogo(null)}
          onConfirmar={(nota) =>
            resolver.mutate({
              solicitudId: dialogo.solicitud.id,
              data: { autorizada: false, nota },
            })
          }
        />
      )}
    </div>
  );
}

function FilaSolicitud({
  solicitud,
  obra,
  abierta,
  resuelve,
  rol,
  onAlternar,
  onAutorizar,
  onRechazar,
}: {
  readonly solicitud: SolicitudRespuesta;
  readonly obra: string;
  readonly abierta: boolean;
  readonly resuelve: boolean;
  readonly rol: Rol;
  readonly onAlternar: () => void;
  readonly onAutorizar: () => void;
  readonly onRechazar: () => void;
}) {
  // Costos solo lee la solicitud: la vista de diferencia del plano es del residente y de Control.
  const detalle = useDetalleDeLineas(solicitud.id, abierta, rol !== 'costos');
  const [seccion, setSeccion] = useState<'lineas' | 'ingenieria'>('lineas');
  const conIngenieria = puedeVerIngenieria(rol) && tieneIngenieria(solicitud.estatus);

  // La causa que cuenta es la que confirmó Control; mientras tanto, la que propuso el residente.
  const causa = solicitud.causa ?? solicitud.causa_propuesta;

  return (
    <>
      <tr>
        <td>
          <button
            type="button"
            className="btn btn--ghost btn--sm"
            aria-expanded={abierta}
            aria-label={`Líneas de ${solicitud.motivo}`}
            onClick={onAlternar}
          >
            {abierta ? '▾' : '▸'}
          </button>
        </td>
        <td className="mono text-xs">{obra}</td>
        <td>{solicitud.motivo}</td>
        <td className="is-num tnum">
          {solicitud.renglones ?? 0}
          {solicitud.estatus === 'parcial' && (
            <span className="text-mute text-xs">
              {' '}
              ({solicitud.renglones_autorizados} aut. · {solicitud.renglones_rechazados} rech.)
            </span>
          )}
        </td>
        <td className="text-sm">
          {etiquetaCausa(causa)}
          {!solicitud.causa && solicitud.causa_propuesta && (
            <span className="text-mute text-xs"> (propuesta)</span>
          )}
        </td>
        <td className="text-xs">{fmtFecha(solicitud.solicitado_en)}</td>
        <td>
          <span className={`badge badge--${tonoEstatusSolicitud(solicitud.estatus)}`}>
            {etiquetaEstatusSolicitud(solicitud.estatus)}
          </span>
        </td>
        <td className="mono text-xs">
          {solicitud.orden_cambio ?? <span className="text-mute">—</span>}
        </td>
        {resuelve && (
          <td className="cell-actions">
            {solicitud.estatus === 'solicitada' ? (
              <div className="row gap-4">
                <button type="button" className="btn btn--accent btn--sm" onClick={onAutorizar}>
                  Autorizar
                </button>
                <button type="button" className="btn btn--danger btn--sm" onClick={onRechazar}>
                  Rechazar
                </button>
              </div>
            ) : (
              <span className="text-faint text-sm">—</span>
            )}
          </td>
        )}
      </tr>
      {abierta && (
        <tr style={{ background: 'var(--c-panel-2)' }}>
          <td colSpan={resuelve ? 9 : 8}>
            <div className="col gap-2" style={{ padding: '8px 0 8px 28px' }}>
              {solicitud.estatus === 'rechazada' && solicitud.nota_resolucion && (
                <div role="status">
                  <span className="badge badge--danger">Motivo del rechazo</span>{' '}
                  {solicitud.nota_resolucion}
                </div>
              )}
              {(solicitud.estatus === 'autorizada' || solicitud.estatus === 'parcial') &&
                solicitud.impacto && (
                  <div role="status">
                    <span className="badge badge--ok">Impacto</span> {solicitud.impacto}
                  </div>
                )}
              {conIngenieria && (
                <div className="tabs" role="tablist" aria-label="Detalle de la solicitud">
                  <button
                    type="button"
                    role="tab"
                    aria-selected={seccion === 'lineas'}
                    className={`tabs__tab${seccion === 'lineas' ? ' is-active' : ''}`}
                    onClick={() => setSeccion('lineas')}
                  >
                    Líneas
                  </button>
                  <button
                    type="button"
                    role="tab"
                    aria-selected={seccion === 'ingenieria'}
                    className={`tabs__tab${seccion === 'ingenieria' ? ' is-active' : ''}`}
                    data-testid="tab-ingenieria-para-compras"
                    onClick={() => setSeccion('ingenieria')}
                  >
                    Ingeniería para compras
                  </button>
                </div>
              )}
              {conIngenieria && seccion === 'ingenieria' ? (
                <IngenieriaParaCompras
                  solicitudId={solicitud.id}
                  puedeRecalcular={puedeRecalcularIngenieria(rol)}
                />
              ) : detalle.cargando ? (
                <span className="text-mute text-xs">Cargando líneas…</span>
              ) : (
                detalle.lineas.map((linea) => (
                  <DetalleDeLinea
                    key={linea.id}
                    linea={linea}
                    obraId={solicitud.obra_id}
                    solicitudId={solicitud.id}
                    renglon={detalle.renglones.get(linea.id)}
                    ubicaciones={detalle.ubicaciones.get(linea.id) ?? []}
                    notaDeLaSolicitud={
                      solicitud.estatus === 'rechazada' ? solicitud.nota_resolucion : null
                    }
                  />
                ))
              )}
            </div>
          </td>
        </tr>
      )}
    </>
  );
}

type Renglon = SolicitudEnPlanoRespuesta['renglones'][number];
type Ubicacion = SolicitudEnPlanoRespuesta['ubicaciones'][number];

/**
 * Las líneas de una solicitud con lo que Control necesita para decidir: el aviso de la parte
 * ya aceptada y dónde están las marcas. Las líneas salen de `/lineas`; el aviso y las
 * ubicaciones, de la vista de diferencia (la misma que el residente ve al armar el borrador).
 */
function useDetalleDeLineas(solicitudId: string, habilitado: boolean, conDiferencia = true) {
  const lineasQ = useLineasDeLaSolicitudApiV1SolicitudesCambioSolicitudIdLineasGet<
    LineaDeSolicitudRespuesta[],
    ErrorApi
  >(solicitudId, { query: { enabled: habilitado } });
  const diferenciaQ = useDiferenciaDeLaSolicitudApiV1SolicitudesCambioSolicitudIdDiferenciaGet<
    SolicitudEnPlanoRespuesta,
    ErrorApi
  >(solicitudId, { query: { enabled: habilitado && conDiferencia } });
  const renglones = useMemo(
    () => new Map<string, Renglon>((diferenciaQ.data?.renglones ?? []).map((r) => [r.id, r])),
    [diferenciaQ.data],
  );
  const ubicaciones = useMemo(() => {
    const porLinea = new Map<string, Ubicacion[]>();
    for (const u of diferenciaQ.data?.ubicaciones ?? []) {
      porLinea.set(u.linea_id, [...(porLinea.get(u.linea_id) ?? []), u]);
    }
    return porLinea;
  }, [diferenciaQ.data]);
  return {
    cargando: lineasQ.isLoading,
    lineas: lineasQ.data ?? [],
    renglones,
    ubicaciones,
  };
}

function DetalleDeLinea({
  linea,
  obraId,
  solicitudId,
  renglon,
  ubicaciones = [],
  notaDeLaSolicitud = null,
  children,
}: {
  readonly linea: LineaDeSolicitudRespuesta;
  /** El motivo que ya se muestra arriba (rechazo de toda la solicitud): no se repite en cada línea. */
  readonly notaDeLaSolicitud?: string | null;
  readonly obraId?: string;
  readonly solicitudId?: string;
  readonly renglon?: Renglon;
  readonly ubicaciones?: readonly Ubicacion[];
  readonly children?: ReactNode;
}) {
  const nombre = linea.descripcion ?? linea.actividad_descripcion ?? '—';
  const esExtra = linea.tipo === 'extra_catalogo';
  const estimado = Number(linea.precio_unitario);
  const aviso = renglon?.aviso_de_parte;
  const estatusLinea = linea.estatus ?? 'pendiente';
  return (
    <div className="col gap-2 text-xs" data-testid="linea-de-solicitud">
      <div className="row gap-8" style={{ alignItems: 'center', flexWrap: 'wrap' }}>
        <span className="badge badge--outline">{etiquetaTipoDeLinea(linea.tipo)}</span>
        {estatusLinea !== 'pendiente' && (
          <span className={`badge badge--${tonoEstatusDeLinea(estatusLinea)}`} data-testid="estatus-de-linea">
            {etiquetaEstatusDeLinea(estatusLinea)}
          </span>
        )}
        <span className="mono">{linea.concepto_clave ?? ''}</span>
        <span>{nombre}</span>
        <span className="text-mute">
          {esExtra ? 'necesita' : 'cant.'} {fmtNum(linea.cantidad)} {linea.unidad_clave ?? ''}
        </span>
        {esExtra && linea.cant_base !== null && linea.cant_base !== undefined && (
          <span className="text-mute">
            base {fmtNum(linea.cant_base)} · programada {fmtNum(linea.cant_programada)}
            {linea.cant_autorizada !== null && linea.cant_autorizada !== undefined
              ? ` · techo autorizado ${fmtNum(linea.cant_autorizada)}`
              : ''}
          </span>
        )}
        {linea.sustituye_descripcion && (
          <span className="text-mute">reemplaza: {linea.sustituye_descripcion}</span>
        )}
      </div>
      <div className="text-mute">Por qué: {linea.justificacion}</div>
      {linea.tipo === 'ampliacion' && (
        <div className="col gap-2" data-testid="detalle-de-ampliacion">
          <div className="text-mute">
            {linea.ampliacion_tipo === 'etapa'
              ? `Etapa nueva en el nivel ${linea.ampliacion_nivel_descripcion ?? ''}`
              : 'Nivel nuevo de la obra'}
            : {fmtNum(linea.cantidad)} m² estimados.
          </div>
          {linea.cotizacion_referencia != null && (
            <div data-testid="cotizacion-de-referencia">
              <span className="badge badge--info">Cotización de referencia</span>{' '}
              {fmtMXN(linea.cotizacion_referencia)}
              {linea.precio_m2_referencia != null && ` (${fmtMXN(linea.precio_m2_referencia)} por m²)`}{' '}
              <span className="text-mute">Solo referencia: no se cobra desde aquí.</span>
            </div>
          )}
          {obraId && <EnlaceAlPrecioM2 obraId={obraId} />}
          {estatusLinea === 'autorizada' && (linea.nivel_creado_id || linea.etapa_creada_id) && (
            <div className="row gap-8" style={{ alignItems: 'center', flexWrap: 'wrap' }}>
              <span className="badge badge--ok" data-testid="ampliacion-creada">
                {linea.nivel_creado_id
                  ? `Nivel creado: ${linea.nivel_creado_clave ?? ''} ${linea.nivel_creado_descripcion ?? ''}`
                  : `Etapa creada: ${linea.etapa_creada_clave ?? ''} ${linea.etapa_creada_descripcion ?? ''}`}
              </span>
              {obraId && (
                <Link
                  className="btn btn--ghost btn--sm"
                  data-testid="ir-a-cuantificar"
                  to={direccionParaCuantificarAmpliacion(obraId)}
                >
                  Ir a cuantificar
                </Link>
              )}
            </div>
          )}
        </div>
      )}
      {estimado > 0 && (
        <div className="text-mute">Estimado del residente (solo referencia): {fmtMXN(linea.precio_unitario)}</div>
      )}
      {estatusLinea === 'autorizada' && linea.precio_autorizado != null && (
        <div data-testid="precio-de-control">
          <span className="badge badge--ok">Precio fijado por Control</span> {fmtMXN(linea.precio_autorizado)}
        </div>
      )}
      {estatusLinea === 'rechazada' && linea.nota_resolucion && linea.nota_resolucion !== notaDeLaSolicitud && (
        <div data-testid="motivo-del-rechazo-de-linea">
          <span className="badge badge--danger">Motivo del rechazo</span> {linea.nota_resolucion}
        </div>
      )}
      {linea.adjunto_url && <div className="text-mute">Adjunto: {linea.adjunto_url}</div>}
      {aviso && (
        <div className="badge badge--warn" role="note" data-testid="aviso-de-parte">
          Parte ya aceptada ({aviso.estado.replace(/_/g, ' ')}): {aviso.texto}
        </div>
      )}
      {obraId && solicitudId && ubicaciones.length > 0 && (
        <div className="row gap-8" style={{ flexWrap: 'wrap' }}>
          {ubicaciones.map((u) => (
            <Link
              key={`${u.linea_id}-${u.plano_id}`}
              className="btn btn--ghost btn--sm"
              data-testid="ver-en-el-plano"
              to={direccionDelPlano(obraId, u.plano_id, solicitudId, u.linea_id)}
            >
              Ver en el plano {u.plano_nombre} ({u.marcas} {u.marcas === 1 ? 'marca' : 'marcas'})
            </Link>
          ))}
        </div>
      )}
      {children}
    </div>
  );
}

// ---------------------------------------------------------------------------
// El residente captura
// ---------------------------------------------------------------------------

function NuevaSolicitud({
  onCerrar,
  onEnviada,
  onError,
}: {
  readonly onCerrar: () => void;
  readonly onEnviada: () => void;
  readonly onError: (mensaje: string) => void;
}) {
  const [obraId, setObraId] = useState('');
  const [motivo, setMotivo] = useState('');
  const [causa, setCausa] = useState('');
  const [nivelId, setNivelId] = useState('');
  const [etapaId, setEtapaId] = useState('');
  const [lineas, setLineas] = useState<readonly FormularioLinea[]>([lineaVacia()]);

  const actividadesQ = useActividadesDeObraApiV1ObrasObraIdActividadesGet<
    ActividadRespuesta[],
    ErrorApi
  >(obraId, undefined, { query: { enabled: obraId !== '' } });
  // El residente solo elige: los endpoints de catálogo son de Control de obra y Costos.
  const catalogoQ = useCatalogoParaSolicitarApiV1SolicitudesCambioCatalogoGet({
    query: { staleTime: 60_000 },
  });
  const catalogo = catalogoQ.data;

  const actividades = useMemo(
    () => (actividadesQ.data ?? []).filter((a) => a.estatus !== 'concluida'),
    [actividadesQ.data],
  );

  const pedir = useSolicitarCambioDeObraApiV1ObrasObraIdSolicitudesCambioPost<ErrorApi>({
    mutation: { onSuccess: onEnviada, onError: (err) => onError(err.message) },
  });

  function cambiar(indice: number, cambios: Partial<FormularioLinea>): void {
    setLineas((previas) => previas.map((l, i) => (i === indice ? { ...l, ...cambios } : l)));
  }

  const completa = obraId !== '' && solicitudCompleta(motivo, lineas);

  return (
    <Modal titulo="Nueva solicitud de cambio" onCerrar={onCerrar}>
      <div className="sheet__body" style={{ maxHeight: '70vh', overflowY: 'auto' }}>
        <SelectorObra
          id="sc-obra"
          etiqueta="Obra"
          valor={obraId}
          onCambio={(id) => {
            setObraId(id);
            setLineas([lineaVacia()]);
          }}
          requerido
        />

        <div className="field mt-8">
          <label className="field__label" htmlFor="sc-motivo">
            Por qué hace falta
          </label>
          <textarea
            id="sc-motivo"
            className="input"
            rows={2}
            value={motivo}
            onChange={(e) => setMotivo(e.target.value)}
            placeholder="Faltó el eje 3 y apareció un muro que el proyecto no traía"
          />
          <span className="field__hint">
            Quien autoriza no estuvo en la obra: esto es todo lo que va a tener
            para decidir.
          </span>
        </div>

        <div className="row gap-8 mt-8" style={{ flexWrap: 'wrap' }}>
          <div className="field" style={{ minWidth: 220 }}>
            <label className="field__label" htmlFor="sc-causa">
              Causa (opcional)
            </label>
            <select
              id="sc-causa"
              className="select"
              value={causa}
              onChange={(e) => setCausa(e.target.value)}
            >
              <option value="">No sé / que decida Control</option>
              {CAUSAS.map((c) => (
                <option key={c.valor} value={c.valor}>
                  {c.etiqueta}
                </option>
              ))}
            </select>
            <span className="field__hint">Control de obra la confirma al autorizar.</span>
          </div>
          <div className="field" style={{ minWidth: 180 }}>
            <label className="field__label" htmlFor="sc-nivel">
              Nivel (opcional)
            </label>
            <select
              id="sc-nivel"
              className="select"
              value={nivelId}
              onChange={(e) => setNivelId(e.target.value)}
            >
              <option value="">—</option>
              {(catalogo?.niveles ?? []).map((n) => (
                <option key={n.id} value={n.id}>
                  {n.descripcion}
                </option>
              ))}
            </select>
          </div>
          <div className="field" style={{ minWidth: 180 }}>
            <label className="field__label" htmlFor="sc-etapa">
              Etapa (opcional)
            </label>
            <select
              id="sc-etapa"
              className="select"
              value={etapaId}
              onChange={(e) => setEtapaId(e.target.value)}
            >
              <option value="">—</option>
              {(catalogo?.etapas ?? []).map((e) => (
                <option key={e.id} value={e.id}>
                  {e.descripcion}
                </option>
              ))}
            </select>
          </div>
        </div>

        <h3 className="mt-8" style={{ fontSize: 14 }}>
          Líneas del cambio
        </h3>
        {lineas.map((linea, i) => (
          <LineaEditable
            key={i}
            numero={i + 1}
            linea={linea}
            actividades={actividades}
            conceptos={catalogo?.conceptos ?? []}
            unidades={catalogo?.unidades ?? []}
            niveles={catalogo?.niveles ?? []}
            sinObra={obraId === ''}
            puedeQuitar={lineas.length > 1}
            onCambio={(cambios) => cambiar(i, cambios)}
            onQuitar={() => setLineas((previas) => previas.filter((_, j) => j !== i))}
          />
        ))}
        <button
          type="button"
          className="btn btn--sm mt-8"
          onClick={() => setLineas((previas) => [...previas, lineaVacia()])}
        >
          Agregar línea
        </button>
      </div>

      <div className="sheet__footer">
        <button type="button" className="btn" onClick={onCerrar}>
          Cancelar
        </button>
        <button
          type="button"
          className="btn btn--primary"
          disabled={!completa || pedir.isPending}
          onClick={() =>
            pedir.mutate({
              obraId,
              data: {
                motivo: motivo.trim(),
                causa_propuesta: causa === '' ? null : causa,
                nivel_id: nivelId === '' ? null : nivelId,
                etapa_id: etapaId === '' ? null : etapaId,
                lineas: lineas.map(lineaParaEnviar),
              },
            } as never)
          }
        >
          {pedir.isPending ? 'Enviando…' : 'Enviar a Control de obra'}
        </button>
      </div>
    </Modal>
  );
}

function LineaEditable({
  numero,
  linea,
  actividades,
  conceptos,
  unidades,
  niveles,
  sinObra,
  puedeQuitar,
  onCambio,
  onQuitar,
}: {
  readonly numero: number;
  readonly linea: FormularioLinea;
  readonly actividades: readonly ActividadRespuesta[];
  readonly conceptos: readonly { readonly id: string; readonly clave: string; readonly descripcion?: string | null }[];
  readonly unidades: readonly { readonly id: string; readonly clave: string; readonly nombre?: string | null }[];
  readonly niveles: readonly { readonly id: string; readonly clave: string; readonly descripcion?: string | null }[];
  readonly sinObra: boolean;
  readonly puedeQuitar: boolean;
  readonly onCambio: (cambios: Partial<FormularioLinea>) => void;
  readonly onQuitar: () => void;
}) {
  const id = (campo: string) => `sc-l${numero}-${campo}`;
  const necesitaActividad = linea.tipo === 'extra_catalogo';
  const actividad = actividades.find((a) => a.id === linea.actividadId);

  return (
    <fieldset
      className="col gap-2 mt-8"
      style={{ border: '1px solid var(--c-line, #ccc)', borderRadius: 6, padding: 8 }}
      aria-label={`Línea ${numero}`}
    >
      <div className="row gap-8" style={{ flexWrap: 'wrap', alignItems: 'flex-end' }}>
        <div className="field" style={{ minWidth: 260 }}>
          <label className="field__label" htmlFor={id('tipo')}>
            Línea {numero}: qué se pide
          </label>
          <select
            id={id('tipo')}
            className="select"
            value={linea.tipo}
            onChange={(e) => onCambio({ ...lineaVacia(e.target.value as TipoDeLinea), cantidad: linea.cantidad, justificacion: linea.justificacion })}
          >
            {TIPOS_DE_LINEA.map((t) => (
              <option key={t.valor} value={t.valor}>
                {t.etiqueta}
              </option>
            ))}
          </select>
        </div>
        {puedeQuitar && (
          <button type="button" className="btn btn--ghost btn--sm" onClick={onQuitar}>
            Quitar
          </button>
        )}
      </div>

      {necesitaActividad && (
        <div className="field">
          <label className="field__label" htmlFor={id('actividad')}>
            Actividad
          </label>
          <select
            id={id('actividad')}
            className="select"
            value={linea.actividadId}
            disabled={sinObra}
            onChange={(e) => onCambio({ actividadId: e.target.value })}
          >
            <option value="">{sinObra ? 'Elige primero la obra' : 'Elige la actividad…'}</option>
            {actividades.map((a) => (
              <option key={a.id} value={a.id}>
                {a.concepto_clave ?? ''} {a.descripcion ?? ''} (base {fmtNum(a.cant_base)})
              </option>
            ))}
          </select>
          {actividad && (
            <span className="field__hint">
              Base {fmtNum(actividad.cant_base)} · programada {fmtNum(actividad.cant_programada)}. Pide la
              cantidad <strong>total</strong> que necesitas, no solo la diferencia.
            </span>
          )}
        </div>
      )}

      {linea.tipo === 'sustitucion' && (
        <div className="field">
          <label className="field__label" htmlFor={id('sustituye')}>
            Actividad que se reemplaza
          </label>
          <select
            id={id('sustituye')}
            className="select"
            value={linea.sustituyeA}
            disabled={sinObra}
            onChange={(e) => onCambio({ sustituyeA: e.target.value })}
          >
            <option value="">{sinObra ? 'Elige primero la obra' : 'Elige la actividad…'}</option>
            {actividades.map((a) => (
              <option key={a.id} value={a.id}>
                {a.concepto_clave ?? ''} {a.descripcion ?? ''}
              </option>
            ))}
          </select>
        </div>
      )}

      {(linea.tipo === 'alta_catalogo' || linea.tipo === 'sustitucion') && (
        <div className="field">
          <label className="field__label" htmlFor={id('concepto')}>
            {linea.tipo === 'sustitucion' ? 'Concepto nuevo (opcional si describes)' : 'Concepto del catálogo'}
          </label>
          <select
            id={id('concepto')}
            className="select"
            value={linea.conceptoId}
            onChange={(e) => onCambio({ conceptoId: e.target.value })}
          >
            <option value="">Elige el concepto…</option>
            {conceptos.map((c) => (
              <option key={c.id} value={c.id}>
                {c.clave} · {c.descripcion}
              </option>
            ))}
          </select>
        </div>
      )}

      {(linea.tipo === 'fuera_catalogo' || linea.tipo === 'sustitucion') && (
        <div className="field">
          <label className="field__label" htmlFor={id('descripcion')}>
            Descripción del trabajo
          </label>
          <input
            id={id('descripcion')}
            className="input"
            value={linea.descripcion}
            onChange={(e) => onCambio({ descripcion: e.target.value })}
            placeholder="Demoler muro que el proyecto no traía"
          />
          {linea.tipo === 'fuera_catalogo' && (
            <span className="field__hint">
              No inventes claves: Control de obra lo da de alta al autorizar.
            </span>
          )}
        </div>
      )}

      {linea.tipo === 'ampliacion' && (
        <>
          <div className="field" style={{ maxWidth: 320 }}>
            <label className="field__label" htmlFor={id('amp-tipo')}>
              Qué se amplía
            </label>
            <select
              id={id('amp-tipo')}
              className="select"
              value={linea.ampliacionTipo}
              onChange={(e) =>
                onCambio({
                  ampliacionTipo: e.target.value as FormularioLinea['ampliacionTipo'],
                  ampliacionNivelId: '',
                })
              }
            >
              {TIPOS_DE_AMPLIACION.map((t) => (
                <option key={t.valor} value={t.valor}>
                  {t.etiqueta}
                </option>
              ))}
            </select>
          </div>
          {linea.ampliacionTipo === 'etapa' && (
            <div className="field">
              <label className="field__label" htmlFor={id('amp-nivel')}>
                Nivel donde va la etapa
              </label>
              <select
                id={id('amp-nivel')}
                className="select"
                value={linea.ampliacionNivelId}
                onChange={(e) => onCambio({ ampliacionNivelId: e.target.value })}
              >
                <option value="">Elige el nivel…</option>
                {niveles.map((n) => (
                  <option key={n.id} value={n.id}>
                    {n.clave} · {n.descripcion}
                  </option>
                ))}
              </select>
            </div>
          )}
          <div className="field">
            <label className="field__label" htmlFor={id('descripcion')}>
              {linea.ampliacionTipo === 'etapa' ? 'Nombre de la etapa nueva' : 'Nombre del nivel nuevo'}
            </label>
            <input
              id={id('descripcion')}
              className="input"
              value={linea.descripcion}
              onChange={(e) => onCambio({ descripcion: e.target.value })}
              placeholder={linea.ampliacionTipo === 'etapa' ? 'Ampliación de la cochera' : 'Nivel 3 de la ampliación'}
            />
            <span className="field__hint">
              Es una ampliación de esta misma obra. Al autorizar, Control de obra la da de alta en el
              árbol de la obra y ahí se cuantifican sus m² con su propio presupuesto. La causa se
              captura en «Por qué esta línea».
            </span>
          </div>
        </>
      )}

      <div className="row gap-8" style={{ flexWrap: 'wrap' }}>
        <div className="field" style={{ maxWidth: 160 }}>
          <label className="field__label" htmlFor={id('cantidad')}>
            {linea.tipo === 'ampliacion'
              ? 'm² estimados'
              : necesitaActividad
                ? 'Cantidad total que necesitas'
                : 'Cantidad'}
          </label>
          <input
            id={id('cantidad')}
            className="input"
            type="number"
            min={0}
            step="any"
            value={linea.cantidad}
            onChange={(e) => onCambio({ cantidad: e.target.value })}
          />
        </div>
        {linea.tipo === 'fuera_catalogo' && (
          <div className="field" style={{ maxWidth: 200 }}>
            <label className="field__label" htmlFor={id('unidad')}>
              Unidad
            </label>
            <select
              id={id('unidad')}
              className="select"
              value={linea.unidadId}
              onChange={(e) => onCambio({ unidadId: e.target.value })}
            >
              <option value="">Elige…</option>
              {unidades.map((u) => (
                <option key={u.id} value={u.id}>
                  {u.clave} · {u.nombre}
                </option>
              ))}
            </select>
          </div>
        )}
      </div>

      <div className="field">
        <label className="field__label" htmlFor={id('justificacion')}>
          Por qué esta línea
        </label>
        <input
          id={id('justificacion')}
          className="input"
          value={linea.justificacion}
          onChange={(e) => onCambio({ justificacion: e.target.value })}
        />
      </div>

      <div className="field">
        <label className="field__label" htmlFor={id('adjunto')}>
          Adjunto (opcional)
        </label>
        <input
          id={id('adjunto')}
          className="input"
          value={linea.adjunto}
          onChange={(e) => onCambio({ adjunto: e.target.value })}
          placeholder="Enlace a la foto o al plano marcado"
        />
      </div>
      {!lineaCompleta(linea) && (
        <span className="field__hint">Completa esta línea para poder enviar.</span>
      )}
    </fieldset>
  );
}

// ---------------------------------------------------------------------------
// Control de obra resuelve
// ---------------------------------------------------------------------------

function DialogoAutorizar({
  solicitud,
  guardando,
  onCerrar,
  onConfirmar,
}: {
  readonly solicitud: SolicitudRespuesta;
  readonly guardando: boolean;
  readonly onCerrar: () => void;
  readonly onConfirmar: (datos: {
    causa: never;
    impacto: string;
    orden_cambio: string;
    nota?: string;
    descuenta_ejecutado?: boolean;
    lineas: ReturnType<typeof cuerpoDeDecisiones>;
  }) => void;
}) {
  const [causa, setCausa] = useState(solicitud.causa_propuesta ?? '');
  const [impacto, setImpacto] = useState('');
  const [orden, setOrden] = useState('');
  const [nota, setNota] = useState('');
  const [descuenta, setDescuenta] = useState(false);

  const detalle = useDetalleDeLineas(solicitud.id, true);
  const lineas = detalle.lineas;
  // Control decide cada línea; por defecto todas se autorizan (lo de S1), y se rechaza la que no.
  const [decisiones, setDecisiones] = useState<Readonly<Record<string, DecisionForm>>>({});
  const decision = (id: string): DecisionForm => decisiones[id] ?? DECISION_INICIAL;
  const cambiarDecision = (id: string, cambios: Partial<DecisionForm>) =>
    setDecisiones((previas) => ({ ...previas, [id]: { ...(previas[id] ?? DECISION_INICIAL), ...cambios } }));
  const todas = lineas.map((l) => decision(l.id));
  const resultante = estatusResultante(todas);
  const lineasCompletas = lineas.length > 0 && lineas.every((l) => decisionCompleta(l, decision(l.id)));
  const haySustitucion = lineas.some((l) => l.tipo === 'sustitucion' && decision(l.id).autorizada);
  const quienPaga = CAUSAS.find((c) => c.valor === causa)?.paga;

  return (
    <Modal titulo="Autorizar solicitud de cambio" onCerrar={onCerrar}>
      <div className="sheet__body" style={{ maxHeight: '70vh', overflowY: 'auto' }}>
        <p className="text-mute text-sm">{solicitud.motivo}</p>

        <h3 className="mt-8" style={{ fontSize: 14 }}>
          Decide cada línea
        </h3>
        <div className="col gap-2 mt-8">
          {lineas.map((l, i) => {
            const d = decision(l.id);
            const n = i + 1;
            return (
              <fieldset
                key={l.id}
                className="col gap-2"
                style={{ border: '1px solid var(--c-line, #ccc)', borderRadius: 6, padding: 8 }}
                aria-label={`Línea ${n} de la solicitud`}
              >
                <DetalleDeLinea
                  linea={l}
                  renglon={detalle.renglones.get(l.id)}
                  ubicaciones={detalle.ubicaciones.get(l.id) ?? []}
                  obraId={solicitud.obra_id}
                  solicitudId={solicitud.id}
                >
                  <div className="row gap-8" style={{ flexWrap: 'wrap', alignItems: 'flex-end' }}>
                    <div className="field" style={{ minWidth: 150 }}>
                      <label className="field__label" htmlFor={`sc-dec-${n}`}>
                        Decisión de la línea {n}
                      </label>
                      <select
                        id={`sc-dec-${n}`}
                        className="select"
                        value={d.autorizada ? 'autorizar' : 'rechazar'}
                        onChange={(e) => cambiarDecision(l.id, { autorizada: e.target.value === 'autorizar' })}
                      >
                        <option value="autorizar">Autorizar</option>
                        <option value="rechazar">Rechazar</option>
                      </select>
                    </div>
                    {d.autorizada && (
                      <div className="field" style={{ minWidth: 200 }}>
                        <label className="field__label" htmlFor={`sc-precio-${n}`}>
                          {pideElPrecio(l) ? `Precio de la línea ${n} (lo fija Control)` : `Precio de la línea ${n} (opcional)`}
                        </label>
                        <input
                          id={`sc-precio-${n}`}
                          className="input"
                          type="number"
                          min={0}
                          step="any"
                          value={d.precio}
                          onChange={(e) => cambiarDecision(l.id, { precio: e.target.value })}
                          placeholder={pideElPrecio(l) ? 'Obligatorio' : 'Del catálogo'}
                        />
                      </div>
                    )}
                    {!d.autorizada && (
                      <div className="field" style={{ minWidth: 280, flex: 1 }}>
                        <label className="field__label" htmlFor={`sc-motivo-${n}`}>
                          Motivo del rechazo de la línea {n}
                        </label>
                        <input
                          id={`sc-motivo-${n}`}
                          className="input"
                          value={d.nota}
                          onChange={(e) => cambiarDecision(l.id, { nota: e.target.value })}
                        />
                      </div>
                    )}
                  </div>
                </DetalleDeLinea>
              </fieldset>
            );
          })}
        </div>
        {resultante !== 'autorizada' && (
          <p className="text-sm mt-8" role="status">
            {resultante === 'parcial'
              ? 'La solicitud va a quedar parcial: solo lo autorizado se aplica en la obra; lo rechazado lleva su motivo.'
              : 'Rechazaste todas las líneas: usa «Rechazar» en la bandeja.'}
          </p>
        )}

        <div className="field mt-8">
          <label className="field__label" htmlFor="sc-aut-causa">
            Causa
          </label>
          <select
            id="sc-aut-causa"
            className="select"
            value={causa}
            onChange={(e) => setCausa(e.target.value)}
          >
            <option value="">Elige una de las nueve…</option>
            {CAUSAS.map((c) => (
              <option key={c.valor} value={c.valor}>
                {c.etiqueta}
              </option>
            ))}
          </select>
          <span className="field__hint">
            {solicitud.causa_propuesta
              ? `El residente propuso: ${etiquetaCausa(solicitud.causa_propuesta)}. `
              : ''}
            {quienPaga ? `Quién paga: ${quienPaga}.` : ''}
          </span>
        </div>

        <div className="field mt-8">
          <label className="field__label" htmlFor="sc-aut-impacto">
            Impacto
          </label>
          <textarea
            id="sc-aut-impacto"
            className="input"
            rows={2}
            value={impacto}
            onChange={(e) => setImpacto(e.target.value)}
            placeholder="Sube $18,000 al costo final; lo paga la empresa"
          />
          <span className="field__hint">Cuánto y a quién le mueve (costo, tiempo, quién paga).</span>
        </div>

        <div className="field mt-8">
          <label className="field__label" htmlFor="sc-aut-orden">
            Orden de cambio
          </label>
          <input
            id="sc-aut-orden"
            className="input"
            value={orden}
            onChange={(e) => setOrden(e.target.value)}
            placeholder="OC-2026-014"
          />
          <span className="field__hint">
            Obligatoria: es lo que autoriza el trabajo. Sin ella no se puede guardar.
          </span>
        </div>

        <div className="field mt-8">
          <label className="field__label" htmlFor="sc-aut-nota">
            Nota (opcional)
          </label>
          <textarea
            id="sc-aut-nota"
            className="input"
            rows={2}
            value={nota}
            onChange={(e) => setNota(e.target.value)}
          />
        </div>

        {haySustitucion && (
          <label className="row gap-8 mt-8" style={{ alignItems: 'center' }}>
            <input
              type="checkbox"
              checked={descuenta}
              onChange={(e) => setDescuenta(e.target.checked)}
            />
            <span className="text-sm">
              Descontar lo ya ejecutado de las actividades que se sustituyen
            </span>
          </label>
        )}
      </div>

      <div className="sheet__footer">
        <button type="button" className="btn" onClick={onCerrar}>
          Cancelar
        </button>
        <button
          type="button"
          className="btn btn--accent"
          disabled={
            !autorizacionCompleta({ causa, impacto, orden }) ||
            !lineasCompletas ||
            resultante === 'rechazada' ||
            guardando
          }
          onClick={() =>
            onConfirmar({
              causa: causa as never,
              impacto: impacto.trim(),
              orden_cambio: orden.trim(),
              nota: nota.trim() === '' ? undefined : nota.trim(),
              descuenta_ejecutado: haySustitucion ? descuenta : false,
              lineas: cuerpoDeDecisiones(lineas, decisiones),
            })
          }
        >
          {guardando ? 'Autorizando…' : resultante === 'parcial' ? 'Autorizar parcialmente' : 'Autorizar'}
        </button>
      </div>
    </Modal>
  );
}

function DialogoRechazar({
  solicitud,
  guardando,
  onCerrar,
  onConfirmar,
}: {
  readonly solicitud: SolicitudRespuesta;
  readonly guardando: boolean;
  readonly onCerrar: () => void;
  readonly onConfirmar: (nota: string) => void;
}) {
  const [nota, setNota] = useState('');

  return (
    <Modal titulo="Rechazar solicitud de cambio" onCerrar={onCerrar}>
      <div className="sheet__body">
        <p className="text-mute text-sm">{solicitud.motivo}</p>
        <div className="field">
          <label className="field__label" htmlFor="sc-rechazo">
            Por qué se rechaza
          </label>
          <textarea
            id="sc-rechazo"
            className="input"
            rows={3}
            value={nota}
            onChange={(e) => setNota(e.target.value)}
          />
          <span className="field__hint">
            El residente ve esto: sin motivo, va a volver a pedir lo mismo.
          </span>
        </div>
      </div>
      <div className="sheet__footer">
        <button type="button" className="btn" onClick={onCerrar}>
          Cancelar
        </button>
        <button
          type="button"
          className="btn btn--danger"
          disabled={nota.trim() === '' || guardando}
          onClick={() => onConfirmar(nota.trim())}
        >
          {guardando ? 'Rechazando…' : 'Rechazar'}
        </button>
      </div>
    </Modal>
  );
}
