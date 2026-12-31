/** La lámina del vano elegido: cómo se ve y, debajo, la boquilla, el marco de cantera y el sellado que cuenta, con las cantidades que da el servidor. */

import { useId } from 'react';

import type { ArtefactoColocado, VanoEnPlanoRespuesta } from '@/api/generado/modelo';

import { figura } from './dibujo/CapaDeDibujo';
import { marcoDelVano, type MuroADibujar } from './dibujo/datos';
import { ANCHO_DE_LAMINA, laminaVano, llevaLamina, renglonesDeLamina, type ClaveDeRenglon } from './dibujo/lamina';
import { tramas } from './dibujo/tramas';
import { TIPOS_DE_VANO, type TipoDeVano } from './vanos';

/** Para dibujar el corte de un vano que no está sobre un muro con grosor. */
const GROSOR_DE_DIBUJO = 0.15;

interface Props {
  readonly vano: VanoEnPlanoRespuesta;
  readonly colocado: ArtefactoColocado | null;
  readonly muro: MuroADibujar | null;
  /** La hoja está volteada en un solo eje. */
  readonly espejo?: boolean;
}

export function LaminaDelVano({ vano, colocado, muro, espejo = false }: Props) {
  const id = `lamina-${useId().replace(/[^a-zA-Z0-9]/g, '')}`;
  if (!llevaLamina(vano.tipo)) return null;
  const antepecho = Number(vano.antepecho_m ?? 0);
  const medidas = colocado?.medidas ?? [];
  const cantidades = renglonesDeLamina(medidas);
  const lleva = (clave: ClaveDeRenglon) => cantidades.some((r) => r.clave === clave && r.cantidad !== null);
  const lamina = laminaVano(
    {
      tipo: vano.tipo, ancho: Number(vano.ancho_m), alto: Number(vano.alto_m), antepecho,
      llegaAlPiso: antepecho === 0 && (TIPOS_DE_VANO[vano.tipo as TipoDeVano]?.llegaAlPiso ?? false),
      comoAbre: vano.como_abre ?? null, bisagra: vano.bisagra ?? 1, ladoHoja: vano.lado_hoja ?? 1, apertura: vano.apertura_grados ?? 90,
      grosor: muro?.grosor ?? GROSOR_DE_DIBUJO, material: muro?.material ?? null,
      caraIzquierda: colocado?.cara_izquierda ?? null, caraDerecha: colocado?.cara_derecha ?? null,
      marco: colocado ? marcoDelVano(colocado).marco : [], boquilla: lleva('boquilla'), sellado: lleva('sellado'), espejo,
    },
    id,
  );
  return (
    <div className="lamina-vano" data-testid="lamina-del-vano">
      <svg viewBox={`0 0 ${ANCHO_DE_LAMINA} ${lamina.alto}`} role="img" aria-label={`${vano.clave}: de frente y en planta`}>
        {/* Con la clase del dibujo: las tramas toman de ahí sus colores. */}
        <defs className="visor__dibujo">{tramas(id, 5).map((t, i) => figura(t, i))}</defs>
        {lamina.nodos.map((x, i) => figura(x, i))}
      </svg>
      <dl aria-label="Lo que cuenta cada renglón">
        {cantidades.map((r) => (
          <div key={r.clave} style={{ display: 'contents' }} data-lamina={r.clave}>
            <dt className={r.cantidad === null ? `es-${r.clave} es-nada` : `es-${r.clave}`} aria-hidden />
            <dd>{r.nombre}</dd>
            <dd>{r.cantidad ?? 'No lleva'}</dd>
          </div>
        ))}
      </dl>
    </div>
  );
}
