/**
 * Castillos de la red de muros (fase 2.2): las reglas de colocación de la hoja y la lista de sus castillos.
 *
 * Los castillos los pone el servidor con las reglas (extremos libres, esquinas, T, cruces y una separación máxima a lo largo del tramo); los que se agregan, mueven o
 * quitan a mano sobreviven al recalcular. Cada castillo resta su ancho del largo del tramo al que se carga. Los clics (colocar, mover, partir un tramo) los recibe el
 * visor con «Trazar muro»; aquí se ajustan las reglas y se quita, mueve o restaura cada castillo.
 */

import { useEffect, useState } from 'react';

import type { ErrorApi } from '@/api/cliente';
import {
  getVerCastillosApiV1PlanosPlanoIdCastillosGetQueryKey,
  useGuardarReglasApiV1PlanosPlanoIdCastillosReglasPut,
  useQuitarCastilloApiV1CastillosCastilloIdDelete,
  useRestaurarCastilloApiV1CastillosCastilloIdRestaurarPost,
} from '@/api/generado/castillos-de-la-red/castillos-de-la-red';
import type { CastillosDeLaHojaRespuesta } from '@/api/generado/modelo';
import { queryClient } from '@/app/queryClient';

interface Props {
  readonly planoId: string;
  readonly version: number;
  readonly datos: CastillosDeLaHojaRespuesta | undefined;
  readonly partirAlColocar: boolean;
  readonly onPartirAlColocar: (v: boolean) => void;
  readonly castilloPorMover: string | null;
  readonly onMover: (id: string | null) => void;
  /** Tras cualquier cambio: la red y las cantidades pueden haber cambiado. */
  readonly onCambio: (aviso: string) => void;
  readonly onError: (mensaje: string) => void;
}

const REGLAS = [
  { clave: 'extremos', nombre: 'Extremos libres' },
  { clave: 'esquinas', nombre: 'Esquinas' },
  { clave: 'tes', nombre: 'Tes' },
  { clave: 'cruces', nombre: 'Cruces' },
  { clave: 'jambas', nombre: 'Jambas de vanos (2.3)' },
] as const;

