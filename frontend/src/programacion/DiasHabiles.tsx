/** Los siete días de la semana en una sola pieza: encendidos los que se trabajan. */

import { SEMANA_NATURAL, inicialDeDia, nombreDeDia } from './calendario';

export function DiasHabiles({ dias, onAlternar }: { readonly dias: readonly number[]; readonly onAlternar: (dia: number) => void }) {
  return (
    <span className="barra-prog__dias" role="group" aria-label="Días hábiles">
      {SEMANA_NATURAL.map((dia) => {
        const habil = dias.includes(dia);
        return (
          <button
            key={dia}
            type="button"
            className={`barra-prog__dia${habil ? ' is-habil' : ''}`}
            aria-pressed={habil}
            aria-label={nombreDeDia(dia)}
            title={`${nombreDeDia(dia)}: ${habil ? 'se trabaja' : 'no se trabaja'}`}
            onClick={() => onAlternar(dia)}
          >
            {inicialDeDia(dia)}
          </button>
        );
      })}
    </span>
  );
}
