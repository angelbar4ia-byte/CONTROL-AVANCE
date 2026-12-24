/**
 * El corte del muro dibujado: el tabique y sus capas en orden, cada una con su número y su nombre. Lo usan el artefacto y el panel del muro.
 * El color sale de su `dibujo`; los estilos (`.corte-capas`) valen en claro y en oscuro.
 */

import type { CapaGuardada } from '@/api/generado/modelo';

interface Props {
  readonly capas: readonly Pick<CapaGuardada, 'uid' | 'nombre' | 'dibujo'>[];
  /** Cómo se llama la cara, para quien no ve el dibujo. */
  readonly etiqueta: string;
}

export function CorteDeCapas({ capas, etiqueta }: Props) {
  const nombres = capas.map((c) => c.nombre).join(', ') || 'sin acabados';
  return (
    <div className="corte-capas" role="img" aria-label={`Capas de ${etiqueta}: ${nombres}`}>
      <div className="corte-capas__tabique" aria-hidden="true">
        <span>Tabique</span>
      </div>
      {capas.map((c, i) => (
        <div key={c.uid} className="corte-capas__capa" data-dibujo={c.dibujo} aria-hidden="true">
          <span className="corte-capas__forma" />
          <span className="corte-capas__rotulo">
            {i + 1}
            <span className="corte-capas__nombre"> {c.nombre.split(' ')[0]}</span>
          </span>
        </div>
      ))}
    </div>
  );
}
