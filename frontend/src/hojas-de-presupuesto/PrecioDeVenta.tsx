/**
 * El sobrecosto de la hoja (0225): cómo se llega del costo directo al precio de venta.
 *
 * Por factor (precio = costo ÷ 0.7, que es 42.86 % sobre el costo) o por porcentajes en cascada, como Opus y Neodata. Por factor, uno
 * de los cuatro se deriva para llegar exacto. Las cuentas son del servidor.
 */

import { useState } from 'react';

import type { ConceptoDeSobrecosto, HojaRespuesta, SobrecostoPeticion } from '@/api/generado/modelo';
import { fmtMXN } from '@/lib/formato';
import { Sheet } from '@/lib/Sheet';
import { CARGOS, fmtPct, leerSobrecosto, sobreElCosto, type FormaDeSobrecosto } from './reglas';

/** El desglose tal como está guardado. */
export function DesgloseDeVenta({ hoja }: { readonly hoja: HojaRespuesta }) {
  const { venta } = hoja;
  return (
    <table className="table" aria-label="Del costo directo al precio de venta">
      <tbody>
        <tr>
          <td>Costo directo</td>
          <td className="is-num" />
          <td className="is-num mono">{fmtMXN(hoja.total)}</td>
        </tr>
        {venta.cargos.length === 0 ? (
          <tr>
            <td>Sobrecosto sin desglosar</td>
            <td className="is-num mono">{fmtPct(venta.sobrecosto_pct)}</td>
            <td className="is-num mono">{fmtMXN(Number(hoja.total_venta) - Number(hoja.total) - Number(venta.redondeo))}</td>
          </tr>
        ) : (
          venta.cargos.map((c) => (
            <tr key={c.concepto}>
              <td>
                {CARGOS[c.concepto]}
                {c.derivado && <span className="text-xs text-mute"> · calculado para llegar al factor</span>}
              </td>
              <td className="is-num mono">{c.pct == null ? 'Sin capturar' : fmtPct(c.pct)}</td>
              <td className="is-num mono">{c.pct == null ? '—' : fmtMXN(c.importe)}</td>
            </tr>
          ))
        )}
        {Number(venta.redondeo) !== 0 && (
          <tr>
            <td>Redondeo de los precios unitarios a centavos</td>
            <td className="is-num" />
            <td className="is-num mono">{fmtMXN(venta.redondeo)}</td>
          </tr>
        )}
        <tr>
          <td>
            <strong>Precio de venta</strong>
          </td>
          <td className="is-num mono">{fmtPct(venta.sobrecosto_pct)}</td>
          <td className="is-num mono">
            <strong>{fmtMXN(hoja.total_venta)}</strong>
          </td>
        </tr>
      </tbody>
    </table>
  );
}

interface Props {
  readonly hoja: HojaRespuesta;
  readonly ocupado: boolean;
  readonly error: string | null;
  readonly onGuardar: (peticion: SobrecostoPeticion) => void;
  readonly onCerrar: () => void;
}

const CONCEPTOS = Object.keys(CARGOS) as ConceptoDeSobrecosto[];

export function EditorDeSobrecosto({ hoja, ocupado, error, onGuardar, onCerrar }: Props) {
  const { venta } = hoja;
  const [f, setF] = useState<FormaDeSobrecosto>(() => ({
    modo: venta.modo,
    factor: String(Number(venta.factor)),
    ajusta: venta.ajusta,
    pct: Object.fromEntries(
      CONCEPTOS.map((c) => {
        const cargo = venta.cargos.find((x) => x.concepto === c);
        return [c, cargo?.pct == null || cargo.derivado ? '' : String(Number(cargo.pct))];
      }),
    ) as Record<ConceptoDeSobrecosto, string>,
  }));
  const leido = leerSobrecosto(f);
  const porFactor = f.modo === 'factor';
  const pct = porFactor ? sobreElCosto(f.factor) : null;

  return (
    <Sheet titulo="Precio de venta" subtitulo={hoja.folio} onCerrar={onCerrar}>
      <form
        className="sheet__body col gap-12"
        onSubmit={(e) => {
          e.preventDefault();
          if (typeof leido !== 'string') onGuardar(leido);
        }}
      >
        <fieldset className="col gap-8" style={{ border: 0, padding: 0, margin: 0 }}>
          <legend className="field__label">Cómo se fija</legend>
          <label className="row gap-8 text-sm">
            <input type="radio" name="modo" checked={porFactor} onChange={() => setF({ ...f, modo: 'factor' })} />
            Por factor: costo ÷ factor
          </label>
          <label className="row gap-8 text-sm">
            <input type="radio" name="modo" checked={!porFactor} onChange={() => setF({ ...f, modo: 'porcentajes' })} />
            Por porcentajes en cascada
          </label>
        </fieldset>
        {porFactor && (
          <>
            <label className="field">
              <span className="field__label">Factor</span>
              <input className="input mono" inputMode="decimal" value={f.factor} onChange={(e) => setF({ ...f, factor: e.target.value })} />
              {pct !== null && <span className="text-xs text-mute">Es {fmtPct(pct)} sobre el costo directo.</span>}
            </label>
            <label className="field">
              <span className="field__label">El que se calcula para llegar al factor</span>
              <select className="select" value={f.ajusta} onChange={(e) => setF({ ...f, ajusta: e.target.value as ConceptoDeSobrecosto })}>
                {CONCEPTOS.map((c) => (
                  <option key={c} value={c}>
                    {CARGOS[c]}
                  </option>
                ))}
              </select>
            </label>
          </>
        )}
        {CONCEPTOS.filter((c) => !porFactor || c !== f.ajusta).map((c) => (
          <label key={c} className="field">
            <span className="field__label">{CARGOS[c]} (%)</span>
            <input
              className="input mono"
              inputMode="decimal"
              placeholder="Sin capturar"
              value={f.pct[c]}
              onChange={(e) => setF({ ...f, pct: { ...f.pct, [c]: e.target.value } })}
            />
          </label>
        ))}
        <p className="text-xs text-mute">Cada porcentaje va sobre el costo directo más los anteriores.</p>
        {(error ?? (typeof leido === 'string' ? leido : null)) && (
          <p className="text-sm" role="alert">
            {typeof leido === 'string' ? leido : error}
          </p>
        )}
        <button type="submit" className="btn btn--primary" disabled={ocupado || typeof leido === 'string'}>
          Guardar
        </button>
      </form>
    </Sheet>
  );
}
