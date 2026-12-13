/**
 * Versiones de prototipo por cantidades (0185, fase 4.2): lo que la obra tomó y lo que Control de obra publica.
 *
 * - Una versión es una copia completa e inmutable de las cantidades del prototipo (árbol, espacios base y cotas por nivel): «1.0», «1.1»…
 * - La casa guarda de qué versión salió y se queda en ella: lo que el prototipo cambie después NO le llega solo. Si hay una versión más nueva se avisa, se ven las
 *   diferencias y Control de obra la actualiza a mano (también puede volver a una anterior).
 * - Las cotas por nivel del prototipo se editan en `CotasDelPrototipo`, dentro de este panel: viajan en la versión y la casa las toma solo si le faltan.
 * - Los precios tienen su propio eje (la versión del catálogo) y no viajan aquí.
 *
 * No calcula nada: pinta lo que responde el servidor.
 */

import { useState } from 'react';

import type { ErrorApi } from '@/api/cliente';
import { queryClient } from '@/app/queryClient';
import {
  useActualizarVersionDeLaObraApiV1ObrasObraIdVersionDePrototipoActualizarPost,
  useDiferenciasDeVersionesApiV1PrototiposPrototipoIdVersionesDiferenciasGet,
  usePublicarVersionApiV1PrototiposPrototipoIdVersionesPost,
  useVersionDeLaObraApiV1ObrasObraIdVersionDePrototipoGet,
  useVersionesDelPrototipoApiV1PrototiposPrototipoIdVersionesGet,
} from '@/api/generado/versiones-de-prototipo/versiones-de-prototipo';
import { CotasDelPrototipo } from './CotasDelPrototipo';

interface Comunes {
  readonly puedeEditar: boolean;
  readonly onCambio: (aviso: string) => void;
  readonly onError: (mensaje: string) => void;
}

function mensaje(err: unknown, defecto: string): string {
  return err instanceof Error ? err.message : defecto;
}

function refrescar() {
  for (const parte of ['/espacios', '/prototipos', '/obras', '/trazos', '/cuantificacion']) {
    void queryClient.invalidateQueries({ predicate: (q) => JSON.stringify(q.queryKey).includes(parte) });
  }
}

interface ResumenCambios {
  readonly partidas_nuevas: number;
  readonly partidas_quitadas: number;
  readonly cantidades_que_suben: number;
  readonly cantidades_que_bajan: number;
  readonly otros_cambios_del_arbol: number;
  readonly espacios_nuevos: number;
  readonly espacios_quitados: number;
  readonly espacios_cambiados: number;
  readonly niveles_con_cambio: number;
  readonly hay_cambios: boolean;
}

/** El resumen de lo que cambió entre dos versiones, en palabras. */
export function textoDelResumen(r: ResumenCambios | null | undefined): string {
  if (!r || !r.hay_cambios) return 'Sin cambios en las cantidades.';
  const partes: string[] = [];
  const cuenta = (n: number, uno: string, varios: string) => {
    if (n > 0) partes.push(`${n} ${n === 1 ? uno : varios}`);
  };
  cuenta(r.partidas_nuevas, 'partida nueva', 'partidas nuevas');
  cuenta(r.partidas_quitadas, 'partida quitada', 'partidas quitadas');
  cuenta(r.cantidades_que_suben, 'cantidad que sube', 'cantidades que suben');
  cuenta(r.cantidades_que_bajan, 'cantidad que baja', 'cantidades que bajan');
  cuenta(r.otros_cambios_del_arbol, 'otro cambio del árbol', 'otros cambios del árbol');
  cuenta(r.espacios_nuevos, 'espacio nuevo', 'espacios nuevos');
  cuenta(r.espacios_quitados, 'espacio quitado', 'espacios quitados');
  cuenta(r.espacios_cambiados, 'espacio cambiado', 'espacios cambiados');
  cuenta(r.niveles_con_cambio, 'nivel con cotas distintas', 'niveles con cotas distintas');
  return `${partes.join(' · ')}.`;
}

