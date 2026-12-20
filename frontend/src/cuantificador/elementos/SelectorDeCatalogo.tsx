/**
 * Un selector de un catálogo de artefacto (unidad o familia) con «Dar de alta» (Presupuesto como catálogo guía, fase P4).
 *
 * La unidad y la familia del artefacto ya no son texto libre: se eligen de los catálogos de la organización. Quien puede (Control de obra y Costos) da de
 * alta una nueva sin salir de la pantalla del artefacto; los demás roles solo eligen y se les explica a quién pedírselo. El valor es la CLAVE de la
 * unidad o el NOMBRE de la familia (lo que se ve), que el servidor resuelve contra el catálogo y rechaza si no existe.
 */

import { useState } from 'react';

import { ErrorBanner } from '@/lib/ErrorBanner';

export interface OpcionDeCatalogo {
  readonly valor: string;
  readonly etiqueta: string;
}

interface Props {
  readonly etiqueta: string;
  /** El aria-label del selector (las pruebas lo buscan por él). */
  readonly nombreAccesible: string;
  readonly valor: string;
  readonly opciones: readonly OpcionDeCatalogo[];
  /** Deshabilitado (la plantilla no es editable). */
  readonly deshabilitado: boolean;
  /** Control de obra y Costos dan de alta; el servidor lo impone con 403. */
  readonly puedeDarDeAlta: boolean;
  readonly cargando?: boolean;
  readonly maxLength: number;
  /** Qué se teclea para dar de alta (la clave de una unidad; el nombre de una familia). */
  readonly placeholderDeAlta: string;
  readonly onElegir: (valor: string) => void;
  /** Da de alta y devuelve el valor con que queda elegido. Lanza el motivo si el servidor la rechaza. */
  readonly onDarDeAlta: (texto: string) => Promise<string>;
}

const ALTA = '__alta__';

export function SelectorDeCatalogo({
  etiqueta,
  nombreAccesible,
  valor,
  opciones,
  deshabilitado,
  puedeDarDeAlta,
  cargando = false,
  maxLength,
  placeholderDeAlta,
  onElegir,
  onDarDeAlta,
}: Props) {
  const [dandoDeAlta, setDandoDeAlta] = useState(false);
  const [texto, setTexto] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [ocupado, setOcupado] = useState(false);
  // Un valor que ya no está en el catálogo (se renombró o lo trae una plantilla vieja) se conserva a la vista, no se pierde en silencio.
  const hayValor = valor !== '' && opciones.some((o) => o.valor === valor);

  async function altaDe() {
    const limpio = texto.trim();
    if (!limpio) return;
    setError(null);
    setOcupado(true);
    try {
      const nuevo = await onDarDeAlta(limpio);
      onElegir(nuevo);
      setTexto('');
      setDandoDeAlta(false);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'No se pudo dar de alta.');
    } finally {
      setOcupado(false);
    }
  }

  return (
    <div className="mct__campo">
      <label style={{ display: 'grid', gap: 2 }}>
        {etiqueta}
        <select
          className="input"
          aria-label={nombreAccesible}
          value={dandoDeAlta ? ALTA : valor}
          disabled={deshabilitado || cargando}
          onChange={(e) => {
            if (e.target.value === ALTA) {
              setDandoDeAlta(true);
              return;
            }
            setDandoDeAlta(false);
            onElegir(e.target.value);
          }}
        >
          <option value="">Sin dato</option>
          {valor !== '' && !hayValor && !cargando && <option value={valor}>{valor} (ya no está en el catálogo)</option>}
          {opciones.map((o) => (
            <option key={o.valor} value={o.valor}>
              {o.etiqueta}
            </option>
          ))}
          {puedeDarDeAlta && <option value={ALTA}>+ Dar de alta una nueva…</option>}
        </select>
      </label>
      {!puedeDarDeAlta && !deshabilitado && (
        <span className="text-mute text-xs">Si falta una, Control de obra o Costos la dan de alta.</span>
      )}
      {dandoDeAlta && puedeDarDeAlta && (
        <div className="row" style={{ gap: 6, marginTop: 4, flexWrap: 'wrap' }}>
          <input
            className="input"
            aria-label={`${nombreAccesible}: nueva`}
            value={texto}
            maxLength={maxLength}
            placeholder={placeholderDeAlta}
            autoFocus
            onChange={(e) => setTexto(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === 'Enter') {
                e.preventDefault();
                void altaDe();
              }
            }}
          />
          <button type="button" className="btn btn--sm btn--primary" disabled={ocupado || texto.trim() === ''} onClick={() => void altaDe()}>
            Dar de alta
          </button>
          <button
            type="button"
            className="btn btn--sm btn--ghost"
            onClick={() => {
              setDandoDeAlta(false);
              setError(null);
            }}
          >
            Cancelar
          </button>
        </div>
      )}
      {error && <ErrorBanner mensaje={error} />}
    </div>
  );
}
