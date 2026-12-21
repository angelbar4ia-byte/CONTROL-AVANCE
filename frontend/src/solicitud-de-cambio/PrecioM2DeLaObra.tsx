/**
 * Precio por m² de la obra (S5, D-535).
 *
 * Es lo que el cliente paga por cada m² de una ampliación, **con IVA**. Con él se cotiza de
 * **referencia** una ampliación que pidió el cliente; no cobra ni factura.
 *
 * ## Qué hace la pantalla
 *
 *  1. Elige la obra (o llega con `?obra=` desde una solicitud de ampliación).
 *  2. Dice **cuánto vale hoy** y **de dónde sale**: pactado de la obra, configuración de la
 *     organización o valor por defecto.
 *  3. Control de obra y Costos lo **fijan o cambian** (importe mayor que cero) con una nota de con
 *     quién se pactó, o **quitan** el pactado para que la obra vuelva al de la organización.
 *  4. Una **vista del efecto** cotiza de ejemplo N m² con el precio vigente.
 *
 * Quien no fija (residente, supervisor, super intendente) lo ve solo de lectura. La frontera real es el servidor (403).
 * Control de obra y Costos además ven y fijan arriba el **valor de la organización** (el de las obras sin pactado).
 */

import { useState } from 'react';
import { useSearchParams } from 'react-router-dom';

import type { ErrorApi } from '@/api/cliente';
import type { PrecioM2Respuesta } from '@/api/generado/modelo';
import {
  useFijarPrecioM2ApiV1ObrasObraIdPrecioM2Put,
  useQuitarPrecioM2ApiV1ObrasObraIdPrecioM2Delete,
  useVerPrecioM2ApiV1ObrasObraIdPrecioM2Get,
} from '@/api/generado/precio-m2-de-la-obra/precio-m2-de-la-obra';
import { useSesion } from '@/app/sesion';
import { ErrorBanner } from '@/lib/ErrorBanner';
import { SelectorObra } from '@/lib/SelectorObra';
import { fmtMXN } from '@/lib/formato';
import {
  cotizacionDeEjemplo,
  errorDelPrecio,
  ETIQUETA_DE_ORIGEN,
  EXPLICACION_DE_ORIGEN,
  fmtFechaHora,
  leerMetros,
  leerPrecio,
  precioParaEnviar,
  ETIQUETA_DE_ROL_EN_PRECIO_M2,
  puedeFijarPrecioM2,
  puedeFijarPrecioM2DeLaOrganizacion,
  quienFijoElPrecio,
  type OrigenPrecioM2,
} from './precioM2';
import { PrecioM2DeLaOrganizacion } from './PrecioM2DeLaOrganizacion';

/** Pantalla completa, con su propia ruta (`/precio-m2`). */
export default function PrecioM2DeLaObraPagina() {
  const { sesion } = useSesion();
  const [parametros] = useSearchParams();
  const [obraId, setObraId] = useState(parametros.get('obra') ?? '');
  if (!sesion) return null;
  return (
    <div className="page">
      <div className="page__header">
        <div className="page__titlewrap">
          <div className="page__eyebrow mono">{ETIQUETA_DE_ROL_EN_PRECIO_M2[sesion.rol] ?? 'Control de obra'}</div>
          <h1 className="page__title">Precio por m² de la obra</h1>
          <div className="page__subtitle">
            Lo que el cliente paga por cada m² de una ampliación, con IVA. Con él se cotiza de referencia lo que
            el cliente pide ampliar; no cobra ni factura.
          </div>
        </div>
      </div>
      {puedeFijarPrecioM2DeLaOrganizacion(sesion.rol) && <PrecioM2DeLaOrganizacion />}
      <div className="card mb-8">
        <div className="card__body">
          <SelectorObra id="precio-m2-obra" etiqueta="Obra" valor={obraId} onCambio={setObraId} />
        </div>
      </div>
      {obraId === '' ? (
        <div className="empty">
          <div className="empty-title">Elige una obra</div>
          <div className="empty-sub">Aquí ves y cambias el precio por m² con el que se cotizan sus ampliaciones.</div>
        </div>
      ) : (
        <PrecioM2DeLaObra key={obraId} obraId={obraId} />
      )}
    </div>
  );
}

