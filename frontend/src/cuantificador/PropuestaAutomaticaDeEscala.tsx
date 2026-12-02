/**
 * Propuesta automática de escala: al abrir un plano PDF SIN escala se lee el texto de su hoja y, si dice una escala,
 * se muestra en el aviso del gate («Escala propuesta: 1:50 · Aceptar / Rechazar»). Solo propone: una escala mal leída
 * falsea todas las cantidades, así que nada se aplica sin que una persona acepte. Aceptar usa el mismo camino que
 * calibrar (`PUT /planos/{id}/escala`, que recalcula; el padre sincroniza las tomas). Si no hay propuesta (imagen, PDF
 * sin texto o sin escala escrita) no se pinta nada y el aviso queda como siempre. El servidor decide quién puede calibrar.
 */

import { useEffect, useState } from 'react';

import type { ErrorApi } from '@/api/cliente';
import { useCalibrarEscalaApiV1PlanosPlanoIdEscalaPut } from '@/api/generado/cuantificacion/cuantificacion';
import type { EscalaRespuesta } from '@/api/generado/modelo';
import { fmtNum } from '@/lib/formato';
import {
  candidatosDeEscala,
  coberturaDeLaHoja,
  confianzaDeLaPropuesta,
  cuerpoDeEscalaDeHoja,
  metrosPorUnidad,
  type CandidatoDeEscala,
} from './escalaAuto';
import { ESCALA_PDF, textoDeLaHoja } from './pdf';

interface Props {
  readonly planoId: string;
  /** La URL firmada del PDF del plano. */
  readonly urlDelPdf: string;
  readonly onAplicada: (respuesta: EscalaRespuesta) => void;
}

const clave = (planoId: string) => `escala-propuesta-rechazada:${planoId}`;

function rechazadaAntes(planoId: string): boolean {
  try {
    return window.sessionStorage.getItem(clave(planoId)) === '1';
  } catch {
    return false;
  }
}

export function PropuestaAutomaticaDeEscala({ planoId, urlDelPdf, onAplicada }: Props) {
  const [hoja, setHoja] = useState<{ candidatos: CandidatoDeEscala[]; anchoPt: number; altoPt: number } | null>(null);
  const [rechazada, setRechazada] = useState(() => rechazadaAntes(planoId));
  const [error, setError] = useState<string | null>(null);
  const calibrar = useCalibrarEscalaApiV1PlanosPlanoIdEscalaPut<ErrorApi>();

  useEffect(() => {
    setRechazada(rechazadaAntes(planoId));
    setHoja(null);
    setError(null);
    let vigente = true;
    textoDeLaHoja(urlDelPdf).then(
      (r) => vigente && setHoja({ candidatos: candidatosDeEscala(r.textos), anchoPt: r.anchoPt, altoPt: r.altoPt }),
      () => undefined, // sin lectura no hay propuesta: el aviso sigue como siempre
    );
    return () => {
      vigente = false;
    };
  }, [planoId, urlDelPdf]);

  const propuesta = hoja?.candidatos[0];
  const confianza = hoja ? confianzaDeLaPropuesta(hoja.candidatos) : null;
  if (!hoja || !propuesta || !confianza || rechazada) return null;

  const cobertura = coberturaDeLaHoja(hoja.anchoPt, hoja.altoPt, propuesta.denominador);

  async function aceptar() {
    if (!propuesta) return;
    setError(null);
    try {
      onAplicada(await calibrar.mutateAsync({ planoId, data: cuerpoDeEscalaDeHoja(propuesta.denominador, ESCALA_PDF) }));
    } catch (err) {
      setError(err instanceof Error ? err.message : 'No se pudo aplicar la escala.');
    }
  }

  function rechazar() {
    setRechazada(true);
    try {
      window.sessionStorage.setItem(clave(planoId), '1');
    } catch {
      /* sin almacenamiento: se recuerda solo mientras el aviso esté abierto */
    }
  }

  return (
    <div className="badge badge--outline row" role="group" aria-label="Escala propuesta" data-testid="propuesta-de-escala" style={{ gap: 8, alignItems: 'center', flexWrap: 'wrap' }}>
      <span>
        <strong data-testid="propuesta-de-escala-valor">Escala propuesta: 1:{propuesta.denominador}</strong> (leída de la hoja: «{propuesta.texto}») ·{' '}
        <span data-testid="propuesta-de-escala-confianza" data-nivel={confianza.nivel}>
          confianza {confianza.nivel}: {confianza.motivo}
        </span>
        . 1 unidad de plano = {metrosPorUnidad(propuesta.denominador, ESCALA_PDF).toPrecision(4)} m; la hoja cubriría {fmtNum(cobertura.ancho)} × {fmtNum(cobertura.alto)} m: si no es razonable, rechaza y calibra a mano.
        Es solo una propuesta: no se aplica hasta que la aceptes.
      </span>
      <button type="button" className="btn btn--sm btn--primary" data-testid="aceptar-escala-propuesta" disabled={calibrar.isPending} onClick={() => void aceptar()}>
        {calibrar.isPending ? 'Aplicando…' : 'Aceptar'}
      </button>
      <button type="button" className="btn btn--sm" data-testid="rechazar-escala-propuesta" disabled={calibrar.isPending} onClick={rechazar}>
        Rechazar
      </button>
      {error && <span role="alert">{error}</span>}
    </div>
  );
}
