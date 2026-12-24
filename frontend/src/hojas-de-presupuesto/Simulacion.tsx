/**
 * «¿Qué pasa si…?»: cuánto se movería la hoja con otros costos de insumo.
 *
 * Es un cálculo del servidor que no guarda nada: ni la hoja ni el catálogo cambian.
 */

import { keepPreviousData, useQuery } from '@tanstack/react-query';
import { useState } from 'react';

import type { ErrorApi } from '@/api/cliente';
import {
  simularHojaApiV1HojasDePresupuestoHojaIdSimulacionPost as simular,
  useExplosionDeHojaApiV1HojasDePresupuestoHojaIdExplosionGet,
} from '@/api/generado/hojas-de-presupuesto/hojas-de-presupuesto';
import type {
  CategoriaExplosion,
  ExplosionDeHojaRespuesta,
  HojaRespuesta,
  InsumoDeHojaRespuesta,
  InsumoSimuladoRespuesta,
  SimulacionRespuesta,
  SimularPeticion,
} from '@/api/generado/modelo';
import { BotonDeHistorial, HistorialDeInsumo } from '@/catalogos/HistorialDeCosto';
import { ErrorBanner } from '@/lib/ErrorBanner';
import { conSigno, fmtMXN } from '@/lib/formato';
import { CATEGORIAS, fmtCantidad, fmtPct, leerCambio, porCategoria } from './reglas';

