/** Los artefactos que no son muro, en «Presupuesto»: elegir uno deja listo su trazo (punto, línea, área o puerta y ventana). */

import { useListarArtefactosApiV1ArtefactosGet } from '@/api/generado/artefactos/artefactos';
import type { Artefacto } from '@/api/generado/modelo';

import { GENERAL, NOMBRE_DE_LA_FORMA } from './reglas';

interface Props {
  readonly elegido: string | null;
  readonly onElegir: (artefacto: Artefacto) => void;
  readonly onAbrir?: (seleccion: string) => void;
}

export function GeneralesDelPresupuesto({ elegido, onElegir, onAbrir }: Props) {
  const consulta = useListarArtefactosApiV1ArtefactosGet();
  const lista = consulta.data ?? [];
  if (consulta.isError)
    return (
      <p className="text-sm" role="alert">
        No se pudieron cargar los demás artefactos.
      </p>
    );
  if (lista.length === 0) return null;
  return (
    <ul aria-label="Otros artefactos" style={{ listStyle: 'none', margin: '8px 0 0', padding: 0, display: 'grid', gap: 4 }}>
      {lista.map((a) => {
        const trazable = a.autorizacion.autorizado;
        const activo = elegido === a.id;
        return (
          <li key={a.id} data-testid="artefacto-general-en-presupuesto" data-clave={a.clave ?? ''}>
            <button
              type="button"
              className={activo ? 'chip is-active artefacto-en-lista' : 'chip artefacto-en-lista'}
              style={{ width: '100%', display: 'grid', textAlign: 'left', height: 'auto', borderRadius: 10, whiteSpace: 'normal' }}
              aria-pressed={activo}
              disabled={!trazable}
              aria-label={trazable ? `Trazar con el artefacto ${a.nombre}` : `El artefacto ${a.nombre} no se puede trazar todavía`}
              onClick={() => onElegir(a)}
            >
              <span>{a.nombre}</span>
              <span className="text-mute text-xs">
                {a.clave ?? 'Sin clave'} · {NOMBRE_DE_LA_FORMA[a.forma]} · v{a.autorizacion.se_traza_con_version ?? a.version}
              </span>
            </button>
            {!trazable && (
              <span className="text-xs" style={{ display: 'block' }}>
                {a.autorizacion.aviso}
              </span>
            )}
            {!trazable && onAbrir && (
              <button type="button" className="btn btn--ghost btn--sm" style={{ minHeight: 44 }} onClick={() => onAbrir(`${GENERAL}${a.id}`)}>
                Abrir el artefacto
              </button>
            )}
          </li>
        );
      })}
    </ul>
  );
}
