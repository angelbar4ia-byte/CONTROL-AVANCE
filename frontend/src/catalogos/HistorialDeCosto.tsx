/** Los costos que ha tenido un insumo: cuándo cambió, cuánto y de dónde salió (0230). */

import { History } from 'lucide-react';
import { useEffect, useRef, useState, type KeyboardEvent, type PointerEvent } from 'react';

import type { ErrorApi } from '@/api/cliente';
import { useHistorialDeCostoDeInsumoApiV1InsumosInsumoIdHistorialDeCostoGet } from '@/api/generado/catalogos/catalogos';
import type { CostoDeInsumoRespuesta, HistorialDeCostoRespuesta } from '@/api/generado/modelo';
import { ErrorBanner } from '@/lib/ErrorBanner';
import { conSigno, fmtFecha, fmtMXN } from '@/lib/formato';
import { Sheet } from '@/lib/Sheet';
import { marcasDe, tramosDe, trazoDe } from './graficaDeCosto';

const ORIGEN: Record<string, string> = { base: 'Catálogo', almacen: 'Almacén' };
const origenDe = (c: CostoDeInsumoRespuesta) => (c.origen ? (ORIGEN[c.origen] ?? c.origen) : '—');
const variacionDe = (c: CostoDeInsumoRespuesta) => (c.variacion_pct == null ? null : conSigno(c.variacion_pct, (n) => `${n.toFixed(2)} %`));

export function BotonDeHistorial({ clave, onClick }: { readonly clave: string; readonly onClick: () => void }) {
  return (
    <button type="button" className="btn btn--ghost btn--icon btn--sm" style={{ verticalAlign: 'middle', height: 20 }} title="Historial de costo" aria-label={`Historial de costo de ${clave}`} onClick={onClick}>
      <History size={13} strokeWidth={1.6} aria-hidden />
    </button>
  );
}

/** El mismo contenido, en su cajón. */
export function HistorialDeInsumo({ insumo, onCerrar }: { readonly insumo: { readonly id: string; readonly clave: string }; readonly onCerrar: () => void }) {
  return (
    <Sheet titulo={insumo.clave} subtitulo="Historial de costo" ancho={680} onCerrar={onCerrar}>
      <div className="sheet__body">
        <HistorialDeCosto insumoId={insumo.id} />
      </div>
    </Sheet>
  );
}

