/**
 * Un campo que se guarda al salir de él o con Enter (Esc regresa al valor que estaba), y una lista que se guarda al elegir.
 *
 * Al capturar de corrido, el valor guardado de un campo puede llegar cuando ya se escribe en el que sigue: lo tecleado se respeta. Lo que
 * no se pudo guardar no se queda a la vista: el campo vuelve al valor que sí está guardado.
 */

import { useEffect, useRef, useState, type InputHTMLAttributes, type SelectHTMLAttributes } from 'react';

interface Props extends Pick<InputHTMLAttributes<HTMLInputElement>, 'aria-label' | 'className' | 'inputMode' | 'maxLength' | 'placeholder' | 'title' | 'disabled' | 'style'> {
  /** El guardado. Vacío: sin capturar. */
  readonly valor: string;
  /** Lo que se manda a guardar: `null` si quedó vacío y `undefined` si no se entiende. */
  readonly leer: (texto: string) => string | null | undefined;
  /** Si promete algo, `false` es que no se guardó. */
  readonly onGuardar: (valor: string | null) => Promise<boolean> | void;
}

export function CampoQueGuarda({ valor, leer, onGuardar, ...resto }: Props) {
  /** Lo que se está escribiendo o guardando. Nulo: se ve el guardado. */
  const [escrito, setEscrito] = useState<string | null>(null);
  const [enfocado, setEnfocado] = useState(false);
  const [visto, setVisto] = useState(valor);
  if (valor !== visto) {
    setVisto(valor);
    if (!enfocado) setEscrito(null);
  }
  const campo = useRef<HTMLInputElement>(null);
  // Como en una hoja de cálculo: lo que se teclea al entrar reemplaza lo que había, también si acaba de llegar.
  useEffect(() => {
    if (enfocado && escrito === null) campo.current?.select();
  }, [enfocado, escrito, valor]);
  const leido = escrito === null ? null : leer(escrito);
  const olvidar = () => setEscrito((e) => (e === escrito ? null : e));

  return (
    <input
      {...resto}
      ref={campo}
      aria-invalid={leido === undefined}
      value={escrito ?? valor}
      onChange={(e) => setEscrito(e.target.value)}
      onFocus={() => setEnfocado(true)}
      onKeyDown={(e) => {
        if (e.key === 'Enter') e.currentTarget.blur();
        if (e.key === 'Escape') setEscrito(null);
      }}
      onBlur={() => {
        setEnfocado(false);
        if (escrito === null) return;
        if (leido === undefined || esElMismo(leido, leer(valor))) olvidar();
        else void Promise.resolve(onGuardar(leido)).then((guardado) => guardado === false && olvidar());
      }}
    />
  );
}

interface PropsDeLista<T extends string> extends Pick<SelectHTMLAttributes<HTMLSelectElement>, 'aria-label' | 'children' | 'className' | 'disabled' | 'style'> {
  readonly valor: T;
  /** Si promete algo, `false` es que no se guardó. */
  readonly onGuardar: (valor: T) => Promise<boolean> | void;
}

export function ListaQueGuarda<T extends string>({ valor, onGuardar, ...resto }: PropsDeLista<T>) {
  /** Lo que se está guardando. Nulo: se ve el guardado. */
  const [elegido, setElegido] = useState<T | null>(null);
  const [visto, setVisto] = useState(valor);
  if (valor !== visto) {
    setVisto(valor);
    setElegido(null);
  }
  return (
    <select
      {...resto}
      value={elegido ?? valor}
      onChange={(e) => {
        const este = e.target.value as T;
        setElegido(este);
        void Promise.resolve(onGuardar(este)).then((guardado) => guardado === false && setElegido((otro) => (otro === este ? null : otro)));
      }}
    />
  );
}

const esElMismo = (a: string | null, b: string | null | undefined) => a === b || (a !== null && b != null && Number(a) === Number(b));