export function CastillosDeLaRed({ planoId, version, datos, partirAlColocar, onPartirAlColocar, castilloPorMover, onMover, onCambio, onError }: Props) {
  const guardar = useGuardarReglasApiV1PlanosPlanoIdCastillosReglasPut<ErrorApi>();
  const quitar = useQuitarCastilloApiV1CastillosCastilloIdDelete<ErrorApi>();
  const restaurar = useRestaurarCastilloApiV1CastillosCastilloIdRestaurarPost<ErrorApi>();
  const [reglas, setReglas] = useState({ extremos: true, esquinas: true, tes: true, cruces: true, jambas: false, separacion: '', elemento: 'K-1' });

  useEffect(() => {
    const r = datos?.reglas;
    if (!r) return;
    setReglas({
      extremos: r.extremos ?? true, esquinas: r.esquinas ?? true, tes: r.tes ?? true, cruces: r.cruces ?? true, jambas: r.jambas ?? false,
      separacion: r.separacion_max_m != null ? String(r.separacion_max_m) : '', elemento: r.elemento_ref ?? 'K-1',
    });
  }, [datos?.reglas]);

  const recargar = () => void queryClient.invalidateQueries({ queryKey: getVerCastillosApiV1PlanosPlanoIdCastillosGetQueryKey(planoId) });
  const fallo = (err: unknown) => onError(err instanceof Error ? err.message : 'No se pudo cambiar el castillo.');
  const separacion = reglas.separacion.trim() === '' ? null : Number(reglas.separacion);
  const separacionValida = separacion === null || (Number.isFinite(separacion) && separacion >= 0.3);

  async function guardarReglas() {
    try {
      const r = await guardar.mutateAsync({
        planoId, params: { version_plano: version },
        data: {
          extremos: reglas.extremos, esquinas: reglas.esquinas, tes: reglas.tes, cruces: reglas.cruces, jambas: reglas.jambas,
          separacion_max_m: separacion === null ? null : String(separacion), elemento_ref: reglas.elemento.trim() || 'K-1',
        },
      });
      recargar();
      onCambio(`Reglas guardadas: ${r.tramos.length} tramo${r.tramos.length === 1 ? '' : 's'} cambiaron de largo medido.`);
    } catch (err) {
      fallo(err);
    }
  }

  async function quitarUno(id: string) {
    try {
      await quitar.mutateAsync({ castilloId: id });
      recargar();
      onCambio('Castillo quitado.');
    } catch (err) {
      fallo(err);
    }
  }

  async function restaurarUno(id: string) {
    try {
      await restaurar.mutateAsync({ castilloId: id });
      recargar();
      onCambio('Castillo devuelto a lo que dice la regla.');
    } catch (err) {
      fallo(err);
    }
  }

  const castillos = datos?.castillos ?? [];
  return (
    <section role="group" aria-label="Castillos de la red" data-testid="castillos-de-la-red" style={{ display: 'grid', gap: 6 }}>
      <div className="text-xs text-mute">Castillos · se descuentan del largo del muro</div>
      {datos?.avisos?.map((a) => (
        <div key={a} className="text-xs" role="status">{a}</div>
      ))}
      <div className="row" style={{ gap: 8, flexWrap: 'wrap' }}>
        {REGLAS.map((r) => (
          <label key={r.clave} className="text-xs row" style={{ gap: 4 }}>
            <input
              type="checkbox"
              data-testid={`castillos-regla-${r.clave}`}
              checked={reglas[r.clave]}
              onChange={(e) => setReglas((a) => ({ ...a, [r.clave]: e.target.checked }))}
            />
            {r.nombre}
          </label>
        ))}
      </div>
      <div className="row" style={{ gap: 6, flexWrap: 'wrap' }}>
        <label className="text-xs row" style={{ gap: 4 }}>
          Separación máx. (m)
          <input
            className="input"
            style={{ width: 70 }}
            inputMode="decimal"
            data-testid="castillos-separacion"
            placeholder="sin"
            value={reglas.separacion}
            aria-invalid={!separacionValida}
            onChange={(e) => setReglas((a) => ({ ...a, separacion: e.target.value }))}
          />
        </label>
        <label className="text-xs row" style={{ gap: 4 }}>
          Castillo
          <input className="input" style={{ width: 70 }} data-testid="castillos-elemento" value={reglas.elemento} onChange={(e) => setReglas((a) => ({ ...a, elemento: e.target.value }))} />
        </label>
        <button type="button" className="btn btn--sm" data-testid="castillos-guardar-reglas" disabled={!separacionValida || guardar.isPending} onClick={() => void guardarReglas()}>
          Guardar reglas
        </button>
      </div>
      {!separacionValida && <div className="text-xs">La separación máxima es de al menos 0.30 m.</div>}
      <label className="text-xs row" style={{ gap: 4 }}>
        <input type="checkbox" data-testid="castillos-partir" checked={partirAlColocar} onChange={(e) => onPartirAlColocar(e.target.checked)} />
        Al colocar sobre un tramo, partirlo en ese punto (forma una T)
      </label>
      <ul style={{ listStyle: 'none', margin: 0, padding: 0, display: 'grid', gap: 2 }} aria-label="Castillos de la hoja">
        {castillos.length === 0 && <li className="text-xs text-mute">Sin castillos: elige «Castillo» y haz clic en un nodo o en un tramo.</li>}
        {castillos.map((c) => (
          <li key={c.id} className="row text-xs" style={{ gap: 6, opacity: c.suprimido ? 0.5 : 1 }} data-testid="castillo-fila" data-origen={c.origen} data-suprimido={c.suprimido}>
            <span>
              {c.origen === 'manual' ? 'A mano' : (c.regla ?? 'regla')}
              {c.movido ? ' (movido)' : ''}
              {c.suprimido ? ' (quitado)' : ''} · {c.nodo_id ? 'en nodo' : `a ${c.distancia_m ?? '?'} m`}
            </span>
            {c.suprimido ? (
              <button type="button" className="btn btn--ghost btn--sm" onClick={() => void restaurarUno(c.id)}>
                Restaurar
              </button>
            ) : (
              <>
                <button
                  type="button"
                  className="btn btn--ghost btn--sm"
                  aria-pressed={castilloPorMover === c.id}
                  onClick={() => onMover(castilloPorMover === c.id ? null : c.id)}
                >
                  {castilloPorMover === c.id ? 'Cancelar' : 'Mover'}
                </button>
                <button type="button" className="btn btn--ghost btn--sm" data-testid="castillo-quitar" onClick={() => void quitarUno(c.id)}>
                  Quitar
                </button>
                {c.origen === 'regla' && c.movido && (
                  <button type="button" className="btn btn--ghost btn--sm" onClick={() => void restaurarUno(c.id)}>
                    Restaurar
                  </button>
                )}
              </>
            )}
          </li>
        ))}
      </ul>
    </section>
  );
}