export function Simulacion({ hoja }: { readonly hoja: HojaRespuesta }) {
  /** Por clave de insumo, el porcentaje que se le cambia. */
  const [cambios, setCambios] = useState<ReadonlyMap<string, string>>(new Map());
  const [deHoy, setDeHoy] = useState(false);
  const [texto, setTexto] = useState('');
  const [categoria, setCategoria] = useState<CategoriaExplosion | ''>('');
  const [soloCambian, setSoloCambian] = useState(false);
  const [pct, setPct] = useState('');
  const [insumo, setInsumo] = useState<{ id: string; clave: string } | null>(null);
  const explosion = useExplosionDeHojaApiV1HojasDePresupuestoHojaIdExplosionGet<ExplosionDeHojaRespuesta, ErrorApi>(hoja.id);
  const peticion: SimularPeticion = { cambios: [...cambios].map(([clave, p]) => ({ clave, pct: p })), costos_de_hoy: deHoy };
  const hay = cambios.size > 0 || deHoy;
  const simulacion = useQuery<SimulacionRespuesta, ErrorApi>({
    // Empieza con la ruta de la hoja para que se recalcule cuando ella cambie.
    queryKey: [`/api/v1/hojas-de-presupuesto/${hoja.id}/simulacion`, peticion],
    queryFn: ({ signal }) => simular(hoja.id, peticion, undefined, signal),
    enabled: hay,
    placeholderData: keepPreviousData,
  });

  if (explosion.error) return <ErrorBanner mensaje={explosion.error.message} />;
  if (!explosion.data) return <div className="text-mute text-sm">Cargando…</div>;
  const { insumos } = explosion.data;
  if (insumos.length === 0) return <p className="text-sm text-mute">Ningún concepto de la hoja tiene matriz con insumos: no hay qué simular.</p>;

  const resultado = hay ? simulacion.data : undefined;
  const movidos = new Map(resultado?.insumos.map((i) => [i.clave, i]));
  const buscado = texto.trim().toLowerCase();
  const filas = insumos.filter(
    (i) =>
      `${i.clave} ${i.descripcion ?? ''}`.toLowerCase().includes(buscado) &&
      (!categoria || i.categoria === categoria) &&
      (!soloCambian || movidos.has(i.clave) || cambios.has(i.clave)),
  );
  // A lo que no tiene costo no se le puede subir un porcentaje, salvo que hoy sí lo tenga en el catálogo.
  const seCambia = (i: InsumoDeHojaRespuesta) => i.costo != null || deHoy;
  const alcanza = filas.filter(seCambia);
  const leido = leerCambio(pct);
  function cambiar(claves: readonly string[], valor: string | null) {
    const otros = new Map(cambios);
    for (const clave of claves) {
      if (valor === null || Number(valor) === 0) otros.delete(clave);
      else otros.set(clave, valor);
    }
    setCambios(otros);
  }

  return (
    <div className="col gap-12">
      <p className="text-sm text-mute">Cambia el costo de los insumos y mira cuánto se mueve el presupuesto. Es un cálculo: no cambia la hoja ni el catálogo.</p>
      {simulacion.error && <ErrorBanner mensaje={simulacion.error.message} />}
      {resultado && (
        <div style={{ opacity: simulacion.isFetching ? 0.6 : 1 }}>
          <Totales resultado={resultado} />
        </div>
      )}

      <div>
        <form
          className="filterbar"
          onSubmit={(e) => {
            e.preventDefault();
            if (leido === null) return;
            cambiar(alcanza.map((i) => i.clave), leido);
          }}
        >
          <input type="search" className="input" style={{ flex: 1, minWidth: 180 }} aria-label="Buscar insumo" placeholder="Buscar por clave o descripción: acero" value={texto} onChange={(e) => setTexto(e.target.value)} />
          <select className="select" style={{ width: 'auto' }} aria-label="Tipo de insumo" value={categoria} onChange={(e) => setCategoria(e.target.value as CategoriaExplosion | '')}>
            <option value="">Todos los tipos</option>
            {porCategoria(insumos).map((c) => (
              <option key={c.categoria} value={c.categoria}>
                {CATEGORIAS[c.categoria]}
              </option>
            ))}
          </select>
          <label className="row gap-4 text-sm">
            Cambiar
            <input
              className="input mono"
              style={{ width: 72, textAlign: 'right' }}
              inputMode="decimal"
              aria-label="Cambio en porcentaje"
              aria-invalid={pct !== '' && leido === null}
              title="Sube con 10, baja con -10"
              placeholder="10"
              value={pct}
              onChange={(e) => setPct(e.target.value)}
            />
            %
          </label>
          <button type="submit" className="btn btn--sm" disabled={leido === null || alcanza.length === 0}>
            {alcanza.length === 1 ? 'Aplicar al que se ve' : `Aplicar a los ${alcanza.length} que se ven`}
          </button>
          {hay && (
            <button
              type="button"
              className="btn btn--sm btn--ghost"
              onClick={() => {
                setCambios(new Map());
                setDeHoy(false);
                setSoloCambian(false);
              }}
            >
              Empezar de nuevo
            </button>
          )}
          <div className="row gap-16" style={{ flexBasis: '100%', flexWrap: 'wrap' }}>
            <label className="row gap-4 text-sm">
              <input type="checkbox" checked={deHoy} onChange={(e) => setDeHoy(e.target.checked)} />
              Partir de los costos que hoy tiene el catálogo
            </label>
            <label className="row gap-4 text-sm">
              <input type="checkbox" checked={soloCambian} disabled={!hay} onChange={(e) => setSoloCambian(e.target.checked)} />
              Ver solo los que cambian{resultado ? ` (${movidos.size})` : ''}
            </label>
          </div>
        </form>
        <div className="table-wrap">
          <div className="table-scroll" style={{ maxHeight: 420 }}>
            <table className="table" aria-label="Insumos a simular">
              <thead>
                <tr>
                  <th className="cell-larga">Insumo</th>
                  <th>Tipo</th>
                  <th className="is-num">Cantidad</th>
                  <th className="is-num">Costo</th>
                  <th className="is-num">Cambio en %</th>
                  <th className="is-num">Costo nuevo</th>
                  <th className="is-num">Importe</th>
                  <th className="is-num">Importe nuevo</th>
                </tr>
              </thead>
              <tbody>
                {filas.length === 0 && (
                  <tr>
                    <td colSpan={8} className="text-mute text-sm">
                      Ninguno coincide.
                    </td>
                  </tr>
                )}
                {filas.map((i) => (
                  <FilaDeInsumo
                    key={i.clave}
                    insumo={i}
                    movido={movidos.get(i.clave)}
                    cambio={cambios.get(i.clave) ?? ''}
                    editable={seCambia(i)}
                    onCambio={(valor) => cambiar([i.clave], valor)}
                    onHistorial={i.insumo_id ? () => setInsumo({ id: i.insumo_id!, clave: i.clave }) : null}
                  />
                ))}
              </tbody>
            </table>
          </div>
        </div>
      </div>

      {resultado && <Conceptos hoja={hoja} resultado={resultado} />}
      {insumo && <HistorialDeInsumo insumo={insumo} onCerrar={() => setInsumo(null)} />}
    </div>
  );
}

