/**
 * La salida de una instalación como **artefacto** (3.3, D-659): sus partes, cada una un elemento de UN concepto (salida con ducto, ranura y conexión, cableado, placa o luminaria,
 * mueble o equipo). Solo muestra lo que el cálculo del servidor ya trae; una parte que no va (sin ranura, sin cableado) se ve tachada para que se note.
 */

import type { ArtefactoDeLaSalida as Artefacto } from '@/api/generado/modelo';

interface Props {
  readonly artefacto: Artefacto | null | undefined;
}

const num = (n: number) => (Number.isInteger(n) ? String(n) : n.toFixed(2));

export function ArtefactoDeLaSalida({ artefacto }: Props) {
  if (!artefacto) return null;
  return (
    <div className="text-xs" data-testid="artefacto-de-la-salida" data-artefacto={artefacto.clave} aria-label={`${artefacto.nombre}: sus partes`}>
      <div className="text-mute">{artefacto.nombre} · {artefacto.partes.filter((p) => p.incluida).length} de {artefacto.partes.length} elementos</div>
      <ul style={{ margin: 0, paddingLeft: 16 }}>
        {artefacto.partes.map((p) => {
          const concepto = p.concepto as { clave?: string; descripcion?: string } | null;
          return (
            <li key={p.elemento_clave} data-parte={p.parte} data-incluida={p.incluida} style={p.incluida ? undefined : { textDecoration: 'line-through', opacity: 0.6 }}>
              {p.nombre}
              {p.incluida && concepto?.clave ? (
                <>
                  {' '}
                  <span className="mono">{concepto.clave}</span>
                  {p.cantidad != null ? ` · ${num(p.cantidad)} ${p.unidad ?? ''}` : ''}
                </>
              ) : (
                ' · no va'
              )}
            </li>
          );
        })}
      </ul>
    </div>
  );
}
