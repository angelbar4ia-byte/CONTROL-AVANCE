/**
 * Las partes del presupuesto de la obra con su resumen de diferencias (fase 4.1; D-659 §4): lo medido ya no mueve el presupuesto, cada parte se acepta por separado al enviarla.
 * Es la misma aceptación que ofrece la pantalla de partes (`AceptacionDeLasPartes`); aquí queda a la mano de quien mide.
 */

import { useState } from 'react';

import type { ErrorApi } from '@/api/cliente';
import type { DiferenciasDeParteRespuesta } from '@/api/generado/modelo';
import { useDiferenciasDePartesApiV1ObrasObraIdPartesDiferenciasGet } from '@/api/generado/partes/partes';
import { useSesion } from '@/app/sesion';
import AceptacionDeLasPartes from '@/partes/AceptacionDeLasPartes';
import { hayCambios, textoDelResumen } from '@/partes/diferencias';
import { etiquetaDeEstado, puedeAccion, tonoDeEstado } from '@/partes/reglas';

interface Props {
  readonly obraId: string;
}

export function PartesDelPresupuesto({ obraId }: Props) {
  const { sesion } = useSesion();
  const [aceptando, setAceptando] = useState<string | null>(null);
  const consulta = useDiferenciasDePartesApiV1ObrasObraIdPartesDiferenciasGet<DiferenciasDeParteRespuesta[], ErrorApi>(obraId, undefined, {
    query: { enabled: obraId !== '' },
  });
  const partes = consulta.data ?? [];
  if (partes.length === 0) return null;
  const puede = puedeAccion(sesion?.rol ?? null, 'enviar_a_presupuesto');
  const pendientes = partes.filter((p) => hayCambios(p)).length;

  return (
    <section aria-label="Partes del presupuesto" data-testid="partes-del-presupuesto" style={{ padding: '4px 8px 8px' }}>
      <div className="estacion__subtitulo" style={{ margin: '4px 0' }}>
        {pendientes === 0
          ? 'Partes: nada por aceptar'
          : `Partes: ${pendientes} ${pendientes === 1 ? 'tiene' : 'tienen'} diferencias por aceptar`}
      </div>
      <ul style={{ listStyle: 'none', margin: 0, padding: 0 }}>
        {partes.map((p) => (
          <li key={p.clave} className="row gap-8" style={{ alignItems: 'baseline', flexWrap: 'wrap', padding: '2px 0' }}>
            <span className="text-sm">{p.nombre}</span>
            <span className={`badge badge--${tonoDeEstado(p.estado)}`}>{etiquetaDeEstado(p.estado)}</span>
            <span className="text-xs text-mute">{textoDelResumen(p)}</span>
            {puede && p.aceptable && (
              <button
                type="button"
                className="btn btn--sm"
                style={{ marginLeft: 'auto' }}
                aria-label={`Revisar diferencias y enviar ${p.nombre}`}
                onClick={() => setAceptando(p.clave)}
              >
                Revisar y enviar
              </button>
            )}
          </li>
        ))}
      </ul>
      {aceptando && <AceptacionDeLasPartes obraId={obraId} claves={[aceptando]} onCerrar={() => setAceptando(null)} />}
    </section>
  );
}
