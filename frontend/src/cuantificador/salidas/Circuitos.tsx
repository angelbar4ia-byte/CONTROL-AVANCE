/**
 * Los circuitos eléctricos de una hoja (0243): el cuadro del panel de trazos y el selector «Circuito» de cada salida. El servidor los arma y los mide; aquí solo se pinta lo que
 * responde y se manda lo que la persona cambia. Solo Control de obra escribe; los demás ven lo mismo sin botones.
 */

import { useEffect } from 'react';

import type { ErrorApi } from '@/api/cliente';
import {
  useArmarCircuitosApiV1PlanosPlanoIdCircuitosArmarPost,
  useCambiarCircuitoApiV1CircuitosElectricosCircuitoIdPut,
  useCuadroDeCircuitosApiV1PlanosPlanoIdCircuitosGet,
  useNuevoCircuitoApiV1PlanosPlanoIdCircuitosPost,
  usePasarSalidasAlCircuitoApiV1CircuitosElectricosCircuitoIdSalidasPut,
  useQuitarCircuitoApiV1CircuitosElectricosCircuitoIdDelete,
} from '@/api/generado/instalaciones-electricas/instalaciones-electricas';
import type { CambioDelCircuitoAmperes, CambioDelCircuitoCalibre, CircuitoDelCuadro, CuadroDeCircuitos } from '@/api/generado/modelo';

import { refrescarAutotrazo } from './autotrazo';
import { useCircuitoAbierto } from './circuitoAbierto';

interface Mensajes {
  readonly onCambio: (aviso: string) => void;
  readonly onError: (mensaje: string) => void;
}

const UNO_NUEVO = 'nuevo';
const PASTILLAS = [15, 20, 30, 40, 50] as const;
const CALIBRES = ['14', '12', '10', '8'] as const;

const metros = (n: number) => `${n.toLocaleString('es-MX', { minimumFractionDigits: 1, maximumFractionDigits: 2 })} m`;
const nombreDelCircuito = (c: Pick<CircuitoDelCuadro, 'numero' | 'nombre'>) => `C${c.numero} · ${c.nombre}`;

/** El renglón del cuadro: `C2 · Contactos · 8 de 10 · 1 × 20 A · cal. 12 · 24.4 m`. */
export function renglonDelCircuito(c: CircuitoDelCuadro): string {
  const manguera = c.mangueras.reduce((s, x) => s + x.metros, 0);
  return [
    nombreDelCircuito(c),
    `${c.cuentan} de ${c.limite}`,
    `${c.polos} × ${c.amperes} A`,
    c.calibre === null ? 'Sin cable en el catálogo' : `cal. ${c.calibre}`,
    c.mangueras.length === 0 ? 'Sin dato' : metros(manguera),
  ].join(' · ');
}

/** Lo que se hace con un circuito: pasar salidas, cambiarle pastilla o calibre, quitarlo y volver a armar. */
function useCambiosDeCircuitos(planoId: string, { onCambio, onError }: Mensajes) {
  const armar = useArmarCircuitosApiV1PlanosPlanoIdCircuitosArmarPost<ErrorApi>();
  const nuevo = useNuevoCircuitoApiV1PlanosPlanoIdCircuitosPost<ErrorApi>();
  const pasar = usePasarSalidasAlCircuitoApiV1CircuitosElectricosCircuitoIdSalidasPut<ErrorApi>();
  const cambiar = useCambiarCircuitoApiV1CircuitosElectricosCircuitoIdPut<ErrorApi>();
  const quitar = useQuitarCircuitoApiV1CircuitosElectricosCircuitoIdDelete<ErrorApi>();

  async function hacer(accion: () => Promise<unknown>, aviso: string) {
    try {
      await accion();
      refrescarAutotrazo();
      onCambio(aviso);
    } catch (err) {
      onError(err instanceof Error ? err.message : 'No se pudo cambiar el circuito.');
    }
  }

  return {
    ocupado: armar.isPending || nuevo.isPending || pasar.isPending || cambiar.isPending || quitar.isPending,
    armar: () => hacer(() => armar.mutateAsync({ planoId }), 'Los circuitos se volvieron a armar.'),
    pasar: (destino: string, salida: string) =>
      hacer(
        () => (destino === UNO_NUEVO ? nuevo.mutateAsync({ planoId, data: { salidas: [salida] } }) : pasar.mutateAsync({ circuitoId: destino, data: { salidas: [salida] } })),
        'La salida cambió de circuito.',
      ),
    pastilla: (c: CircuitoDelCuadro, amperes: number) =>
      hacer(() => cambiar.mutateAsync({ circuitoId: c.id, data: { amperes: amperes as CambioDelCircuitoAmperes } }), `${nombreDelCircuito(c)}: pastilla de ${amperes} A.`),
    calibre: (c: CircuitoDelCuadro, calibre: string) =>
      hacer(() => cambiar.mutateAsync({ circuitoId: c.id, data: { calibre: calibre as CambioDelCircuitoCalibre } }), `${nombreDelCircuito(c)}: cable calibre ${calibre}.`),
    quitar: (c: CircuitoDelCuadro) => hacer(() => quitar.mutateAsync({ circuitoId: c.id }), `${nombreDelCircuito(c)} quitado.`),
  };
}

