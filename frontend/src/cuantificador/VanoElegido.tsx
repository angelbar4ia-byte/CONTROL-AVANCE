/**
 * «Elemento colocado»: el detalle de un vano elegido en el plano (puerta, ventana, cancel, arco o paso). Lo que es, lo
 * que descuenta y dónde está; y lo que se puede cambiar: las piezas idénticas, la hoja de una puerta (lado, bisagra y
 * apertura), ir al muro o quitarlo. Mover y ensanchar se hace con las asas en el plano: la versión sigue al ancho.
 */

import { useEffect, useState, type ReactNode } from 'react';

import type { VanoEnPlanoRespuesta } from '@/api/generado/modelo';

import { DondeCuenta } from './DondeCuenta';
import type { CambioDeHoja } from './accionesDeVano';
import { TIPOS_DE_VANO, descuentoDelVano, llevaAntepecho, type TipoDeVano } from './vanos';

/** Aperturas de la hoja que se ofrecen (D-632). */
export const APERTURAS_DE_HOJA = [0, 45, 90, 135] as const;

interface Props {
  readonly obraId?: string;
  readonly vano: VanoEnPlanoRespuesta;
  /** Cómo se llama el muro, la línea o el área donde está. */
  readonly colocadoEn: string;
  /** Por cuántas caras cuenta el muro (el descuento es ancho × alto × piezas × caras). */
  readonly caras: number;
  readonly puedeEditar: boolean;
  readonly onPiezas: (piezas: number) => void;
  readonly onHoja: (cambio: CambioDeHoja) => void;
  /** Los conceptos por pieza que se pueden elegir (clave y descripción). */
  readonly conceptos: readonly { readonly id: string; readonly clave: string; readonly descripcion: string }[];
  readonly onConcepto: (conceptoId: string | null) => void;
  readonly onJambas: (jambas: boolean | null) => void;
  readonly onDistanciaAlNodo: (distancia: number, desde: 'ini' | 'fin') => void;
  readonly onIrAlTrazo: () => void;
  readonly onQuitar: () => void;
  /** El dibujo del vano, de frente y en planta. */
  readonly lamina?: ReactNode;
  /** El artefacto que lleva (boquillas, marco…), si lleva uno. */
  readonly artefacto?: ReactNode;
}

function Fila({ etiqueta, valor }: { readonly etiqueta: string; readonly valor: string }) {
  return (
    <>
      <span className="text-mute text-sm">{etiqueta}</span>
      <span className="mono text-sm" style={{ textAlign: 'right' }}>
        {valor}
      </span>
    </>
  );
}

