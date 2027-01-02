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
  QuitarArranquesFijosPeticion,
  SucesoraDeEdicionRespuesta,
} from '@/api/generado/modelo';
import { ErrorBanner } from '@/lib/ErrorBanner';
import { useClavesPorRecurso } from '@/lib/idempotencia';
import { Modal } from '@/lib/Modal';
import { CambioDeFechas, PorQueNoSeMueve } from './DependientesAfectadas';
import { lugarDe, type FilaGantt } from './filas';
import { PorMotivo } from './PorMotivo';
import { cuantasActividades } from './reglas';

/** A quiénes: `peticion` vacía es toda la obra. */
export interface AlcanceDeArranques {
  readonly titulo: string;
  readonly peticion: QuitarArranquesFijosPeticion;
}

interface Props {
  readonly obraId: string;
  readonly alcance: AlcanceDeArranques;
  readonly actividades: readonly FilaGantt[];
  readonly onCerrar: () => void;
  readonly onQuitados: (resultado: ArranquesQuitadosRespuesta) => void;
}

export function QuitarArranquesFijos({
  obraId,
  alcance,
  actividades,
  onCerrar,
  onQuitados,
}: Props) {
  const idempotente = useClavesPorRecurso();
  const previa = useQuery<ArranquesQuitadosRespuesta, ErrorApi>({
    queryKey: [`/api/v1/obras/${obraId}/programa/arranques-fijos/previa`, alcance.peticion],
    queryFn: ({ signal }) => calcular(obraId, alcance.peticion, undefined, signal),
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
        {previa.data && <Resultado r={previa.data} nombreDe={nombreDe} />}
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
            onClick={() => quitar.mutate({ obraId, data: alcance.peticion })}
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
}: {
  readonly r: ArranquesQuitadosRespuesta;
  readonly nombreDe: (actividadId: string) => string;
}) {
  const seMueven = r.afectadas.filter((s) => !s.motivo);
  const noSeMueven = r.afectadas.filter((s) => s.motivo);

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
      {r.conservan.length > 0 && (
        <section className="col gap-8" aria-label="Lo conservan">
          <h3 className="card__title">Lo conservan ({r.conservan.length})</h3>
          <PorMotivo de={r.conservan}>{(c) => nombreDe(c.actividad_id)}</PorMotivo>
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
