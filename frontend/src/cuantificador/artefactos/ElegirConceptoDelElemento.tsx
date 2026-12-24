/** Buscar un concepto del catálogo para un elemento (o un equivalente) del artefacto. */

import { useState } from 'react';

import { useBuscarConceptosApiV1CuantificadorCatalogoDeConceptosGet } from '@/api/generado/catalogo-guia/catalogo-guia';
import { Sheet } from '@/lib/Sheet';

import type { ConceptoDelBorrador } from './reglas';

interface Props {
  readonly obraId: string;
  readonly titulo: string;
  readonly onElegir: (concepto: ConceptoDelBorrador) => void;
  readonly onCerrar: () => void;
}

export function ElegirConceptoDelElemento({ obraId, titulo, onElegir, onCerrar }: Props) {
  const [q, setQ] = useState('');
  const resultados = useBuscarConceptosApiV1CuantificadorCatalogoDeConceptosGet({ q: q.trim() || null, obra_id: obraId || null, limite: 40 });
  return (
    <Sheet titulo={titulo} subtitulo="Catálogo de conceptos" onCerrar={onCerrar}>
      <div className="sheet__body" style={{ display: 'grid', gap: 10, alignContent: 'start' }}>
        <label className="text-sm">
          Buscar en el catálogo
          <input autoFocus value={q} placeholder="Clave o descripción…" aria-label="Buscar concepto para el elemento" onChange={(e) => setQ(e.target.value)} />
        </label>
        <ul aria-label="Conceptos para el elemento" className="artefacto-general__opciones">
          {(resultados.data ?? []).map((c) => (
            <li key={c.concepto_id}>
              <button
                type="button"
                className="btn btn--ghost artefacto-general__opcion"
                onClick={() =>
                  onElegir({
                    concepto_id: c.concepto_id,
                    clave: c.clave,
                    descripcion: c.descripcion_corta ?? c.descripcion,
                    unidad: c.unidad ?? '',
                    etiqueta: null,
                  })
                }
              >
                <span className="mono">{c.clave}</span>
                <span>{c.descripcion_corta ?? c.descripcion}</span>
                <span className="text-mute text-xs">{c.unidad ?? 'sin unidad'}</span>
              </button>
            </li>
          ))}
        </ul>
        {resultados.isSuccess && (resultados.data ?? []).length === 0 && <p className="text-mute text-sm">Ningún concepto del catálogo coincide.</p>}
      </div>
    </Sheet>
  );
}
