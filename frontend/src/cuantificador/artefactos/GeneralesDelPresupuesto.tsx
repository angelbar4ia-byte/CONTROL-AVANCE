/** Un artefacto general en la lista de «Presupuesto», junto a los de muro: elegir uno deja listo su trazo (punto, línea, área o puerta y ventana). */

import type { Artefacto, CostoDeArtefacto } from '@/api/generado/modelo';
import { fmtMXN } from '@/lib/formato';

import { GENERAL, NOMBRE_DE_LA_FORMA } from './reglas';

interface Props {
  readonly artefacto: Artefacto;
  readonly costo: CostoDeArtefacto | undefined;
  readonly elegido: boolean;
  readonly onElegir: (artefacto: Artefacto) => void;
  readonly onAbrir?: (seleccion: string) => void;
}

export function RenglonGeneral({ artefacto: a, costo, elegido, onElegir, onAbrir }: Props) {
  const trazable = a.autorizacion.autorizado;
  return (
    <tr
      data-testid="artefacto-general-en-presupuesto"
      data-clave={a.clave ?? ''}
      data-autorizado={trazable}
      className={elegido ? 'is-active' : undefined}
      style={trazable ? undefined : { opacity: 0.6 }}
    >
      <td className={a.clave ? undefined : 'text-mute'}>{a.clave ?? '—'}</td>
      <td>
        <button
          type="button"
          className="btn btn--ghost btn--sm artefacto-en-lista"
          style={{ display: 'block', width: '100%', minWidth: 0, textAlign: 'left', height: 'auto', padding: 0, whiteSpace: 'normal' }}
          aria-pressed={elegido}
          disabled={!trazable}
          aria-label={trazable ? `Trazar con el artefacto ${a.nombre}` : `El artefacto ${a.nombre} no se puede trazar todavía`}
          onClick={() => onElegir(a)}
        >
          {a.nombre}
          <span style={{ display: 'flex', flexWrap: 'wrap', gap: 4, alignItems: 'center', marginTop: 2 }}>
            <span className="text-mute text-xs">v{a.autorizacion.se_traza_con_version ?? a.version}</span>
            <span className={trazable ? 'badge badge--ok' : 'badge badge--warn'}>{trazable ? 'autorizado' : 'sin autorizar'}</span>
          </span>
        </button>
        <span className="text-mute text-xs">{NOMBRE_DE_LA_FORMA[a.forma]}</span>
        {!trazable && (
          <span className="text-xs mct__aviso" style={{ display: 'block' }}>
            {a.autorizacion.aviso}
          </span>
        )}
        {!trazable && onAbrir && (
          <button type="button" className="btn btn--ghost btn--sm artefacto-campo" onClick={() => onAbrir(`${GENERAL}${a.id}`)}>
            Abrir el artefacto
          </button>
        )}
        {costo && (
          <span style={{ display: 'flex', flexWrap: 'wrap', gap: 4, alignItems: 'center', marginTop: 2 }} data-testid="costo-del-artefacto">
            <span className="text-xs">{costo.costo != null ? `${fmtMXN(costo.costo)} ${costo.por.split(' (')[0]}` : 'Sin costo'}</span>
            {!costo.completo && (
              <span className="badge badge--warn" title={[...costo.sin_precio, ...costo.avisos].join(' ')}>
                Incompleto
              </span>
            )}
          </span>
        )}
      </td>
      <td className={a.unidad ? undefined : 'text-mute'}>{a.unidad ?? '—'}</td>
      <td className={a.familia ? 'text-xs' : 'text-mute text-xs'}>{a.familia ?? '—'}</td>
    </tr>
  );
}
