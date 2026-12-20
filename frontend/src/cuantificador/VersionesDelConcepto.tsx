/**
 * Las versiones de un concepto (Presupuesto como catálogo guía, P2): el concepto es la descripción y utilización de un elemento en un presupuesto y
 * **cada cambio de parámetro del elemento crea una versión nueva**. Aquí se ve la vigente y, al abrirla, el historial: qué cambió y cuándo.
 * Sin precios: el Cuantificador mide; el PU de cada versión lo confirma Costos al actualizar el APU. Solo lectura.
 */

import { useState } from 'react';

import {
  getVersionesDelConceptoApiV1ConceptosConceptoIdVersionesPorParametroGetQueryKey,
  useVersionesDelConceptoApiV1ConceptosConceptoIdVersionesPorParametroGet,
} from '@/api/generado/elementos-parametricos/elementos-parametricos';

interface Props {
  readonly conceptoId: string;
  readonly clave: string;
  /** Los parámetros del elemento hoy: si cambian, es otra consulta (la primera, aún en vuelo, no cuenta como la de después del cambio). */
  readonly huella?: string;
}

/** La versión que rige hoy: la más alta; `null` si el concepto aún no ha cambiado nunca de parámetros. */
export function versionVigente(versiones: readonly { readonly version: number }[]): number | null {
  return versiones.length === 0 ? null : Math.max(...versiones.map((v) => v.version));
}

export function VersionesDelConcepto({ conceptoId, clave, huella = '' }: Props) {
  // Una lectura en vuelo antes del cambio se reutilizaría al invalidar; con la huella en la llave, cada cambio de parámetro lee de nuevo.
  const consulta = useVersionesDelConceptoApiV1ConceptosConceptoIdVersionesPorParametroGet(conceptoId, {
    query: { queryKey: [...getVersionesDelConceptoApiV1ConceptosConceptoIdVersionesPorParametroGetQueryKey(conceptoId), huella] },
  });
  const [abierto, setAbierto] = useState(false);
  const versiones = consulta.data ?? [];
  const vigente = versionVigente(versiones);
  if (vigente === null) return null;
  return (
    <span data-versiones-del-concepto={clave}>
      <button
        type="button"
        className="badge badge--outline"
        aria-expanded={abierto}
        aria-label={`Versiones de ${clave}: la vigente es la ${vigente}`}
        title="Cada cambio de parámetro del elemento crea una versión nueva del concepto"
        onClick={() => setAbierto(!abierto)}
      >
        v{vigente}
      </button>
      {abierto && (
        <ol aria-label={`Historial de versiones de ${clave}`} className="text-xs" style={{ margin: '4px 0 0', paddingLeft: 18, display: 'grid', gap: 2 }}>
          {[...versiones].reverse().map((v) => (
            <li key={v.version} value={v.version} data-version={v.version}>
              <strong>v{v.version}</strong> · {v.motivo ?? 'Alta'} <span className="text-mute">({v.vigente_desde}{v.elemento_clave ? ` · ${v.elemento_clave}` : ''})</span>
            </li>
          ))}
        </ol>
      )}
    </span>
  );
}
