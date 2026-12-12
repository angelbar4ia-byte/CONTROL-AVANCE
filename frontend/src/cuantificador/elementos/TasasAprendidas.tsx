/**
 * Paramétrico, papel 2: las tasas y ensambles aprendidos. Es solo lectura: reutiliza el catálogo de ensambles
 * (`GET /ensambles`), donde cada ensamble publica la tasa que aprendió de su cohorte y su dispersión. Armar o generar
 * un ensamble sigue en la pantalla de Ensambles; aquí no se calcula ni se escribe nada.
 */

import { useListarEnsamblesApiV1EnsamblesGet } from '@/api/generado/ensambles/ensambles';
import type { EnsambleRespuesta } from '@/api/generado/modelo';
import type { ErrorApi } from '@/api/cliente';
import { puedeConsultarEnsambles, tasaPublicada } from '@/ensambles/reglas';
import { fmtMXN, fmtNum } from '@/lib/formato';
import type { Rol } from '@/shell/navegacion';

interface Props {
  readonly rol?: string | null;
}

export function TasasAprendidas({ rol }: Props) {
  const puedeVer = rol != null && puedeConsultarEnsambles(rol as Rol);
  const consulta = useListarEnsamblesApiV1EnsamblesGet<EnsambleRespuesta[], ErrorApi>({}, { query: { enabled: puedeVer } });
  const ensambles = (consulta.data ?? []).filter((e) => e.estatus === 'activo' || e.estatus === undefined);

  return (
    <section data-testid="parametrico-tasas" aria-labelledby="parametrico-tasas-titulo">
      <h3 id="parametrico-tasas-titulo">Tasas y ensambles aprendidos</h3>
      <p className="text-mute text-sm">
        Lo que los ensambles aprendieron de las obras ya construidas: la tasa publicada por unidad del concepto divisor y qué tanto varía entre obras.
        Solo se lee; los ensambles se arman y se generan desde Ensambles.
      </p>
      {!puedeVer ? (
        <p className="text-mute text-sm" data-testid="parametrico-tasas-sin-permiso">
          Las tasas aprendidas las consultan Control de obra y Super intendente.
        </p>
      ) : consulta.isLoading ? (
        <p className="text-mute text-sm">Cargando ensambles…</p>
      ) : ensambles.length === 0 ? (
        <p className="text-mute text-sm" data-testid="parametrico-tasas-vacio">
          Todavía no hay ensambles aprendidos.
        </p>
      ) : (
        <table className="tabla">
          <thead>
            <tr>
              <th>Clave</th>
              <th>Ensamble</th>
              <th>Divisor</th>
              <th>Tasa</th>
              <th>Dispersión</th>
            </tr>
          </thead>
          <tbody>
            {ensambles.map((e) => (
              <tr key={e.id} data-testid="parametrico-tasa">
                <td className="is-key mono">{e.clave}</td>
                <td>{e.nombre}</td>
                <td className="text-mute text-sm">{e.divisor_nombre ?? '—'}</td>
                <td className="is-num">{tasaPublicada(e.tasa, e.dispersion) ? fmtMXN(e.tasa) : '—'}</td>
                <td className="is-num">{tasaPublicada(e.tasa, e.dispersion) ? `${fmtNum(e.dispersion)}%` : '—'}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </section>
  );
}