export function VanoElegido({ obraId, vano, colocadoEn, caras, puedeEditar, onPiezas, onHoja, conceptos, onConcepto, onJambas, onDistanciaAlNodo, onIrAlTrazo, onQuitar, artefacto, lamina }: Props) {
  const tipo = (vano.tipo in TIPOS_DE_VANO ? vano.tipo : 'puerta') as TipoDeVano;
  const datos = TIPOS_DE_VANO[tipo];
  const ancho = Number(vano.ancho_m);
  const alto = Number(vano.alto_m);
  const antepecho = Number(vano.antepecho_m ?? 0);
  const posicion = vano.posicion_m == null ? null : Number(vano.posicion_m);
  const descuento = descuentoDelVano(ancho, alto, vano.piezas, caras);

  const [piezas, setPiezas] = useState(String(vano.piezas));
  const [distancia, setDistancia] = useState('');
  const [desdeNodo, setDesdeNodo] = useState<'ini' | 'fin'>('ini');
  const [conceptoTecleado, setConceptoTecleado] = useState('');
  useEffect(() => setConceptoTecleado(vano.concepto_propio_id ? (vano.concepto?.clave ?? '') : ''), [vano.id, vano.concepto_propio_id, vano.concepto?.clave]);
  useEffect(() => setPiezas(String(vano.piezas)), [vano.id, vano.piezas]);

  const bisagra = (vano.bisagra ?? 1) === -1 ? -1 : 1;
  const ladoHoja = (vano.lado_hoja ?? 1) === -1 ? -1 : 1;
  const apertura = vano.apertura_grados ?? 90;
  const chip = (activo: boolean, etiqueta: string, alPulsar: () => void) => (
    <button type="button" className={activo ? 'chip is-active' : 'chip'} aria-pressed={activo} onClick={alPulsar}>
      {etiqueta}
    </button>
  );

  return (
    <div className="col gap-8" role="group" aria-label="Elemento colocado" data-testid="vano-elegido">
      <div className="kv" style={{ display: 'grid', gridTemplateColumns: '1fr auto', gap: '4px 8px' }}>
        <Fila etiqueta="Elemento" valor={vano.clave} />
        <Fila etiqueta="Tipo" valor={datos.nombre} />
        <Fila etiqueta="Ancho" valor={`${ancho} m`} />
        <Fila etiqueta="Alto" valor={`${alto} m`} />
        {llevaAntepecho(tipo) && <Fila etiqueta="Del piso a la ventana" valor={`${antepecho} m`} />}
        <Fila etiqueta="Piezas" valor={String(vano.piezas)} />
        <Fila etiqueta="Descuento" valor={`−${descuento.toFixed(2)} m²`} />
        <Fila etiqueta="Llega al piso" valor={antepecho === 0 && datos.llegaAlPiso ? 'sí' : 'no'} />
        <Fila etiqueta="Colocado en" valor={colocadoEn} />
        <Fila etiqueta="Posición" valor={posicion === null ? '—' : `${posicion.toFixed(2)} m desde el inicio`} />
        {tipo !== 'castillo' && (
          <Fila
            etiqueta="Concepto por pieza"
            valor={
              vano.concepto
                ? `${vano.concepto.clave} (${vano.concepto.origen === 'vano' ? 'de este vano' : 'de su tipo'})`
                : vano.concepto_propuesto
                  ? 'propuesto: espera autorización'
                  : 'sin concepto: no suma piezas'
            }
          />
        )}
        {tipo !== 'castillo' && <Fila etiqueta="Castillos en las jambas" valor={vano.con_jambas ? 'sí' : 'no'} />}
      </div>

      {lamina}

      {artefacto}

      {puedeEditar && (
        <>
          <div className="text-xs text-mute">Edición</div>
          <label className="opciones__campo" htmlFor="vano-piezas">
            <span>Piezas idénticas</span>
            <input
              id="vano-piezas"
              className="input"
              inputMode="numeric"
              value={piezas}
              onChange={(e) => {
                setPiezas(e.target.value);
                const n = Number(e.target.value);
                if (Number.isInteger(n) && n >= 1 && n <= 999) onPiezas(n);
              }}
            />
          </label>

          {tipo !== 'castillo' && (
            <>
              <div className="opciones__fila opciones__fila--nodo" role="group" aria-label="Distancia a un nodo">
                <label className="opciones__campo" htmlFor="vano-distancia">
                  <span>A (m) del nodo</span>
                  <input
                    id="vano-distancia"
                    className="input"
                    inputMode="decimal"
                    value={distancia}
                    onChange={(e) => setDistancia(e.target.value)}
                    onKeyDown={(e) => {
                      const n = Number(distancia.replace(',', '.'));
                      if (e.key === 'Enter' && distancia.trim() !== '' && Number.isFinite(n) && n >= 0) onDistanciaAlNodo(n, desdeNodo);
                    }}
                  />
                </label>
                {chip(desdeNodo === 'ini', 'Inicial', () => setDesdeNodo('ini'))}
                {chip(desdeNodo === 'fin', 'Final', () => setDesdeNodo('fin'))}
              </div>
              <label className="opciones__campo" htmlFor="vano-concepto">
                <span>Concepto de este vano</span>
                <input
                  id="vano-concepto"
                  className="input"
                  list="vano-conceptos"
                  placeholder="El de su tipo"
                  value={conceptoTecleado}
                  onChange={(e) => setConceptoTecleado(e.target.value)}
                  onBlur={() => {
                    const clave = conceptoTecleado.trim().toUpperCase();
                    if (clave === '') return onConcepto(null);
                    const c = conceptos.find((x) => x.clave.toUpperCase() === clave);
                    if (c) onConcepto(c.id);
                  }}
                />
                <datalist id="vano-conceptos">
                  {conceptos.map((c) => (
                    <option key={c.id} value={c.clave}>
                      {c.descripcion}
                    </option>
                  ))}
                </datalist>
              </label>
              {obraId && <DondeCuenta obraId={obraId} cosaId={vano.id} />}
              <label className="opciones__campo" htmlFor="vano-jambas">
                <span>Castillos en las jambas</span>
                <select
                  id="vano-jambas"
                  className="input"
                  value={vano.jambas_propias == null ? 'tipo' : vano.jambas_propias ? 'si' : 'no'}
                  onChange={(e) => onJambas(e.target.value === 'tipo' ? null : e.target.value === 'si')}
                >
                  <option value="tipo">Los de su tipo</option>
                  <option value="si">Sí, en este vano</option>
                  <option value="no">No, en este vano</option>
                </select>
              </label>
            </>
          )}

          {tipo === 'puerta' && (
            <>
              <div className="text-xs text-mute">Hoja</div>
              <div className="opciones__fila" role="group" aria-label="Lado de la hoja">
                {chip(ladoHoja === -1, 'Abre al otro lado', () => onHoja({ lado_hoja: -1 }))}
                {chip(ladoHoja === 1, 'Abre al lado inicial', () => onHoja({ lado_hoja: 1 }))}
              </div>
              <div className="opciones__fila" role="group" aria-label="Bisagra">
                {chip(bisagra === -1, 'Bisagra izquierda', () => onHoja({ bisagra: -1 }))}
                {chip(bisagra === 1, 'Bisagra derecha', () => onHoja({ bisagra: 1 }))}
              </div>
              <div className="opciones__fila" role="group" aria-label="Apertura de la hoja">
                {APERTURAS_DE_HOJA.map((g) => chip(apertura === g, `${g}°`, () => onHoja({ apertura_grados: g })))}
              </div>
            </>
          )}
        </>
      )}

      <div className="row" style={{ gap: 6 }}>
        <button type="button" className="btn btn--sm" onClick={onIrAlTrazo}>
          Ir al trazo
        </button>
        {puedeEditar && (
          <button type="button" className="btn btn--sm btn--danger" onClick={onQuitar}>
            Quitar el vano
          </button>
        )}
      </div>
      <div className="text-mute text-xs">
        Arrastra sus asas en el plano para moverlo o cambiar su ancho: la versión sigue al ancho.
      </div>
    </div>
  );
}
