/** Una tabla con una columna por periodo. Todas miden lo mismo: las barras se pintan encima en porcentaje. */

import type { CSSProperties, ReactNode } from 'react';

import type { PeriodoDeProgramaRespuesta } from '@/api/generado/modelo';
import { fmtFecha } from '@/lib/formato';
import { fechasDe } from './reglas';

/** Cabe un acumulado de nueve cifras. */
const ANCHO = 132;

export function TablaDePeriodos({
  etiqueta,
  fijas,
  periodos,
  titulos,
  pie,
  children,
}: {
  readonly etiqueta: string;
  /** El ancho de las columnas de la izquierda. La primera no se mueve al recorrer los periodos. */
  readonly fijas: readonly number[];
  readonly periodos: readonly PeriodoDeProgramaRespuesta[];
  readonly titulos: ReactNode;
  readonly pie: ReactNode;
  readonly children: ReactNode;
}) {
  const estilo: CSSProperties = { minWidth: fijas.reduce((a, b) => a + b, 0) + periodos.length * ANCHO };
  return (
    <div className="table-wrap">
      <div className="table-scroll" style={{ maxHeight: '70vh' }}>
        <table className="table tabla-periodos" aria-label={etiqueta} style={estilo}>
          <colgroup>
            {fijas.map((ancho, i) => (
              <col key={i} style={{ width: ancho }} />
            ))}
            {periodos.map((p) => (
              <col key={p.etiqueta} style={{ width: ANCHO }} />
            ))}
          </colgroup>
          <thead>
            <tr>
              {titulos}
              {periodos.map((p) => (
                <th key={p.etiqueta} className="is-num" title={fechasDe(p)}>
                  {p.etiqueta}
                  {p.desde && <div className="text-xs">{fmtFecha(p.desde)}</div>}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>{children}</tbody>
          <tfoot>{pie}</tfoot>
        </table>
      </div>
    </div>
  );
}
