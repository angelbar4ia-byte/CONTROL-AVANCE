/**
 * Una paleta flotante movible sobre el plano (fase 3.1): Medir a la izquierda y Construir a la derecha.
 *
 * Se mueve arrastrando su asa (el encabezado) o, con el teclado, con las flechas sobre el asa (Mayús = pasos grandes).
 * No se sale del lienzo: se acomoda dentro de su contenedor, también cuando éste cambia de tamaño. Se pliega con el
 * botón del encabezado y recuerda dónde quedó y si estaba plegada (por paleta, en este navegador).
 *
 * La posición inicial se ancla al borde que le toca (`lado`); al moverla pasa a coordenadas del contenedor.
 */

import { ChevronDown, ChevronUp, GripVertical } from 'lucide-react';
import { useCallback, useEffect, useLayoutEffect, useRef, useState, type KeyboardEvent, type PointerEvent, type ReactNode } from 'react';

export interface PosicionDePaleta {
  readonly x: number;
  readonly y: number;
}

interface Guardado {
  readonly posicion: PosicionDePaleta | null;
  readonly plegada: boolean;
}

const CLAVE = (id: string) => `cuantificador:paleta:${id}`;
const PASO = 10;
const PASO_GRANDE = 50;
/** Lo mínimo de la paleta que queda siempre a la vista al acomodarla (el asa se puede alcanzar). */
export const MARGEN = 4;

/** Deja la paleta dentro del contenedor: nunca más allá de sus bordes. */
export function acomodar(pos: PosicionDePaleta, paleta: { ancho: number; alto: number }, contenedor: { ancho: number; alto: number }): PosicionDePaleta {
  const maxX = Math.max(MARGEN, contenedor.ancho - paleta.ancho - MARGEN);
  const maxY = Math.max(MARGEN, contenedor.alto - paleta.alto - MARGEN);
  return { x: Math.min(Math.max(pos.x, MARGEN), maxX), y: Math.min(Math.max(pos.y, MARGEN), maxY) };
}

function leer(id: string): Guardado {
  try {
    const crudo = window.localStorage.getItem(CLAVE(id));
    if (crudo === null) return { posicion: null, plegada: false };
    const v = JSON.parse(crudo) as Partial<{ x: number; y: number; plegada: boolean }>;
    const posicion = typeof v.x === 'number' && typeof v.y === 'number' ? { x: v.x, y: v.y } : null;
    return { posicion, plegada: v.plegada === true };
  } catch {
    return { posicion: null, plegada: false };
  }
}

function guardar(id: string, g: Guardado) {
  try {
    window.localStorage.setItem(CLAVE(id), JSON.stringify({ ...(g.posicion ?? {}), plegada: g.plegada }));
  } catch {
    // Sin almacenamiento (ventana privada, sitio bloqueado): la paleta funciona igual, solo no recuerda.
  }
}

interface Props {
  /** Clave estable de la paleta (`medir`, `construir`): con ella recuerda su lugar. */
  readonly id: string;
  readonly titulo: string;
  /** Desde qué borde del lienzo arranca. */
  readonly lado: 'izquierda' | 'derecha';
  /** Lo que dice el lector de pantalla del conjunto (el cuerpo es una barra de herramientas aparte). */
  readonly descripcion?: string;
  readonly children: ReactNode;
}

