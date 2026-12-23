/**
 * Los castillos de UN muro de la red, en el panel del muro (sin cambiar de herramienta): lo que pide su artefacto, lo que hay puesto en la planta, una tablita por tipo con las
 * piezas y los metros que suben (lo que se paga), el aviso de separación y, del castillo elegido, su lugar («Castillo a 6.60 m»), su tipo, quitarlo, agregar otro y volver al
 * artefacto. Arrastrarlos se hace en la planta; aquí se escribe la medida exacta.
 */

import { useEffect, useState } from 'react';

import type { ErrorApi } from '@/api/cliente';
import {
  getVerCastillosApiV1PlanosPlanoIdCastillosGetQueryKey,
  useColocarCastilloApiV1PlanosPlanoIdCastillosPost,
  useMoverCastilloApiV1CastillosCastilloIdPatch,
  useQuitarCastilloApiV1CastillosCastilloIdDelete,
  useRestaurarCastilloApiV1CastillosCastilloIdRestaurarPost,
  useRestaurarCastillosDelMuroApiV1TrazosTrazoIdCastillosRestaurarPost,
} from '@/api/generado/castillos-de-la-red/castillos-de-la-red';
import { useListarElementosParametricosApiV1ElementosParametricosGet } from '@/api/generado/elementos-parametricos/elementos-parametricos';
import type { CastillosDeLaHojaRespuesta } from '@/api/generado/modelo';
import { queryClient } from '@/app/queryClient';

import {
  castillosDelMuro,
  distanciaEnElMuro,
  enLaEsquinaContadosEnOtroMuro,
  loQuePideElMuro,
  nivelesDelMuro,
  lugarParaAgregar,
  origenDelCastillo,
  resumenDeCastillos,
  tablaPorTipo,
  type EjeDeMuro,
  type PedidoDeMuro,
} from './castillosDeLaRed';

interface Props {
  readonly planoId: string;
  readonly version: number;
  readonly trazoId: string;
  readonly largoM: number;
  /** Lo que pide el artefacto de este muro (o la hoja, sin artefacto). */
  readonly pedido?: PedidoDeMuro;
  /** Las dos puntas del muro en la planta: con ellas cada castillo dice a cuántos metros está. */
  readonly eje?: EjeDeMuro;
  readonly datos: CastillosDeLaHojaRespuesta | undefined;
  readonly castilloElegido: string | null;
  readonly onElegir: (id: string | null) => void;
  readonly onCambio: (aviso: string) => void;
  readonly onError: (mensaje: string) => void;
}

const dosDecimales = (n: number) => n.toFixed(2);

