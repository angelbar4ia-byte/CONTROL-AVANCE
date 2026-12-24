/** El sobrecosto mínimo de la organización (0229): lo fija Control de obra y vale para todos los presupuestos a clientes. */

import { useMutation, useQueryClient } from '@tanstack/react-query';
import { useState } from 'react';

import type { ErrorApi } from '@/api/cliente';
import {
  fijarSobrecostoMinimoApiV1HojasDePresupuestoSobrecostoMinimoPut as fijar,
  useVerSobrecostoMinimoApiV1HojasDePresupuestoSobrecostoMinimoGet,
} from '@/api/generado/hojas-de-presupuesto/hojas-de-presupuesto';
import type { SobrecostoMinimoCuerpoOutput } from '@/api/generado/modelo';
import { ErrorBanner } from '@/lib/ErrorBanner';
import { factorDe, fmtPct, leerMinimo } from './reglas';

export function MinimoDeSobrecosto({ editable }: { readonly editable: boolean }) {
  const queryClient = useQueryClient();
  const [borrador, setBorrador] = useState<string | null>(null);
  const consulta = useVerSobrecostoMinimoApiV1HojasDePresupuestoSobrecostoMinimoGet<SobrecostoMinimoCuerpoOutput, ErrorApi>();
  const guardar = useMutation<unknown, ErrorApi, string | null>({
    mutationFn: (pct) => fijar({ pct }),
    // De él depende qué hojas quedan por debajo.
    onSuccess: async () => {
      await queryClient.invalidateQueries({ predicate: (q) => /hojas-de-presupuesto/.test(String(q.queryKey[0])) });
      setBorrador(null);
    },
  });

  if (consulta.error) return <span className="text-sm text-mute">No se pudo leer el sobrecosto mínimo</span>;
  if (!consulta.data) return null;
  const { pct } = consulta.data;
  if (!editable) {
    return <span className="text-sm text-mute">{pct == null ? 'Sin mínimo de sobrecosto' : `Sobrecosto mínimo: ${fmtPct(pct)}`}</span>;
  }

  const actual = pct == null ? '' : String(Number(pct));
  const texto = borrador ?? actual;
  const leido = leerMinimo(texto);
  const cambio = leido !== undefined && (leido === null ? pct != null : Number(leido) !== Number(pct ?? NaN));
  return (
    <form
      className="row gap-8"
      onSubmit={(e) => {
        e.preventDefault();
        if (cambio) guardar.mutate(leido);
      }}
    >
      <label className="row gap-4 text-sm" title="Vale para todos los presupuestos a clientes. Vacío: sin mínimo.">
        Sobrecosto mínimo
        <input
          className="input mono"
          style={{ width: 84 }}
          inputMode="decimal"
          aria-label="Sobrecosto mínimo en porcentaje"
          aria-invalid={leido === undefined}
          placeholder="Sin mínimo"
          value={texto}
          onChange={(e) => setBorrador(e.target.value)}
        />
        %
      </label>
      {leido != null && <span className="text-xs text-mute">factor {factorDe(Number(leido))}</span>}
      {cambio && (
        <button type="submit" className="btn btn--sm" disabled={guardar.isPending}>
          {leido === null ? 'Quitar el mínimo' : 'Guardar el mínimo'}
        </button>
      )}
      {guardar.error && <ErrorBanner mensaje={guardar.error.message} />}
    </form>
  );
}
