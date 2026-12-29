/**
 * Asignación de un trazo a la instalación de gas en el detalle de un trazo: un **punto** se mide como la **salida** de un aparato de gas (estufa, boiler, asador, tanque…) y una **línea** como el
 * **recorrido** de una tubería de gas (con su diámetro). La longitud del recorrido sale de la línea y de la escala; las salidas que alimenta se conectan después en el panel de la zona. Un punto
 * o una línea mide una sola instalación. No calcula nada: manda lo capturado al servidor.
 */

import { useState } from 'react';

import type { ErrorApi } from '@/api/cliente';
import {
  useAgregarInstalacionDeGasApiV1ZonasDeLosaZonaIdInstalacionesDeGasPost,
  useDefinicionDeLaInstalacionDeGasApiV1BibliotecaDeElementosInstalacionDeGasClaveGet,
} from '@/api/generado/instalaciones-de-gas/instalaciones-de-gas';
import type { ZonaDeLosa } from '@/api/generado/modelo';

import { avisoDelAutotrazo, refrescarAutotrazo } from './salidas/autotrazo';
import { avisoDeLoQueDejo } from './salidas/unaSolaVez';
import { refrescarInstalacionesDeGas } from './InstalacionesDeGasDeLaZona';

function mensaje(err: unknown, defecto: string): string {
  return err instanceof Error ? err.message : defecto;
}

interface Props {
  readonly trazoId: string;
  readonly zonas: readonly ZonaDeLosa[];
  readonly onCambio: (aviso: string) => void;
  readonly onError: (mensaje: string) => void;
}

/** En el detalle de un punto: medirlo como la salida de un aparato. */
export function SalidaDeGasDelPunto(p: Props) {
  const agregar = useAgregarInstalacionDeGasApiV1ZonasDeLosaZonaIdInstalacionesDeGasPost<ErrorApi>();
  const [zonaId, setZonaId] = useState('');
  const [aparato, setAparato] = useState('estufa');
  const [variante, setVariante] = useState('');
  const ficha = useDefinicionDeLaInstalacionDeGasApiV1BibliotecaDeElementosInstalacionDeGasClaveGet('SAL-GAS').data;
  const zona = p.zonas.find((z) => z.id === zonaId) ?? p.zonas[0];
  if (!zona) return null;
  const elegido = ficha?.aparatos.find((a) => a.clave === aparato);
  async function medir() {
    if (!zona) return;
    if (!elegido) {
      p.onError('Elige el aparato de la salida.');
      return;
    }
    try {
      const nueva = await agregar.mutateAsync({
        zonaId: zona.id,
        data: { elemento_clave: 'SAL-GAS', trazo_id: p.trazoId, aparato: elegido.clave, ...(variante && elegido.variantes.some((v) => v.clave === variante) ? { variante } : {}) },
      });
      refrescarInstalacionesDeGas();
      refrescarAutotrazo();
      p.onCambio(`Salida de gas de ${elegido.nombre} agregada a «${zona.nombre}» con este punto.${avisoDeLoQueDejo(nueva.dejo_de_contar, 'El punto')}${avisoDelAutotrazo(nueva.autotrazo)}`);
    } catch (err) {
      p.onError(mensaje(err, 'No se pudo tomar el punto como salida de gas.'));
    }
  }
  return (
    <div className="zonas-losa__trazo" data-testid="salida-de-gas-del-punto">
      <div className="opciones__titulo">Salida de gas</div>
      <p className="text-mute text-xs">
        Cada salida de gas toma del catálogo vigente su salida, su ranura en muro y su equipo (estufa, asador, tanque), cada uno en la partida de su espacio. Un punto mide una sola instalación.
        No valida valores de norma.
      </p>
      <label className="mct__campo">
        Zona
        <select className="input" aria-label="Zona de la salida de gas del punto" value={zona.id} onChange={(e) => setZonaId(e.target.value)}>
          {p.zonas.map((z) => (
            <option key={z.id} value={z.id}>
              {z.nombre}
            </option>
          ))}
        </select>
      </label>
      <label className="mct__campo">
        Aparato
        <select className="input" aria-label="Aparato de la salida de gas del punto" value={aparato} onChange={(e) => { setAparato(e.target.value); setVariante(''); }}>
          {ficha?.aparatos.map((a) => (
            <option key={a.clave} value={a.clave}>
              {a.nombre}
            </option>
          ))}
        </select>
      </label>
      {(elegido?.variantes.length ?? 0) > 1 && (
        <label className="mct__campo">
          Variante
          <select className="input" aria-label="Variante de la salida de gas del punto" value={variante} onChange={(e) => setVariante(e.target.value)}>
            <option value="">La de tu presupuesto</option>
            {elegido?.variantes.map((v) => (
              <option key={v.clave} value={v.clave}>
                {v.clave} · {v.etiqueta}
              </option>
            ))}
          </select>
        </label>
      )}
      <button type="button" className="btn btn--sm" disabled={agregar.isPending} onClick={() => void medir()}>
        Medir una salida de gas con este punto
      </button>
    </div>
  );
}

