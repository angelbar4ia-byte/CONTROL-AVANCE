/**
 * El área de trabajo de la pestaña «Paramétrico» en sus tres papeles: (1) los drivers de la obra (global, por obra o mixto) y la semilla del muro
 * confinado, (2) las tasas y ensambles aprendidos (lectura) y (3) el crecimiento por espacios (aún solo el lugar). El concepto vive en el elemento: ya no se cambia por obra desde aquí. Todo lo calcula y valida el servidor.
 */

import { CrecimientoPorEspacios } from './CrecimientoPorEspacios';
import { SemillaDeConfinado } from './SemillaDeConfinado';
import { TablaDeDrivers } from './TablaDeDrivers';
import { TasasAprendidas } from './TasasAprendidas';

interface Props {
  readonly obraId: string;
  readonly obraClave?: string | null;
  readonly rol?: string | null;
}

/** Q3: Costos y Control de obra editan (proponen) los drivers; el servidor lo vuelve a exigir. */
export const puedeEditarElParametrico = (rol: string | null | undefined) => rol === 'costos' || rol === 'control_obra';

/** F3: solo Control de obra autoriza un cambio de driver. */
export const puedeAutorizarDrivers = (rol: string | null | undefined) => rol === 'control_obra';

export function PantallaParametrica({ obraId, obraClave, rol }: Props) {
  const puedeEditar = puedeEditarElParametrico(rol);
  return (
    <section className="pantalla-elementos" role="region" id="area-parametrico" aria-label="Paramétrico">
      <div className="pantalla-elementos__tarjeta">
        <div className="mct mct--ancha">
          <header className="mct__cabecera">
            <div>
              <h2 className="mct__titulo">Paramétrico</h2>
              <p className="text-mute text-sm">
                Tres papeles: los drivers de la obra, las tasas que los ensambles aprendieron y, más adelante, el crecimiento por espacios. El concepto de cada elemento y de cada cadena vive en el propio elemento; el Paramétrico no lo cambia
                por obra.
              </p>
            </div>
          </header>
          {obraId === '' ? (
            <div className="empty">
              <div className="empty-title">Elige una obra</div>
            </div>
          ) : (
            <>
              <TablaDeDrivers obraId={obraId} obraClave={obraClave} puedeEditar={puedeEditar} puedeAutorizar={puedeAutorizarDrivers(rol)} />
              <SemillaDeConfinado puedeEditar={puedeEditar} />
              <TasasAprendidas rol={rol} />
              <CrecimientoPorEspacios />
            </>
          )}
        </div>
      </div>
    </section>
  );
}
