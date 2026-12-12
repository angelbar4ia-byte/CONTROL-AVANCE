/**
 * Los recintos del plano (2.4): los cuartos cerrados que forman los muros del nivel, a paño (de cara a cara). El servidor los detecta y los PROPONE; aquí se
 * confirman con su nombre y tipo (el del texto del plano, o el que se elija), y se ven los confirmados que dejaron de cerrarse. La línea divisoria (una
 * línea sin muro que cierra o parte un recinto) se traza con «Trazar muro» → «Línea divisoria» y aquí se listan y se quitan.
 *
 * No calcula nada: pinta lo que responde el servidor. Solo Control de obra confirma; los demás roles leen.
 */

import { useState } from 'react';

import type { ErrorApi } from '@/api/cliente';
import { queryClient } from '@/app/queryClient';
import {
  useConfirmarRecintoApiV1PlanosPlanoIdRecintosConfirmarPost,
  useDescartarRecintoApiV1PlanosPlanoIdRecintosDescartarPost,
  useRecuperarRecintoApiV1PlanosPlanoIdRecintosRecuperarPost,
  useQuitarDivisoriaApiV1LineasDivisoriasDivisoriaIdDelete,
  useVerDivisoriasApiV1PlanosPlanoIdLineasDivisoriasGet,
  useVerRecintosApiV1PlanosPlanoIdRecintosGet,
} from '@/api/generado/recintos/recintos';

import { opcionesDeTipo } from './tiposDeEspacio';
import { useTiposDeEspacio } from './useTiposDeEspacio';

interface Props {
  readonly planoId: string;
  readonly puedeEditar: boolean;
  readonly onCambio: (aviso: string) => void;
  readonly onError: (mensaje: string) => void;
}

const m2 = (n: number) => `${n.toFixed(2)} m²`;
const mensaje = (err: unknown, defecto: string) => (err instanceof Error ? err.message : defecto);

/** Lo que cambia al confirmar o quitar: los recintos, las divisorias, los espacios y lo medido. */
function refrescarRecintos() {
  void queryClient.invalidateQueries({ predicate: (q) => JSON.stringify(q.queryKey).includes('/recintos') });
  void queryClient.invalidateQueries({ predicate: (q) => JSON.stringify(q.queryKey).includes('/lineas-divisorias') });
  void queryClient.invalidateQueries({ predicate: (q) => JSON.stringify(q.queryKey).includes('/espacios') });
}