const variacion = (antes: string, ahora: string) => {
  const pct = Number(antes) === 0 ? null : (Number(ahora) / Number(antes) - 1) * 100;
  return `${conSigno(Number(ahora) - Number(antes), fmtMXN)}${pct === null ? '' : ` (${conSigno(pct.toFixed(2), fmtPct)})`}`;
};

function Totales({ resultado: r }: { readonly resultado: SimulacionRespuesta }) {
  const tarjetas = [
    ['Costo directo', r.costo_antes, r.costo_ahora],
    ['Precio de venta con el mismo sobrecosto', r.venta_antes, r.venta_ahora],
  ] as const;
  return (
    <div className="kpi-grid" role="status" aria-label="Resultado de la simulación" style={{ marginBottom: 0 }}>
      {tarjetas.map(([etiqueta, antes, ahora]) => (
        <div key={etiqueta} className="kpi">
          <span className="kpi__label">{etiqueta}</span>
          <span className="kpi__value">{fmtMXN(ahora)}</span>
          <span className="kpi__sub">
            {variacion(antes, ahora)} · hoy {fmtMXN(antes)}
          </span>
        </div>
      ))}
      {r.sobrecosto_sin_subir_pct != null && (
        <div className={r.bajo_el_minimo ? 'kpi kpi--alert' : 'kpi'}>
          <span className="kpi__label">Sobrecosto si no subes el precio de venta</span>
          <span className="kpi__value">{fmtPct(r.sobrecosto_sin_subir_pct)}</span>
          <span className="kpi__sub">
            hoy {fmtPct(r.sobrecosto_pct)}
            {r.minimo_pct != null && ` · mínimo ${fmtPct(r.minimo_pct)}`}
            {r.bajo_el_minimo && <span className="badge badge--danger">Bajo el mínimo</span>}
          </span>
        </div>
      )}
    </div>
  );
}

function FilaDeInsumo({
  insumo: i,
  movido,
  cambio,
  editable,
  onCambio,
  onHistorial,
}: {
  readonly insumo: InsumoDeHojaRespuesta;
  readonly movido: InsumoSimuladoRespuesta | undefined;
  readonly cambio: string;
  readonly editable: boolean;
  readonly onCambio: (pct: string | null) => void;
  readonly onHistorial: (() => void) | null;
}) {
  return (
    <tr aria-label={i.clave}>
      <td className="text-sm cell-larga">
        <span className="mono">{i.clave}</span>
        <div className="text-xs text-mute truncate" title={i.descripcion ?? undefined}>
          {i.descripcion ?? '—'}
        </div>
      </td>
      <td className="text-sm">{CATEGORIAS[i.categoria]}</td>
      <td className="is-num mono">
        {fmtCantidad(i.cantidad)} <span className="text-xs text-mute">{i.unidad}</span>
      </td>
      <td className="is-num mono">
        {onHistorial && <BotonDeHistorial clave={i.clave} onClick={onHistorial} />} {i.costo == null ? <span className="badge badge--danger">Sin costo</span> : fmtMXN(i.costo)}
        {i.varios_costos && <div className="text-xs text-mute">promedio</div>}
      </td>
      <td className="is-num">
        <Porcentaje key={cambio} valor={cambio} etiqueta={`Cambio de ${i.clave} en porcentaje`} editable={editable} onGuardar={onCambio} />
      </td>
      <td className="is-num mono">{movido ? <strong>{fmtMXN(movido.costo_ahora)}</strong> : '—'}</td>
      <td className="is-num mono">{i.costo == null ? '—' : fmtMXN(i.importe)}</td>
      <td className="is-num mono">
        {movido ? (
          <>
            <strong>{fmtMXN(movido.importe_ahora)}</strong>
            <div className="text-xs text-mute">{conSigno(Number(movido.importe_ahora) - Number(movido.importe_antes), fmtMXN)}</div>
          </>
        ) : (
          '—'
        )}
      </td>
    </tr>
  );
}

