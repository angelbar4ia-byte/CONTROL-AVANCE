/** Lo que comparten las vistas que enseñan los insumos de la hoja. */

import type { CategoriaExplosion, InsumoDeHojaRespuesta } from '@/api/generado/modelo';
import { fmtMXN } from '@/lib/formato';
import { CATEGORIAS, porCategoria } from './reglas';

export function BuscarInsumo({ texto, onTexto }: { readonly texto: string; readonly onTexto: (texto: string) => void }) {
  return (
    <input
      type="search"
      className="input"
      style={{ flex: 1, minWidth: 180 }}
      aria-label="Buscar insumo"
      placeholder="Buscar por clave o descripción: acero"
      value={texto}
      onChange={(e) => onTexto(e.target.value)}
    />
  );
}

export function TipoDeInsumo({
  insumos,
  categoria,
  onCategoria,
}: {
  readonly insumos: readonly InsumoDeHojaRespuesta[];
  readonly categoria: CategoriaExplosion | '';
  readonly onCategoria: (categoria: CategoriaExplosion | '') => void;
}) {
  return (
    <select className="select" style={{ width: 'auto' }} aria-label="Tipo de insumo" value={categoria} onChange={(e) => onCategoria(e.target.value as CategoriaExplosion | '')}>
      <option value="">Todos los tipos</option>
      {porCategoria(insumos).map((c) => (
        <option key={c.categoria} value={c.categoria}>
          {CATEGORIAS[c.categoria]}
        </option>
      ))}
    </select>
  );
}

/** Lo que no suma y lo que no cuadra. */
export function SobreLaExplosion({
  insumos,
  total,
  costoDirecto,
  diferencia,
}: {
  readonly insumos: readonly InsumoDeHojaRespuesta[];
  readonly total: string;
  readonly costoDirecto: string;
  readonly diferencia: string;
}) {
  const sinCosto = insumos.filter((i) => i.costo == null).length;
  return (
    <>
      {sinCosto > 0 && (
        <div className="text-sm">
          <span className="badge badge--danger">{sinCosto} sin costo</span> No suman al importe.
        </div>
      )}
      {Math.abs(Number(diferencia)) >= 0.01 && (
        <div className="text-sm text-mute">
          La explosión suma {fmtMXN(total)} y el costo directo es {fmtMXN(costoDirecto)}. La diferencia de {fmtMXN(diferencia)} viene de precios capturados a
          mano, matrices internas que cambiaron después o redondeo.
        </div>
      )}
    </>
  );
}
