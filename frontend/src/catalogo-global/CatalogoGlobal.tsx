/**
 * Catálogo global: cada concepto con la versión que rige, su precio y lo que tiene pendiente (0223).
 *
 * Costos prepara los precios y Control de obra los autoriza; Super intendente y Proyectos consultan. El detalle de un concepto
 * —sus versiones, su matriz y qué cambió— se abre a un lado.
 */

import { Download } from 'lucide-react';
import { useMemo, useState } from 'react';
import { useSearchParams } from 'react-router-dom';

import type { ErrorApi } from '@/api/cliente';
import { useListarCatalogoGlobalApiV1CatalogoGlobalGet } from '@/api/generado/catalogo-global/catalogo-global';
import type { ConceptoGlobalRespuesta } from '@/api/generado/modelo';
import { useSesion } from '@/app/sesion';
import { descargarCsv } from '@/lib/csv';
import { ErrorBanner } from '@/lib/ErrorBanner';
import { fmtFecha, fmtMXN } from '@/lib/formato';
import { FilasVirtuales, useTablaVirtual } from '@/lib/tablaVirtual';
import { DetalleDelConcepto } from './DetalleDelConcepto';
import { PreciosPedidos } from './PreciosPedidos';
import {
  FILTROS,
  avisosDe,
  catalogoACsv,
  diasDelPrecio,
  filtrar,
  ordenar,
  sinPrecio,
  type FiltroDeEstado,
  type Orden,
} from './reglas';

export default function CatalogoGlobal() {
  const { sesion } = useSesion();
  const [texto, setTexto] = useState('');
  const [filtro, setFiltro] = useState<FiltroDeEstado>('');
  const [familia, setFamilia] = useState('');
  const [orden, setOrden] = useState<Orden>('clave');
  // El concepto abierto va en la dirección: el cuantificador enlaza aquí y un precio se puede compartir.
  const [params, setParams] = useSearchParams();
  const abierto = params.get('concepto');
  const setAbierto = (id: string | null) => setParams(id ? { concepto: id } : {}, { replace: true });
  const [hoy] = useState(() => new Date());

  const consulta = useListarCatalogoGlobalApiV1CatalogoGlobalGet<ConceptoGlobalRespuesta[], ErrorApi>();
  const todas = useMemo(() => consulta.data ?? [], [consulta.data]);
  const familias = useMemo(
    () => [...new Set(todas.map((f) => f.familia).filter((f): f is string => Boolean(f)))].sort((a, b) => a.localeCompare(b, 'es')),
    [todas],
  );
  const filas = useMemo(
    () => ordenar(filtrar(todas, { texto, filtro, familia }, hoy), orden),
    [todas, texto, filtro, familia, orden, hoy],
  );
  const pendientes = useMemo(
    () =>
      (['por_autorizar', 'por_actualizar', 'sin_precio'] as const).map((f) => ({
        filtro: f,
        etiqueta: FILTROS.find((x) => x.valor === f)!.etiqueta,
        cuantos: filtrar(todas, { texto: '', filtro: f, familia: '' }, hoy).length,
      })),
    [todas, hoy],
  );
  const virtual = useTablaVirtual(filas);

  if (!sesion) return null;

  return (
    <div className="page">
      <div className="page__header">
        <div className="page__titlewrap">
          <div className="page__eyebrow mono">Presupuesto</div>
          <h1 className="page__title">Catálogo global</h1>
          <div className="page__subtitle">
            Cada concepto con la versión que rige, su matriz y su precio a costo directo. Costos prepara los precios y Control de
            obra los autoriza.
          </div>
        </div>
      </div>

      {consulta.error && <ErrorBanner mensaje={consulta.error.message} />}

      <PreciosPedidos rol={sesion.rol} catalogo={todas} onAbrir={setAbierto} />

      <div className="row gap-12 mb-8" style={{ flexWrap: 'wrap' }} role="group" aria-label="Lo pendiente">
        {pendientes.map((p) => (
          <button
            key={p.filtro}
            type="button"
            className="card"
            style={{ minWidth: 150, textAlign: 'left', cursor: 'pointer' }}
            aria-pressed={filtro === p.filtro}
            onClick={() => setFiltro(filtro === p.filtro ? '' : p.filtro)}
          >
            <span className="card__body col gap-2">
              <span className="text-xs text-mute">{p.etiqueta}</span>
              <span className="mono">{consulta.data ? p.cuantos : '—'}</span>
            </span>
          </button>
        ))}
      </div>

      <div className="filterbar" style={{ flexWrap: 'wrap' }}>
        <input
          type="search"
          className="input"
          style={{ flex: 1, minWidth: 200 }}
          placeholder="Buscar por clave, descripción o elemento"
          aria-label="Buscar concepto"
          value={texto}
          onChange={(e) => setTexto(e.target.value)}
        />
        <select
          className="select"
          style={{ width: 'auto' }}
          aria-label="Estado"
          value={filtro}
          onChange={(e) => setFiltro(e.target.value as FiltroDeEstado)}
        >
          {FILTROS.map((f) => (
            <option key={f.valor} value={f.valor}>
              {f.etiqueta}
            </option>
          ))}
        </select>
        {familias.length > 0 && (
          <select
            className="select"
            style={{ width: 'auto', maxWidth: 220 }}
            aria-label="Familia"
            value={familia}
            onChange={(e) => setFamilia(e.target.value)}
          >
            <option value="">Todas las familias</option>
            {familias.map((f) => (
              <option key={f} value={f}>
                {f}
              </option>
            ))}
          </select>
        )}
        <select
          className="select"
          style={{ width: 'auto' }}
          aria-label="Ordenar por"
          value={orden}
          onChange={(e) => setOrden(e.target.value as Orden)}
        >
          <option value="clave">Por clave</option>
          <option value="precio">Precio más alto</option>
          <option value="antiguedad">Precio más viejo</option>
        </select>
        <button
          type="button"
          className="btn btn--sm"
          disabled={filas.length === 0}
          onClick={() => descargarCsv('catalogo-global.csv', catalogoACsv(filas))}
        >
          <Download size={14} aria-hidden /> Exportar CSV
        </button>
      </div>

      <div className="table-wrap">
        <div className="table-scroll" ref={virtual.ref} style={virtual.estilo}>
          <table className="table" aria-label="Conceptos del catálogo">
            <thead>
              <tr>
                <th>Clave</th>
                <th className="cell-larga">Concepto</th>
                <th>Unidad</th>
                <th>Versión</th>
                <th className="is-num">Precio unitario</th>
                <th className="is-num">Destajo</th>
                <th>Desde</th>
                <th>Estado</th>
                <th className="cell-actions">Detalle</th>
              </tr>
            </thead>
            <tbody>
              {consulta.isLoading || filas.length === 0 ? (
                <tr>
                  <td colSpan={9}>
                    <div className="text-mute text-sm" style={{ padding: '24px 0' }}>
                      {consulta.isLoading
                        ? 'Cargando…'
                        : todas.length === 0
                          ? 'El catálogo no tiene conceptos todavía.'
                          : 'Ningún concepto coincide.'}
                    </div>
                  </td>
                </tr>
              ) : (
                <FilasVirtuales control={virtual}>
                  {(f) => <Fila key={f.concepto_id} fila={f} hoy={hoy} onAbrir={() => setAbierto(f.concepto_id)} />}
                </FilasVirtuales>
              )}
            </tbody>
          </table>
        </div>
      </div>
      <div className="text-xs text-mute mt-8" role="status">
        {consulta.data && `${filas.length} de ${todas.length} conceptos`}
      </div>

      {abierto !== null && (
        <DetalleDelConcepto key={abierto} conceptoId={abierto} rol={sesion.rol} catalogo={todas} onCerrar={() => setAbierto(null)} />
      )}
    </div>
  );
}

