/**
 * Qué herramienta está activa y qué se está colocando con ella.
 *
 * Reúne el estado que antes estaba suelto en `Cuantificador.tsx`:
 *
 *  - `herramienta`: la herramienta de la barra (seleccionar, línea, polígono, vano…).
 *  - `muroNuevo`: el tipo, el acabado y la plantilla con que nace el siguiente muro.
 *  - `opcionesVano`: las opciones con que se coloca el siguiente vano.
 *  - Los tres modos de «colocar»: un revestimiento (`revestimientoPorColocar`), un elemento paramétrico
 *    (`elementoPorColocar`) y una zona de losa o su punto de nivel (`zonaPorColocar`). Cada uno marca lo que se
 *    trace con la herramienta de dibujo como algo en particular, y los tres terminan con Esc.
 *
 * Sigue siendo el mismo estado, con los mismos nombres y los mismos setters: no hay un «tipo activo» único
 * todavía. `modoDeColocacion` ya dice cuál de los tres está en curso, que es lo que haría falta para unirlos
 * después sin tocar a quien los usa.
 *
 * Lo que decide si una herramienta se puede elegir (escala calibrada, matriz que cuenta, área elegida…) sigue en
 * `cambiarHerramienta`, en el componente: lee estado que no es de aquí.
 */

import { useEffect, useState } from 'react';

import { OPCIONES_DE_VANO_INICIALES, type OpcionesDelVano } from './OpcionesDeVano';
import { acabadoPorDefecto, type Acabado, type TipoDeMuro } from './ClasificacionDeMuro';
import type { RevestimientoPorColocar } from './RevestimientosDelMuro';
import type { PorColocar } from './ZonasDeLosa';
import type { Herramienta } from './geometria';

/** El tipo de muro y el acabado con que nace el siguiente muro (F-22): el trazo se guarda ya clasificado. */
export interface MuroNuevo {
  readonly tipo: TipoDeMuro | null;
  readonly acabado: Acabado;
  readonly plantillaId?: string | null;
  readonly nivelId?: string | null;
  readonly etapaId?: string | null;
}

/** «Colocar este elemento» (D-604): lo que se trace nace marcado como este elemento, sin pedir concepto. */
export interface ElementoPorColocar {
  readonly id: string;
  readonly clave: string;
  readonly tipo: string;
  readonly nombre?: string;
  /** Manera 3 «por elemento» (P2): además del elemento, lo que se trace queda ligado al concepto (o matriz) y a la partida elegidos en Presupuesto. */
  readonly porElemento?: boolean;
}

export type ModoDeColocacion = 'revestimiento' | 'elemento' | 'zona';

/** Cuál de los modos de colocar está en curso, si hay alguno. Con varios a la vez, manda el primero de esta lista. */
export function modoDeColocacion(estado: {
  readonly revestimientoPorColocar: RevestimientoPorColocar | null;
  readonly elementoPorColocar: ElementoPorColocar | null;
  readonly zonaPorColocar: PorColocar | null;
}): ModoDeColocacion | null {
  if (estado.revestimientoPorColocar !== null) return 'revestimiento';
  if (estado.elementoPorColocar !== null) return 'elemento';
  if (estado.zonaPorColocar !== null) return 'zona';
  return null;
}

export const MURO_NUEVO_INICIAL: MuroNuevo = { tipo: null, acabado: acabadoPorDefecto() };

/** Esc suelta lo que se esperaba colocar. */
function useSoltarConEsc(hayAlgo: boolean, soltar: () => void) {
  useEffect(() => {
    if (!hayAlgo) return;
    const cerrar = (e: KeyboardEvent) => {
      if (e.key === 'Escape') soltar();
    };
    window.addEventListener('keydown', cerrar);
    return () => window.removeEventListener('keydown', cerrar);
    // `soltar` solo pone el estado en `null`: no hace falta rearmar el oyente con él.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [hayAlgo]);
}

export function useHerramientas() {
  const [herramienta, setHerramienta] = useState<Herramienta>('seleccionar');
  const [muroNuevo, setMuroNuevo] = useState<MuroNuevo>(MURO_NUEVO_INICIAL);
  const [opcionesVano, setOpcionesVano] = useState<OpcionesDelVano>(OPCIONES_DE_VANO_INICIALES);
  /** Un revestimiento (un concepto del catálogo) que espera su largo sobre un muro: la siguiente línea que se dibuje (D-645). */
  const [revestimientoPorColocar, setRevestimientoPorColocar] = useState<RevestimientoPorColocar | null>(null);
  const [elementoPorColocar, setElementoPorColocar] = useState<ElementoPorColocar | null>(null);
  // Zonas de losa (0137): «Dibujar losa» de una zona o «Colocar punto de nivel exterior»: lo que se trace nace con ese rol.
  const [zonaPorColocar, setZonaPorColocar] = useState<PorColocar | null>(null);

  useSoltarConEsc(revestimientoPorColocar !== null, () => setRevestimientoPorColocar(null));
  useSoltarConEsc(zonaPorColocar !== null, () => setZonaPorColocar(null));
  useSoltarConEsc(elementoPorColocar !== null, () => setElementoPorColocar(null));

  return {
    herramienta,
    setHerramienta,
    muroNuevo,
    setMuroNuevo,
    opcionesVano,
    setOpcionesVano,
    revestimientoPorColocar,
    setRevestimientoPorColocar,
    elementoPorColocar,
    setElementoPorColocar,
    zonaPorColocar,
    setZonaPorColocar,
    modoDeColocacion: modoDeColocacion({ revestimientoPorColocar, elementoPorColocar, zonaPorColocar }),
  };
}
