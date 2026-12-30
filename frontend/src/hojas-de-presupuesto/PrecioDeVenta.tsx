/**
 * El sobrecosto de la hoja (0226): cómo se llega del costo directo al precio de venta.
 *
 * Por factor (precio = costo ÷ 0.7, que es 42.86 % sobre el costo) o por porcentajes en cascada, como Opus y Neodata. Por factor, uno
 * de los cuatro se deriva para llegar exacto. Las cuentas son del servidor.
 *
 * El sobrecosto puede tener un mínimo (0229). Solo Control de obra baja de ahí, y al guardarlo lo autoriza para esa hoja.
 */

import { useState } from 'react';

import type { ConceptoDeSobrecosto, HojaRespuesta, SobrecostoPeticion, VentaRespuesta } from '@/api/generado/modelo';
import { fmtFecha, fmtMXN } from '@/lib/formato';
import { Sheet } from '@/lib/Sheet';
import { CARGOS, fmtPct, formaDeVenta, leerSobrecosto, quedaBajoElMinimo, sobreElCosto, sobrecostoDe, type FormaDeSobrecosto } from './reglas';

/** El guardado o uno que todavía es propuesta. */
export function DesgloseDeVenta({
  costo,
  venta,
  desglose,
}: {
  readonly costo: string;
  readonly venta: string;
  readonly desglose: Pick<VentaRespuesta, 'cargos' | 'sobrecosto_pct' | 'redondeo'>;
}) {
  return (
    <table className="table tabla-desglose" aria-label="Del costo directo al precio de venta">
      <tbody>
        <tr>
          <td>Costo directo</td>
          <td className="is-num" />
          <td className="is-num mono">{fmtMXN(costo)}</td>
        </tr>
        {desglose.cargos.length === 0 ? (
          <tr>
            <td>Sobrecosto sin desglosar</td>
            <td className="is-num mono">{fmtPct(desglose.sobrecosto_pct)}</td>
            <td className="is-num mono">{fmtMXN(Number(venta) - Number(costo) - Number(desglose.redondeo))}</td>
          </tr>
        ) : (
          desglose.cargos.map((c) => (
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
        {Number(desglose.redondeo) !== 0 && (
          <tr>
            <td>Redondeo de los precios unitarios a centavos</td>
            <td className="is-num" />
            <td className="is-num mono">{fmtMXN(desglose.redondeo)}</td>
          </tr>
        )}
        <tr>
          <td>
            <strong>Precio de venta</strong>
          </td>
          <td className="is-num mono">{fmtPct(desglose.sobrecosto_pct)}</td>
          <td className="is-num mono">
            <strong>{fmtMXN(venta)}</strong>
          </td>
        </tr>
      </tbody>
    </table>
  );
}

/** Cómo queda contra el mínimo, y quién autorizó bajar de él. */
export function ContraElMinimo({ hoja }: { readonly hoja: HojaRespuesta }) {
  const { venta } = hoja;
  if (venta.minimo_de_la_organizacion_pct == null) return null;
  if (hoja.bajo_el_minimo) {
    return (
      <div className="row gap-8 text-sm">
        <span className="badge badge--danger">Bajo el mínimo</span>
        <span>
          El sobrecosto es {fmtPct(venta.sobrecosto_pct)} y el mínimo, {fmtPct(venta.minimo_pct!)}. Solo Control de obra puede bajar de ahí.
        </span>
      </div>
    );
  }
  return (
    <span className="text-sm text-mute">
      {venta.minimo_autorizado_en
        ? `Control de obra autorizó bajar hasta ${fmtPct(venta.minimo_pct!)} (${venta.minimo_autorizado_por ?? 'sin nombre'}, ${fmtFecha(venta.minimo_autorizado_en)}). El mínimo de la organización es ${fmtPct(venta.minimo_de_la_organizacion_pct)}.`
        : `El sobrecosto mínimo es ${fmtPct(venta.minimo_de_la_organizacion_pct)}.`}
    </span>
  );
}

/** Antes de guardar un sobrecosto que queda debajo. */
export function AvisoDelMinimo({ autoriza }: { readonly autoriza: boolean }) {
  return (
    <div className="text-sm">
      <span className="badge badge--warn">Bajo el mínimo</span>{' '}
      {autoriza ? 'Al guardar lo autorizas para este presupuesto.' : 'Solo Control de obra puede bajar de ahí.'}
    </div>
  );
}

interface Props {
  readonly hoja: HojaRespuesta;
  /** Control de obra puede guardar por debajo del mínimo. */
  readonly autoriza: boolean;
  readonly ocupado: boolean;
  readonly error: string | null;
  readonly onGuardar: (peticion: SobrecostoPeticion) => void;
  readonly onCerrar: () => void;
}

const CONCEPTOS = Object.keys(CARGOS) as ConceptoDeSobrecosto[];

export function EditorDeSobrecosto({ hoja, autoriza, ocupado, error, onGuardar, onCerrar }: Props) {
  // Control de obra se mide contra el de la organización: el que ya autorizó aquí lo puede volver a bajar.
  const minimo = autoriza ? hoja.venta.minimo_de_la_organizacion_pct : hoja.venta.minimo_pct;
  const [f, setF] = useState<FormaDeSobrecosto>(() => formaDeVenta(hoja.venta));
  const leido = leerSobrecosto(f);
  const quedaria = sobrecostoDe(f);
  const debajo = quedaBajoElMinimo(quedaria, minimo);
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
        <p className="text-xs text-mute">
          Cada porcentaje va sobre el costo directo más los anteriores.
          {!porFactor && quedaria !== null && ` En total, ${fmtPct(quedaria)} sobre el costo directo.`}
          {minimo != null && ` El mínimo es ${fmtPct(minimo)}.`}
        </p>
        {debajo && <AvisoDelMinimo autoriza={autoriza} />}
        {(error ?? (typeof leido === 'string' ? leido : null)) && (
          <p className="text-sm" role="alert">
            {typeof leido === 'string' ? leido : error}
          </p>
        )}
        <button type="submit" className="btn btn--primary" disabled={ocupado || typeof leido === 'string' || (debajo && !autoriza)}>
          {debajo && autoriza ? 'Guardar y autorizar' : 'Guardar'}
        </button>
      </form>
    </Sheet>
  );
}