/** De qué versión del prototipo salió la casa; si hay una más nueva avisa y Control de obra la actualiza a mano. */
export function VersionDeLaObra({ obraId, puedeEditar, onCambio, onError }: Comunes & { readonly obraId: string }) {
  const consulta = useVersionDeLaObraApiV1ObrasObraIdVersionDePrototipoGet(obraId, { query: { enabled: obraId !== '' } });
  const actualizar = useActualizarVersionDeLaObraApiV1ObrasObraIdVersionDePrototipoActualizarPost<ErrorApi>();
  const [viendo, setViendo] = useState(false);
  const datos = consulta.data;
  if (!datos?.version) return null;
  const { version, vigente } = datos;

  async function pasar(numero: number | null, etiqueta: string) {
    try {
      const r = await actualizar.mutateAsync({ obraId, data: { numero } });
      refrescar();
      setViendo(false);
      const e = r.efecto;
      onCambio(`La casa pasó a la versión ${etiqueta}: ${e.creados} espacio(s) nuevo(s), ${e.actualizados} actualizado(s), ${e.omitidos} no se tocaron.`);
    } catch (err) {
      onError(mensaje(err, 'No se pudo actualizar la casa a la versión del prototipo.'));
    }
  }

  return (
    <div className="zonas-losa__trazo" data-testid="version-de-la-obra" data-desfasada={datos.desfasada ? 'si' : 'no'}>
      <div className="row" style={{ gap: 6, flexWrap: 'wrap', alignItems: 'center' }}>
        <span className="opciones__titulo">Versión del prototipo</span>
        <span className="badge badge--outline" data-testid="version-de-la-obra-etiqueta">
          {version.etiqueta}
        </span>
        {!datos.desfasada && <span className="text-mute text-xs">Es la vigente.</span>}
        {datos.desfasada && vigente && (
          <span className="badge badge--warn" role="status" data-testid="version-nueva-disponible">
            Hay una versión nueva: {vigente.etiqueta}
          </span>
        )}
      </div>
      <p className="text-mute text-xs">
        Esta casa se queda en la versión que tomó: lo que el prototipo cambie después no le llega solo; se actualiza a mano.
      </p>
      {datos.desfasada && vigente && (
        <>
          <div className="text-sm" data-testid="resumen-de-diferencias">
            {textoDelResumen(datos.resumen)}
          </div>
          <div className="row" style={{ gap: 6 }}>
            <button type="button" className="btn btn--sm" onClick={() => setViendo(!viendo)}>
              {viendo ? 'Ocultar diferencias' : 'Ver diferencias'}
            </button>
            {puedeEditar && (
              <button
                type="button"
                className="btn btn--sm btn--primary"
                disabled={actualizar.isPending}
                onClick={() => void pasar(null, vigente.etiqueta)}
              >
                Actualizar a la versión {vigente.etiqueta}
              </button>
            )}
          </div>
          {viendo && (
            <ul className="text-sm" style={{ margin: 0, paddingLeft: 18 }} data-testid="diferencias-de-la-obra">
              {(datos.diferencias?.nodos ?? []).map((n) => (
                <li key={`n-${n.ruta}`}>
                  {n.nombre}: {n.cambio}
                  {n.cambio === 'cantidad' ? ` (${n.antes} → ${n.ahora})` : ''}
                </li>
              ))}
              {(datos.diferencias?.espacios ?? []).map((e) => (
                <li key={`e-${e.plantilla_id}`}>
                  Espacio «{e.nombre}»: {e.cambio}
                </li>
              ))}
              {(datos.diferencias?.niveles ?? []).map((n) => (
                <li key={`v-${n.nivel_id}`}>
                  Nivel {n.clave ?? ''}: cotas {n.cambio}
                </li>
              ))}
            </ul>
          )}
        </>
      )}
    </div>
  );
}

/** Las versiones del prototipo: lista, diferencias contra lo que aún no se publica y publicar con una nota (Control de obra). */
export function VersionesDelPrototipo({ prototipoId, puedeEditar, onCambio, onError }: Comunes & { readonly prototipoId: string }) {
  const lista = useVersionesDelPrototipoApiV1PrototiposPrototipoIdVersionesGet(prototipoId);
  const sinPublicar = useDiferenciasDeVersionesApiV1PrototiposPrototipoIdVersionesDiferenciasGet(prototipoId, {});
  const publicar = usePublicarVersionApiV1PrototiposPrototipoIdVersionesPost<ErrorApi>();
  const [nota, setNota] = useState('');
  const datos = lista.data;
  if (!datos) return null;

  async function hacerPublicar() {
    try {
      const v = await publicar.mutateAsync({ prototipoId, data: { nota: nota.trim() === '' ? null : nota.trim() } });
      setNota('');
      refrescar();
      onCambio(`Versión ${v.etiqueta} publicada: las casas ya asignadas siguen en la suya hasta que las actualices.`);
    } catch (err) {
      onError(mensaje(err, 'No se pudo publicar la versión.'));
    }
  }

  return (
    <details data-testid="versiones-del-prototipo">
      <summary className="text-sm">
        Versiones del prototipo ({datos.versiones.length}){datos.vigente ? ` · vigente ${datos.vigente.etiqueta}` : ''}
      </summary>
      <p className="text-mute text-xs">
        Cada versión es una copia completa e inmutable de las cantidades. Las casas nuevas toman la vigente; las ya asignadas no cambian solas.
      </p>
      <ul className="text-sm" style={{ margin: 0, paddingLeft: 18 }}>
        {datos.versiones.map((v) => (
          <li key={v.id} data-version={v.etiqueta}>
            <strong>{v.etiqueta}</strong>
            {v.nota ? ` · ${v.nota}` : ''} · {v.obras} {v.obras === 1 ? 'casa' : 'casas'}
          </li>
        ))}
      </ul>
      <div className="text-sm" data-testid="cambios-sin-publicar" data-hay={datos.hay_cambios_sin_publicar ? 'si' : 'no'}>
        {datos.hay_cambios_sin_publicar
          ? `Sin publicar: ${textoDelResumen(sinPublicar.data?.resumen)}`
          : 'No hay cambios sin publicar.'}
      </div>
      <CotasDelPrototipo prototipoId={prototipoId} puedeEditar={puedeEditar} onCambio={onCambio} onError={onError} />
      {puedeEditar && datos.hay_cambios_sin_publicar && (
        <div className="zonas-losa__form" role="group" aria-label="Publicar versión">
          <label className="mct__campo">
            Nota de la versión (opcional)
            <input className="input" aria-label="Nota de la versión" value={nota} maxLength={500} onChange={(e) => setNota(e.target.value)} />
          </label>
          <button type="button" className="btn btn--sm btn--primary" disabled={publicar.isPending} onClick={() => void hacerPublicar()}>
            Publicar versión nueva
          </button>
        </div>
      )}
    </details>
  );
}
