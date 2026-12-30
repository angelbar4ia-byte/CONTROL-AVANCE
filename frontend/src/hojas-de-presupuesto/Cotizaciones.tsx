/**
 * Lo que se le ha cotizado al cliente de una hoja (0227).
 *
 * Cada cotización es una foto: cambiar la hoja no la toca. Emitir otra reemplaza a la que seguía sin respuesta, y de la aceptada
 * Control de obra crea la obra.
 */

import { useMutation, useQueryClient } from '@tanstack/react-query';
import { useMemo, useState } from 'react';

import { claveDeIdempotencia, guardarArchivo, type ArchivoDescargado, type ErrorApi } from '@/api/cliente';
import {
  archivoDeCotizacionApiV1CotizacionesDeHojaCotizacionIdArchivoGet as descargar,
  cotizarHojaApiV1HojasDePresupuestoHojaIdCotizacionesPost as cotizar,
  crearObraDeCotizacionApiV1CotizacionesDeHojaCotizacionIdObraPost as crearObra,
  responderCotizacionDeHojaApiV1CotizacionesDeHojaCotizacionIdRespuestaPost as responder,
  useListarCotizacionesDeHojaApiV1HojasDePresupuestoHojaIdCotizacionesGet,
  useProgramaParaLaObraApiV1CotizacionesDeHojaCotizacionIdProgramaGet,
} from '@/api/generado/cotizaciones-de-hoja/cotizaciones-de-hoja';
import {
  Rol,
  type ClusterRespuesta,
  type CotizacionDeHojaRespuesta,
  type HojaRespuesta,
  type ObraDeCotizacionRespuesta,
  type ProgramaParaLaObraRespuesta,
  type ProyectoRespuesta,
  type UsuarioRespuesta,
} from '@/api/generado/modelo';
import { useListarClustersApiV1ClustersGet, useListarProyectosApiV1ProyectosGet } from '@/api/generado/proyectos/proyectos';
import { useListarUsuariosApiV1UsuariosGet } from '@/api/generado/usuarios/usuarios';
import { ErrorBanner } from '@/lib/ErrorBanner';
import { fmtFecha, fmtMXN } from '@/lib/formato';
import { Modal } from '@/lib/Modal';
import { alternarDia, SEMANA_LABORAL } from '@/programacion/calendario';
import { DiasHabiles } from '@/programacion/DiasHabiles';
import { opcionesCluster } from '@/proyectos/AltaObra';
import type { Rol as RolDeSesion } from '@/shell/navegacion';
import { Comparar } from './Comparar';
import { EnSuExcel } from './EnSuExcel';
import { estadoDeCotizacion, fmtPct, impideCotizar, leerCotizacion, loQueTieneSemanas, obraCreada, puedeArmar } from './reglas';

type Paso = { tipo: 'emitir' } | { tipo: 'aceptada' | 'rechazada' | 'obra' | 'comparar' | 'en-su-excel'; cotizacion: CotizacionDeHojaRespuesta };

