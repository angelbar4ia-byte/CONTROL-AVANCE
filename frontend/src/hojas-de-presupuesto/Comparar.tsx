/** Qué cambió entre dos cotizaciones: cuánto, por qué y en qué conceptos (0227). La más antigua siempre va primero. */

import { Download } from 'lucide-react';
import { useState } from 'react';

import type { ErrorApi } from '@/api/cliente';
import {
  useCompararCotizacionesApiV1CotizacionesDeHojaCotizacionIdComparacionGet,
  useCotizacionesComparablesApiV1CotizacionesDeHojaCotizacionIdComparablesGet,
} from '@/api/generado/cotizaciones-de-hoja/cotizaciones-de-hoja';
import type {
  ComparacionDeCotizacionesRespuesta,
  CotizacionComparableRespuesta,
  CotizacionDeHojaRespuesta,
  LadoDeComparacionRespuesta,
  LineaComparadaRespuesta,
} from '@/api/generado/modelo';
import { descargarCsv } from '@/lib/csv';
import { ErrorBanner } from '@/lib/ErrorBanner';
import { conSigno, fmtFecha, fmtMXN } from '@/lib/formato';
import { Sheet } from '@/lib/Sheet';
import { CAMBIO, comparacionACsv, conCualComparar, fmtCantidad, fmtPct, MOTIVOS } from './reglas';

export function Comparar({ cotizacion, onCerrar }: { readonly cotizacion: CotizacionDeHojaRespuesta; readonly onCerrar: () => void }) {
  const [elegida, setElegida] = useState<string | null>(null);
  const otras = useCotizacionesComparablesApiV1CotizacionesDeHojaCotizacionIdComparablesGet<CotizacionComparableRespuesta[], ErrorApi>(cotizacion.id);
  const con = elegida ?? conCualComparar(cotizacion.creada_en, otras.data ?? [])?.id;
  const comparacion = useCompararCotizacionesApiV1CotizacionesDeHojaCotizacionIdComparacionGet<ComparacionDeCotizacionesRespuesta, ErrorApi>(
    cotizacion.id,
    { con: con ?? '' },
    { query: { enabled: con !== undefined } },
  );
  const error = otras.error ?? comparacion.error;

  return (
    <Sheet titulo={`Comparar ${cotizacion.folio}`} subtitulo={cotizacion.cliente} ancho={1080} onCerrar={onCerrar}>
      <div className="sheet__body col gap-12">
        {error && <ErrorBanner mensaje={error.message} />}
        {otras.data?.length === 0 && <p className="text-sm text-mute">Es la única cotización de este presupuesto y de este cliente: no hay con qué compararla.</p>}
        {con !== undefined && (
          <label className="field">
            <span className="field__label">Contra</span>
            <select className="select" value={con} onChange={(e) => setElegida(e.target.value)}>
              {otras.data!.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.folio} · {fmtFecha(c.creada_en)} · {fmtMXN(c.subtotal)}
                  {c.misma_hoja ? '' : ` · ${c.nombre}`}
                </option>
              ))}
            </select>
          </label>
        )}
        {comparacion.isLoading && <div className="text-mute text-sm">Cargando…</div>}
        {comparacion.data && <Resultado c={comparacion.data} />}
      </div>
    </Sheet>
  );
}

const enPuntos = (n: number) => `${n.toLocaleString('es-MX', { minimumFractionDigits: 2, maximumFractionDigits: 2 })} puntos`;
const iva = (lado: LadoDeComparacionRespuesta) => (lado.iva_pct == null ? 'más IVA' : `${fmtMXN(lado.iva)} (${Number(lado.iva_pct)} %)`);

