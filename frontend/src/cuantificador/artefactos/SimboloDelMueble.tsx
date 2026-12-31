/** En la paleta, el mismo dibujo que en el plano. Lo que no tiene dibujo (una línea, un artefacto propio) se queda con sus letras. */

import { figura } from '../dibujo/CapaDeDibujo';
import { MUEBLES } from '../dibujo/muebles';
import { lapiz } from '../dibujo/nodo';
import { claveDeSalida, SALIDAS } from '../dibujo/salidas';
import { rotuloEnElPlano } from './reglas';

interface Props {
  readonly nombre: string;
  readonly simbolo: string | null | undefined;
  readonly linea: boolean;
}

const LADO = 40;

export function SimboloDelMueble({ nombre, simbolo, linea }: Props) {
  const letras = rotuloEnElPlano(nombre, simbolo ?? null);
  const mueble = linea || !simbolo ? undefined : MUEBLES[simbolo];
  const salida = linea || !simbolo || mueble ? undefined : SALIDAS[claveDeSalida(simbolo, null)];
  if (!mueble && !salida) return <>{letras}</>;
  // El mueble cabe en el cuadro a su proporción; la salida se centra en el suyo, medida en radios.
  const k = mueble ? (LADO - 6) / Math.max(mueble.ancho, mueble.fondo) : 8;
  const nodos = mueble ? mueble.dibuja(lapiz(k)) : salida!.dibuja(lapiz(k));
  const arriba = mueble ? (-mueble.fondo * k) / 2 : salida!.donde === 'muro' ? -k : 0;
  return (
    <>
      <svg className="instalaciones__dibujo" width={LADO} height={LADO} viewBox={`${-LADO / 2} ${-LADO / 2} ${LADO} ${LADO}`} aria-hidden>
        <g className="visor__dibujo">
          <g className={mueble ? 'mueble' : `salida s-${salida!.servicio}`} transform={`translate(0 ${arriba})`}>
            {nodos.map((x, i) => figura(x, i))}
          </g>
        </g>
      </svg>
      <span className="sr-only">{letras}</span>
    </>
  );
}
