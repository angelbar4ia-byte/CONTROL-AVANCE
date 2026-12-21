/**
 * Valor de la organización del precio por m² (`cotizacion_precio_m2`, migración 0213).
 *
 * Es el precio **con IVA** que vale en toda obra que no tiene uno pactado; sin él rige el valor por defecto. Lo ven y
 * lo fijan Control de obra y Costos. Cambiarlo no mueve lo ya cotizado, solo las cotizaciones de referencia que se
 * calculen desde ahora. La frontera real es el servidor (403).
 */

import { useQueryClient } from '@tanstack/react-query';
import { useState } from 'react';

import type { ErrorApi } from '@/api/cliente';
import type { PrecioM2DeLaOrganizacionRespuesta } from '@/api/generado/modelo';
import {
  useFijarPrecioM2DeLaOrganizacionApiV1ConfiguracionPrecioM2DeLaOrganizacionPut,
  useVerPrecioM2DeLaOrganizacionApiV1ConfiguracionPrecioM2DeLaOrganizacionGet,
} from '@/api/generado/precio-m2-de-la-obra/precio-m2-de-la-obra';
import { ErrorBanner } from '@/lib/ErrorBanner';
import { fmtMXN } from '@/lib/formato';
import { errorDelPrecio, leerPrecio, precioParaEnviar } from './precioM2';

export function PrecioM2DeLaOrganizacion() {
  const [precio, setPrecio] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [aviso, setAviso] = useState<string | null>(null);
  const queryClient = useQueryClient();

  const consulta = useVerPrecioM2DeLaOrganizacionApiV1ConfiguracionPrecioM2DeLaOrganizacionGet<
    PrecioM2DeLaOrganizacionRespuesta,
    ErrorApi
  >();
  const fijar = useFijarPrecioM2DeLaOrganizacionApiV1ConfiguracionPrecioM2DeLaOrganizacionPut<ErrorApi>({
    mutation: {
      onSuccess: () => {
        setError(null);
        setPrecio('');
        setAviso('Valor de la organización guardado: rige en las obras sin precio pactado.');
        void consulta.refetch();
        // El precio de cada obra sin pactado cambia con él.
        void queryClient.invalidateQueries({
          predicate: (q) => {
            const llave = q.queryKey.find((k): k is string => typeof k === 'string');
            return llave !== undefined && /^\/api\/v1\/obras\/[^/]+\/precio-m2$/.test(llave);
          },
        });
      },
      onError: (e) => setError(e.message),
    },
  });

  const actual = consulta.data;
  const nuevo = leerPrecio(precio);
  const errorDePrecio = errorDelPrecio(precio);

  return (
    <section aria-label="Valor de la organización" data-testid="precio-m2-de-la-organizacion" className="card mb-8">
      <div className="card__header">
        <div className="card__title">Valor de la organización</div>
      </div>
      <div className="card__body col gap-8">
        <div className="text-mute text-sm">
          Es el precio por m² con IVA que se usa en toda obra que no tiene uno pactado. Cambiarlo no mueve lo ya
          cotizado.
        </div>
        {consulta.error && <ErrorBanner mensaje={consulta.error.message} />}
        {error && <ErrorBanner mensaje={error} />}
        {aviso && (
          <div role="status" data-testid="aviso-valor-de-la-organizacion">
            <span className="badge badge--ok">Listo</span> {aviso}
          </div>
        )}
        {actual ? (
          <div className="row gap-8" style={{ alignItems: 'baseline', flexWrap: 'wrap' }}>
            <span className="mono" style={{ fontSize: 22 }} data-testid="valor-de-la-organizacion">
              {fmtMXN(actual.precio_m2)}
            </span>
            <span className="text-mute">por m², con IVA</span>
            <span
              className={`badge badge--${actual.configurado ? 'ok' : 'info'}`}
              data-testid="estado-del-valor-de-la-organizacion"
            >
              {actual.configurado ? 'Configurado' : 'Valor por defecto'}
            </span>
          </div>
        ) : (
          !consulta.error && <div className="text-mute text-sm">Cargando…</div>
        )}
        <div className="row gap-8" style={{ flexWrap: 'wrap', alignItems: 'flex-end' }}>
          <div className="field">
            <label className="field__label" htmlFor="precio-m2-organizacion">
              Precio por m² de la organización, con IVA (MXN)
            </label>
            <input
              id="precio-m2-organizacion"
              className="input mono"
              inputMode="decimal"
              placeholder="17,000.00"
              value={precio}
              aria-invalid={errorDePrecio !== null}
              onChange={(e) => {
                setPrecio(e.target.value);
                setAviso(null);
              }}
            />
          </div>
          <button
            type="button"
            className="btn btn--primary"
            disabled={nuevo === null || fijar.isPending}
            onClick={() => {
              if (nuevo === null) return;
              setAviso(null);
              fijar.mutate({ data: { precio_m2: precioParaEnviar(nuevo) } });
            }}
          >
            Guardar valor de la organización
          </button>
        </div>
        {errorDePrecio && (
          <div role="alert" className="text-sm" style={{ color: 'var(--c-danger)' }}>
            {errorDePrecio}
          </div>
        )}
      </div>
    </section>
  );
}