export function HistorialDeCosto({ insumoId }: { readonly insumoId: string }) {
  const consulta = useHistorialDeCostoDeInsumoApiV1InsumosInsumoIdHistorialDeCostoGet<HistorialDeCostoRespuesta, ErrorApi>(insumoId);
  if (consulta.error) return <ErrorBanner mensaje={consulta.error.message} />;
  const h = consulta.data;
  if (!h) return <div className="text-mute text-sm">Cargando…</div>;
  const conCosto = h.cambios.filter((c) => c.costo != null);

  return (
    <div className="col gap-12">
      <p className="text-sm">{h.descripcion}</p>
      <div className="row gap-8" style={{ alignItems: 'baseline' }}>
        <span className="text-sm text-mute">Costo vigente</span>
        <strong className="mono">{h.costo == null ? 'Sin costo' : fmtMXN(h.costo)}</strong>
        {h.costo != null && h.unidad && <span className="text-sm text-mute">por {h.unidad}</span>}
      </div>
      {h.cambios.length === 0 && <p className="text-sm text-mute">Nunca ha tenido costo.</p>}
      {conCosto.length > 1 && <Grafica cambios={h.cambios} />}
      {h.cambios.length > 0 && (
        <div className="table-wrap">
          <div className="table-scroll" style={{ maxHeight: 420 }}>
            <table className="table" aria-label="Costos que ha tenido">
              <thead>
                <tr>
                  <th>Desde</th>
                  <th className="is-num">Costo</th>
                  <th className="is-num">Cambio</th>
                  <th>De dónde salió</th>
                  <th>Quién</th>
                </tr>
              </thead>
              <tbody>
                {[...h.cambios].reverse().map((c) => (
                  <tr key={c.desde}>
                    <td className="text-sm">{fmtFecha(c.desde)}</td>
                    <td className="is-num mono">{c.costo == null ? 'Sin costo' : fmtMXN(c.costo)}</td>
                    <td className="is-num mono">{variacionDe(c) ?? '—'}</td>
                    <td className="text-sm">{origenDe(c)}</td>
                    <td className="text-sm">{c.usuario ?? '—'}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </div>
  );
}

const ALTO = 200;
const MARGEN = { arriba: 12, derecha: 88, abajo: 26, izquierda: 72 };

/** Línea escalonada: el costo no sube poco a poco, cambia de un día para otro. */
function Grafica({ cambios }: { readonly cambios: readonly CostoDeInsumoRespuesta[] }) {
  const [hoy] = useState(() => Date.now());
  const [elegido, setElegido] = useState<number | null>(null);
  const caja = useRef<HTMLDivElement>(null);
  const [ancho, setAncho] = useState(640);
  useEffect(() => {
    const el = caja.current;
    if (!el || typeof ResizeObserver === 'undefined') return;
    const observador = new ResizeObserver(() => setAncho(el.clientWidth || 640));
    observador.observe(el);
    return () => observador.disconnect();
  }, []);
  const tramos = tramosDe(cambios, hoy);
  const primero = tramos[0]!;
  const ultimo = tramos.at(-1)!;
  const marcas = marcasDe(tramos.map((t) => t.costo));
  const [abajo, arriba] = [marcas[0]!, marcas.at(-1)!];
  const x = (fecha: number) => MARGEN.izquierda + ((fecha - primero.desde) / (ultimo.hasta - primero.desde || 1)) * (ancho - MARGEN.izquierda - MARGEN.derecha);
  const y = (costo: number) => ALTO - MARGEN.abajo - ((costo - abajo) / (arriba - abajo)) * (ALTO - MARGEN.arriba - MARGEN.abajo);
  const tramo = elegido === null ? null : tramos[elegido]!;
  const fin = cambios.at(-1)!.costo == null ? fmtFecha(new Date(ultimo.hasta)) : 'Hoy';

  function alMover(e: PointerEvent<SVGSVGElement>) {
    const enX = e.clientX - e.currentTarget.getBoundingClientRect().left;
    const pasados = tramos.filter((t) => x(t.desde) <= enX).length;
    setElegido(Math.max(0, pasados - 1));
  }
  function alTeclear(e: KeyboardEvent) {
    const paso = { ArrowLeft: -1, ArrowRight: 1 }[e.key];
    if (!paso) return;
    e.preventDefault();
    setElegido(Math.min(tramos.length - 1, Math.max(0, (elegido ?? tramos.length - 1) + paso)));
  }

  return (
    <div ref={caja} style={{ position: 'relative' }}>
      <svg
        width={ancho}
        height={ALTO}
        role="img"
        aria-label={`Costo de ${fmtMXN(primero.costo)} a ${fmtMXN(ultimo.costo)} del ${fmtFecha(new Date(primero.desde))} a ${fin.toLowerCase()}`}
        tabIndex={0}
        onPointerMove={alMover}
        onPointerLeave={() => setElegido(null)}
        onFocus={() => setElegido(tramos.length - 1)}
        onBlur={() => setElegido(null)}
        onKeyDown={alTeclear}
        style={{ display: 'block', touchAction: 'pan-y' }}
      >
        {marcas.map((m) => (
          <g key={m}>
            <line x1={MARGEN.izquierda} x2={ancho - MARGEN.derecha} y1={y(m)} y2={y(m)} stroke="var(--c-line)" strokeWidth={1} />
            <text x={MARGEN.izquierda - 8} y={y(m)} dy="0.32em" textAnchor="end" fontSize={11} fill="var(--c-text-mute)">
              {fmtMXN(m)}
            </text>
          </g>
        ))}
        <text x={MARGEN.izquierda} y={ALTO - 8} fontSize={11} fill="var(--c-text-mute)">
          {fmtFecha(new Date(primero.desde))}
        </text>
        <text x={ancho - MARGEN.derecha} y={ALTO - 8} textAnchor="end" fontSize={11} fill="var(--c-text-mute)">
          {fin}
        </text>
        {tramo && <line x1={x(tramo.desde)} x2={x(tramo.desde)} y1={MARGEN.arriba} y2={ALTO - MARGEN.abajo} stroke="var(--c-line-strong)" strokeWidth={1} />}
        <path d={trazoDe(tramos, x, y)} fill="none" stroke="var(--c-accent)" strokeWidth={2} strokeLinejoin="round" strokeLinecap="round" />
        <circle cx={x(ultimo.hasta)} cy={y(ultimo.costo)} r={4} fill="var(--c-accent)" stroke="var(--c-bg)" strokeWidth={2} />
        <text x={x(ultimo.hasta) + 10} y={y(ultimo.costo)} dy="0.32em" fontSize={12} fontWeight={600} fill="var(--c-text)">
          {fmtMXN(ultimo.costo)}
        </text>
        {tramo && <circle cx={x(tramo.desde)} cy={y(tramo.costo)} r={4} fill="var(--c-accent)" stroke="var(--c-bg)" strokeWidth={2} />}
      </svg>
      {tramo && (
        <div
          role="status"
          className="card"
          style={{
            position: 'absolute',
            top: 0,
            left: x(tramo.desde),
            width: 'max-content',
            transform: x(tramo.desde) > ancho / 2 ? 'translateX(calc(-100% - 8px))' : 'translateX(8px)',
            pointerEvents: 'none',
          }}
        >
          <div className="card__body col gap-2" style={{ padding: '6px 10px' }}>
            <strong className="mono">{fmtMXN(tramo.costo)}</strong>
            <span className="text-xs text-mute">
              desde {fmtFecha(tramo.cambio.desde)}
              {variacionDe(tramo.cambio) && ` · ${variacionDe(tramo.cambio)}`}
            </span>
          </div>
        </div>
      )}
    </div>
  );
}