export function PrecioM2DeLaObra({ obraId }: { readonly obraId: string }) {
  const { sesion } = useSesion();
  const [precio, setPrecio] = useState('');
  const [nota, setNota] = useState('');
  const [metros, setMetros] = useState('40');
  const [error, setError] = useState<string | null>(null);
  const [aviso, setAviso] = useState<string | null>(null);

  const consulta = useVerPrecioM2ApiV1ObrasObraIdPrecioM2Get<PrecioM2Respuesta, ErrorApi>(obraId);
  const fijar = useFijarPrecioM2ApiV1ObrasObraIdPrecioM2Put<ErrorApi>({
    mutation: {
      onSuccess: () => {
        setError(null);
        setPrecio('');
        setNota('');
        setAviso('Precio por m² guardado: las ampliaciones nuevas de esta obra se cotizan con él.');
        void consulta.refetch();
      },
      onError: (e) => setError(e.message),
    },
  });
  const quitar = useQuitarPrecioM2ApiV1ObrasObraIdPrecioM2Delete<ErrorApi>({
    mutation: {
      onSuccess: () => {
        setError(null);
        setAviso('Se quitó el precio pactado: la obra vuelve al precio de la organización.');
        void consulta.refetch();
      },
      onError: (e) => setError(e.message),
    },
  });

  if (!sesion) return null;
  const puedeFijar = puedeFijarPrecioM2(sesion.rol);
  const actual = consulta.data;
  const origen = (actual?.origen ?? 'lista') as OrigenPrecioM2;
  const nuevo = leerPrecio(precio);
  const errorDePrecio = errorDelPrecio(precio);
  const m2 = leerMetros(metros);
  const ocupado = fijar.isPending || quitar.isPending;
  const quien = quienFijoElPrecio(actual?.fijado_por, actual?.fijado_por_nombre, sesion.usuarioId);

  return (
    <section aria-label="Precio por m² de la obra" data-testid="precio-m2-de-la-obra" className="col gap-8">
      {consulta.error && <ErrorBanner mensaje={consulta.error.message} />}
      {error && <ErrorBanner mensaje={error} />}
      {aviso && (
        <div role="status" data-testid="aviso-precio-m2">
          <span className="badge badge--ok">Listo</span> {aviso}
        </div>
      )}

      {consulta.isLoading || !actual ? (
        <div className="text-mute text-sm" style={{ padding: 24 }}>
          Cargando…
        </div>
      ) : (
        <>
          <div className="card">
            <div className="card__header">
              <div className="card__title">Precio vigente</div>
            </div>
            <div className="card__body col gap-2">
              <div className="row gap-8" style={{ alignItems: 'baseline', flexWrap: 'wrap' }}>
                <span className="mono" style={{ fontSize: 28 }} data-testid="precio-m2-vigente">
                  {fmtMXN(actual.precio_m2)}
                </span>
                <span className="text-mute">por m², con IVA</span>
                <span
                  className={`badge badge--${origen === 'pactado' ? 'ok' : 'info'}`}
                  data-testid="origen-precio-m2"
                >
                  {ETIQUETA_DE_ORIGEN[origen]}
                </span>
              </div>
              <div className="text-mute text-sm">{EXPLICACION_DE_ORIGEN[origen]}</div>
              {origen === 'pactado' && (
                <div className="text-sm" data-testid="quien-y-cuando">
                  {quien}
                  {actual.actualizado_en ? ` el ${fmtFechaHora(actual.actualizado_en)}` : ''}.
                  {actual.nota ? <> Nota: «{actual.nota}»</> : null}
                </div>
              )}
            </div>
          </div>

          {puedeFijar ? (
            <div className="card">
              <div className="card__header">
                <div className="card__title">{origen === 'pactado' ? 'Cambiar el precio pactado' : 'Pactar un precio para esta obra'}</div>
              </div>
              <div className="card__body col gap-8">
                <div className="row gap-8" style={{ flexWrap: 'wrap', alignItems: 'flex-start' }}>
                  <div className="field">
                    <label className="field__label" htmlFor="precio-m2-nuevo">
                      Precio por m² con IVA (MXN)
                    </label>
                    <input
                      id="precio-m2-nuevo"
                      className="input mono"
                      inputMode="decimal"
                      placeholder="15,000.00"
                      value={precio}
                      aria-invalid={errorDePrecio !== null}
                      onChange={(e) => {
                        setPrecio(e.target.value);
                        setAviso(null);
                      }}
                    />
                  </div>
                  <div className="field" style={{ flex: '1 1 260px' }}>
                    <label className="field__label" htmlFor="precio-m2-nota">
                      Nota (opcional): con quién y cómo se pactó
                    </label>
                    <input
                      id="precio-m2-nota"
                      className="input"
                      maxLength={300}
                      value={nota}
                      onChange={(e) => setNota(e.target.value)}
                      placeholder="Pactado con el cliente en la firma"
                    />
                  </div>
                </div>
                {errorDePrecio && (
                  <div role="alert" className="text-sm" style={{ color: 'var(--c-danger)' }}>
                    {errorDePrecio}
                  </div>
                )}
                {nuevo !== null && (
                  <div className="text-mute text-sm" data-testid="vista-del-cambio">
                    Se guardaría {fmtMXN(nuevo)} por m², con IVA
                    {origen === 'pactado' ? ` (hoy ${fmtMXN(actual.precio_m2)})` : ''}. Afecta solo las cotizaciones
                    de referencia que se calculen desde ahora; las ya hechas no cambian.
                  </div>
                )}
                <div className="row gap-8" style={{ flexWrap: 'wrap' }}>
                  <button
                    type="button"
                    className="btn btn--primary"
                    disabled={nuevo === null || ocupado}
                    onClick={() => {
                      if (nuevo === null) return;
                      setAviso(null);
                      fijar.mutate({
                        obraId,
                        data: { precio_m2: precioParaEnviar(nuevo), nota: nota.trim() === '' ? null : nota.trim() },
                      });
                    }}
                  >
                    {origen === 'pactado' ? 'Cambiar precio' : 'Fijar precio'}
                  </button>
                  {origen === 'pactado' && (
                    <button
                      type="button"
                      className="btn btn--ghost"
                      disabled={ocupado}
                      onClick={() => {
                        setAviso(null);
                        quitar.mutate({ obraId });
                      }}
                    >
                      Quitar el pactado
                    </button>
                  )}
                </div>
              </div>
            </div>
          ) : (
            <div className="text-mute text-sm" data-testid="precio-m2-solo-lectura">
              Solo Control de obra y Costos pueden fijar o cambiar este precio.
            </div>
          )}

          <div className="card">
            <div className="card__header">
              <div className="card__title">Efecto en una cotización de referencia</div>
            </div>
            <div className="card__body col gap-8">
              <div className="row gap-8" style={{ alignItems: 'flex-end', flexWrap: 'wrap' }}>
                <div className="field">
                  <label className="field__label" htmlFor="precio-m2-metros">
                    m² de ejemplo
                  </label>
                  <input
                    id="precio-m2-metros"
                    className="input mono"
                    inputMode="decimal"
                    value={metros}
                    onChange={(e) => setMetros(e.target.value)}
                  />
                </div>
                <div data-testid="cotizacion-de-ejemplo">
                  {m2 === null ? (
                    <span className="text-mute">Escribe los m² para ver la cotización.</span>
                  ) : (
                    <>
                      <span className="mono">{fmtMXN(cotizacionDeEjemplo(m2, Number(actual.precio_m2)))}</span>{' '}
                      <span className="text-mute">
                        ({m2} m² × {fmtMXN(actual.precio_m2)}, con IVA)
                      </span>
                    </>
                  )}
                </div>
              </div>
              <div className="text-mute text-sm">Solo referencia: no se cobra ni se factura desde aquí.</div>
            </div>
          </div>
        </>
      )}
    </section>
  );
}