/** Se aplica al salir del campo o con Enter; vacío quita el cambio y Esc regresa al que estaba. */
function Porcentaje({
  valor,
  etiqueta,
  editable,
  onGuardar,
}: {
  readonly valor: string;
  readonly etiqueta: string;
  readonly editable: boolean;
  readonly onGuardar: (pct: string | null) => void;
}) {
  const [texto, setTexto] = useState(valor);
  const leido = texto.trim() === '' ? '' : leerCambio(texto);
  return (
    <input
      className="input mono"
      style={{ width: 80, textAlign: 'right' }}
      inputMode="decimal"
      aria-label={etiqueta}
      aria-invalid={leido === null}
      title={editable ? 'Sube con 10, baja con -10' : 'No tiene costo que cambiar'}
      disabled={!editable}
      value={texto}
      onChange={(e) => setTexto(e.target.value)}
      onKeyDown={(e) => {
        if (e.key === 'Enter') e.currentTarget.blur();
        if (e.key === 'Escape') setTexto(valor);
      }}
      onBlur={() => {
        if (leido === null) setTexto(valor);
        else if (leido !== valor) onGuardar(leido === '' ? null : leido);
      }}
    />
  );
}

function Conceptos({ hoja, resultado: r }: { readonly hoja: HojaRespuesta; readonly resultado: SimulacionRespuesta }) {
  const numeros = new Map(hoja.renglones.map((x) => [x.id, x.numero]));
  const fijo = r.sin_desglose.reduce((suma, x) => suma + Number(x.importe ?? 0), 0);
  return (
    <>
      <div className="table-wrap">
        <div className="table-scroll">
          <table className="table" aria-label="Conceptos que cambian">
            <thead>
              <tr>
                <th>Nº</th>
                <th className="cell-larga">Concepto que cambia</th>
                <th className="is-num">Cantidad</th>
                <th className="is-num">Costo unitario</th>
                <th className="is-num">Nuevo</th>
                <th className="is-num">Importe</th>
                <th className="is-num">Nuevo</th>
                <th className="is-num">Diferencia</th>
              </tr>
            </thead>
            <tbody>
              {r.conceptos.length === 0 && (
                <tr>
                  <td colSpan={8} className="text-mute text-sm">
                    Ningún concepto cambia.
                  </td>
                </tr>
              )}
              {r.conceptos.map((c) => (
                <tr key={c.renglon_id}>
                  <td className="mono text-sm">{numeros.get(c.renglon_id) ?? '—'}</td>
                  <td className="text-sm cell-larga">
                    <span className="mono">{c.clave || 'Fuera de catálogo'}</span>
                    <div className="text-xs text-mute truncate" title={c.descripcion}>
                      {c.descripcion}
                    </div>
                  </td>
                  <td className="is-num mono">{fmtCantidad(c.cantidad)}</td>
                  <td className="is-num mono">{fmtMXN(c.precio_antes)}</td>
                  <td className="is-num mono">{fmtMXN(c.precio_ahora)}</td>
                  <td className="is-num mono">{fmtMXN(c.importe_antes)}</td>
                  <td className="is-num mono">{fmtMXN(c.importe_ahora)}</td>
                  <td className="is-num mono">{conSigno(Number(c.importe_ahora) - Number(c.importe_antes), fmtMXN)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
      {r.sin_desglose.length > 0 && (
        <p className="text-sm text-mute">
          {r.sin_desglose.length === 1
            ? `Un concepto que suma ${fmtMXN(fijo)} se queda como está: no tiene matriz. Lo ves en «Explosión de insumos».`
            : `${r.sin_desglose.length} conceptos que suman ${fmtMXN(fijo)} se quedan como están: no tienen matriz. Los ves en «Explosión de insumos».`}
        </p>
      )}
      {r.sin_costo_hoy.length > 0 && (
        <p className="text-sm text-mute">Sin costo en el catálogo, se quedan con el de su matriz: {r.sin_costo_hoy.join(', ')}.</p>
      )}
    </>
  );
}
