/**
 * La cohorte declarada de un ensamble: los prototipos sobre los que se usa y se
 * mide su tasa (skill `erp-parametrico` §5.7, error nº 10).
 *
 * **La cohorte se declara a mano, nunca se deriva.** Ninguna condición sobre
 * niveles o m² separa bien a los prototipos; es una decisión de quien conoce el
 * producto, y por eso aquí solo se declara y se retira. Retirar a un prototipo
 * cambia la declaración y nada más: lo que el ensamble ya generó ahí no se toca
 * (el panel lo marca "fuera de la cohorte" en la tabla de instancias), y la tasa
 * ya publicada pasa a "Desactualizada".
 */

import { useState } from 'react';
import { useQueryClient } from '@tanstack/react-query';

import {
  getListarCohorteApiV1EnsamblesEnsambleIdCohorteGetQueryKey,
  getListarInstanciasApiV1EnsamblesEnsambleIdInstanciasGetQueryKey,
  getListarEnsamblesApiV1EnsamblesGetQueryKey,
  getObtenerEnsambleApiV1EnsamblesEnsambleIdGetQueryKey,
  useDeclararCohorteApiV1EnsamblesEnsambleIdCohortePost,
  useListarCohorteApiV1EnsamblesEnsambleIdCohorteGet,
  useRetirarDeCohorteApiV1EnsamblesEnsambleIdCohortePrototipoIdDelete,
} from '@/api/generado/ensambles/ensambles';
import { useListarPrototiposApiV1PrototiposGet } from '@/api/generado/proyectos/proyectos';
import type {
  CohorteItemRespuesta,
  EnsambleRespuesta,
  PrototipoRespuesta,
} from '@/api/generado/modelo';
import type { ErrorApi } from '@/api/cliente';
import { CampoSelect } from '@/catalogos/Campos';
import { ErrorBanner } from '@/lib/ErrorBanner';
import { estaEnLaCohorte } from './reglas';

interface Props {
  readonly ensamble: EnsambleRespuesta;
  /** Solo Control de obra declara y retira; los demás la consultan. */
  readonly escribe: boolean;
}

export function CohorteEnsamble({ ensamble, escribe }: Props) {
  const cliente = useQueryClient();
  const [elegido, setElegido] = useState('');

  const cohorteQ = useListarCohorteApiV1EnsamblesEnsambleIdCohorteGet<
    CohorteItemRespuesta[],
    ErrorApi
  >(ensamble.id);
  const prototiposQ = useListarPrototiposApiV1PrototiposGet<PrototipoRespuesta[], ErrorApi>(
    undefined,
    { query: { enabled: escribe } },
  );
  const cohorte = cohorteQ.data ?? [];

  /** La cohorte cambió: la tasa ya publicada puede no coincidir con ella y las
   * instancias pueden haber quedado dentro o fuera. */
  function refrescar() {
    for (const queryKey of [
      getListarCohorteApiV1EnsamblesEnsambleIdCohorteGetQueryKey(ensamble.id),
      getListarInstanciasApiV1EnsamblesEnsambleIdInstanciasGetQueryKey(ensamble.id),
      getObtenerEnsambleApiV1EnsamblesEnsambleIdGetQueryKey(ensamble.id),
      getListarEnsamblesApiV1EnsamblesGetQueryKey(),
    ]) {
      void cliente.invalidateQueries({ queryKey });
    }
  }

  const declarar = useDeclararCohorteApiV1EnsamblesEnsambleIdCohortePost<ErrorApi>({
    mutation: {
      onSuccess: () => {
        setElegido('');
        refrescar();
      },
    },
  });
  const retirar = useRetirarDeCohorteApiV1EnsamblesEnsambleIdCohortePrototipoIdDelete<ErrorApi>({
    mutation: { onSuccess: refrescar },
  });

  const candidatos = (prototiposQ.data ?? []).filter((p) => !estaEnLaCohorte(cohorte, p.id));
  const error = declarar.error ?? retirar.error ?? cohorteQ.error;

  return (
    <section className="card">
      <div className="card__header">
        <div>
          <h3 className="card__title">Cohorte declarada</h3>
          <div className="card__sub">
            Los prototipos sobre los que se mide la tasa; se declaran a mano (§5.7).
          </div>
        </div>
        <span className="badge badge--outline tnum">{cohorte.length}</span>
      </div>
      <div className="card__body col gap-8">
        {cohorte.length === 0 ? (
          <div className="text-mute text-sm">Sin cohorte declarada.</div>
        ) : (
          <div className="row gap-8" style={{ flexWrap: 'wrap' }}>
            {cohorte.map((item) => (
              <span key={item.prototipo_id} className="badge badge--outline mono">
                {item.prototipo_clave}
                {escribe && (
                  <button
                    type="button"
                    className="btn btn--sm"
                    aria-label={`Quitar ${item.prototipo_clave} de la cohorte`}
                    disabled={retirar.isPending}
                    onClick={() =>
                      retirar.mutate({ ensambleId: ensamble.id, prototipoId: item.prototipo_id })
                    }
                    style={{ marginLeft: 8 }}
                  >
                    Quitar
                  </button>
                )}
              </span>
            ))}
          </div>
        )}

        {escribe && (
          <div className="row gap-8" style={{ alignItems: 'flex-end' }}>
            <div style={{ flex: 1 }}>
              <CampoSelect
                id="cohorte-prototipo"
                etiqueta="Declarar un prototipo"
                valor={elegido}
                onCambio={setElegido}
                opciones={candidatos.map((p) => ({
                  valor: p.id,
                  etiqueta: `${p.clave} · ${p.nombre}`,
                }))}
                vacio={candidatos.length === 0 ? 'No quedan prototipos por declarar' : 'Elige un prototipo…'}
              />
            </div>
            <button
              type="button"
              className="btn btn--accent"
              disabled={elegido === '' || declarar.isPending}
              onClick={() =>
                declarar.mutate({ ensambleId: ensamble.id, data: { prototipo_ids: [elegido] } })
              }
            >
              {declarar.isPending ? 'Declarando…' : 'Declarar'}
            </button>
          </div>
        )}

        {error && <ErrorBanner mensaje={error.message} />}
      </div>
    </section>
  );
}
