/**
 * Quitar el arranque fijo a toda la obra o a un frente de una sola vez
 * (§11.2 `POST /obras/{id}/programa/arranques-fijos/quitar`).
 *
 * Antes de confirmar se ve a cuántas se les quita, cuáles cambian de fecha y cuáles lo
 * conservan. Lo calcula el servidor (`/previa`); aquí solo se muestra.
 */

import { useQuery } from '@tanstack/react-query';
import { useMemo, type ReactNode } from 'react';

import type { ErrorApi } from '@/api/cliente';
import {
  previaDeQuitarArranquesFijosApiV1ObrasObraIdProgramaArranquesFijosPreviaPost as calcular,
  useQuitarArranquesFijosDelProgramaApiV1ObrasObraIdProgramaArranquesFijosQuitarPost as useQuitar,
} from '@/api/generado/programacion/programacion';
import type {
  ArranquesQuitadosRespuesta,
  ObraRespuesta,
  QuitarArranquesFijosPeticion,
  SucesoraDeEdicionRespuesta,
} from '@/api/generado/modelo';
import { ErrorBanner } from '@/lib/ErrorBanner';
import { useClavesPorRecurso } from '@/lib/idempotencia';
import { Modal } from '@/lib/Modal';
import { CambioDeFechas, PorQueNoSeMueve } from './DependientesAfectadas';
import { lugarDe, type FilaGantt } from './filas';
import { cuantasActividades } from './reglas';

/** A quiénes: `peticion` vacía es toda la obra. */
export interface AlcanceDeArranques {
  readonly titulo: string;
  readonly peticion: QuitarArranquesFijosPeticion;
}

interface Props {
  readonly obra: Pick<ObraRespuesta, 'id' | 'estatus' | 'fecha_inicio'>;
  readonly alcance: AlcanceDeArranques;
  readonly actividades: readonly FilaGantt[];
  readonly onCerrar: () => void;
  readonly onQuitados: (resultado: ArranquesQuitadosRespuesta) => void;
}

const LO_CONSERVAN: Record<string, { readonly titulo: string; readonly explica?: string }> = {
  asignada: {
    titulo: 'Asignadas a un contratista',
    explica: 'Sus fechas cambian con una reprogramación.',
  },
  iniciada: { titulo: 'Ya empezaron' },
  sin_fecha_de_arranque: {
    titulo: 'La obra no tiene fecha de arranque',
    explica:
      'Sin arranque fijo se irían antes de su día. La fecha se pone al declarar la junta de arranque.',
  },
};

export function QuitarArranquesFijos({ obra, alcance, actividades, onCerrar, onQuitados }: Props) {
  const idempotente = useClavesPorRecurso();
  const previa = useQuery<ArranquesQuitadosRespuesta, ErrorApi>({
    queryKey: [`/api/v1/obras/${obra.id}/programa/arranques-fijos/previa`, alcance.peticion],
    queryFn: ({ signal }) => calcular(obra.id, alcance.peticion, undefined, signal),
    // El programa pudo cambiar desde la última vez que se abrió.
    staleTime: 0,
    gcTime: 0,
  });
  const quitar = useQuitar<ErrorApi>({ mutation: { onSuccess: onQuitados }, ...idempotente });

  const nombres = useMemo(
    () =>
      new Map(
        actividades.map((fila) => [
          fila.actividadId,
          [fila.descripcion, lugarDe(fila)].filter(Boolean).join(' · '),
        ]),
      ),
    [actividades],
  );
  const nombreDe = (id: string) => nombres.get(id) ?? id;

  const error = previa.error ?? quitar.error;
  const nSueltas = previa.data?.sueltas.length ?? 0;

  return (
    <Modal titulo={`Quitar arranque fijo · ${alcance.titulo}`} onCerrar={onCerrar}>
      <div className="sheet__body col gap-16">
        {error && <ErrorBanner mensaje={error.message} />}
        {previa.isLoading && (
          <div className="text-sm text-mute" role="status">
            Calculando qué se mueve…
          </div>
        )}
        {previa.data && (
          <Resultado r={previa.data} nombreDe={nombreDe}>
            {nSueltas > 0 && obra.estatus === 'pendiente' && obra.fecha_inicio !== null && (
              <div className="text-sm" role="note">
                <span className="badge badge--warn">La obra no ha arrancado</span> Si la junta de
                arranque se declara otro día, las que conservan su día ya no se recorren con la
                obra. Si esa fecha puede cambiar, hazlo después de la junta.
              </div>
            )}
          </Resultado>
        )}
      </div>
      <div className="sheet__footer">
        <button type="button" className="btn btn--ghost" onClick={onCerrar}>
          {previa.data && nSueltas === 0 ? 'Cerrar' : 'Cancelar'}
        </button>
        {nSueltas > 0 && (
          <button
            type="button"
            className="btn btn--accent"
            disabled={quitar.isPending}
            onClick={() => quitar.mutate({ obraId: obra.id, data: alcance.peticion })}
          >
            {quitar.isPending ? 'Quitando…' : `Quitar a ${cuantasActividades(nSueltas)}`}
          </button>
        )}
      </div>
    </Modal>
  );
}

