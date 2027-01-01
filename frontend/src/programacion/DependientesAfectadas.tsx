/**
 * Lo que se mueve al guardar una fecha, una duración, unos vínculos o sin su arranque fijo:
 * las actividades que dependen de ella (0218) y, en los dos últimos casos, también ella.
 *
 * Se enseña **antes** de guardar porque ahí se decide: cada una se recorre, o se refuerza
 * con más cuadrillas para que termine cuando ya estaba programada. Las fechas las calcula
 * el servidor (`/programacion/previa`); aquí solo se muestran.
 */

import { useState, type ReactNode } from 'react';

import type { SucesoraDeEdicionRespuesta } from '@/api/generado/modelo';
import { fmtFecha } from '@/lib/formato';
import { porqueNoSeMovio } from '@/reprogramaciones/reglas';

interface Props {
  readonly afectadas: readonly SucesoraDeEdicionRespuesta[];
  /** La que se está editando: sale en la lista si sus predecesoras la mueven o la moverían. */
  readonly editadaId: string;
  readonly nombreDe: (actividadId: string) => string;
  /** Reforzar cambia la duración: es de Control de obra y Supervisor. */
  readonly puedeReforzar: boolean;
  readonly ocupado: boolean;
  /** Cuadrillas nuevas de una actividad; `null` = que se recorra. */
  readonly onReforzar: (actividadId: string, cuadrillas: number | null) => void;
  readonly reforzadas: Readonly<Record<string, number>>;
  readonly onConfirmar: () => void;
  readonly onCancelar: () => void;
}

export function DependientesAfectadas({
  afectadas,
  editadaId,
  nombreDe,
  puedeReforzar,
  ocupado,
  onReforzar,
  reforzadas,
  onConfirmar,
  onCancelar,
}: Props) {
  const seMueven = afectadas.filter((s) => !s.motivo).length;
  const esEsta = (s: SucesoraDeEdicionRespuesta) => s.actividad_id === editadaId;
  const comoSeLlama = (s: SucesoraDeEdicionRespuesta) =>
    esEsta(s) ? 'Esta actividad' : nombreDe(s.actividad_id);
  // Sin arranque fijo, sus predecesoras solo la atrasan: no sirve de nada para adelantarla.
  const laDetieneSuArranque = (s: SucesoraDeEdicionRespuesta) =>
    s.motivo === 'arranque_fijo' && s.inicio_nuevo > s.inicio_anterior;
  return (
    <section className="card" aria-label="Lo que mueve este cambio">
      <div className="card__header">
        <div>
          <h3 className="card__title">
            {seMueven > 0
              ? `Este cambio mueve ${seMueven} actividad(es)`
              : afectadas.some(esEsta)
                ? 'Este cambio no mueve ninguna actividad'
                : 'Este cambio no mueve a las que dependen'}
          </h3>
          <div className="card__sub">{queLesPasa(seMueven, puedeReforzar)}</div>
        </div>
      </div>
      <div className="card__body col gap-12">
        {afectadas.map((s) => (
          <div key={s.actividad_id} data-testid="dependiente" className="col gap-4">
            <strong className="text-sm">{comoSeLlama(s)}</strong>
            {s.motivo ? (
              <PorQueNoSeMueve sucesora={s}>
                {esEsta(s) &&
                  ` Si debe moverse, vuelve y ${
                    laDetieneSuArranque(s) ? 'quítale el arranque fijo' : 'captura su fecha'
                  }.`}
              </PorQueNoSeMueve>
            ) : (
              <>
                <CambioDeFechas de={s} />
                {puedeReforzar && (!esEsta(s) || leSirveReforzarse(s, reforzadas)) && (
                  <Refuerzo
                    key={reforzadas[s.actividad_id] ?? 'sin'}
                    nombre={comoSeLlama(s)}
                    sucesora={s}
                    puestas={reforzadas[s.actividad_id] ?? null}
                    ocupado={ocupado}
                    onCambio={(n) => onReforzar(s.actividad_id, n)}
                  />
                )}
              </>
            )}
          </div>
        ))}
        {puedeReforzar && afectadas.some((s) => !esEsta(s) && laDetieneSuArranque(s)) && (
          <span className="field__hint">
            Las de arranque fijo se mueven con sus predecesoras si se lo quitas desde su panel, o a
            varias de una vez desde el programa.
          </span>
        )}
        <div className="row gap-8">
          <button
            type="button"
            className="btn btn--primary"
            disabled={ocupado}
            onClick={onConfirmar}
          >
            {ocupado ? 'Calculando…' : 'Confirmar y guardar'}
          </button>
          <button type="button" className="btn" disabled={ocupado} onClick={onCancelar}>
            Volver
          </button>
        </div>
      </div>
    </section>
  );
}

