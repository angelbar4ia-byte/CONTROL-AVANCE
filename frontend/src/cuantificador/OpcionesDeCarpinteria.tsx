/**
 * Las dos herramientas de la fase 2.6 que no son un vano de muro:
 *
 * - **Cancel de baño** (regadera): una línea (dos clics, su largo por la escala es el ancho) con un alto, dentro de un espacio de tipo baño. No descuenta muro.
 * - **Domo**: una pieza SOBRE la losa de una azotea o un entrepiso (un clic en su centro). Deja su hueco en la losa.
 *
 * Cada una toma su tipo del catálogo de tipos de vano (CB-01…, D-01…) y se puede cambiar en la pieza concreta. Los conceptos por pieza y los de subcontrato por m² los autoriza
 * Control de obra por la bandeja de conceptos nuevos: mientras no se autoricen la pieza no suma nada (se dice aquí).
 */

import { useEffect } from 'react';

import { useListarVersionesApiV1VanosVersionGet } from '@/api/generado/vanos-catalogo/vanos-catalogo';
import type { VersionDeVanoRespuesta } from '@/api/generado/modelo';

import { CampoDecimal } from './CampoDecimal';
import { useEspaciosDeLaObra } from './EspaciosDeLaObra';

export type PiezaDeCarpinteria = 'cancel_bano' | 'domo';

export interface OpcionesDeCarpinteria {
  readonly versionId: string | null;
  /** El baño donde va el cancel; vacío = el único baño de la obra, si solo hay uno. */
  readonly espacioId: string;
  /** Solo el domo: el giro del rectángulo, en grados. */
  readonly anguloGrados: number;
  /** Solo el cancel de baño: el alto propio de esta pieza; 0 = el del tipo. */
  readonly altoM: number;
}

export const OPCIONES_DE_CARPINTERIA_INICIALES: OpcionesDeCarpinteria = { versionId: null, espacioId: '', anguloGrados: 0, altoM: 0 };

const NOMBRES: Readonly<Record<PiezaDeCarpinteria, string>> = { cancel_bano: 'Cancel de baño', domo: 'Domo' };

/** La versión que se coloca: la elegida o, si no, la primera de su tipo. */
export function versionDeLaPieza(versiones: readonly VersionDeVanoRespuesta[], pieza: PiezaDeCarpinteria, opciones: OpcionesDeCarpinteria): VersionDeVanoRespuesta | undefined {
  const delTipo = versiones.filter((v) => v.tipo === pieza);
  return delTipo.find((v) => v.id === opciones.versionId) ?? delTipo[0];
}

interface Props {
  readonly pieza: PiezaDeCarpinteria;
  readonly obraId: string;
  readonly opciones: OpcionesDeCarpinteria;
  readonly onCambiar: (cambio: Partial<OpcionesDeCarpinteria>) => void;
}

export function OpcionesDeCarpinteria({ pieza, obraId, opciones, onCambiar }: Props) {
  const lista = useListarVersionesApiV1VanosVersionGet();
  const espacios = useEspaciosDeLaObra(obraId);
  const versiones = lista.data ?? [];
  const delTipo = versiones.filter((v) => v.tipo === pieza);
  const version = versionDeLaPieza(versiones, pieza, opciones);
  const banos = espacios.filter((e) => e.tipo === 'bano');
  const esCancel = pieza === 'cancel_bano';

  // Con un solo baño en la obra no hay nada que elegir.
  useEffect(() => {
    if (esCancel && opciones.espacioId === '' && banos.length === 1 && banos[0]) onCambiar({ espacioId: banos[0].id });
  }, [esCancel, opciones.espacioId, banos.length]); // eslint-disable-line react-hooks/exhaustive-deps

  return (
    <section className="opciones" aria-label={`Opciones del ${NOMBRES[pieza].toLowerCase()}`} style={{ display: 'grid', gap: 8, minWidth: 240 }} data-testid={`opciones-${pieza}`}>
      <div className="text-xs text-mute">Tipo</div>
      <div className="row" style={{ gap: 4, flexWrap: 'wrap' }}>
        {delTipo.map((v) => (
          <button
            key={v.id}
            type="button"
            className={version?.id === v.id ? 'btn btn--sm btn--primary' : 'btn btn--sm'}
            aria-pressed={version?.id === v.id}
            title={`${v.clave} · ${Number(v.ancho_m)} × ${Number(v.alto_m)} m`}
            onClick={() => onCambiar({ versionId: v.id })}
          >
            {v.clave}{' '}
            <span className="text-mute">
              {Number(v.ancho_m)}×{Number(v.alto_m)}
            </span>
          </button>
        ))}
        {delTipo.length === 0 && <span className="text-xs text-mute">El catálogo de tipos aún no existe: se crea al abrir la herramienta Vano.</span>}
      </div>
      {version && (
        <div className="text-xs text-mute" data-testid="conceptos-de-la-pieza">
          Por pieza: {version.concepto_clave ?? (version.propuesta_clave ? `propuesto (${version.propuesta_clave})` : 'sin concepto: no suma piezas')} · Subcontrato por m²:{' '}
          {version.subcontrato_clave ?? (version.propuesta_subcontrato_clave ? `propuesto (${version.propuesta_subcontrato_clave})` : 'sin matriz: no suma m²')}
        </div>
      )}
      {esCancel ? (
        <>
          <label className="text-xs" style={{ display: 'grid', gap: 2 }}>
            Baño
            <select className="input" aria-label="Baño del cancel" value={opciones.espacioId} onChange={(e) => onCambiar({ espacioId: e.target.value })}>
              <option value="">Elige el baño…</option>
              {banos.map((e) => (
                <option key={e.id} value={e.id}>
                  {e.nombre}
                </option>
              ))}
            </select>
          </label>
          {banos.length === 0 && <div className="text-xs text-mute">No hay espacios de tipo baño: crea uno en Espacios y márcalo como baño.</div>}
          <label className="text-xs">
            Alto propio (m) · 0 = el del tipo
            <CampoDecimal etiqueta="Alto del cancel de baño (m)" valor={opciones.altoM} onValor={(n) => onCambiar({ altoM: n })} />
          </label>
          <div className="text-xs text-mute">Dos clics: los extremos del cancel (su largo por la escala es el ancho). No descuenta muro.</div>
        </>
      ) : (
        <>
          <label className="text-xs">
            Giro (°)
            <CampoDecimal etiqueta="Giro del domo (grados)" valor={opciones.anguloGrados} onValor={(n) => onCambiar({ anguloGrados: n })} />
          </label>
          <div className="text-xs text-mute">Un clic en el centro, sobre la losa de la azotea o de un entrepiso: deja su hueco en la losa.</div>
        </>
      )}
    </section>
  );
}
