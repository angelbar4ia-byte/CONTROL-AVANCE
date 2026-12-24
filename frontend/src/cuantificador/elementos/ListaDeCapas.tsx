/**
 * La pila ordenada de capas de una cara: número, selector de capa (solo las que tienen conceptos para esa cara y no están ya), subir, quitar y
 * «+ Capa». La usan el artefacto y el panel del muro; qué se escribe bajo cada renglón lo dice quien la usa.
 */

import type { ReactNode } from 'react';

import type { CapaDeAcabado } from '@/api/generado/modelo';

import { capaDelCatalogo, type CapaElegida, type CaraDeCapa, ofrecibles, primeraQueFalta, subirCapa, uidLibre } from './capas';

interface Props {
  readonly cara: CaraDeCapa;
  /** Cómo se llama la columna («interior», «hacia la azotea»), para nombrar los controles. */
  readonly etiqueta: string;
  readonly capas: readonly CapaElegida[];
  /** Las capas de las demás caras: sus identificadores no se repiten. */
  readonly otras?: readonly CapaElegida[];
  readonly catalogo: readonly CapaDeAcabado[];
  readonly editable: boolean;
  readonly ocupado?: boolean;
  readonly onCambio: (capas: CapaElegida[]) => void;
  readonly detalle?: (capa: CapaElegida) => ReactNode;
}

export function ListaDeCapas({ cara, etiqueta, capas, otras = [], catalogo, editable, ocupado = false, onCambio, detalle }: Props) {
  const siguiente = primeraQueFalta(catalogo, cara, capas);
  const nuevoUid = () => uidLibre([...capas, ...otras]);
  return (
    <>
      {capas.length === 0 && <p className="text-mute text-sm capas__vacia">Sin acabados</p>}
      <ol className="capas__lista" aria-label={`Capas de ${etiqueta}`}>
        {capas.map((c, i) => {
          const opciones = ofrecibles(catalogo, cara, capas, c);
          const enCatalogo = opciones.some((o) => o.id === c.capa_id);
          return (
            <li key={c.uid} className="capas__renglon" data-capa={c.nombre}>
              <strong className="capas__numero">{i + 1}</strong>
              <select
                className="input capas__selector"
                aria-label={`Capa ${i + 1} de ${etiqueta}`}
                value={enCatalogo ? (c.capa_id as string) : ''}
                disabled={!editable || ocupado}
                onChange={(e) => {
                  const elegida = opciones.find((o) => o.id === e.target.value);
                  if (elegida) onCambio(capas.map((x, k) => (k === i ? capaDelCatalogo(elegida, cara, nuevoUid()) : x)));
                }}
              >
                {!enCatalogo && <option value="">{c.nombre}</option>}
                {opciones.map((o) => (
                  <option key={o.id} value={o.id}>
                    {o.nombre}
                  </option>
                ))}
              </select>
              {editable && (
                <span className="capas__botones">
                  <button type="button" className="btn capas__boton" aria-label={`Subir capa ${i + 1} de ${etiqueta}`} disabled={i === 0 || ocupado} onClick={() => onCambio(subirCapa(capas, i))}>
                    ↑
                  </button>
                  <button type="button" className="btn capas__boton" aria-label={`Quitar capa ${i + 1} de ${etiqueta}`} disabled={ocupado} onClick={() => onCambio(capas.filter((_, k) => k !== i))}>
                    ×
                  </button>
                </span>
              )}
              {detalle && <div className="capas__detalle">{detalle(c)}</div>}
            </li>
          );
        })}
      </ol>
      {editable && (
        <button
          type="button"
          className="btn capas__agregar"
          aria-label={`Agregar capa a ${etiqueta}`}
          disabled={!siguiente || ocupado}
          onClick={() => siguiente && onCambio([...capas, capaDelCatalogo(siguiente, cara, nuevoUid())])}
        >
          + Capa
        </button>
      )}
    </>
  );
}
