/**
 * Los presupuestos que se arman para clientes (0225): la lista y el alta.
 *
 * Se puede partir de lo cuantificado, del catálogo que mandó el cliente, de otra hoja o de cero. Las cantidades se copian; los precios
 * son los del catálogo global.
 */

import { useMutation } from '@tanstack/react-query';
import { useMemo, useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';

import type { ErrorApi } from '@/api/cliente';
import {
  crearHojaApiV1HojasDePresupuestoPost,
  useListarHojasApiV1HojasDePresupuestoGet,
  useOrigenesDeHojaApiV1HojasDePresupuestoOrigenesGet,
} from '@/api/generado/hojas-de-presupuesto/hojas-de-presupuesto';
import type { CreadoRespuesta, OrigenDeHojaRespuesta, ResumenDeHojaRespuesta } from '@/api/generado/modelo';
import { useSesion } from '@/app/sesion';
import { ErrorBanner } from '@/lib/ErrorBanner';
import { fmtFecha, fmtMXN } from '@/lib/formato';
import { Modal } from '@/lib/Modal';
import { MinimoDeSobrecosto } from './MinimoDeSobrecosto';
import { estadoDeCotizacion, puedeArmar } from './reglas';

export default function Hojas() {
  const { sesion } = useSesion();
  const [texto, setTexto] = useState('');
  const [archivadas, setArchivadas] = useState(false);
  const [nueva, setNueva] = useState(false);
  const consulta = useListarHojasApiV1HojasDePresupuestoGet<ResumenDeHojaRespuesta[], ErrorApi>();
  const todas = useMemo(() => consulta.data ?? [], [consulta.data]);
  const filas = useMemo(() => {
    const t = texto.trim().toLowerCase();
    return todas.filter(
      (h) => (archivadas || !h.archivada_en) && `${h.folio} ${h.nombre} ${h.cliente ?? ''}`.toLowerCase().includes(t),
    );
  }, [todas, texto, archivadas]);
  if (!sesion) return null;
  const arma = puedeArmar(sesion.rol);

  return (
    <div className="page">
      <div className="page__header">
        <div className="page__titlewrap">
          <div className="page__eyebrow mono">Presupuesto</div>
          <h1 className="page__title">Presupuestos a clientes</h1>
          <div className="page__subtitle">Se arman con lo cuantificado y los precios del catálogo global. El precio de venta sale del sobrecosto de cada uno.</div>
        </div>
        {arma && (
          <button type="button" className="btn btn--primary" onClick={() => setNueva(true)}>
            Nuevo presupuesto
          </button>
        )}
      </div>
      {consulta.error && <ErrorBanner mensaje={consulta.error.message} />}
      <div className="filterbar">
        <input type="search" className="input" style={{ flex: 1, minWidth: 200 }} aria-label="Buscar presupuesto" placeholder="Buscar por folio, nombre o cliente" value={texto} onChange={(e) => setTexto(e.target.value)} />
        <label className="row gap-4 text-sm" style={{ alignItems: 'center' }}>
          <input type="checkbox" checked={archivadas} onChange={(e) => setArchivadas(e.target.checked)} />
          Ver archivados
        </label>
        <MinimoDeSobrecosto editable={sesion.rol === 'control_obra'} />
      </div>
      <div className="table-wrap">
        <div className="table-scroll">
          <table className="table">
            <thead>
              <tr>
                <th>Folio</th>
                <th>Nombre</th>
                <th>Cliente</th>
                <th>Cantidades de</th>
                <th className="is-num">Costo directo</th>
                <th className="is-num">Precio de venta</th>
                <th>Estado</th>
                <th>Cotización</th>
                <th>Último cambio</th>
              </tr>
            </thead>
            <tbody>
              {filas.length === 0 ? (
                <tr>
                  <td colSpan={9} className="text-mute text-sm">
                    {consulta.isLoading ? 'Cargando…' : todas.length === 0 ? 'Todavía no hay presupuestos para clientes.' : 'Ninguno coincide.'}
                  </td>
                </tr>
              ) : (
                filas.map((h) => (
                  <tr key={h.id}>
                    <td className="is-key">
                      <Link to={`/hojas-de-presupuesto/${h.id}`}>{h.folio}</Link>
                    </td>
                    <td className="text-sm">
                      <Link to={`/hojas-de-presupuesto/${h.id}`}>{h.nombre}</Link>
                    </td>
                    <td className="text-sm">{h.cliente ?? 'Sin cliente'}</td>
                    <td className="text-sm">{h.origen ?? 'Desde cero'}</td>
                    <td className="is-num mono">{h.conceptos > 0 && h.conceptos === h.sin_precio ? 'Sin precio' : fmtMXN(h.total)}</td>
                    <td className="is-num mono">
                      {h.conceptos > 0 && h.conceptos === h.sin_precio ? '—' : fmtMXN(h.total_venta)}
                      {h.bajo_el_minimo && (
                        <div>
                          <span className="badge badge--danger">Bajo el mínimo</span>
                        </div>
                      )}
                    </td>
                    <td>
                      <Estado hoja={h} />
                    </td>
                    <td className="text-sm">
                      <UltimaCotizacion hoja={h} />
                    </td>
                    <td className="text-sm">{fmtFecha(h.updated_at)}</td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </div>
      {nueva && <NuevaHoja hojas={todas} onCerrar={() => setNueva(false)} />}
    </div>
  );
}

function Estado({ hoja: h }: { readonly hoja: ResumenDeHojaRespuesta }) {
  if (h.archivada_en) return <span className="badge badge--outline">Archivado</span>;
  if (h.conceptos === 0) return <span className="badge badge--outline">Vacío</span>;
  if (h.sin_precio === 0 && h.por_actualizar === 0) return <span className="badge badge--ok">Al día</span>;
  return (
    <span className="row gap-4">
      {h.sin_precio > 0 && <span className="badge badge--danger">{h.sin_precio} sin precio</span>}
      {h.por_actualizar > 0 && <span className="badge badge--warn">{h.por_actualizar} por actualizar</span>}
    </span>
  );
}

function UltimaCotizacion({ hoja: { ultima_cotizacion: c } }: { readonly hoja: ResumenDeHojaRespuesta }) {
  if (!c) return <span className="text-mute">Sin cotizar</span>;
  const { texto, tono } = estadoDeCotizacion(c);
  return (
    <>
      <span className={`badge badge--${tono}`}>{texto}</span>
      <div className="mono text-xs text-mute">{c.folio}</div>
    </>
  );
}

type Partir = 'cuantificado' | 'catalogo' | 'copia' | 'cero';

function NuevaHoja({ hojas, onCerrar }: { readonly hojas: readonly ResumenDeHojaRespuesta[]; readonly onCerrar: () => void }) {
  const navegar = useNavigate();
  const [nombre, setNombre] = useState('');
  const [cliente, setCliente] = useState('');
  const [partir, setPartir] = useState<Partir>('cuantificado');
  const [de, setDe] = useState('');
  const origenes = useOrigenesDeHojaApiV1HojasDePresupuestoOrigenesGet<OrigenDeHojaRespuesta[], ErrorApi>();
  const crear = useMutation<CreadoRespuesta, ErrorApi>({
    mutationFn: () =>
      crearHojaApiV1HojasDePresupuestoPost({
        nombre: nombre.trim(),
        cliente: cliente.trim() || null,
        presupuesto_id: partir === 'cuantificado' ? de : null,
        copiar_de: partir === 'copia' ? de : null,
      }),
    onSuccess: ({ id }) => navegar(`/hojas-de-presupuesto/${id}`),
  });
  const completo = partir === 'catalogo' || (nombre.trim() !== '' && (partir === 'cero' || de !== ''));

  return (
    <Modal titulo="Nuevo presupuesto" onCerrar={onCerrar}>
      <form
        className="sheet__body col gap-12"
        onSubmit={(e) => {
          e.preventDefault();
          if (partir === 'catalogo') navegar('/hojas-de-presupuesto/importar', { state: { nombre: nombre.trim(), cliente: cliente.trim() } });
          else if (completo) crear.mutate();
        }}
      >
        {crear.error && <ErrorBanner mensaje={crear.error.message} />}
        <label className="field">
          <span className="field__label">Nombre</span>
          <input className="input" maxLength={500} value={nombre} onChange={(e) => setNombre(e.target.value)} />
        </label>
        <label className="field">
          <span className="field__label">Cliente (opcional)</span>
          <input className="input" maxLength={500} value={cliente} onChange={(e) => setCliente(e.target.value)} />
        </label>
        <label className="field">
          <span className="field__label">Empezar</span>
          <select
            className="select"
            value={partir}
            onChange={(e) => {
              setPartir(e.target.value as Partir);
              setDe('');
            }}
          >
            <option value="cuantificado">Con lo cuantificado</option>
            <option value="catalogo">Con el catálogo de conceptos del cliente (Excel)</option>
            <option value="copia">Copiando otro presupuesto</option>
            <option value="cero">Desde cero</option>
          </select>
        </label>
        {partir === 'cuantificado' && (
          <label className="field">
            <span className="field__label">Cuantificación</span>
            <select className="select" value={de} onChange={(e) => setDe(e.target.value)}>
              <option value="">{origenes.data?.length === 0 ? 'No hay ninguna confirmada' : 'Elige…'}</option>
              {(origenes.data ?? []).map((o) => (
                <option key={o.presupuesto_id} value={o.presupuesto_id}>
                  {o.clave} · {o.nombre} · versión {o.version}
                  {o.de_una_obra ? ' (de una obra)' : ''}
                </option>
              ))}
            </select>
          </label>
        )}
        {partir === 'copia' && (
          <label className="field">
            <span className="field__label">Presupuesto</span>
            <select className="select" value={de} onChange={(e) => setDe(e.target.value)}>
              <option value="">{hojas.length === 0 ? 'No hay ninguno' : 'Elige…'}</option>
              {hojas.map((h) => (
                <option key={h.id} value={h.id}>
                  {h.folio} · {h.nombre}
                </option>
              ))}
            </select>
          </label>
        )}
        {origenes.error && <ErrorBanner mensaje={origenes.error.message} />}
        <button type="submit" className="btn btn--primary" style={{ justifyContent: 'center' }} disabled={!completo || crear.isPending}>
          {partir === 'catalogo' ? 'Elegir el Excel' : 'Crear'}
        </button>
      </form>
    </Modal>
  );
}