function Resultado({ c }: { readonly c: ComparacionDeCotizacionesRespuesta }) {
  const { antes, ahora } = c;
  const resta = (a: string, b: string) => conSigno(Number(b) - Number(a), fmtMXN);
  const puntos = antes.sobrecosto_pct == null || ahora.sobrecosto_pct == null ? null : Number(ahora.sobrecosto_pct) - Number(antes.sobrecosto_pct);
  const filas: readonly (readonly [string, string, string, string])[] = [
    ['Costo directo', fmtMXN(antes.costo_directo), fmtMXN(ahora.costo_directo), resta(antes.costo_directo, ahora.costo_directo)],
    [
      'Sobrecosto',
      antes.sobrecosto_pct == null ? '—' : fmtPct(antes.sobrecosto_pct),
      ahora.sobrecosto_pct == null ? '—' : fmtPct(ahora.sobrecosto_pct),
      puntos === null ? '—' : conSigno(puntos.toFixed(2), enPuntos),
    ],
    ['Subtotal antes de IVA', fmtMXN(antes.subtotal), fmtMXN(ahora.subtotal), conSigno(c.diferencia, fmtMXN)],
    ['IVA', iva(antes), iva(ahora), ''],
    // Con IVA de un lado y «más IVA» del otro, restar los totales no dice nada.
    ['Total', fmtMXN(antes.total), fmtMXN(ahora.total), (antes.iva_pct == null) === (ahora.iva_pct == null) ? resta(antes.total, ahora.total) : '—'],
  ];
  const motivos = MOTIVOS.filter(([clave]) => Number(c[clave]) !== 0);

  return (
    <>
      <div className="table-wrap">
        <div className="table-scroll">
          <table className="table" aria-label="Las dos cotizaciones">
            <thead>
              <tr>
                <th />
                {[antes, ahora].map((lado) => (
                  <th key={lado.id} className="is-num">
                    {lado.folio} · {fmtFecha(lado.creada_en)}
                  </th>
                ))}
                <th className="is-num">Diferencia</th>
              </tr>
            </thead>
            <tbody>
              {antes.nombre !== ahora.nombre && (
                <tr>
                  <td className="text-sm">Presupuesto</td>
                  <td className="is-num text-sm">{antes.nombre}</td>
                  <td className="is-num text-sm">{ahora.nombre}</td>
                  <td />
                </tr>
              )}
              {filas.map(([que, a, b, dif]) => (
                <tr key={que}>
                  <td className="text-sm">{que}</td>
                  <td className="is-num mono">{a}</td>
                  <td className="is-num mono">{b}</td>
                  <td className="is-num mono">{dif}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      {motivos.length > 0 && (
        <section className="card" aria-label="Por qué cambió el subtotal">
          <div className="card__body col gap-4">
            <strong className="text-sm">Por qué cambió el subtotal</strong>
            {motivos.map(([clave, etiqueta]) => (
              <div key={clave} className="row text-sm" style={{ justifyContent: 'space-between', maxWidth: 420 }}>
                <span>{etiqueta}</span>
                <span className="mono">{conSigno(c[clave], fmtMXN)}</span>
              </div>
            ))}
            <div className="row text-sm" style={{ justifyContent: 'space-between', maxWidth: 420 }}>
              <strong>Diferencia</strong>
              <strong className="mono">{conSigno(c.diferencia, fmtMXN)}</strong>
            </div>
          </div>
        </section>
      )}

      <div className="row gap-12" style={{ justifyContent: 'space-between' }}>
        <span className="text-sm">
          {c.cambios.length === 0 ? 'Llevan los mismos conceptos, cantidades y precios.' : `${c.cambios.length} ${c.cambios.length === 1 ? 'cambio' : 'cambios'}.`}
          {c.iguales > 0 && c.cambios.length > 0 && ` ${c.iguales} ${c.iguales === 1 ? 'concepto sigue' : 'conceptos siguen'} igual.`}
        </span>
        {c.cambios.length > 0 && (
          <button type="button" className="btn btn--sm" onClick={() => descargarCsv(`${antes.folio}-${ahora.folio}.csv`, comparacionACsv(c))}>
            <Download size={14} aria-hidden /> Exportar CSV
          </button>
        )}
      </div>
      {c.cambios.length > 0 && (
        <div className="table-wrap">
          <div className="table-scroll">
            <table className="table" aria-label="Conceptos que cambiaron">
              <thead>
                <tr>
                  <th>Concepto</th>
                  <th>Qué pasó</th>
                  <th className="is-num">Cantidad</th>
                  <th className="is-num">Precio</th>
                  <th className="is-num">Importe</th>
                  <th className="is-num">Diferencia</th>
                </tr>
              </thead>
              <tbody>
                {c.cambios.map((x, i) => (
                  // Un concepto puede repetirse en la misma partida: solo el lugar los distingue.
                  <tr key={i}>
                    <td className="text-sm" style={{ whiteSpace: 'normal', minWidth: 260 }}>
                      {x.partida && <div className="text-xs text-mute">{x.partida}</div>}
                      <span className="mono">{x.clave ?? 'Fuera de catálogo'}</span> {x.descripcion}
                      {x.descripcion_anterior && <div className="text-xs text-mute">Antes decía: {x.descripcion_anterior}</div>}
                    </td>
                    <td>
                      <span className={`badge badge--${CAMBIO[x.tipo].tono}`}>{CAMBIO[x.tipo].texto}</span>
                    </td>
                    <DeAntesAAhora antes={x.antes} ahora={x.ahora} de={(l) => `${fmtCantidad(l.cantidad)} ${x.unidad ?? ''}`} />
                    <DeAntesAAhora antes={x.antes} ahora={x.ahora} de={(l) => fmtMXN(l.precio)} />
                    <DeAntesAAhora antes={x.antes} ahora={x.ahora} de={(l) => fmtMXN(l.importe)} />
                    <td className="is-num mono">
                      <strong>{conSigno(x.diferencia, fmtMXN)}</strong>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </>
  );
}

/** El valor de ahora con el de antes arriba, o uno solo si no cambió o si de un lado no estaba. */
function DeAntesAAhora({
  antes,
  ahora,
  de,
}: {
  readonly antes: LineaComparadaRespuesta | null | undefined;
  readonly ahora: LineaComparadaRespuesta | null | undefined;
  readonly de: (linea: LineaComparadaRespuesta) => string;
}) {
  const [a, b] = [antes && de(antes), ahora && de(ahora)];
  return (
    <td className="is-num mono">
      {a && b && a !== b && <div className="text-xs text-mute">antes {a}</div>}
      {b ?? a}
    </td>
  );
}
