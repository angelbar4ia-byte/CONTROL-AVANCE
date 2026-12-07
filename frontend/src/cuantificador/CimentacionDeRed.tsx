/**
 * Cimentación en red (fase 2.5): la red de muros del nivel 0. Muestra las cotas del nivel (desplante y piso de planta baja, de donde sale la altura), el botón «Copiar la red de
 * planta baja» y el tipo de cada tramo con el concepto que le da su elemento. Los tramos se trazan con la misma herramienta de muros (aquí «Trazar cimentación»).
 * El tipo no escribe cantidades: las escribe la función de aportes desde los elementos (cimiento, zapata corrida…) que cuelgan del tramo.
 */

import { useState } from 'react';

import type { ErrorApi } from '@/api/cliente';
import {
  useCopiarPlantaBajaApiV1PlanosPlanoIdCimentacionCopiarPlantaBajaPost,
  useFijarTipoApiV1CimentacionTramosTrazoIdTipoPut,
} from '@/api/generado/cimentación-en-red/cimentación-en-red';
import type { CimentacionRespuesta } from '@/api/generado/modelo';

interface Props {
  readonly planoId: string;
  readonly version: number;
  readonly datos: CimentacionRespuesta;
  /** Las demás hojas de la obra: de una de ellas (la de planta baja) se copia la red. */
  readonly otrasHojas: readonly { readonly id: string; readonly nombre: string }[];
  readonly onCambio: (aviso: string) => void;
  readonly onError: (mensaje: string) => void;
}

const TIPOS = [
  { clave: 'cimiento_mamposteria', nombre: 'Cimiento de mampostería' },
  { clave: 'zapata_corrida', nombre: 'Zapata corrida' },
  { clave: 'cadena_desplante', nombre: 'Cadena de desplante' },
  { clave: 'contratrabe', nombre: 'Contratrabe' },
  { clave: 'muro_concreto', nombre: 'Muro de concreto' },
] as const;
type Tipo = (typeof TIPOS)[number]['clave'];

export function CimentacionDeRed({ planoId, version, datos, otrasHojas, onCambio, onError }: Props) {
  const copiar = useCopiarPlantaBajaApiV1PlanosPlanoIdCimentacionCopiarPlantaBajaPost<ErrorApi>();
  const fijar = useFijarTipoApiV1CimentacionTramosTrazoIdTipoPut<ErrorApi>();
  const [origen, setOrigen] = useState('');
  const [claveContratrabe, setClaveContratrabe] = useState('CT1-15x25');
  const v = datos.verticales;
  const fallo = (err: unknown) => onError(err instanceof Error ? err.message : 'No se pudo completar la acción de cimentación.');

  async function copiarRed() {
    try {
      const r = await copiar.mutateAsync({ planoId, data: { version_plano: version, origen_plano_id: origen, origen_version: 1 } });
      onCambio(`Red copiada de planta baja: ${r.nodos} nodos y ${r.tramos.length} tramos. Desde aquí cada red se edita por separado.`);
    } catch (err) {
      fallo(err);
    }
  }

  async function cambiarTipo(trazoId: string, tipo: Tipo) {
    try {
      await fijar.mutateAsync({ trazoId, data: { tipo, elemento_clave: tipo === 'contratrabe' ? claveContratrabe : null } });
      onCambio('Tipo del tramo guardado.');
    } catch (err) {
      fallo(err);
    }
  }

  return (
    <section className="col" data-testid="cimentacion-de-red" aria-label="Cimentación en red">
      <p className="text-xs" data-testid="cimentacion-verticales">
        Desplante {v.cota_desplante_m ?? 'sin cota'} m · piso de planta baja {v.cota_piso_planta_baja_m} m
        {v.altura_m != null ? ` · altura ${v.altura_m.toFixed(2)} m` : ''}
      </p>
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
          <button type="button" data-testid="cimentacion-copiar" disabled={origen === '' || copiar.isPending} onClick={() => void copiarRed()}>
            Copiar la red de planta baja
          </button>
        </div>
      )}
      {datos.tramos.length > 0 && (
        <ul className="col" data-testid="cimentacion-tramos">
          {datos.tramos.map((t, i) => (
            <li key={t.trazo_id} className="row" style={{ gap: 6, flexWrap: "wrap" }} data-testid="cimentacion-tramo">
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
              <span className="text-xs" data-testid="cimentacion-concepto">
                {t.concepto ? `${t.concepto.clave}${t.concepto.provisional ? ' (propuesto)' : ''}` : 'sin concepto aún'}
              </span>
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