export function CastillosDelMuro({ planoId, version, trazoId, largoM, pedido, eje, datos, castilloElegido, onElegir, onCambio, onError }: Props) {
  const mover = useMoverCastilloApiV1CastillosCastilloIdPatch<ErrorApi>();
  const quitar = useQuitarCastilloApiV1CastillosCastilloIdDelete<ErrorApi>();
  const restaurar = useRestaurarCastilloApiV1CastillosCastilloIdRestaurarPost<ErrorApi>();
  const restaurarMuro = useRestaurarCastillosDelMuroApiV1TrazosTrazoIdCastillosRestaurarPost<ErrorApi>();
  const colocar = useColocarCastilloApiV1PlanosPlanoIdCastillosPost<ErrorApi>();
  const biblioteca = useListarElementosParametricosApiV1ElementosParametricosGet();
  const [mensaje, setMensaje] = useState<string | null>(null);
  const [distancia, setDistancia] = useState('');

  const delMuro = castillosDelMuro(datos?.castillos ?? [], trazoId);
  const distanciaDe = (c: (typeof delMuro)[number]) => distanciaEnElMuro(c, trazoId, eje);
  // De la punta de inicio a la otra, como se leen en la planta.
  const vivos = delMuro.filter((c) => !c.suprimido).sort((a, b) => (distanciaDe(a) ?? 0) - (distanciaDe(b) ?? 0));
  const quitados = delMuro.filter((c) => c.suprimido);
  const elegido = delMuro.find((c) => c.id === castilloElegido) ?? null;
  const tabla = tablaPorTipo(delMuro);
  const niveles = nivelesDelMuro(delMuro);
  const enOtroMuro = enLaEsquinaContadosEnOtroMuro(datos?.castillos ?? [], trazoId, eje);
  const distanciaDelElegido = elegido ? distanciaDe(elegido) : null;
  const avisos = (datos?.separaciones ?? []).filter((s) => s.tramo_ids.includes(trazoId));
  const tipos = [...new Set([...(biblioteca.data ?? []).filter((e) => e.tipo === 'castillo').map((e) => e.clave), ...delMuro.map((c) => c.elemento_ref)])].sort();

  // La medida del castillo elegido se escribe aquí; al elegir otro (o moverlo en la planta) se vuelve a leer.
  useEffect(() => {
    setDistancia(distanciaDelElegido != null ? dosDecimales(distanciaDelElegido) : '');
  }, [elegido?.id, distanciaDelElegido]);

  const recargar = () => void queryClient.invalidateQueries({ queryKey: getVerCastillosApiV1PlanosPlanoIdCastillosGetQueryKey(planoId) });
  const fallo = (err: unknown) => onError(err instanceof Error ? err.message : 'No se pudo cambiar el castillo.');

  async function hacer(accion: () => Promise<{ readonly mensaje?: string | null }>, dicho: string) {
    try {
      const m = (await accion()).mensaje ?? null;
      setMensaje(m);
      recargar();
      onCambio(m ?? dicho);
    } catch (err) {
      fallo(err);
    }
  }

  const distanciaNumero = Number(distancia);
  const distanciaValida = distancia.trim() !== '' && Number.isFinite(distanciaNumero) && distanciaNumero >= 0 && distanciaNumero <= largoM;
  const sinCambioDeLugar = distanciaDelElegido != null && Math.abs(distanciaDelElegido - distanciaNumero) < 0.005;

  return (
    <section role="group" aria-label="Castillos del muro" data-testid="castillos-del-muro" style={{ display: 'grid', gap: 6, minWidth: 0, maxWidth: '100%' }}>
      <div className="row" style={{ gap: 6, flexWrap: 'wrap', alignItems: 'center', justifyContent: 'space-between' }}>
        <strong className="text-sm" data-testid="castillos-titulo">
          {loQuePideElMuro(pedido)}
        </strong>
        <div className="row" style={{ gap: 6, flexWrap: 'wrap' }}>
          <button
            type="button"
            className="btn btn--sm"
            data-testid="castillo-agregar"
            disabled={colocar.isPending || largoM <= 0}
            onClick={() =>
              void hacer(
                async () => {
                  const r = await colocar.mutateAsync({
                    planoId,
                    data: {
                      version_plano: version,
                      tramo_id: trazoId,
                      distancia_m: String(lugarParaAgregar(vivos.map(distanciaDe).filter((d): d is number => d !== null), largoM)),
                    },
                  });
                  if (r.castillo_id) onElegir(r.castillo_id);
                  return r;
                },
                'Castillo agregado.',
              )
            }
          >
            Agregar castillo
          </button>
          <button
            type="button"
            className="btn btn--ghost btn--sm"
            data-testid="castillos-volver-al-artefacto"
            disabled={restaurarMuro.isPending}
            onClick={() => void hacer(() => restaurarMuro.mutateAsync({ trazoId }), 'Los castillos del muro volvieron a lo que dice su artefacto.')}
          >
            Volver al artefacto
          </button>
        </div>
      </div>
      {niveles.length > 0 && (
        <div className="text-xs text-mute" data-testid="castillos-niveles">
          {niveles.length > 1 ? `Cruza del nivel ${niveles[0]!.numero} al nivel ${niveles[niveles.length - 1]!.numero}` : `Nivel ${niveles[0]!.etiqueta}`}
        </div>
      )}
      <div className="text-xs" data-testid="castillos-del-muro-resumen">
        {resumenDeCastillos(delMuro)}
      </div>
      {tabla.length > 0 && (
        <table className="text-xs" data-testid="castillos-tabla" style={{ borderCollapse: 'collapse', width: '100%', tableLayout: 'fixed' }}>
          <thead>
            <tr>
              <th scope="col" style={{ textAlign: 'left' }}>Tipo</th>
              <th scope="col" style={{ textAlign: 'right' }}>Piezas</th>
              <th scope="col" style={{ textAlign: 'right' }}>Suben (m)</th>
            </tr>
          </thead>
          <tbody>
            {tabla.map((f) => (
              <tr key={f.tipo} data-tipo={f.tipo}>
                <th scope="row" style={{ textAlign: 'left', fontWeight: 600, overflow: 'hidden', textOverflow: 'ellipsis' }}>{f.tipo}</th>
                <td style={{ textAlign: 'right' }}>{f.piezas}</td>
                <td style={{ textAlign: 'right' }}>{dosDecimales(f.metros)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      {avisos.map((a) => (
        <div key={a.aviso} className="badge badge--warn" role="status" data-testid="castillos-aviso-separacion" style={{ whiteSpace: 'normal', height: 'auto', lineHeight: 1.35 }}>
          {a.aviso}
        </div>
      ))}
      <ul style={{ listStyle: 'none', margin: 0, padding: 0, display: 'grid', gap: 2 }} aria-label="Castillos del muro">
        {vivos.length === 0 && <li className="text-xs text-mute">Este muro no tiene castillos en la planta.</li>}
        {[...vivos, ...quitados].map((c) => (
          <li key={c.id} style={{ opacity: c.suprimido ? 0.5 : 1 }} data-testid="castillo-fila" data-origen={c.origen} data-suprimido={c.suprimido} data-tipo={c.elemento_ref}>
            <div className="row text-xs" style={{ gap: 6, flexWrap: 'wrap' }}>
              <button
                type="button"
                className="btn btn--ghost btn--sm"
                aria-pressed={castilloElegido === c.id}
                aria-label={`Castillo ${c.elemento_ref}, ${origenDelCastillo(c)}, ${distanciaDe(c) != null ? `a ${dosDecimales(distanciaDe(c) as number)} m` : 'en un nodo'}${c.suprimido ? ', quitado' : ''}`}
                onClick={() => onElegir(castilloElegido === c.id ? null : c.id)}
              >
                <strong>{c.elemento_ref}</strong>
              </button>
              <span data-testid="castillo-origen">{c.suprimido ? 'Quitado' : origenDelCastillo(c)}</span>
              <span className="text-mute">{distanciaDe(c) != null ? `a ${dosDecimales(distanciaDe(c) as number)} m` : 'en un nodo'}</span>
              {c.suprimido && (
                <button type="button" className="btn btn--ghost btn--sm" data-testid="castillo-restaurar" onClick={() => void hacer(() => restaurar.mutateAsync({ castilloId: c.id }), 'Castillo devuelto a lo que dice la regla.')}>
                  Restaurar
                </button>
              )}
            </div>
          </li>
        ))}
      </ul>
      {enOtroMuro.length > 0 && (
        <div className="text-xs text-mute" data-testid="castillos-en-la-esquina-del-otro-muro">
          {enOtroMuro.length} en la esquina, {enOtroMuro.length === 1 ? 'contado' : 'contados'} en el otro muro
        </div>
      )}
      {elegido && !elegido.suprimido && (
        <div className="row text-xs" style={{ gap: 6, flexWrap: 'wrap', minWidth: 0 }} role="group" aria-label={`Acciones del castillo ${elegido.elemento_ref}`} data-testid="castillo-acciones">
          {distanciaDelElegido != null ? (
            <label className="row" style={{ gap: 4 }}>
              Castillo a
              <input
                className="input"
                style={{ width: 70 }}
                inputMode="decimal"
                data-testid="castillo-distancia"
                aria-invalid={distancia.trim() !== '' && !distanciaValida}
                value={distancia}
                onChange={(e) => setDistancia(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === 'Enter' && distanciaValida && !sinCambioDeLugar) {
                    void hacer(() => mover.mutateAsync({ castilloId: elegido.id, data: { tramo_id: trazoId, distancia_m: String(distanciaNumero) } }), 'Castillo movido.');
                  }
                }}
              />
              m
            </label>
          ) : (
            <span className="text-mute">Arrástralo en la planta.</span>
          )}
          {distanciaDelElegido != null && (
            <button
              type="button"
              className="btn btn--ghost btn--sm"
              data-testid="castillo-poner-distancia"
              disabled={!distanciaValida || sinCambioDeLugar || mover.isPending}
              onClick={() => void hacer(() => mover.mutateAsync({ castilloId: elegido.id, data: { tramo_id: trazoId, distancia_m: String(distanciaNumero) } }), 'Castillo movido.')}
            >
              Mover
            </button>
          )}
          <label className="row" style={{ gap: 4 }}>
            Tipo
            <select
              className="input"
              style={{ minWidth: 0, maxWidth: 140 }}
              data-testid="castillo-tipo"
              value={elegido.elemento_ref}
              disabled={mover.isPending}
              onChange={(e) => void hacer(() => mover.mutateAsync({ castilloId: elegido.id, data: { elemento_ref: e.target.value } }), `Castillo cambiado a ${e.target.value}.`)}
            >
              {tipos.map((t) => (
                <option key={t} value={t}>
                  {t}
                </option>
              ))}
            </select>
          </label>
          <button type="button" className="btn btn--ghost btn--sm" data-testid="castillo-quitar" disabled={quitar.isPending} onClick={() => void hacer(() => quitar.mutateAsync({ castilloId: elegido.id }), 'Castillo quitado.')}>
            Quitar
          </button>
          {elegido.origen === 'regla' && (elegido.movido || elegido.tipo_a_mano) && (
            <button type="button" className="btn btn--ghost btn--sm" data-testid="castillo-restaurar" onClick={() => void hacer(() => restaurar.mutateAsync({ castilloId: elegido.id }), 'Castillo devuelto a lo que dice la regla.')}>
              Restaurar
            </button>
          )}
        </div>
      )}
      {mensaje && (
        <div className="text-xs" role="status" data-testid="castillos-mensaje">
          {mensaje}
        </div>
      )}
    </section>
  );
}
