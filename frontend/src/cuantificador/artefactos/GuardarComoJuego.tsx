/** Guardar varios muebles elegidos como un juego: conserva su acomodo para ponerlos después de un clic. */

import { useQueryClient } from '@tanstack/react-query';
import { useState } from 'react';

import type { ErrorApi } from '@/api/cliente';
import { useGuardarJuegoApiV1JuegosPost } from '@/api/generado/artefactos/artefactos';

interface Props {
  readonly colocadoIds: readonly string[];
  readonly onAviso: (aviso: string) => void;
}

export function GuardarComoJuego({ colocadoIds, onAviso }: Props) {
  const qc = useQueryClient();
  const guardar = useGuardarJuegoApiV1JuegosPost<ErrorApi>();
  const [nombre, setNombre] = useState('');
  async function hacer() {
    try {
      await guardar.mutateAsync({ data: { nombre: nombre.trim(), colocado_ids: [...colocadoIds] } });
      await qc.invalidateQueries({ predicate: (q) => JSON.stringify(q.queryKey).includes('juegos') });
      onAviso(`Juego «${nombre.trim()}» guardado. Está en Presupuesto, Instalaciones.`);
      setNombre('');
    } catch (e) {
      onAviso(e instanceof Error ? e.message : 'No se pudo guardar el juego.');
    }
  }
  return (
    <form
      className="zonas-losa__trazo"
      data-testid="guardar-como-juego"
      onSubmit={(e) => {
        e.preventDefault();
        void hacer();
      }}
    >
      <label className="mct__campo">
        Nombre del juego
        <input className="input" value={nombre} maxLength={60} onChange={(e) => setNombre(e.target.value)} />
      </label>
      <button type="submit" className="btn btn--sm" disabled={nombre.trim() === '' || guardar.isPending}>
        Guardar como juego
      </button>
    </form>
  );
}
