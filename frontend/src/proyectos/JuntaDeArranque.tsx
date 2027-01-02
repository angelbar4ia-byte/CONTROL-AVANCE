/**
 * La junta de arranque (D-537, §11.2 `POST /obras/{id}/iniciar`): la obra pasa de `pendiente`
 * a `iniciada` y su programa arranca ese día.
 *
 * Si no es el planeado, las actividades se recorren con la obra. Antes de declararla se ve
 * cuánto y cuáles conservan su fecha. Lo calcula el servidor (`/iniciar/previa`); aquí solo
 * se muestra.
 */

import { useQuery, useQueryClient } from '@tanstack/react-query';
import { useState } from 'react';

import type { ErrorApi } from '@/api/cliente';
import {
  previaDeLaJuntaDeArranqueApiV1ObrasObraIdIniciarPreviaPost as calcular,
  useIniciarObraApiV1ObrasObraIdIniciarPost as useIniciar,
} from '@/api/generado/obras/obras';
import { useArranqueDeLaObraApiV1ObrasObraIdArranqueGet as useArranque } from '@/api/generado/partes/partes';
import type {
  FechaConservadaRespuesta,
  ObraIniciadaRespuesta,
  ProgramaRecorridoRespuesta,
} from '@/api/generado/modelo';
import { ErrorBanner } from '@/lib/ErrorBanner';
import { fmtFecha } from '@/lib/formato';
import { useClavesPorRecurso } from '@/lib/idempotencia';
import { hoyISO } from '@/materiales/formulario';
import { PorMotivo } from '@/programacion/PorMotivo';
import { lugarDe } from '@/programacion/filas';
import { CampoTexto } from './Campos';
import { queLeHaceLaJunta } from './reglas';

/** Con esto se vuelve a calcular cuando cambia algo de la obra. */
export const claveDeLaPrevia = (obraId: string) => [`/api/v1/obras/${obraId}/iniciar/previa`];

export function JuntaDeArranque({
  obraId,
  onDeclarada,
}: {
  readonly obraId: string;
  readonly onDeclarada: (junta: ObraIniciadaRespuesta) => void;
}) {
  const [fecha, setFecha] = useState(() => hoyISO());
  // Al teclear el año, el campo pasa por 0002, 0020 y 0203.
  const completa = fecha >= '1000';
  // Requisito de la junta: ¿todo validado? Avisa; lo que impide es asignar (el candado).
  const arranque = useArranque(obraId);
  const previa = useQuery<ProgramaRecorridoRespuesta, ErrorApi>({
    queryKey: [...claveDeLaPrevia(obraId), fecha],
    queryFn: ({ signal }) => calcular(obraId, { fecha }, undefined, signal),
    enabled: completa,
    staleTime: 0,
    gcTime: 0,
    // Casi siempre falla por la fecha: que se vea de una vez.
    retry: false,
  });

  const consultas = useQueryClient();
  // Se da una sola vez; la clave de idempotencia es por (método, ruta), así que un doble
  // clic no la repite.
  const iniciar = useIniciar<ErrorApi>({
    mutation: {
      onSuccess: (junta) => {
        // Mueve las fechas de toda la obra: cada pantalla vuelve a pedir lo suyo al abrirse.
        void consultas.invalidateQueries({ refetchType: 'none' });
        onDeclarada(junta);
      },
    },
    ...useClavesPorRecurso(),
  });
  const error = iniciar.error ?? previa.error;

  return (
    <div className="card">
      <div className="card__header">
        <div>
          <h3 className="card__title">Junta de arranque</h3>
          <div className="card__sub">
            Marca la obra como iniciada. Su fecha es el arranque del programa: si no es el día
            planeado, las actividades se recorren con la obra (D-537).
          </div>
        </div>
      </div>
      <div className="card__body col gap-12">
        {arranque.data && (
          <div className="row gap-8" style={{ alignItems: 'center', flexWrap: 'wrap' }}>
            <span className={`badge badge--${arranque.data.todo_validado ? 'ok' : 'warn'}`}>
              {arranque.data.todo_validado
                ? 'Todo validado'
                : `Falta validar ${arranque.data.sin_autorizar.length} de ${arranque.data.total} partes`}
            </span>
            <span className="text-xs text-mute">
              Requisito de la junta. {arranque.data.candado_asignar
                ? 'El candado impide asignar lo no validado.'
                : 'Sin candado: avisa, no impide asignar.'}
            </span>
          </div>
        )}
        <CampoTexto
          id="junta-fecha"
          etiqueta="Fecha de la junta"
          valor={fecha}
          onCambio={(nueva) => {
            setFecha(nueva);
            iniciar.reset();
          }}
          tipo="date"
        />
        {error && <ErrorBanner mensaje={error.message} />}
        {previa.isFetching ? (
          <div className="text-sm text-mute" role="status">
            Calculando qué se mueve…
          </div>
        ) : (
          completa && previa.data && <LoQueSeRecorre r={previa.data} />
        )}
        <div className="row">
          <button
            type="button"
            className="btn btn--accent"
            disabled={!completa || previa.isFetching || iniciar.isPending}
            onClick={() => iniciar.mutate({ obraId, data: { fecha } })}
          >
            {iniciar.isPending ? 'Declarando…' : 'Declarar junta de arranque'}
          </button>
        </div>
      </div>
    </div>
  );
}

