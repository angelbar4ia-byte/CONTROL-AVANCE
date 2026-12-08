/**
 * Cimentación en red (fase 2.5): la red de muros del nivel 0 bajo la LOSA DE CIMENTACIÓN. Las obras llevan losa de cimentación con contratrabes bajo los muros; los muros de planta baja
 * desplantan directo sobre la losa. El panel muestra las cotas (desplante = lecho inferior de la contratrabe, cara superior de la losa = lecho superior y arranque del muro de PB), la
 * losa, el botón «Copiar la red de planta baja» (crea contratrabes) y el tipo de cada tramo con el concepto que le da su elemento. Los tramos se trazan con la misma herramienta de
 * muros (aquí «Trazar cimentación»). Dar tipo CREA el elemento del tramo y su cantidad la escribe la función de aportes (la cantidad solo cuenta en un espacio con partida).
 */

import { useState } from 'react';

import type { ErrorApi } from '@/api/cliente';
import {
  useCopiarPlantaBajaApiV1PlanosPlanoIdCimentacionCopiarPlantaBajaPost,
  useFijarTipoApiV1CimentacionTramosTrazoIdTipoPut,
} from '@/api/generado/cimentación-en-red/cimentación-en-red';
import type { CimentacionRespuesta } from '@/api/generado/modelo';

import { useEspaciosDeLaObra } from './EspaciosDeLaObra';

interface Props {
  readonly obraId: string;
  readonly planoId: string;
  readonly version: number;
  readonly datos: CimentacionRespuesta;
  /** Las demás hojas de la obra: de una de ellas (la de planta baja) se copia la red. */
  readonly otrasHojas: readonly { readonly id: string; readonly nombre: string }[];
  readonly onCambio: (aviso: string) => void;
  readonly onError: (mensaje: string) => void;
}

/** La contratrabe es el tipo por omisión; los demás se quedan para obras con cimiento corrido. */
const TIPOS = [
  { clave: 'contratrabe', nombre: 'Contratrabe' },
  { clave: 'cimiento_mamposteria', nombre: 'Cimiento de mampostería' },
  { clave: 'zapata_corrida', nombre: 'Zapata corrida' },
  { clave: 'cadena_desplante', nombre: 'Cadena de desplante' },
  { clave: 'muro_concreto', nombre: 'Muro de concreto' },
] as const;
type Tipo = (typeof TIPOS)[number]['clave'];

