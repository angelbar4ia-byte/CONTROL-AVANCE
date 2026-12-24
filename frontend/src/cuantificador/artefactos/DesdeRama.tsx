/** Armar un artefacto desde una rama del presupuesto: un elemento por concepto, con la cantidad del presupuesto. Nace por validar. */

import { useState } from 'react';

import type { ErrorApi } from '@/api/cliente';
import {
  useArtefactoDesdeRamaApiV1ObrasObraIdArtefactosDesdeRamaPost,
  useRamasParaArtefactoApiV1ObrasObraIdRamasParaArtefactoGet,
} from '@/api/generado/artefactos/artefactos';
import { ErrorBanner } from '@/lib/ErrorBanner';
import { fmtMXN } from '@/lib/formato';
import { Sheet } from '@/lib/Sheet';

interface Props {
  readonly obraId: string;
  readonly onCreado: (artefactoId: string) => void;
  readonly onCerrar: () => void;
}

export function DesdeRama({ obraId, onCreado, onCerrar }: Props) {
  const ramas = useRamasParaArtefactoApiV1ObrasObraIdRamasParaArtefactoGet(obraId);
  const crear = useArtefactoDesdeRamaApiV1ObrasObraIdArtefactosDesdeRamaPost<ErrorApi>();
  const [q, setQ] = useState('');
  const buscado = q.trim().toLowerCase();
  const filas = (ramas.data ?? []).filter((r) => r.ruta.join(' ').toLowerCase().includes(buscado));
  return (
    <Sheet titulo="Desde una rama del presupuesto" subtitulo="Ramas de 2 a 25 conceptos" onCerrar={onCerrar}>
      <div className="sheet__body" style={{ display: 'grid', gap: 10, alignContent: 'start' }}>
        <label className="text-sm" style={{ display: 'grid', gap: 4 }}>
          Buscar la rama
          <input className="input artefacto-campo" autoFocus value={q} aria-label="Buscar la rama" onChange={(e) => setQ(e.target.value)} />
        </label>
        {crear.error && <ErrorBanner mensaje={crear.error.message} />}
        {ramas.isError && <ErrorBanner mensaje="No se pudieron cargar las ramas del presupuesto." />}
        <ul aria-label="Ramas del presupuesto" className="artefacto-general__opciones">
          {filas.map((r) => (
            <li key={r.rama_id}>
              <button
                type="button"
                className="btn btn--ghost artefacto-general__opcion"
                disabled={crear.isPending}
                onClick={() =>
                  void crear.mutateAsync({ obraId, data: { rama_id: r.rama_id } }).then((a) => onCreado(a.id), () => undefined)
                }
              >
                <span>{r.ruta.join(' › ')}</span>
                <span className="text-mute text-xs">
                  {r.conceptos} conceptos{r.importe === null ? '' : ` · ${fmtMXN(r.importe)}`}
                </span>
              </button>
            </li>
          ))}
        </ul>
        {ramas.isSuccess && filas.length === 0 && <p className="text-mute text-sm">Ninguna rama del presupuesto de la obra tiene entre 2 y 25 conceptos.</p>}
      </div>
    </Sheet>
  );
}
