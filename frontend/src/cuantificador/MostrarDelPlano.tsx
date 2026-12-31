/** El botón «Mostrar» del plano: prende y apaga cada clase de dibujo que hay en la hoja. */

import { ListFilter } from 'lucide-react';
import { useLayoutEffect, useRef, useState } from 'react';

import { NOMBRE_DE_CATEGORIA, SE_ATENUAN, type Categoria } from './dibujo/mostrar';

/** Lo que ocupa el menú, con su margen. */
const ANCHO_DEL_MENU = 240;

interface Props {
  readonly presentes: readonly Categoria[];
  readonly ocultas: ReadonlySet<Categoria>;
  readonly onAlternar: (c: Categoria) => void;
}

export function MostrarDelPlano({ presentes, ocultas, onAlternar }: Props) {
  const [abierto, setAbierto] = useState(false);
  /** Hacia dónde abre el menú: al lado donde cabe. */
  const [haciaLaDerecha, setHaciaLaDerecha] = useState(false);
  const boton = useRef<HTMLButtonElement>(null);
  // La cabecera puede acomodarse después de abrirlo (llegan datos y el botón pasa a otro renglón): el lado se vuelve a medir en cada pintado.
  // Sin dependencias a propósito; no hace bucle porque el mismo lado no vuelve a pintar.
  // eslint-disable-next-line react-hooks/exhaustive-deps
  useLayoutEffect(() => {
    if (abierto && boton.current) setHaciaLaDerecha(boton.current.getBoundingClientRect().right < ANCHO_DEL_MENU);
  });
  if (presentes.length === 0) return null;
  const apagadas = presentes.filter((c) => ocultas.has(c)).length;
  return (
    <div className="mostrar" onKeyDown={(e) => e.key === 'Escape' && setAbierto(false)}>
      <button
        ref={boton}
        type="button"
        className={apagadas ? 'btn-icono is-activo' : 'btn-icono'}
        aria-label="Mostrar"
        title={apagadas ? 'Mostrar: hay cosas apagadas en el plano' : 'Mostrar: qué se ve en el plano'}
        aria-expanded={abierto}
        onClick={() => setAbierto(!abierto)}
      >
        <ListFilter size={16} aria-hidden />
      </button>
      {abierto && (
        <div className={haciaLaDerecha ? 'mostrar__menu mostrar__menu--derecha' : 'mostrar__menu'} role="group" aria-label="Qué se muestra en el plano">
          {presentes.map((c) => (
            <button
              key={c}
              type="button"
              className={ocultas.has(c) ? 'chip mostrar__opcion' : 'chip mostrar__opcion is-active'}
              aria-pressed={!ocultas.has(c)}
              title={SE_ATENUAN.has(c) ? 'Al apagarlos se atenúan' : undefined}
              onClick={() => onAlternar(c)}
            >
              {NOMBRE_DE_CATEGORIA[c]}
            </button>
          ))}
        </div>
      )}
    </div>
  );
}