export function CimentacionDeRed({ obraId, planoId, version, datos, otrasHojas, onCambio, onError }: Props) {
  const copiar = useCopiarPlantaBajaApiV1PlanosPlanoIdCimentacionCopiarPlantaBajaPost<ErrorApi>();
  const fijar = useFijarTipoApiV1CimentacionTramosTrazoIdTipoPut<ErrorApi>();
  const [origen, setOrigen] = useState('');
  const [claveContratrabe, setClaveContratrabe] = useState('CT1-15x25');
  const [espacio, setEspacio] = useState('');
  const espacios = useEspaciosDeLaObra(obraId);
  const v = datos.verticales;
  const losa = datos.losa;
  const fallo = (err: unknown) => onError(err instanceof Error ? err.message : 'No se pudo completar la acción de cimentación.');

  async function copiarRed() {
    try {
      const r = await copiar.mutateAsync({ planoId, data: { version_plano: version, origen_plano_id: origen, origen_version: 1, espacio_id: espacio === '' ? null : espacio } });
      onCambio(`Red copiada de planta baja como contratrabes: ${r.nodos} nodos y ${r.tramos.length} tramos. ${(r.avisos ?? []).join(' ')} Desde aquí cada red se edita por separado.`.replace('  ', ' '));
    } catch (err) {
      fallo(err);
    }
  }

  async function cambiarTipo(trazoId: string, tipo: Tipo, aparente = false) {
    try {
      const r = await fijar.mutateAsync({
        trazoId,
        data: { tipo, elemento_clave: tipo === 'contratrabe' ? claveContratrabe : null, aparente, espacio_id: espacio === '' ? null : espacio },
      });
      onCambio(`Tipo del tramo guardado y su elemento creado. ${(r.avisos ?? []).join(' ')}`.trim());
    } catch (err) {
      fallo(err);
    }
  }

  return (
    <section className="col" data-testid="cimentacion-de-red" aria-label="Cimentación en red">
      <p className="text-xs" data-testid="cimentacion-verticales">
        Desplante {v.cota_desplante_m ?? 'sin cota'} m (lecho inferior de la contratrabe)
        {v.cara_superior_de_la_losa_m != null ? ` · cara superior de la losa ${v.cara_superior_de_la_losa_m} m (lecho superior y arranque del muro de PB)` : ''} · piso de planta
        baja {v.cota_piso_planta_baja_m} m
        {v.altura_m != null ? ` · muro de cimentación ${v.altura_m.toFixed(2)} m` : ''}
      </p>
      {losa ? (
        <p className="text-xs" data-testid="cimentacion-losa">
          Losa de cimentación «{losa.nombre}»{losa.espesor_m != null ? ` · ${losa.espesor_m} m de espesor` : ''}
        </p>
      ) : (
        <p className="text-xs" role="status" data-testid="cimentacion-sin-losa">
          Falta la losa de cimentación: dibuja una zona de losa con su polígono en esta hoja para copiar la red y dar tipo a los tramos.
        </p>
      )}
      <label className="text-xs">
        Espacio donde se miden los tramos
        <select className="input" data-testid="cimentacion-espacio" value={espacio} onChange={(e) => setEspacio(e.target.value)}>
          <option value="">El de la losa (o el que ya tengan)</option>
          {espacios.map((x) => (
            <option key={x.id} value={x.id}>
              {x.nombre}
            </option>
          ))}
        </select>
      </label>
      {datos.tramos.length === 0 && (
        <div className="col">
          <label className="text-xs">
            Hoja de planta baja
            <select className="input" data-testid="cimentacion-origen" value={origen} onChange={(e) => setOrigen(e.target.value)}>
              <option value="">Elige la hoja…</option>
              {otrasHojas.map((h) => (
                <option key={h.id} value={h.id}>
                  {h.nombre}
                </option>
              ))}
            </select>
          </label>
          <button type="button" data-testid="cimentacion-copiar" disabled={origen === '' || losa == null || copiar.isPending} onClick={() => void copiarRed()}>
            Copiar la red de planta baja
          </button>
        </div>
      )}
      {datos.tramos.length > 0 && (
        <ul className="col" data-testid="cimentacion-tramos">
          {datos.tramos.map((t, i) => (
            <li key={t.trazo_id} className="row" style={{ gap: 6, flexWrap: 'wrap' }} data-testid="cimentacion-tramo">
              <span className="text-xs">
                Tramo {i + 1} · {t.largo_medido_m.toFixed(2)} m
              </span>
              <select className="input" aria-label={`Tipo del tramo ${i + 1}`} value={t.tipo ?? ''} onChange={(e) => void cambiarTipo(t.trazo_id, e.target.value as Tipo)}>
                <option value="" disabled>
                  Sin tipo
                </option>
                {TIPOS.map((x) => (
                  <option key={x.clave} value={x.clave}>
                    {x.nombre}
                  </option>
                ))}
              </select>
              {t.tipo === 'cadena_desplante' && (
                <label className="text-xs">
                  <input type="checkbox" data-testid="cimentacion-aparente" checked={t.aparente} onChange={(e) => void cambiarTipo(t.trazo_id, 'cadena_desplante', e.target.checked)} /> Aparente
                </label>
              )}
              <span className="text-xs" data-testid="cimentacion-concepto">
                {t.concepto ? `${t.concepto.clave}${t.concepto.provisional ? ' (propuesto)' : ''}` : 'sin concepto aún'}
              </span>
              {t.espacio_id == null && t.tipo != null && (
                <span className="text-xs" data-testid="cimentacion-sin-espacio">
                  sin espacio: no escribe cantidad
                </span>
              )}
              {t.cotas?.aviso && <span className="text-xs">{t.cotas.aviso}</span>}
            </li>
          ))}
        </ul>
      )}
      {datos.tramos.some((t) => t.tipo === 'contratrabe') && (
        <label className="text-xs">
          Contratrabe (clave de la biblioteca)
          <input className="input" value={claveContratrabe} onChange={(e) => setClaveContratrabe(e.target.value)} />
        </label>
      )}
    </section>
  );
}
