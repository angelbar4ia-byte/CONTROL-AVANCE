/** Busca un concepto del catálogo global y lo elige con un clic. Dice su unidad y si tiene precio. */

import { useMemo, useState } from 'react';

import type { ConceptoGlobalRespuesta } from '@/api/generado/modelo';
import { fmtMXN } from '@/lib/formato';
import { filtrar, sinPrecio } from './reglas';

const MAXIMO = 12;

interface Props {
  readonly catalogo: readonly ConceptoGlobalRespuesta[];
  readonly etiqueta: string;
  readonly ocupado?: boolean;
  readonly onElegir: (concepto: ConceptoGlobalRespuesta) => void;
}

export function BuscarConcepto({ catalogo, etiqueta, ocupado = false, onElegir }: Props) {
  const [texto, setTexto] = useState('');
  const buscado = texto.trim().length >= 2;
  const encontrados = useMemo(
    () => (buscado ? filtrar(catalogo, { texto, filtro: '', familia: '' }, new Date()) : []),
    [buscado, catalogo, texto],
  );
  return (
    <div className="col gap-4">
      <input type="search" className="input" aria-label={etiqueta} placeholder="Busca por clave o descripción" value={texto} onChange={(e) => setTexto(e.target.value)} />
      {buscado && encontrados.length === 0 && <span className="text-xs text-mute">Ningún concepto coincide.</span>}
      {encontrados.length > 0 && (
        <ul style={{ listStyle: 'none', margin: 0, padding: 0 }} aria-label="Conceptos encontrados">
          {encontrados.slice(0, MAXIMO).map((c) => (
            <li key={c.concepto_id}>
              <button
                type="button"
                className="btn btn--ghost btn--sm"
                style={{ width: '100%', justifyContent: 'flex-start' }}
                disabled={ocupado}
                onClick={() => {
                  onElegir(c);
                  setTexto('');
                }}
              >
                <span className="mono">{c.clave}</span>
                <span className="truncate">{c.descripcion}</span>
                <span className="text-mute">
                  {c.unidad ?? 'sin unidad'} · {sinPrecio(c) ? 'Sin precio' : fmtMXN(c.precio_unitario)}
                </span>
              </button>
            </li>
          ))}
        </ul>
      )}
      {encontrados.length > MAXIMO && <span className="text-xs text-mute">Hay {encontrados.length - MAXIMO} más: escribe algo más preciso.</span>}
    </div>
  );
}