export function Cotizaciones({ hoja, rol }: { readonly hoja: HojaRespuesta; readonly rol: RolDeSesion }) {
  const queryClient = useQueryClient();
  const [paso, setPaso] = useState<Paso | null>(null);
  const [aviso, setAviso] = useState<string | null>(null);
  const [soloPartidas, setSoloPartidas] = useState(false);
  const consulta = useListarCotizacionesDeHojaApiV1HojasDePresupuestoHojaIdCotizacionesGet<CotizacionDeHojaRespuesta[], ErrorApi>(hoja.id);
  const bajar = useMutation<unknown, ErrorApi, { id: string; formato: 'pdf' | 'xlsx' }>({
    mutationFn: async ({ id, formato }) =>
      guardarArchivo((await descargar(id, { formato, detalle: soloPartidas ? 'partidas' : 'conceptos' })) as unknown as ArchivoDescargado),
  });
  const terminar = (texto: string) => {
    setPaso(null);
    setAviso(texto);
    void queryClient.invalidateQueries({ predicate: (q) => /hojas-de-presupuesto|\/obras/.test(String(q.queryKey[0])) });
  };

  const lista = consulta.data ?? [];
  const arma = puedeArmar(rol);
  const aceptada = lista.some((c) => c.estado === 'aceptada');
  const impedimento = impideCotizar(hoja, aceptada, rol);

  return (
    <div className="col gap-12">
      {consulta.error && <ErrorBanner mensaje={consulta.error.message} />}
      {bajar.error && <ErrorBanner mensaje={bajar.error.message} />}
      {aviso && (
        <div className="text-sm" role="status">
          {aviso}
        </div>
      )}
      <div className="row gap-12" style={{ alignItems: 'center', flexWrap: 'wrap' }}>
        {arma && (
          <button type="button" className="btn btn--primary" disabled={impedimento !== null} onClick={() => setPaso({ tipo: 'emitir' })}>
            Emitir cotización
          </button>
        )}
        {arma && impedimento && <span className="text-sm text-mute">{impedimento}</span>}
        <label className="row gap-4 text-sm" style={{ alignItems: 'center' }}>
          <input type="checkbox" checked={soloPartidas} onChange={(e) => setSoloPartidas(e.target.checked)} />
          Descargar solo el importe por partida
        </label>
      </div>
      <div className="table-wrap">
        <div className="table-scroll">
          <table className="table" aria-label="Cotizaciones">
            <thead>
              <tr>
                <th>Folio</th>
                <th>Cliente</th>
                <th>Emitida</th>
                <th>Válida hasta</th>
                <th className="is-num">Subtotal</th>
                <th className="is-num">Total</th>
                <th>Estado</th>
                <th className="cell-actions">Acciones</th>
              </tr>
            </thead>
            <tbody>
              {lista.length === 0 && (
                <tr>
                  <td colSpan={8} className="text-mute text-sm">
                    {consulta.isLoading ? 'Cargando…' : 'Todavía no se le ha cotizado al cliente.'}
                  </td>
                </tr>
              )}
              {lista.map((c) => {
                const estado = estadoDeCotizacion(c);
                return (
                  <tr key={c.id} aria-label={c.folio}>
                    <td className="is-key">{c.folio}</td>
                    <td className="text-sm">{c.cliente}</td>
                    <td className="text-sm">
                      {fmtFecha(c.creada_en)}
                      <div className="text-xs text-mute">{c.creada_por ?? '—'}</div>
                    </td>
                    <td className="text-sm">{c.vence_en ? fmtFecha(c.vence_en) : 'Sin vigencia'}</td>
                    <td className="is-num mono">{fmtMXN(c.subtotal)}</td>
                    <td className="is-num mono">
                      {fmtMXN(c.total)}
                      <div className="text-xs text-mute">{c.iva_pct == null ? 'más IVA' : `con IVA ${Number(c.iva_pct)} %`}</div>
                    </td>
                    <td className="text-sm">
                      <span className={`badge badge--${estado.tono}`}>{estado.texto}</span>
                      {c.obra_clave && <div className="text-xs">Obra {c.obra_clave}</div>}
                      {c.respuesta && <div className="text-xs">«{c.respuesta}»</div>}
                    </td>
                    <td className="cell-actions" style={{ width: 'auto' }}>
                      {/* En una pantalla angosta se acomodan en renglones, sin partir un grupo: así ninguno queda fuera de la vista. */}
                      <span className="row gap-4" style={{ justifyContent: 'flex-end', flexWrap: 'wrap', minWidth: 184 }}>
                        <span className="row gap-4">
                          <button type="button" className="btn btn--sm" disabled={bajar.isPending} aria-label={`PDF de ${c.folio}`} onClick={() => bajar.mutate({ id: c.id, formato: 'pdf' })}>
                            PDF
                          </button>
                          <button type="button" className="btn btn--sm" disabled={bajar.isPending} aria-label={`Excel de ${c.folio}`} onClick={() => bajar.mutate({ id: c.id, formato: 'xlsx' })}>
                            Excel
                          </button>
                          <button
                            type="button"
                            className="btn btn--sm"
                            title="El Excel que mandó el cliente, con estos precios"
                            aria-label={`En su Excel: ${c.folio}`}
                            onClick={() => setPaso({ tipo: 'en-su-excel', cotizacion: c })}
                          >
                            En su Excel
                          </button>
                        </span>
                        <button type="button" className="btn btn--sm" aria-label={`Comparar ${c.folio}`} onClick={() => setPaso({ tipo: 'comparar', cotizacion: c })}>
                          Comparar
                        </button>
                        {arma && c.estado === 'enviada' && (
                          <span className="row gap-4">
                            {!c.vencida && (
                              <button type="button" className="btn btn--sm" onClick={() => setPaso({ tipo: 'aceptada', cotizacion: c })}>
                                La aceptó
                              </button>
                            )}
                            <button type="button" className="btn btn--ghost btn--sm" onClick={() => setPaso({ tipo: 'rechazada', cotizacion: c })}>
                              La rechazó
                            </button>
                          </span>
                        )}
                        {rol === 'control_obra' && c.estado === 'aceptada' && !c.obra_id && (
                          <button type="button" className="btn btn--primary btn--sm" onClick={() => setPaso({ tipo: 'obra', cotizacion: c })}>
                            Crear la obra
                          </button>
                        )}
                      </span>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </div>
      {aceptada && rol !== 'control_obra' && lista.every((c) => !c.obra_id) && (
        <p className="text-sm text-mute">El cliente ya aceptó. Control de obra crea la obra desde aquí.</p>
      )}

      {paso?.tipo === 'emitir' && (
        <Emitir hoja={hoja} reemplaza={lista.find((c) => c.estado === 'enviada')?.folio ?? null} onHecho={() => terminar('Cotización emitida.')} onCerrar={() => setPaso(null)} />
      )}
      {(paso?.tipo === 'aceptada' || paso?.tipo === 'rechazada') && (
        <Responder cotizacion={paso.cotizacion} respuesta={paso.tipo} onHecho={() => terminar('Se registró la respuesta del cliente.')} onCerrar={() => setPaso(null)} />
      )}
      {paso?.tipo === 'comparar' && <Comparar cotizacion={paso.cotizacion} onCerrar={() => setPaso(null)} />}
      {paso?.tipo === 'en-su-excel' && <EnSuExcel cotizacion={paso.cotizacion} onCerrar={() => setPaso(null)} />}
      {paso?.tipo === 'obra' && <CrearObra cotizacion={paso.cotizacion} onHecho={terminar} onCerrar={() => setPaso(null)} />}
    </div>
  );
}

function Emitir({ hoja, reemplaza, onHecho, onCerrar }: { readonly hoja: HojaRespuesta; readonly reemplaza: string | null; readonly onHecho: () => void; readonly onCerrar: () => void }) {
  const [f, setF] = useState({ cliente: hoja.cliente ?? '', vigencia: '15', iva: '16', condiciones: '' });
  const leida = leerCotizacion(f);
  const enCero = hoja.renglones.filter((r) => r.tipo === 'concepto' && Number(r.cantidad) === 0).length;
  const emitir = useMutation<unknown, ErrorApi>({
    mutationFn: () => (typeof leida === 'string' ? Promise.reject(new Error(leida)) : cotizar(hoja.id, leida)),
    onSuccess: onHecho,
  });
  return (
    <Modal titulo="Emitir cotización" onCerrar={onCerrar}>
      <form
        className="sheet__body col gap-12"
        onSubmit={(e) => {
          e.preventDefault();
          emitir.mutate();
        }}
      >
        {emitir.error && <ErrorBanner mensaje={emitir.error.message} />}
        <p className="text-sm">
          Se cotiza lo que hoy tiene el presupuesto: <strong className="mono">{fmtMXN(hoja.total_venta)}</strong> antes de IVA.
        </p>
        {hoja.por_actualizar > 0 && (
          <p className="text-sm">
            <span className="badge badge--warn">{hoja.por_actualizar} con otro precio en el catálogo</span> Actualiza los precios antes, si quieres cotizar con los de hoy.
          </p>
        )}
        {hoja.bajo_el_minimo && (
          <p className="text-sm">
            <span className="badge badge--danger">Bajo el mínimo</span> El sobrecosto es {fmtPct(hoja.venta.sobrecosto_pct)} y el mínimo, {fmtPct(hoja.venta.minimo_pct!)}.
          </p>
        )}
        {enCero > 0 && <p className="text-sm text-mute">{enCero === 1 ? 'Un concepto en cantidad 0 no sale' : `${enCero} conceptos en cantidad 0 no salen`} en la cotización.</p>}
        {reemplaza && <p className="text-sm text-mute">Reemplaza a {reemplaza}, que sigue sin respuesta.</p>}
        <label className="field">
          <span className="field__label">Cliente</span>
          <input className="input" maxLength={500} value={f.cliente} onChange={(e) => setF({ ...f, cliente: e.target.value })} />
        </label>
        <label className="field">
          <span className="field__label">Días de vigencia (vacío: sin vigencia)</span>
          <input className="input mono" inputMode="numeric" value={f.vigencia} onChange={(e) => setF({ ...f, vigencia: e.target.value })} />
        </label>
        <label className="field">
          <span className="field__label">IVA en % (vacío: precios más IVA)</span>
          <input className="input mono" inputMode="decimal" value={f.iva} onChange={(e) => setF({ ...f, iva: e.target.value })} />
        </label>
        <label className="field">
          <span className="field__label">Condiciones para el cliente</span>
          <textarea
            className="textarea"
            rows={4}
            maxLength={4000}
            placeholder="Forma de pago, tiempo de entrega, qué no incluye…"
            value={f.condiciones}
            onChange={(e) => setF({ ...f, condiciones: e.target.value })}
          />
        </label>
        {typeof leida === 'string' && (
          <p className="text-sm" role="alert">
            {leida}
          </p>
        )}
        <button type="submit" className="btn btn--primary" disabled={typeof leida === 'string' || emitir.isPending}>
          Emitir
        </button>
      </form>
    </Modal>
  );
}

function Responder({
  cotizacion,
  respuesta,
  onHecho,
  onCerrar,
}: {
  readonly cotizacion: CotizacionDeHojaRespuesta;
  readonly respuesta: 'aceptada' | 'rechazada';
  readonly onHecho: () => void;
  readonly onCerrar: () => void;
}) {
  const [nota, setNota] = useState('');
  const guardar = useMutation<unknown, ErrorApi>({ mutationFn: () => responder(cotizacion.id, { respuesta, nota: nota.trim() || null }), onSuccess: onHecho });
  return (
    <Modal titulo={respuesta === 'aceptada' ? 'El cliente la aceptó' : 'El cliente la rechazó'} onCerrar={onCerrar}>
      <form
        className="sheet__body col gap-12"
        onSubmit={(e) => {
          e.preventDefault();
          guardar.mutate();
        }}
      >
        {guardar.error && <ErrorBanner mensaje={guardar.error.message} />}
        <p className="text-sm">
          {cotizacion.folio} por {fmtMXN(cotizacion.total)}. La respuesta no se puede cambiar después.
        </p>
        <label className="field">
          <span className="field__label">Nota (opcional)</span>
          <textarea className="textarea" rows={2} maxLength={1000} value={nota} onChange={(e) => setNota(e.target.value)} />
        </label>
        <button type="submit" className="btn btn--primary" disabled={guardar.isPending}>
          Registrar
        </button>
      </form>
    </Modal>
  );
}

function CrearObra({ cotizacion, onHecho, onCerrar }: { readonly cotizacion: CotizacionDeHojaRespuesta; readonly onHecho: (aviso: string) => void; readonly onCerrar: () => void }) {
  const [clusterId, setClusterId] = useState('');
  const [clave, setClave] = useState('');
  const [plantas, setPlantas] = useState('');
  const [residenteId, setResidenteId] = useState('');
  /** Nulo: nadie la ha tocado y vale la del presupuesto. */
  const [fecha, setFecha] = useState<string | null>(null);
  const [conSemanas, setConSemanas] = useState(true);
  const [dias, setDias] = useState(SEMANA_LABORAL);
  // Una clave por intento: un doble clic no deja dos obras.
  const idem = useMemo(claveDeIdempotencia, []);
  const proyectos = useListarProyectosApiV1ProyectosGet<ProyectoRespuesta[], ErrorApi>();
  const clusters = useListarClustersApiV1ClustersGet<ClusterRespuesta[], ErrorApi>();
  const residentes = useListarUsuariosApiV1UsuariosGet<UsuarioRespuesta[], ErrorApi>({ rol: Rol.residente });
  // Siempre el de hoy: el programa se pudo mover después de cotizar.
  const programa = useProgramaParaLaObraApiV1CotizacionesDeHojaCotizacionIdProgramaGet<ProgramaParaLaObraRespuesta, ErrorApi>(cotizacion.id, {
    query: { staleTime: 0, gcTime: 0 },
  });
  const arranque = fecha ?? programa.data?.arranque ?? '';
  const conPrograma = conSemanas && programa.data?.semanas != null;
  const crear = useMutation<ObraDeCotizacionRespuesta, ErrorApi>({
    mutationFn: () =>
      crearObra(
        cotizacion.id,
        {
          cluster_id: clusterId,
          clave: clave.trim(),
          plantas: plantas ? Number(plantas) : null,
          residente_id: residenteId || null,
          fecha_inicio: arranque || null,
          con_programa: conPrograma,
          dias_habiles: [...dias],
        },
        { headers: { 'Idempotency-Key': idem } },
      ),
    onSuccess: (r) => onHecho(obraCreada(clave.trim(), r)),
  });
  return (
    <Modal titulo="Crear la obra" onCerrar={onCerrar}>
      <form
        className="sheet__body col gap-12"
        onSubmit={(e) => {
          e.preventDefault();
          crear.mutate();
        }}
      >
        {crear.error && <ErrorBanner mensaje={crear.error.message} />}
        <p className="text-sm">
          Nace con las partidas y cantidades de {cotizacion.folio}, y con su presupuesto a costo directo: {fmtMXN(cotizacion.costo_directo)}.
        </p>
        <label className="field">
          <span className="field__label">Cluster</span>
          <select className="select" value={clusterId} onChange={(e) => setClusterId(e.target.value)}>
            <option value="">Selecciona un cluster</option>
            {opcionesCluster(proyectos.data ?? [], clusters.data ?? []).map((o) => (
              <option key={o.valor} value={o.valor}>
                {o.etiqueta}
              </option>
            ))}
          </select>
        </label>
        <label className="field">
          <span className="field__label">Clave de la obra</span>
          <input className="input mono" placeholder="FRESNO 01" value={clave} onChange={(e) => setClave(e.target.value)} />
        </label>
        <label className="field">
          <span className="field__label">Arranque (opcional)</span>
          <input className="input mono" type="date" min="2000-01-01" max="2099-12-31" value={arranque} onChange={(e) => setFecha(e.target.value)} />
          <span className="text-xs text-mute">Sin fecha se cuenta desde hoy. Al iniciar la obra, el programa se recorre a ese día.</span>
        </label>
        {programa.error && <ErrorBanner mensaje={`No se pudo leer el programa del presupuesto y la obra nacería sin él. ${programa.error.message}`} />}
        {programa.data?.semanas === null && <div className="text-sm text-mute">El presupuesto no tiene programa: las actividades nacen sin semanas.</div>}
        {programa.data?.semanas != null && (
          <div className="col gap-8">
            <label className="row gap-8 text-sm" style={{ alignItems: 'center' }}>
              <input type="checkbox" checked={conSemanas} onChange={(e) => setConSemanas(e.target.checked)} />
              Con las semanas del presupuesto
            </label>
            {conSemanas && (
              <>
                <div className="text-sm">{loQueTieneSemanas(programa.data)}</div>
                <div className="row gap-8 text-sm" style={{ alignItems: 'center' }}>
                  Se trabaja
                  <DiasHabiles dias={dias} onAlternar={(dia) => setDias(alternarDia(dias, dia))} />
                </div>
                <div className="text-xs text-mute">Cada actividad nace con arranque fijo. Los vínculos entre ellas se ponen en el programa de la obra.</div>
              </>
            )}
          </div>
        )}
        <label className="field">
          <span className="field__label">Plantas (opcional)</span>
          <select className="select" value={plantas} onChange={(e) => setPlantas(e.target.value)}>
            <option value="">Sin decir</option>
            <option value="1">1</option>
            <option value="2">2</option>
          </select>
        </label>
        <label className="field">
          <span className="field__label">Residente (opcional)</span>
          <select className="select" value={residenteId} onChange={(e) => setResidenteId(e.target.value)}>
            <option value="">Sin asignar</option>
            {(residentes.data ?? [])
              .filter((u) => u.estatus === 'activo')
              .map((u) => (
                <option key={u.id} value={u.id}>
                  {u.nombre}
                </option>
              ))}
          </select>
        </label>
        <button type="submit" className="btn btn--primary" disabled={!clusterId || !clave.trim() || programa.isLoading || crear.isPending}>
          Crear la obra
        </button>
      </form>
    </Modal>
  );
}