const useCuadro = (planoId: string) => useCuadroDeCircuitosApiV1PlanosPlanoIdCircuitosGet<CuadroDeCircuitos, ErrorApi>(planoId, { query: { enabled: planoId !== '', retry: false } });

interface Props extends Mensajes {
  readonly planoId: string;
  readonly puedeEditar: boolean;
}

export function PanelDeCircuitos({ planoId, puedeEditar, onCambio, onError }: Props) {
  const cuadro = useCuadro(planoId).data;
  const cambios = useCambiosDeCircuitos(planoId, { onCambio, onError });
  const abierto = useCircuitoAbierto((s) => s.numero);
  const abrir = useCircuitoAbierto((s) => s.abrir);
  useEffect(() => () => abrir(null), [planoId, abrir]);
  const circuitos = cuadro?.circuitos ?? [];
  const sinCircuito = cuadro?.sin_circuito ?? [];
  const avisos = cuadro?.avisos ?? [];
  if (!cuadro || (circuitos.length === 0 && sinCircuito.length === 0 && avisos.length === 0 && !cuadro.por_armar)) return null;

  function volverAArmar() {
    if (circuitos.some((c) => c.a_mano) && !window.confirm('Hay circuitos cambiados a mano: al volver a armar se pierde lo que cambiaste. ¿Volver a armar?')) return;
    void cambios.armar();
  }

  return (
    <section className="zonas-losa" aria-label="Circuitos" data-testid="circuitos-de-la-hoja">
      <div className="estacion__subencabezado">
        <span className="estacion__subtitulo">Circuitos</span>
        {puedeEditar && (
          <button type="button" className="btn btn--sm" disabled={cambios.ocupado} onClick={volverAArmar}>
            Volver a armar los circuitos
          </button>
        )}
      </div>
      <p className="text-mute text-xs">Regla general; que lo confirme tu electricista.</p>
      {cuadro.por_armar && <p className="text-xs" role="status">{cuadro.por_armar}</p>}
      {avisos.map((a) => (
        <p key={a} className="text-xs" role="alert">
          {a}
        </p>
      ))}
      {circuitos.map((c) => (
        <div key={c.id} className="mct__bloque" data-testid="circuito" data-numero={c.numero}>
          <button
            type="button"
            className="btn btn--sm"
            // El renglón es largo y el panel angosto: se parte en vez de empujarlo de lado.
            style={{ whiteSpace: 'normal', textAlign: 'left', height: 'auto', width: '100%' }}
            aria-expanded={abierto === c.numero}
            onClick={() => abrir(abierto === c.numero ? null : c.numero)}>
            {renglonDelCircuito(c)}
          </button>
          {c.a_mano && <span className="badge badge--warn">a mano</span>}
          {abierto === c.numero && <DetalleDelCircuito c={c} circuitos={circuitos} puedeEditar={puedeEditar} cambios={cambios} />}
        </div>
      ))}
      {sinCircuito.length > 0 && (
        <ul className="text-xs" aria-label="Salidas sin circuito">
          {sinCircuito.map((s) => (
            <li key={s.id}>
              {s.nombre}
              {s.espacio ? ` · ${s.espacio}` : ''}: {s.porque}
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

interface DetalleProps {
  readonly c: CircuitoDelCuadro;
  readonly circuitos: readonly CircuitoDelCuadro[];
  readonly puedeEditar: boolean;
  readonly cambios: ReturnType<typeof useCambiosDeCircuitos>;
}

function DetalleDelCircuito({ c, circuitos, puedeEditar, cambios }: DetalleProps) {
  const nombre = nombreDelCircuito(c);
  return (
    <div className="text-xs" data-testid="detalle-del-circuito">
      <div className="text-mute">
        {c.watts === null ? 'Watts: Sin dato' : `${c.watts.toLocaleString('es-MX')} W`}
        {c.tierra ? ` · tierra cal. ${c.tierra}` : ''}
      </div>
      {c.mangueras.map((m) => (
        <div key={`${m.tipo}-${m.diametro}`} className="text-mute">
          Manguera {m.tipo} {m.diametro}″: {metros(m.metros)}
          {m.de_mas > 0 ? ` · ${metros(m.de_mas)} de más` : ''}
        </div>
      ))}
      {c.cables.map((k) => (
        <div key={k.calibre} className="text-mute">
          Cable cal. {k.calibre}: {metros(k.metros)}
          {k.de_mas > 0 ? ` · ${metros(k.de_mas)} de más` : ''}
        </div>
      ))}
      <ul style={{ margin: 0, paddingLeft: 16 }} aria-label={`Salidas de ${nombre}`}>
        {c.salidas.map((s, i) => (
          <li key={s.id}>
            {s.nombre}
            {s.espacio ? ` · ${s.espacio}` : ''}
            {puedeEditar && (
              <select
                className="input"
                aria-label={`Pasar a otro circuito: ${s.nombre} ${i + 1} de ${nombre}`}
                disabled={cambios.ocupado}
                value=""
                onChange={(e) => e.target.value !== '' && void cambios.pasar(e.target.value, s.id)}
              >
                <option value="">Pasar a…</option>
                {circuitos
                  .filter((o) => o.id !== c.id)
                  .map((o) => (
                    <option key={o.id} value={o.id}>
                      {nombreDelCircuito(o)}
                    </option>
                  ))}
                <option value={UNO_NUEVO}>Uno nuevo</option>
              </select>
            )}
          </li>
        ))}
      </ul>
      {puedeEditar && (
        <div className="row" style={{ gap: 8, flexWrap: 'wrap' }}>
          <label className="mct__campo">
            Pastilla
            <select className="input" aria-label={`Pastilla de ${nombre}`} disabled={cambios.ocupado} value={c.amperes} onChange={(e) => void cambios.pastilla(c, Number(e.target.value))}>
              {PASTILLAS.map((a) => (
                <option key={a} value={a}>
                  {c.polos} × {a} A
                </option>
              ))}
            </select>
          </label>
          <label className="mct__campo">
            Calibre
            <select className="input" aria-label={`Calibre de ${nombre}`} disabled={cambios.ocupado} value={c.calibre ?? ''} onChange={(e) => e.target.value !== '' && void cambios.calibre(c, e.target.value)}>
              {c.calibre === null && <option value="">Sin cable en el catálogo</option>}
              {CALIBRES.map((k) => (
                <option key={k} value={k}>
                  cal. {k}
                </option>
              ))}
            </select>
          </label>
          {c.salidas.length === 0 && (
            <button type="button" className="btn btn--sm" disabled={cambios.ocupado} onClick={() => void cambios.quitar(c)}>
              Quitar el circuito vacío
            </button>
          )}
        </div>
      )}
    </div>
  );
}

/** El selector «Circuito» de una salida: la suelta por su id; las de un mueble, «colocado:uid» (una por salida). Sin circuito no se pinta nada. */
export function CircuitoDeLaSalida({ planoId, salidaId, puedeEditar, onCambio, onError }: Props & { readonly salidaId: string }) {
  const circuitos = useCuadro(planoId).data?.circuitos ?? [];
  const cambios = useCambiosDeCircuitos(planoId, { onCambio, onError });
  const suyos = circuitos.flatMap((c) => c.salidas.filter((s) => s.id === salidaId || s.id.startsWith(`${salidaId}:`)).map((s) => ({ c, s })));
  if (suyos.length === 0) return null;
  return (
    <>
      {suyos.map(({ c, s }) => (
        <label key={s.id} className="mct__campo" data-testid="circuito-de-la-salida">
          Circuito
          <select
            className="input"
            aria-label={`Circuito de ${s.nombre}`}
            disabled={!puedeEditar || cambios.ocupado}
            value={c.id}
            onChange={(e) => void cambios.pasar(e.target.value, s.id)}
          >
            {circuitos.map((o) => (
              <option key={o.id} value={o.id}>
                {nombreDelCircuito(o)}
              </option>
            ))}
            <option value={UNO_NUEVO}>Uno nuevo</option>
          </select>
        </label>
      ))}
    </>
  );
}
