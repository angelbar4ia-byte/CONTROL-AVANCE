/**
 * Los atajos de teclado del Cuantificador que no dependen del dibujo en curso.
 *
 * Salieron de `Cuantificador.tsx` tal cual: las mismas teclas, las mismas guardas (un campo de formulario con el
 * foco o un cajón abierto los silencian: escribir «0.5» no debe cambiar de herramienta) y el mismo momento de
 * rearmarse. Los atajos que sí dependen del trazo a medias (Enter, Retroceso, Esc, Ctrl+Z) se quedan junto al
 * dibujo, porque leen su estado.
 */

import { useEffect, type MutableRefObject } from 'react';

import type { Herramienta } from './geometria';

/** Atajo de teclado de cada herramienta de la barra. */
export const ATAJOS: Readonly<Record<string, Herramienta>> = {
  v: 'seleccionar',
  h: 'mano',
  z: 'zoom',
  u: 'hueco',
  b: 'borrar',
  p: 'poligono',
  l: 'linea',
  y: 'polilinea',
  q: 'muro',
  a: 'arco',
  r: 'rectangulo',
  i: 'circulo',
  j: 'elipse',
  w: 'contorno',
  o: 'punto',
  k: 'copiar',
  m: 'mover',
  g: 'vano',
  e: 'escala',
  n: 'nota',
};

/** El evento viene de un campo de formulario: ahí las teclas son para escribir. */
export function esCampoDeTexto(destino: EventTarget | null): boolean {
  const el = destino as HTMLElement | null;
  return el !== null && /^(INPUT|SELECT|TEXTAREA)$/.test(el.tagName);
}

interface OpcionesDeAtajos {
  /** Hay un cajón abierto (guardar, subir plano, nota, reemplazar, calibrar, confirmar borrado): no se atiende nada. */
  readonly hayCajon: boolean;
  /** Hay un trazo o un vano elegido: Supr o Retroceso piden borrarlo. */
  readonly hayAlgoElegido: boolean;
  readonly herramienta: Herramienta;
  readonly herramientasDisponibles: readonly Herramienta[];
  readonly cambiarHerramienta: (herramienta: Herramienta) => void;
  readonly pedirBorrado: () => void;
  readonly alternarMedidas: () => void;
  readonly alternarCotas: () => void;
  readonly alternarDatos: () => void;
}

/**
 * Atajos de herramienta (V, P, L, O, E, N…), M/C/D para medidas, cotas y datos, y Supr o Retroceso para borrar
 * lo elegido. Se ignoran con un campo enfocado o un cajón abierto, igual que los del dibujo.
 *
 * `rearmarCon` es lo que hace volver a armar el oyente: los manejadores leen el estado de ese render, no uno viejo.
 */
export function useAtajosDeHerramienta(opciones: OpcionesDeAtajos, rearmarCon: readonly unknown[]) {
  const { hayCajon } = opciones;
  useEffect(() => {
    if (hayCajon) return;
    const {
      hayAlgoElegido,
      herramienta,
      herramientasDisponibles,
      cambiarHerramienta,
      pedirBorrado,
      alternarMedidas,
      alternarCotas,
      alternarDatos,
    } = opciones;
    function alTeclear(e: KeyboardEvent) {
      if (e.ctrlKey || e.metaKey || e.altKey) return;
      const destino = e.target as HTMLElement | null;
      if (esCampoDeTexto(destino)) return;
      if (destino?.isContentEditable) return;
      if ((e.key === 'Delete' || e.key === 'Backspace') && hayAlgoElegido && herramienta !== 'poligono' && herramienta !== 'linea' && herramienta !== 'hueco') {
        e.preventDefault();
        pedirBorrado();
        return;
      }
      const tecla = e.key.toLowerCase();
      if (tecla === 'm') return alternarMedidas();
      if (tecla === 'c') return alternarCotas();
      if (tecla === 'd') return alternarDatos();
      const h = ATAJOS[tecla];
      if (h && herramientasDisponibles.includes(h)) cambiarHerramienta(h);
    }
    window.addEventListener('keydown', alTeclear);
    return () => window.removeEventListener('keydown', alTeclear);
    // Se rearma con `rearmarCon`, que es lo que lee el manejador (igual que antes de salir del componente).
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [hayCajon, ...rearmarCon]);
}

/**
 * Mayús invierte el ortogonal mientras se mantiene; F8 y F3 encienden y apagan ortogonal y referencia a objetos.
 * `mayus` es la bandera que lee el dibujo en cada movimiento del cursor, por eso es una referencia y no estado.
 */
export function useTeclasDeAyudas(
  mayus: MutableRefObject<boolean>,
  setOrtogonal: (actualizar: (v: boolean) => boolean) => void,
  setReferenciasOn: (actualizar: (v: boolean) => boolean) => void,
) {
  useEffect(() => {
    const suelta = () => {
      mayus.current = false;
    };
    function alApretar(e: KeyboardEvent) {
      if (e.key === 'Shift') mayus.current = true;
      else if (e.key === 'F8') {
        e.preventDefault();
        setOrtogonal((v) => !v);
      } else if (e.key === 'F3') {
        e.preventDefault();
        setReferenciasOn((v) => !v);
      }
    }
    function alSoltar(e: KeyboardEvent) {
      if (e.key === 'Shift') mayus.current = false;
    }
    window.addEventListener('keydown', alApretar);
    window.addEventListener('keyup', alSoltar);
    window.addEventListener('blur', suelta);
    return () => {
      window.removeEventListener('keydown', alApretar);
      window.removeEventListener('keyup', alSoltar);
      window.removeEventListener('blur', suelta);
    };
    // Los tres son estables (una referencia y dos setters de `useState`): se arma una vez.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);
}