function Fila({
  fila,
  hoy,
  onAbrir,
}: {
  readonly fila: ConceptoGlobalRespuesta;
  readonly hoy: Date;
  readonly onAbrir: () => void;
}) {
  const avisos = avisosDe(fila);
  const dias = diasDelPrecio(fila, hoy);
  const falta = sinPrecio(fila);
  return (
    <tr>
      <td className="is-key">{fila.clave}</td>
      <td className="text-sm cell-larga">
        <div className="truncate" title={fila.descripcion}>
          {fila.descripcion}
        </div>
      </td>
      <td className="text-sm">{fila.unidad ?? '—'}</td>
      <td className="text-sm">
        {fila.version == null ? '—' : `v${fila.version}`}
        {fila.activas > 1 && <span className="text-xs text-mute"> · {fila.activas} activas</span>}
      </td>
      <td className="is-num mono">{falta ? '—' : fmtMXN(fila.precio_unitario)}</td>
      <td className="is-num mono">{falta ? '—' : fmtMXN(fila.precio_destajo)}</td>
      <td className="text-sm" title={dias === null ? undefined : `Hace ${dias} días`}>
        {falta ? '—' : fmtFecha(fila.precio_desde)}
      </td>
      <td>
        {avisos.length === 0 ? (
          <span className="badge badge--ok">Al día</span>
        ) : (
          <span className="row gap-4">
            <span className={`badge badge--${avisos[0]!.tono}`}>{avisos[0]!.etiqueta}</span>
            {avisos.length > 1 && (
              <span className="text-xs text-mute" title={avisos.map((a) => a.etiqueta).join(' · ')}>
                +{avisos.length - 1}
              </span>
            )}
          </span>
        )}
      </td>
      <td className="cell-actions">
        <button type="button" className="btn btn--sm" aria-label={`Abrir ${fila.clave}`} onClick={onAbrir}>
          Abrir
        </button>
      </td>
    </tr>
  );
}