/** Lo que dejó la junta: la tarjeta ya no está y aquí se sabe qué falta reprogramar. */
export function JuntaDeclarada({ junta }: { readonly junta: ObraIniciadaRespuesta }) {
  return (
    <section className="card" aria-label="El programa arranca con la obra">
      <div className="card__header">
        <div>
          <h3 className="card__title">El programa arranca con la obra</h3>
          <div className="card__sub">Cada cambio quedó en la bitácora del programa.</div>
        </div>
      </div>
      <div className="card__body col gap-12">
        <LoQueSeRecorre r={junta.programa} declarada />
      </div>
    </section>
  );
}

function LoQueSeRecorre({
  r,
  declarada = false,
}: {
  readonly r: ProgramaRecorridoRespuesta;
  readonly declarada?: boolean;
}) {
  const antes = r.conservan.filter((c) => c.antes_de_la_junta).length;
  return (
    <>
      <div className="text-sm">{queLeHaceLaJunta(r, declarada)}</div>
      {r.conservan.length > 0 && (
        <section className="col gap-8" aria-label="Conservan su fecha">
          <div className="row gap-8" style={{ alignItems: 'center', flexWrap: 'wrap' }}>
            <strong className="text-sm">Conservan su fecha ({r.conservan.length})</strong>
            {antes > 0 && <span className="badge badge--warn">{antes} antes de la junta</span>}
          </div>
          <PorMotivo de={r.conservan}>{(c) => <Conservada de={c} />}</PorMotivo>
          {r.esperan > 0 && (
            <div className="text-sm text-mute">
              Las que van detrás de ellas ({r.esperan}) se recorren cuando esas se reprogramen.
            </div>
          )}
        </section>
      )}
    </>
  );
}

function Conservada({ de: c }: { readonly de: FechaConservadaRespuesta }) {
  const lugar = lugarDe({ nivel: c.nivel_descripcion, etapa: c.etapa_descripcion });
  // La que solo tiene capturado su término se reconoce por él.
  const [que, queda, tocaria] =
    c.fecha_inicio === null
      ? ['Término', c.fecha_termino, c.termino_con_la_obra]
      : ['Inicio', c.fecha_inicio, c.inicio_con_la_obra];
  return (
    <>
      {[c.descripcion ?? 'Sin descripción', lugar].filter(Boolean).join(' · ')}
      {c.contratista && <div className="text-mute">{c.contratista}</div>}
      <div>
        <span className="mono tnum">
          {que} {fmtFecha(queda)}
        </span>
        ; le tocaría el <span className="mono tnum">{fmtFecha(tocaria)}</span>
        {c.antes_de_la_junta && (
          <>
            {' '}
            <span className="badge badge--warn">Antes de la junta</span>
          </>
        )}
      </div>
    </>
  );
}