export function PaletaFlotante({ id, titulo, lado, descripcion, children }: Props) {
  const raiz = useRef<HTMLDivElement>(null);
  const arrastre = useRef<{ dx: number; dy: number } | null>(null);
  const inicial = useRef(leer(id));
  const [posicion, setPosicion] = useState<PosicionDePaleta | null>(inicial.current.posicion);
  const [plegada, setPlegada] = useState(inicial.current.plegada);

  const medidas = useCallback(() => {
    const el = raiz.current;
    const padre = el?.offsetParent as HTMLElement | null;
    if (!el || !padre) return null;
    return { paleta: { ancho: el.offsetWidth, alto: el.offsetHeight }, contenedor: { ancho: padre.clientWidth, alto: padre.clientHeight } };
  }, []);

  /** Mueve la paleta (ya acomodada) y la recuerda. */
  const mover = useCallback(
    (nueva: PosicionDePaleta, recordar: boolean) => {
      const m = medidas();
      const acomodada = m ? acomodar(nueva, m.paleta, m.contenedor) : nueva;
      setPosicion(acomodada);
      if (recordar) guardar(id, { posicion: acomodada, plegada });
    },
    [id, medidas, plegada],
  );

  // Si el lienzo se encoge (ventana, panel lateral), la paleta no se queda fuera.
  useLayoutEffect(() => {
    if (posicion === null) return;
    const m = medidas();
    if (!m) return;
    const a = acomodar(posicion, m.paleta, m.contenedor);
    if (a.x !== posicion.x || a.y !== posicion.y) setPosicion(a);
  }, [posicion, plegada, medidas]);
  useEffect(() => {
    const alCambiar = () => setPosicion((p) => {
      if (p === null) return p;
      const m = medidas();
      return m ? acomodar(p, m.paleta, m.contenedor) : p;
    });
    window.addEventListener('resize', alCambiar);
    return () => window.removeEventListener('resize', alCambiar);
  }, [medidas]);

  function alBajar(e: PointerEvent<HTMLDivElement>) {
    if (e.button !== 0) return;
    const el = raiz.current;
    const padre = el?.offsetParent as HTMLElement | null;
    if (!el || !padre) return;
    const caja = el.getBoundingClientRect();
    const cajaPadre = padre.getBoundingClientRect();
    arrastre.current = { dx: e.clientX - caja.left, dy: e.clientY - caja.top };
    // Al empezar a moverla se pasa de «anclada al borde» a coordenadas del contenedor.
    setPosicion({ x: caja.left - cajaPadre.left, y: caja.top - cajaPadre.top });
    e.currentTarget.setPointerCapture?.(e.pointerId);
    e.preventDefault();
  }
  function alMover(e: PointerEvent<HTMLDivElement>) {
    const a = arrastre.current;
    const padre = raiz.current?.offsetParent as HTMLElement | null;
    if (!a || !padre) return;
    const cajaPadre = padre.getBoundingClientRect();
    mover({ x: e.clientX - a.dx - cajaPadre.left, y: e.clientY - a.dy - cajaPadre.top }, false);
  }
  function alSoltar(e: PointerEvent<HTMLDivElement>) {
    if (!arrastre.current) return;
    arrastre.current = null;
    if (e.currentTarget.hasPointerCapture?.(e.pointerId)) e.currentTarget.releasePointerCapture?.(e.pointerId);
    setPosicion((p) => {
      if (p !== null) guardar(id, { posicion: p, plegada });
      return p;
    });
  }
  function alTeclear(e: KeyboardEvent<HTMLDivElement>) {
    const paso = e.shiftKey ? PASO_GRANDE : PASO;
    const delta: readonly [number, number] | undefined = ({ ArrowLeft: [-paso, 0], ArrowRight: [paso, 0], ArrowUp: [0, -paso], ArrowDown: [0, paso] } as Record<string, [number, number]>)[e.key];
    if (!delta) return;
    e.preventDefault();
    e.stopPropagation();
    const el = raiz.current;
    const padre = el?.offsetParent as HTMLElement | null;
    if (!el || !padre) return;
    const base = posicion ?? { x: el.getBoundingClientRect().left - padre.getBoundingClientRect().left, y: el.getBoundingClientRect().top - padre.getBoundingClientRect().top };
    mover({ x: base.x + delta[0], y: base.y + delta[1] }, true);
  }
  function alternarPliegue() {
    const nueva = !plegada;
    setPlegada(nueva);
    guardar(id, { posicion, plegada: nueva });
  }

  const estilo = posicion ? { left: posicion.x, top: posicion.y, right: 'auto' } : undefined;
  return (
    <div
      ref={raiz}
      className={`paleta paleta--${lado}${plegada ? ' is-plegada' : ''}`}
      data-paleta={id}
      data-movida={posicion ? '' : undefined}
      style={estilo}
    >
      <div
        className="paleta__asa"
        role="group"
        aria-label={`Mover la paleta ${titulo}`}
        title={`Arrastra para mover la paleta ${titulo} (o usa las flechas con el asa enfocada)`}
        tabIndex={0}
        onPointerDown={alBajar}
        onPointerMove={alMover}
        onPointerUp={alSoltar}
        onPointerCancel={alSoltar}
        onKeyDown={alTeclear}
      >
        <GripVertical size={12} aria-hidden />
        <span className="paleta__titulo">{titulo}</span>
        <button
          type="button"
          className="paleta__plegar"
          aria-label={`${plegada ? 'Desplegar' : 'Plegar'} la paleta ${titulo}`}
          aria-expanded={!plegada}
          title={plegada ? 'Desplegar' : 'Plegar'}
          onPointerDown={(e) => e.stopPropagation()}
          onClick={alternarPliegue}
        >
          {plegada ? <ChevronDown size={12} aria-hidden /> : <ChevronUp size={12} aria-hidden />}
        </button>
      </div>
      {descripcion && <span className="sr-only">{descripcion}</span>}
      {!plegada && <div className="paleta__cuerpo">{children}</div>}
    </div>
  );
}
