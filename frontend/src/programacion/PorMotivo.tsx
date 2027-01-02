/** Las actividades que un cambio deja como están, agrupadas por qué las detiene. */

import type { ReactNode } from 'react';

const MOTIVOS: Record<string, { readonly titulo: string; readonly explica?: string }> = {
  asignada: {
    titulo: 'Asignadas a un contratista',
    explica: 'Sus fechas cambian con una reprogramación.',
  },
  iniciada: { titulo: 'Ya empezaron' },
  sin_fecha_de_arranque: {
    titulo: 'La obra no tiene fecha de arranque',
    explica:
      'Sin arranque fijo se irían antes de su día. La fecha se pone al declarar la junta de arranque.',
  },
};

export function PorMotivo<T extends { readonly actividad_id: string; readonly motivo: string }>({
  de,
  children,
}: {
  readonly de: readonly T[];
  /** Qué se dice de cada una. */
  readonly children: (una: T) => ReactNode;
}) {
  const porMotivo = new Map<string, T[]>();
  for (const una of de) porMotivo.set(una.motivo, [...(porMotivo.get(una.motivo) ?? []), una]);
  return [...porMotivo].map(([motivo, ellas]) => (
    <details key={motivo} className="text-sm">
      <summary style={{ cursor: 'pointer' }}>
        {MOTIVOS[motivo]?.titulo ?? motivo} ({ellas.length}).{' '}
        <span className="text-mute">{MOTIVOS[motivo]?.explica}</span>
      </summary>
      <ul style={{ margin: '4px 0 0', paddingLeft: 20 }}>
        {ellas.map((una) => (
          <li key={una.actividad_id}>{children(una)}</li>
        ))}
      </ul>
    </details>
  ));
}