function Resultado({
  r,
  nombreDe,
  children,
}: {
  readonly r: ArranquesQuitadosRespuesta;
  readonly nombreDe: (actividadId: string) => string;
  /** Lo que hay que saber antes de la lista. */
  readonly children?: ReactNode;
}) {
  const seMueven = r.afectadas.filter((s) => !s.motivo);
  const noSeMueven = r.afectadas.filter((s) => s.motivo);
  const porMotivo = new Map<string, string[]>();
  for (const { motivo, actividad_id } of r.conservan)
    porMotivo.set(motivo, [...(porMotivo.get(motivo) ?? []), actividad_id]);

  return (
    <>
      {r.sueltas.length > 0 ? (
        <div className="text-sm">
          Se le quita a <strong>{cuantasActividades(r.sueltas.length)}</strong>. Cada una conserva
          su día y solo se recorre si una predecesora termina después.
        </div>
      ) : (
        <div className="text-sm">
          {r.conservan.length > 0
            ? 'Por ahora no se le puede quitar a ninguna.'
            : 'Ya ninguna tiene arranque fijo.'}
        </div>
      )}
      {children}
      {porMotivo.size > 0 && (
        <section className="col gap-8" aria-label="Lo conservan">
          <h3 className="card__title">Lo conservan ({r.conservan.length})</h3>
          {[...porMotivo].map(([motivo, ids]) => (
            <details key={motivo} className="text-sm">
              <summary style={{ cursor: 'pointer' }}>
                {LO_CONSERVAN[motivo]?.titulo ?? motivo} ({ids.length}).{' '}
                <span className="text-mute">{LO_CONSERVAN[motivo]?.explica}</span>
              </summary>
              <ul style={{ margin: '4px 0 0', paddingLeft: 20 }}>
                {ids.map((id) => (
                  <li key={id}>{nombreDe(id)}</li>
                ))}
              </ul>
            </details>
          ))}
        </section>
      )}
      {noSeMueven.length > 0 && (
        <Lista titulo="No se mueven, aunque el cambio las empuja" de={noSeMueven} nombreDe={nombreDe}>
          {(s) => <PorQueNoSeMueve sucesora={s} />}
        </Lista>
      )}
      {seMueven.length > 0 ? (
        <Lista titulo="Cambian de fecha" de={seMueven} nombreDe={nombreDe}>
          {(s) => <CambioDeFechas de={s} />}
        </Lista>
      ) : (
        r.sueltas.length > 0 && <div className="text-sm">Ninguna cambia de fecha.</div>
      )}
    </>
  );
}

function Lista({
  titulo,
  de,
  nombreDe,
  children,
}: {
  readonly titulo: string;
  readonly de: readonly SucesoraDeEdicionRespuesta[];
  readonly nombreDe: (actividadId: string) => string;
  readonly children: (s: SucesoraDeEdicionRespuesta) => ReactNode;
}) {
  return (
    <section className="col gap-8" aria-label={titulo}>
      <h3 className="card__title">
        {titulo} ({de.length})
      </h3>
      {de.map((s) => (
        <div key={s.actividad_id} className="col gap-4">
          <strong className="text-sm">{nombreDe(s.actividad_id)}</strong>
          {children(s)}
        </div>
      ))}
    </section>
  );
}
