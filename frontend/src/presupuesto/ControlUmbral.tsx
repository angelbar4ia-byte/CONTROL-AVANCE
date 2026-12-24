/** Desde qué porcentaje se marca una desviación (§3.6). Vale para toda la organización. */

import { useMutation } from '@tanstack/react-query';
import { useState } from 'react';

import type { ErrorApi } from '@/api/cliente';
import type { UmbralRespuesta } from '@/api/generado/modelo';
import {
  fijarUmbralDeDesviacionApiV1ConfiguracionUmbralDeDesviacionPut,
  useVerUmbralDeDesviacionApiV1ConfiguracionUmbralDeDesviacionGet,
} from '@/api/generado/presupuesto/presupuesto';
import { ErrorBanner } from '@/lib/ErrorBanner';

interface Props {
  readonly editable: boolean;
  readonly onCambiado: () => void;
}

export function ControlUmbral({ editable, onCambiado }: Props) {
  const [borrador, setBorrador] = useState<string | null>(null);
  const consulta = useVerUmbralDeDesviacionApiV1ConfiguracionUmbralDeDesviacionGet<UmbralRespuesta, ErrorApi>();
  const guardar = useMutation<UmbralRespuesta, ErrorApi, string>({
    mutationFn: (valor) =>
      fijarUmbralDeDesviacionApiV1ConfiguracionUmbralDeDesviacionPut({ umbral_pct: valor }),
    onSuccess: () => {
      setBorrador(null);
      onCambiado();
    },
  });

  if (!consulta.data) return null;
  const actual = String(Number(consulta.data.umbral_pct));
  if (!editable) {
    return <span className="text-sm text-mute">Se marca desde ±{actual} %</span>;
  }

  const valor = borrador ?? actual;
  const valido = valor !== '' && Number(valor) >= 0 && Number(valor) <= 100;
  return (
    <form
      className="row gap-4"
      style={{ alignItems: 'center' }}
      onSubmit={(e) => {
        e.preventDefault();
        if (valido) guardar.mutate(valor);
      }}
    >
      <label className="row gap-4 text-sm" style={{ alignItems: 'center' }}>
        Se marca desde ±
        <input
          type="number"
          className="input"
          style={{ width: 72 }}
          min={0}
          max={100}
          step={0.01}
          aria-label="Umbral de desviación en porcentaje"
          title="Vale para toda la organización"
          value={valor}
          onChange={(e) => setBorrador(e.target.value)}
        />
        %
      </label>
      {borrador !== null && Number(borrador) !== Number(actual) && (
        <button type="submit" className="btn btn--sm" disabled={!valido || guardar.isPending}>
          Guardar umbral
        </button>
      )}
      {guardar.error && <ErrorBanner mensaje={guardar.error.message} />}
    </form>
  );
}