export function PanelDeRecintos({ planoId, puedeEditar, onCambio, onError }: Props) {
  const consulta = useVerRecintosApiV1PlanosPlanoIdRecintosGet(planoId, undefined, { query: { enabled: planoId !== '' } });
  const divisorias = useVerDivisoriasApiV1PlanosPlanoIdLineasDivisoriasGet(planoId, undefined, { query: { enabled: planoId !== '' } });
  const confirmar = useConfirmarRecintoApiV1PlanosPlanoIdRecintosConfirmarPost<ErrorApi>();
  const quitar = useQuitarDivisoriaApiV1LineasDivisoriasDivisoriaIdDelete<ErrorApi>();
  const descartar = useDescartarRecintoApiV1PlanosPlanoIdRecintosDescartarPost<ErrorApi>();
  const recuperar = useRecuperarRecintoApiV1PlanosPlanoIdRecintosRecuperarPost<ErrorApi>();
  const [nombres, setNombres] = useState<Record<string, string>>({});
  const catalogo = useTiposDeEspacio();
  const [tipos, setTipos] = useState<Record<string, string>>({});

  const recintos = consulta.data?.recintos ?? [];
  const abiertos = consulta.data?.abiertos ?? [];
  const lineas = divisorias.data ?? [];
  const descartados = consulta.data?.descartados ?? [];
  const propuestos = recintos.filter((r) => r.estado === 'propuesto');
  const confirmados = recintos.filter((r) => r.estado === 'confirmado');

  async function aceptar(firma: string, propuesto: string | null | undefined) {
    const nombre = (nombres[firma] ?? '').trim();
    const tipo = tipos[firma];
    try {
      await confirmar.mutateAsync({
        planoId,
        data: { firma, ...(nombre !== '' ? { nombre } : {}), ...(tipo ? { tipo } : {}) },
      });
      refrescarRecintos();
      onCambio(`Recinto «${nombre !== '' ? nombre : (propuesto ?? 'nuevo')}» confirmado.`);
    } catch (err) {
      onError(mensaje(err, 'No se pudo confirmar el recinto.'));
    }
  }

  async function descartarPropuesta(firma: string, nombre: string | null | undefined) {
    try {
      await descartar.mutateAsync({ planoId, data: { firma } });
      refrescarRecintos();
      onCambio(`Propuesta «${nombre ?? 'recinto'}» descartada: no es un espacio. Se puede recuperar.`);
    } catch (err) {
      onError(mensaje(err, 'No se pudo descartar la propuesta.'));
    }
  }

  async function recuperarPropuesta(firma: string) {
    try {
      await recuperar.mutateAsync({ planoId, data: { firma } });
      refrescarRecintos();
      onCambio('Recinto recuperado: vuelve a proponerse.');
    } catch (err) {
      onError(mensaje(err, 'No se pudo recuperar el recinto.'));
    }
  }

  async function quitarLinea(id: string) {
    try {
      await quitar.mutateAsync({ divisoriaId: id });
      refrescarRecintos();
      onCambio('Línea divisoria quitada.');
    } catch (err) {
      onError(mensaje(err, 'No se pudo quitar la línea divisoria.'));
    }
  }

  return (
    <section className="zonas-losa" aria-label="Recintos del plano" data-testid="recintos-del-plano">
      <div className="estacion__subencabezado">
        <span className="estacion__subtitulo">Recintos</span>
      </div>
      <p className="text-mute text-xs">
        Los muros del nivel que cierran un cuarto lo forman solo; se proponen a paño (de cara a cara de los muros) y se confirman con su nombre.
        {!puedeEditar && ' Solo Control de obra los confirma.'}
      </p>
      {propuestos.length === 0 && confirmados.length === 0 && (
        <div className="text-mute text-sm">Los muros trazados aún no cierran ningún recinto.</div>
      )}
      {propuestos.map((r) => (
        <div key={r.firma} className="row" style={{ gap: 6, flexWrap: 'wrap', alignItems: 'center' }} data-testid="recinto-propuesto" data-firma={r.firma}>
          <strong>{r.nombre_propuesto ?? 'Recinto sin nombre'}</strong>
          <span className="text-mute text-xs">
            {m2(r.area_pano_m2)} a paño · {m2(r.area_ejes_m2)} a ejes
          </span>
          {puedeEditar && (
            <>
              <input
                className="input"
                aria-label="Nombre del recinto"
                placeholder={r.nombre_propuesto ?? 'Nombre'}
                value={nombres[r.firma] ?? ''}
                onChange={(ev) => setNombres((a) => ({ ...a, [r.firma]: ev.target.value }))}
              />
              <select
                className="input"
                aria-label="Tipo de recinto"
                value={tipos[r.firma] ?? (r.tipo_propuesto as string | null | undefined) ?? 'otro'}
                onChange={(ev) => setTipos((a) => ({ ...a, [r.firma]: ev.target.value }))}
              >
                {opcionesDeTipo(catalogo, tipos[r.firma] ?? r.tipo_propuesto).map((t) => (
                  <option key={t.clave} value={t.clave}>
                    {t.nombre}
                  </option>
                ))}
              </select>
              <button type="button" className="btn btn--sm" data-testid="confirmar-recinto" onClick={() => void aceptar(r.firma, r.nombre_propuesto)}>
                Confirmar
              </button>
              <button
                type="button"
                className="btn btn--ghost btn--sm"
                data-testid="descartar-recinto"
                title="No es un espacio (ducto, cubo de escalera, patinillo): la propuesta deja de salir"
                onClick={() => void descartarPropuesta(r.firma, r.nombre_propuesto)}
              >
                Descartar
              </button>
            </>
          )}
        </div>
      ))}
      {confirmados.map((r) => (
        <div key={r.firma} className="row" style={{ gap: 6, flexWrap: 'wrap', alignItems: 'center' }} data-testid="recinto-confirmado">
          <strong>{r.espacio_nombre ?? 'Espacio'}</strong>
          <span className="badge badge--ok">Confirmado</span>
          <span className="text-mute text-xs">{m2(r.area_pano_m2)} a paño</span>
        </div>
      ))}
      {abiertos.map((a) => (
        <div key={a.espacio_id} className="row" style={{ gap: 6, alignItems: 'center' }} data-testid="recinto-abierto">
          <strong>{a.nombre}</strong>
          <span className="badge badge--outline">Ya no cierra</span>
          <span className="text-mute text-xs">Conserva su nombre y ajustes; cierra el muro o traza una línea divisoria.</span>
        </div>
      ))}
      {descartados.map((d) => (
        <div key={d.firma} className="row" style={{ gap: 6, alignItems: 'center' }} data-testid="recinto-descartado">
          <strong>Descartado</strong>
          <span className="text-mute text-xs">{m2(d.area_pano_m2)} a paño · no es un espacio</span>
          {puedeEditar && (
            <button type="button" className="btn btn--sm" data-testid="recuperar-recinto" onClick={() => void recuperarPropuesta(d.firma)}>
              Recuperar
            </button>
          )}
        </div>
      ))}
      {lineas.length > 0 && (
        <div className="estacion__subencabezado">
          <span className="estacion__subtitulo">Líneas divisorias</span>
        </div>
      )}
      {lineas.map((l, i) => (
        <div key={l.id} className="row" style={{ gap: 6, alignItems: 'center' }} data-testid="linea-divisoria">
          <span>Línea divisoria {i + 1}</span>
          {l.extremo_ini_suelto || l.extremo_fin_suelto ? (
            <span className="badge badge--warn" data-testid="divisoria-suelta" title="Perdió su muro (o nunca tocó uno): no cierra nada por ese lado">
              {l.extremo_ini_suelto && l.extremo_fin_suelto ? 'Ningún extremo toca un muro' : 'Un extremo no toca ningún muro'}: quítala o traza el muro de nuevo
            </span>
          ) : (
            <span className="text-mute text-xs">cierra recintos; no genera muro ni cantidad</span>
          )}
          {puedeEditar && (
            <button type="button" className="btn btn--sm" aria-label={`Quitar la línea divisoria ${i + 1}`} onClick={() => void quitarLinea(l.id)}>
              Quitar
            </button>
          )}
        </div>
      ))}
    </section>
  );
}
