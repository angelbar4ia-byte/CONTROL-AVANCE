/**
 * La alineación de la hoja con otra hoja del mismo nivel (migración 0197), en el panel de las instalaciones de la hoja: dice si la hoja está alineada, con qué hoja, con qué error y si la
 * alineación sigue vigente; permite alinear (abre `AlinearHojas`) o quitarla. Sin alineación los recorridos solo leen los muros de esta hoja, como siempre. Solo Control de obra alinea y quita.
 */

import { useState } from 'react';

import type { ErrorApi } from '@/api/cliente';
import {
  getAlineacionDeLaHojaApiV1PlanosPlanoIdAlineacionGetQueryKey,
  useAlineacionDeLaHojaApiV1PlanosPlanoIdAlineacionGet,
  useQuitarAlineacionApiV1PlanosPlanoIdAlineacionDelete,
} from '@/api/generado/alineacion-de-hojas/alineacion-de-hojas';
import { queryClient } from '@/app/queryClient';
import { refrescarAutotrazo } from '../salidas/autotrazo';
import { AlinearHojas } from './AlinearHojas';
import { estadoDeLaAlineacion, textoDelError } from './alineacion';

interface Props {
  readonly planoId: string;
  readonly obraId: string;
  readonly puedeEditar: boolean;
  readonly onCambio: (aviso: string) => void;
  readonly onError: (mensaje: string) => void;
}

export function AlineacionDeLaHoja({ planoId, obraId, puedeEditar, onCambio, onError }: Props) {
  const consulta = useAlineacionDeLaHojaApiV1PlanosPlanoIdAlineacionGet(planoId, { query: { enabled: planoId !== '' && obraId !== '', retry: false } });
  const quitar = useQuitarAlineacionApiV1PlanosPlanoIdAlineacionDelete<ErrorApi>();
  const [abierta, setAbierta] = useState(false);
  const alineacion = consulta.data?.alineacion ?? null;
  if (consulta.data === undefined) return null;
  if (alineacion === null && !puedeEditar) return null;

  async function quitarAlineacion() {
    try {
      await quitar.mutateAsync({ planoId });
      void queryClient.invalidateQueries({ queryKey: getAlineacionDeLaHojaApiV1PlanosPlanoIdAlineacionGetQueryKey(planoId) });
      refrescarAutotrazo();
      onCambio('Alineación quitada: los recorridos automáticos de esta hoja se rehicieron por sus propios muros.');
    } catch (err) {
      onError(err instanceof Error ? err.message : 'No se pudo quitar la alineación.');
    }
  }

  const estado = alineacion ? estadoDeLaAlineacion(alineacion) : null;
  return (
    <section className="zonas-losa" aria-label="Alineación con otra hoja" data-testid="alineacion-de-la-hoja" data-estado={estado?.clave ?? 'sin-alineacion'}>
      <div className="estacion__subencabezado">
        <span className="estacion__subtitulo">Alineación con otra hoja</span>
      </div>
      {alineacion === null ? (
        <p className="text-mute text-xs">
          Esta hoja no está alineada con otra: los recorridos de las instalaciones solo siguen los muros de esta hoja. Si los muros están en la hoja de arquitectura, alinea las dos con dos puntos homólogos.
        </p>
      ) : (
        <div className="col gap-4">
          <span className="text-xs">
            Alineada con <strong data-testid="alineacion-hoja-base">{alineacion.plano_base_nombre}</strong>.
          </span>
          <span className="text-xs" data-testid="alineacion-estado">
            {estado?.texto}
          </span>
          <span className="text-mute text-xs">{textoDelError(alineacion)}</span>
        </div>
      )}
      {puedeEditar && (
        <div className="row" style={{ gap: 6 }}>
          <button type="button" className="btn btn--sm" data-testid="alinear-abrir" onClick={() => setAbierta(true)}>
            {alineacion === null ? 'Alinear con otra hoja…' : 'Volver a alinear…'}
          </button>
          {alineacion !== null && (
            <button type="button" className="btn btn--sm" data-testid="alineacion-quitar" disabled={quitar.isPending} onClick={() => void quitarAlineacion()}>
              Quitar la alineación
            </button>
          )}
        </div>
      )}
      {abierta && (
        <AlinearHojas
          obraId={obraId}
          planoId={planoId}
          onCerrar={() => setAbierta(false)}
          onConfirmada={(aviso) => {
            setAbierta(false);
            onCambio(aviso);
          }}
        />
      )}
    </section>
  );
}