export function CambioDeFechas({ de: s }: { readonly de: SucesoraDeEdicionRespuesta }) {
  // En un teléfono no caben las dos en un renglón: que no se parta una fecha.
  const entera = { whiteSpace: 'nowrap' } as const;
  return (
    <span className="text-sm mono tnum">
      <span style={entera}>
        Inicio {fmtFecha(s.inicio_anterior)} → {fmtFecha(s.inicio_nuevo)}
      </span>
      {' · '}
      <span style={entera}>
        Término{' '}
        {s.termino_anterior === s.termino_nuevo
          ? `${fmtFecha(s.termino_nuevo)} (igual)`
          : `${fmtFecha(s.termino_anterior)} → ${fmtFecha(s.termino_nuevo)}`}
      </span>
    </span>
  );
}

export function PorQueNoSeMueve({
  sucesora: s,
  children,
}: {
  readonly sucesora: SucesoraDeEdicionRespuesta;
  /** Qué hacer si debe moverse. */
  readonly children?: ReactNode;
}) {
  return (
    <span className="text-sm">
      <span className="badge badge--warn">No se mueve</span> {porqueNoSeMovio(s.motivo ?? '')};{' '}
      {s.inicio_nuevo < s.inicio_anterior ? 'ahora podría empezar el' : 'el cambio la empujaría al'}{' '}
      {fmtFecha(s.inicio_nuevo)}.{children}
    </span>
  );
}

/** La que se edita también tiene sus cuadrillas en el formulario: aquí, solo si alcanza. */
function leSirveReforzarse(
  s: SucesoraDeEdicionRespuesta,
  reforzadas: Readonly<Record<string, number>>,
): boolean {
  return s.cuadrillas_sugeridas != null || s.actividad_id in reforzadas;
}

function queLesPasa(seMueven: number, puedeReforzar: boolean): string {
  if (seMueven === 0) return 'No se recorren solas: abajo dice por qué.';
  return puedeReforzar
    ? 'Se recorren, salvo las que refuerces con más cuadrillas: duran menos y, si alcanza, terminan en su fecha.'
    : 'Se recorren al guardar. Si conviene reforzarlas con más cuadrillas, eso lo captura Control de obra o el supervisor.';
}

function Refuerzo({
  nombre,
  sucesora,
  puestas,
  ocupado,
  onCambio,
}: {
  readonly nombre: string;
  readonly sucesora: SucesoraDeEdicionRespuesta;
  readonly puestas: number | null;
  readonly ocupado: boolean;
  readonly onCambio: (cuadrillas: number | null) => void;
}) {
  const sugeridas = sucesora.cuadrillas_sugeridas ?? null;
  const minimo = puestas === null ? sucesora.cuadrillas + 1 : 2;
  const [valor, setValor] = useState(String(puestas ?? sugeridas ?? minimo));
  const cuadrillas = Math.trunc(Number(valor));
  return (
    <div className="row gap-4" style={{ flexWrap: 'wrap', alignItems: 'center' }}>
      <input
        className="input input--mono"
        type="number"
        min={minimo}
        max={50}
        style={{ width: 64 }}
        aria-label={`Cuadrillas para ${nombre}`}
        value={valor}
        onChange={(e) => setValor(e.target.value)}
      />
      <button
        type="button"
        className="btn btn--sm"
        disabled={ocupado || cuadrillas < minimo || cuadrillas > 50 || cuadrillas === puestas}
        onClick={() => onCambio(cuadrillas)}
      >
        Reforzar
      </button>
      {puestas !== null && (
        <button
          type="button"
          className="btn btn--ghost btn--sm"
          disabled={ocupado}
          onClick={() => onCambio(null)}
        >
          Mejor recorrerla
        </button>
      )}
      <span className="field__hint">
        {puestas !== null
          ? `Reforzada a ${puestas} cuadrillas.`
          : sugeridas !== null
            ? `Tiene ${sucesora.cuadrillas}; con ${sugeridas} termina en su fecha.`
            : (sucesora.termino_nuevo ?? '') > (sucesora.termino_anterior ?? '')
              ? `Tiene ${sucesora.cuadrillas}. Reforzarla no alcanza para absorber todo el atraso.`
              : `Tiene ${sucesora.cuadrillas}.`}
      </span>
    </div>
  );
}
