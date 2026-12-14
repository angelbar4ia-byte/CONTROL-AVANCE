/**
 * El listado de artefactos de la pestaña «Presupuesto» (panel derecho): clave, descripción, unidad y familia, con el mismo patrón
 * del listado de elementos. Elegir uno lo deja como el artefacto activo («Trazando con»); el trazo con nivel y cantidades por
 * artefacto es la vía 4 (otra fase). Hoy una plantilla de muro aún no tiene clave, unidad ni familia propias: se muestra «—».
 */

import {
  useCatalogoDelArtefactoApiV1MuroArtefactoCatalogoGet,
  useListarPlantillasApiV1MuroPlantillasGet,
} from '@/api/generado/artefacto-de-muros/artefacto-de-muros';

import { descriptorDelArtefacto, estadoDelArtefacto } from '../elementos/nombreDelArtefacto';

interface Props {
  readonly elegida: string | null;
  readonly onElegir: (plantillaId: string) => void;
}

export function ArtefactosDelPresupuesto({ elegida, onElegir }: Props) {
  const consulta = useListarPlantillasApiV1MuroPlantillasGet();
  const catalogo = useCatalogoDelArtefactoApiV1MuroArtefactoCatalogoGet();
  if (consulta.isLoading) return <p className="text-mute text-sm">Cargando los artefactos…</p>;
  if (consulta.isError)
    return (
      <p className="text-sm" role="alert">
        No se pudieron cargar los artefactos.
      </p>
    );
  const plantillas = consulta.data ?? [];
  if (plantillas.length === 0) return <p className="text-mute text-sm">Aún no hay artefactos.</p>;
  return (
    <table className="tabla-artefactos" aria-label="Artefactos" data-testid="listado-de-artefactos">
      <thead>
        <tr>
          <th scope="col">Clave</th>
          <th scope="col">Descripción</th>
          <th scope="col">Unidad</th>
          <th scope="col">Familia</th>
        </tr>
      </thead>
      <tbody>
        {plantillas.map((p) => (
          <tr key={p.id} className={elegida === p.id ? 'is-active' : undefined}>
            <td className="text-mute">—</td>
            <td>
              <button
                type="button"
                className="btn btn--ghost btn--sm"
                style={{ display: 'block', width: '100%', minWidth: 0, textAlign: 'left', height: 'auto', padding: 0, whiteSpace: 'normal' }}
                aria-pressed={elegida === p.id}
                aria-label={`Trazar con el artefacto ${p.nombre} v${p.version}`}
                onClick={() => onElegir(p.id)}
              >
                {p.nombre}
                <span style={{ display: 'flex', flexWrap: 'wrap', gap: 4, alignItems: 'center', marginTop: 2 }}>
                  <span className="text-mute text-xs">v{p.version}</span>
                  <span className={p.validacion === 'validada' ? 'badge badge--ok' : 'badge badge--warn'}>{estadoDelArtefacto(p)}</span>
                </span>
              </button>
            </td>
            <td className="text-mute">—</td>
            <td className="text-xs">{descriptorDelArtefacto(p, (c) => catalogo.data?.materiales.find((m) => m.clave === c)?.nombre)}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}
