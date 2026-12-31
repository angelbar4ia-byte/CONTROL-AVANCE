/**
 * La capa que dibuja el plano sobre los trazos. No recibe el puntero: lo que se toca sigue siendo lo de siempre, debajo. La escena se rehace solo cuando
 * cambian los datos, la escala de la vista o lo elegido; mover la vista o el cursor no la toca.
 */

import { createElement, memo, type ReactNode } from 'react';

import type { Escena, Pieza } from './escena';
import type { Nodo } from './nodo';
import { tramas } from './tramas';
import type { Transformacion } from '../vista';

export function figura(nodo: Nodo, clave: number | string): ReactNode {
  return createElement(nodo.e, { key: clave, ...nodo.a }, nodo.texto ?? nodo.h?.map((h, i) => figura(h, i)));
}

const Figura = memo(function Figura({ nodo }: { readonly nodo: Nodo }) {
  return <>{figura(nodo, 0)}</>;
});

/** Las piezas seguidas con el mismo tono, en su orden. */
function enGrupos(piezas: readonly Pieza[]): Pieza[][] {
  const grupos: Pieza[][] = [];
  for (const p of piezas) {
    const ultimo = grupos[grupos.length - 1];
    if (ultimo && Boolean(ultimo[0]!.tenue) === Boolean(p.tenue)) ultimo.push(p);
    else grupos.push([p]);
  }
  return grupos;
}

interface Props {
  readonly escena: Escena;
  readonly porPixel: number;
  readonly vista: Transformacion;
  readonly idDeTramas: string;
  /** Lo que se está arrastrando: su pieza se cambia sin rehacer la escena. */
  readonly arrastre: { readonly id: string; readonly pieza: (p: Pieza) => Nodo } | null;
}

export const CapaDeDibujo = memo(function CapaDeDibujo({ escena, porPixel, vista, idDeTramas, arrastre }: Props) {
  return (
    <g className={escena.lejos ? 'visor__dibujo de-lejos' : 'visor__dibujo'} data-testid="dibujo-del-plano" transform={`scale(${porPixel})`}>
      <defs>{tramas(idDeTramas, escena.ppm >= 200 ? 8 : 5).map((t, i) => figura(t, i))}</defs>
      {enGrupos(escena.piezas).map((grupo) => {
        const piezas = grupo.map((p) => (
          <g key={p.clave} data-dibujo={p.id || undefined}>
            <Figura nodo={arrastre !== null && arrastre.id === p.id ? arrastre.pieza(p) : p.nodo} />
          </g>
        ));
        // Lo atenuado va junto: así se atenúa de una vez y no se ven las capas de un muro una bajo otra.
        return grupo[0]!.tenue ? (
          <g key={grupo[0]!.clave} className="visor__tenue">
            {piezas}
          </g>
        ) : (
          piezas
        );
      })}
      {escena.rotulos.map((r) => {
        const ancho = r.caben.x2 - r.caben.x1;
        const alto = r.caben.y2 - r.caben.y1;
        return (
          <g key={`${r.clase}-${r.id}`} className={`rotulo ${r.clase}`} data-rotulo={r.id} transform={vista.contragiro(r.x, r.y)}>
            {r.caja && <rect x={r.x - ancho / 2} y={r.y - alto / 2} width={ancho} height={alto} rx={alto / 2.6} />}
            <text x={r.x} y={r.y} fontSize={r.letra}>
              {r.texto}
            </text>
          </g>
        );
      })}
    </g>
  );
});
