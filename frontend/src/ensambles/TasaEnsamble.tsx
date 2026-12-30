/**
 * Medir y publicar la tasa de un ensamble sobre su cohorte
 * (`GET /ensambles/{id}/tasa/propuesta`, `POST /ensambles/{id}/tasa`; skill
 * `erp-parametrico` §5.7).
 *
 * **El sistema propone, el usuario decide.** Al abrir se mide hoy y se muestra la
 * propuesta con su evidencia; publicarla es un botón aparte. El servidor vuelve
 * a medir al publicar (nunca acepta las cifras de la pantalla), con los mismos
 * orígenes de cantidad que se marcaron aquí.
 *
 * Qué cuenta como evidencia es del usuario: por defecto, cantidades medidas y
 * cargadas. Aceptar las capturadas a mano es una decisión a sabiendas (queda
 * escrita en la tasa); las heredadas y estimadas no se ofrecen, porque una
 * cantidad que sale del mismo ensamble no puede validarlo.
 */

import { useState } from 'react';
import { useQueryClient } from '@tanstack/react-query';

import {
  getListarEnsamblesApiV1EnsamblesGetQueryKey,
  getObtenerEnsambleApiV1EnsamblesEnsambleIdGetQueryKey,
  useProponerTasaDelEnsambleApiV1EnsamblesEnsambleIdTasaPropuestaGet,
  usePublicarTasaDelEnsambleApiV1EnsamblesEnsambleIdTasaPost,
} from '@/api/generado/ensambles/ensambles';
import type { EnsambleRespuesta, PropuestaTasaRespuesta } from '@/api/generado/modelo';
import type { ErrorApi } from '@/api/cliente';
import { CampoCheck } from '@/catalogos/Campos';
import { ErrorBanner } from '@/lib/ErrorBanner';
import { Modal } from '@/lib/Modal';
import { PropuestaDeTasa } from './PropuestaDeTasa';
import { MODOS_POR_DEFECTO, OPCIONES_MODO, modosElegidos } from './reglas';

interface Props {
  readonly ensamble: EnsambleRespuesta;
  readonly onCerrar: () => void;
  /** Para que quien abrió el modal refresque lo que muestra de la tasa. */
  readonly onPublicada?: () => void;
}

export function TasaEnsamble({ ensamble, onCerrar, onPublicada }: Props) {
  const cliente = useQueryClient();
  const [marcados, setMarcados] = useState<ReadonlySet<string>>(new Set(MODOS_POR_DEFECTO));
  const [publicada, setPublicada] = useState<PropuestaTasaRespuesta | null>(null);

  const modos = modosElegidos(marcados);
  const propuestaQ = useProponerTasaDelEnsambleApiV1EnsamblesEnsambleIdTasaPropuestaGet<
    PropuestaTasaRespuesta,
    ErrorApi
  >(ensamble.id, { modos }, { query: { enabled: modos.length > 0, retry: false } });

  const publicar = usePublicarTasaDelEnsambleApiV1EnsamblesEnsambleIdTasaPost<ErrorApi>({
    mutation: {
      onSuccess: (respuesta) => {
        setPublicada(respuesta);
        void cliente.invalidateQueries({
          queryKey: getObtenerEnsambleApiV1EnsamblesEnsambleIdGetQueryKey(ensamble.id),
        });
        void cliente.invalidateQueries({
          queryKey: getListarEnsamblesApiV1EnsamblesGetQueryKey(),
        });
        onPublicada?.();
      },
    },
  });

  function alternar(valor: string, activo: boolean) {
    setPublicada(null);
    publicar.reset();
    setMarcados((previos) => {
      const siguientes = new Set(previos);
      if (activo) siguientes.add(valor);
      else siguientes.delete(valor);
      return siguientes;
    });
  }

  const propuesta = propuestaQ.data;
  const puedePublicar =
    propuesta?.calculada != null && !publicar.isPending && publicada === null;

  return (
    <Modal titulo={`Tasa · ${ensamble.clave}`} onCerrar={onCerrar}>
      <div className="sheet__body" style={{ maxHeight: '70vh' }}>
        <div className="col gap-12">
          <fieldset className="col gap-4" style={{ border: 0, padding: 0, margin: 0 }}>
            <legend className="text-xs text-mute" style={{ textTransform: 'uppercase' }}>
              Qué cantidades cuentan como evidencia
            </legend>
            {OPCIONES_MODO.map((opcion) => (
              <CampoCheck
                key={opcion.valor}
                id={`tasa-modo-${opcion.valor}`}
                etiqueta={opcion.etiqueta}
                valor={marcados.has(opcion.valor)}
                onCambio={(activo) => alternar(opcion.valor, activo)}
                pista={opcion.ayuda}
              />
            ))}
          </fieldset>

          {modos.length === 0 ? (
            <div className="text-mute text-sm" role="status">
              Elige al menos un origen de cantidad para medir.
            </div>
          ) : propuestaQ.isLoading ? (
            <div className="text-mute text-sm">Midiendo…</div>
          ) : propuestaQ.isError ? (
            <ErrorBanner mensaje={propuestaQ.error.message} />
          ) : propuesta ? (
            <PropuestaDeTasa propuesta={propuesta} />
          ) : null}

          {publicar.isError && <ErrorBanner mensaje={publicar.error.message} />}
          {publicada !== null && (
            <div className="text-sm" role="status" data-testid="tasa-publicada">
              <span className="badge badge--ok">Tasa publicada</span> Quedó escrita con su
              dispersión y con las cantidades que aceptaste.
            </div>
          )}
        </div>
      </div>

      <div className="sheet__footer">
        <button
          key="publicar"
          type="button"
          className="btn btn--accent"
          disabled={!puedePublicar}
          onClick={() => publicar.mutate({ ensambleId: ensamble.id, data: { modos_aceptados: modos } })}
        >
          {publicar.isPending ? 'Publicando…' : 'Publicar tasa'}
        </button>
        <button key="cerrar" type="button" className="btn btn--primary" onClick={onCerrar}>
          Cerrar
        </button>
      </div>
    </Modal>
  );
}
