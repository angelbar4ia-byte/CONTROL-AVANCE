/**
 * El recorrido que sale con su salida (3.3): dice si lo trazó el sistema («automático») o una persona lo ajustó («a mano»), y deja moverle el codo, volver a trazarlo desde su
 * salida o ajustar sus vértices. Un recorrido ajustado a mano nadie lo rehace hasta «Volver a trazar». No traza nada: lo hace el servidor.
 */

import { useState } from 'react';

import type { ErrorApi } from '@/api/cliente';
import {
  useAjustarAManoApiV1RecorridosDeInstalacionRecorridoIdVerticesPut,
  useVolverATrazarApiV1RecorridosDeInstalacionRecorridoIdVolverATrazarPost,
} from '@/api/generado/instalaciones-autotrazadas/instalaciones-autotrazadas';

import { refrescarAutotrazo, vertices } from './autotrazo';

interface Props {
  readonly recorridoId: string;
  readonly trazado: 'auto' | 'manual';
  readonly nombre: string;
  readonly puedeEditar: boolean;
  readonly onCambio: (aviso: string) => void;
  readonly onError: (mensaje: string) => void;
  /** Eléctrica por circuitos: la línea es un arco por la losa desde la caja de la que cuelga la salida, no un codo. */
  readonly enArco?: boolean;
}

const mensaje = (err: unknown, defecto: string) => (err instanceof Error ? err.message : defecto);

export function RecorridoAutotrazado({ recorridoId, trazado, nombre, puedeEditar, onCambio, onError, enArco = false }: Props) {
  const retrazar = useVolverATrazarApiV1RecorridosDeInstalacionRecorridoIdVolverATrazarPost<ErrorApi>();
  const ajustar = useAjustarAManoApiV1RecorridosDeInstalacionRecorridoIdVerticesPut<ErrorApi>();
  const [abierto, setAbierto] = useState(false);
  const [texto, setTexto] = useState('');
  const ocupado = retrazar.isPending || ajustar.isPending;

  async function volver(horizontalPrimero?: boolean) {
    try {
      await retrazar.mutateAsync({ recorridoId, data: horizontalPrimero === undefined ? {} : { horizontal_primero: horizontalPrimero } });
      refrescarAutotrazo();
      const hecho = enArco ? 'desde la caja de la que cuelga su salida' : 'desde su salida';
      onCambio(horizontalPrimero === undefined ? `${nombre} se volvió a trazar ${hecho}.` : `${nombre}: el ${enArco ? 'arco' : 'codo'} cambió de lado.`);
    } catch (err) {
      onError(mensaje(err, 'No se pudo volver a trazar el recorrido.'));
    }
  }

  async function aplicar() {
    const v = vertices(texto);
    if (!v) {
      onError('Escribe al menos dos puntos como «x y; x y» (coordenadas del plano).');
      return;
    }
    try {
      await ajustar.mutateAsync({ recorridoId, data: { vertices: v } });
      refrescarAutotrazo();
      setAbierto(false);
      onCambio(`${nombre} quedó ajustado a mano: nadie lo rehace hasta que lo vuelvas a trazar.`);
    } catch (err) {
      onError(mensaje(err, 'No se pudo ajustar la línea del recorrido.'));
    }
  }

  return (
    <div className="row" style={{ gap: 6, flexWrap: 'wrap', alignItems: 'center' }} data-testid="recorrido-autotrazado" data-trazado={trazado}>
      <span
        className={trazado === 'auto' ? 'badge' : 'badge badge--warn'}
        title={trazado === 'auto' ? `Lo trazó el sistema ${enArco ? 'desde la caja de la que cuelga su salida' : 'desde su salida'}; se rehace solo al mover la salida o el origen.` : 'Lo trazó o ajustó una persona; nadie lo rehace hasta «Volver a trazar».'}
      >
        {trazado === 'auto' ? 'automático' : 'a mano'}
      </span>
      {puedeEditar && (
        <>
          <button type="button" className="btn btn--sm" aria-label={`Volver a trazar ${nombre}`} disabled={ocupado} onClick={() => void volver()}>
            Volver a trazar
          </button>
          <button type="button" className="btn btn--sm" aria-label={enArco ? `Arco del otro lado de ${nombre}` : `Mover el codo de ${nombre}`} disabled={ocupado} onClick={() => void volver(false)} title={enArco ? 'Pone el arco del otro lado, desde la caja de la que cuelga la salida, y lo deja automático' : 'Pone el codo del otro lado (sale en vertical) y lo deja automático'}>
            {enArco ? 'Arco del otro lado' : 'Mover el codo'}
          </button>
          <button type="button" className="btn btn--sm" aria-expanded={abierto} aria-label={`Ajustar a mano ${nombre}`} onClick={() => setAbierto((v) => !v)}>
            Ajustar a mano
          </button>
        </>
      )}
      {puedeEditar && abierto && (
        <span className="row" style={{ gap: 6, flexBasis: '100%' }}>
          <input
            className="input"
            aria-label={`Vértices de ${nombre}`}
            placeholder="x y; x y; x y (coordenadas del plano)"
            value={texto}
            onChange={(e) => setTexto(e.target.value)}
          />
          <button type="button" className="btn btn--sm" aria-label={`Aplicar los vértices de ${nombre}`} disabled={ocupado} onClick={() => void aplicar()}>
            Aplicar
          </button>
        </span>
      )}
    </div>
  );
}