/** En el detalle de una línea: medirla como el recorrido de una tubería. */
export function RecorridoDeGasDeLaLinea(p: Props) {
  const agregar = useAgregarInstalacionDeGasApiV1ZonasDeLosaZonaIdInstalacionesDeGasPost<ErrorApi>();
  const [zonaId, setZonaId] = useState('');
  const [diametro, setDiametro] = useState('');
  const [subida, setSubida] = useState('');
  const ficha = useDefinicionDeLaInstalacionDeGasApiV1BibliotecaDeElementosInstalacionDeGasClaveGet('REC-GAS').data;
  const zona = p.zonas.find((z) => z.id === zonaId) ?? p.zonas[0];
  if (!zona) return null;
  async function medir() {
    if (!zona) return;
    const s = subida.trim() === '' ? undefined : Number(subida.trim().replace(',', '.'));
    if (s !== undefined && !(Number.isFinite(s) && s >= 0 && s <= 30)) {
      p.onError('La subida a Planta Alta o azotea va de 0 a 30 m.');
      return;
    }
    try {
      const nueva = await agregar.mutateAsync({
        zonaId: zona.id,
        data: { elemento_clave: 'REC-GAS', trazo_id: p.trazoId, ...(diametro ? { diametro } : {}), ...(s === undefined ? {} : { subida_m: s }) },
      });
      refrescarInstalacionesDeGas();
      p.onCambio(`Recorrido de gas agregado a «${zona.nombre}» con la longitud de esta línea.${avisoDeLoQueDejo(nueva.dejo_de_contar, 'La línea')}`);
    } catch (err) {
      p.onError(mensaje(err, 'No se pudo tomar la línea como recorrido de tubería de gas.'));
    }
  }
  return (
    <div className="zonas-losa__trazo" data-testid="recorrido-de-gas-de-la-linea">
      <div className="opciones__titulo">Recorrido de tubería de gas</div>
      <p className="text-mute text-xs">
        La longitud de esta línea (con la escala del plano) es el largo medido; solo cuenta el exceso sobre el tubo que ya trae cada salida conectada (las salidas se conectan en el panel de la
        zona). Sin mano de obra por ml; el único tubo de gas del catálogo es PE-AL-PE de 3/8″. Un trazo mide una sola instalación.
      </p>
      <label className="mct__campo">
        Zona
        <select className="input" aria-label="Zona del recorrido de gas de la línea" value={zona.id} onChange={(e) => setZonaId(e.target.value)}>
          {p.zonas.map((z) => (
            <option key={z.id} value={z.id}>
              {z.nombre}
            </option>
          ))}
        </select>
      </label>
      <label className="mct__campo">
        Diámetro (pulgadas)
        <select className="input" aria-label="Diámetro del recorrido de gas de la línea" value={diametro} onChange={(e) => setDiametro(e.target.value)}>
          <option value="">{String(ficha?.parametros_por_defecto.diametro ?? '')}″ (por omisión)</option>
          {ficha?.diametros.map((d) => (
            <option key={d} value={d}>
              {d}″
            </option>
          ))}
        </select>
      </label>
      <label className="mct__campo">
        Subida a Planta Alta o azotea (m)
        <input className="input" inputMode="decimal" aria-label="Subida del recorrido de gas de la línea" placeholder="0" value={subida} onChange={(e) => setSubida(e.target.value)} />
      </label>
      <button type="button" className="btn btn--sm" disabled={agregar.isPending} onClick={() => void medir()}>
        Medir un recorrido de gas con esta línea
      </button>
    </div>
  );
}
