/**
 * Asignación de un trazo a la instalación hidrosanitaria en el detalle de un trazo: un **punto** se mide como la **salida** de un aparato (hidráulica o sanitaria) y una **línea** como el
 * **recorrido** de una tubería (con su diámetro). La longitud del recorrido sale de la línea y de la escala; las salidas que alimenta se conectan después en el panel de la zona. Un punto
 * o una línea mide una sola instalación. No calcula nada: manda lo capturado al servidor.
 */

import { useState } from 'react';

import type { ErrorApi } from '@/api/cliente';
import {
  useAgregarInstalacionApiV1ZonasDeLosaZonaIdInstalacionesHidrosanitariasPost,
  useDefinicionDeLaInstalacionApiV1BibliotecaDeElementosInstalacionHidrosanitariaClaveGet,
} from '@/api/generado/instalaciones-hidrosanitarias/instalaciones-hidrosanitarias';
import type { ZonaDeLosa } from '@/api/generado/modelo';

import { avisoDelAutotrazo, refrescarAutotrazo } from './salidas/autotrazo';
import { avisoDeLoQueDejo } from './salidas/unaSolaVez';
import { refrescarInstalaciones } from './InstalacionesHidrosanitariasDeLaZona';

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
export function SalidaDeAparatoDelPunto(p: Props) {
  const agregar = useAgregarInstalacionApiV1ZonasDeLosaZonaIdInstalacionesHidrosanitariasPost<ErrorApi>();
  const [zonaId, setZonaId] = useState('');
  const [servicio, setServicio] = useState<'SAL-HID' | 'SAL-SAN'>('SAL-HID');
  const [aparato, setAparato] = useState('wc');
  const [variante, setVariante] = useState('');
  const ficha = useDefinicionDeLaInstalacionApiV1BibliotecaDeElementosInstalacionHidrosanitariaClaveGet(servicio).data;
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
        data: { elemento_clave: servicio, trazo_id: p.trazoId, aparato: elegido.clave, ...(variante && elegido.variantes.some((v) => v.clave === variante) ? { variante } : {}) },
      });
      refrescarInstalaciones();
      refrescarAutotrazo();
      p.onCambio(`Salida de ${elegido.nombre} agregada a «${zona.nombre}» con este punto.${avisoDeLoQueDejo(nueva.dejo_de_contar, 'El punto')}${avisoDelAutotrazo(nueva.autotrazo)}`);
    } catch (err) {
      p.onError(mensaje(err, 'No se pudo tomar el punto como salida de un aparato.'));
    }
  }
  return (
    <div className="zonas-losa__trazo" data-testid="salida-de-aparato-del-punto">
      <div className="opciones__titulo">Salida de un aparato</div>
      <p className="text-mute text-xs">
        Cada salida toma del catálogo vigente su salida, su ranura en muro y su mueble, cada uno en la partida de su espacio. La hidráulica y la sanitaria se miden por separado. Un punto mide una
        sola instalación.
      </p>
      <label className="mct__campo">
        Zona
        <select className="input" aria-label="Zona de la salida del punto" value={zona.id} onChange={(e) => setZonaId(e.target.value)}>
          {p.zonas.map((z) => (
            <option key={z.id} value={z.id}>
              {z.nombre}
            </option>
          ))}
        </select>
      </label>
      <label className="mct__campo">
        Instalación
        <select className="input" aria-label="Instalación de la salida del punto" value={servicio} onChange={(e) => { setServicio(e.target.value as 'SAL-HID' | 'SAL-SAN'); setVariante(''); }}>
          <option value="SAL-HID">Hidráulica</option>
          <option value="SAL-SAN">Sanitaria</option>
        </select>
      </label>
      <label className="mct__campo">
        Aparato
        <select className="input" aria-label="Aparato de la salida del punto" value={aparato} onChange={(e) => { setAparato(e.target.value); setVariante(''); }}>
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
          <select className="input" aria-label="Variante de la salida del punto" value={variante} onChange={(e) => setVariante(e.target.value)}>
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
        Medir una salida con este punto
      </button>
    </div>
  );
}

/** En el detalle de una línea: medirla como el recorrido de una tubería. */
export function RecorridoDeTuberiaDeLaLinea(p: Props) {
  const agregar = useAgregarInstalacionApiV1ZonasDeLosaZonaIdInstalacionesHidrosanitariasPost<ErrorApi>();
  const [zonaId, setZonaId] = useState('');
  const [servicio, setServicio] = useState<'REC-HID' | 'REC-SAN'>('REC-HID');
  const [diametro, setDiametro] = useState('');
  const [subida, setSubida] = useState('');
  const ficha = useDefinicionDeLaInstalacionApiV1BibliotecaDeElementosInstalacionHidrosanitariaClaveGet(servicio).data;
  const zona = p.zonas.find((z) => z.id === zonaId) ?? p.zonas[0];
  if (!zona) return null;
  async function medir() {
    if (!zona) return;
    const s = subida.trim() === '' ? undefined : Number(subida.trim().replace(',', '.'));
    if (s !== undefined && !(Number.isFinite(s) && s >= 0 && s <= 30)) {
      p.onError('La subida a Planta Alta va de 0 a 30 m.');
      return;
    }
    try {
      const nueva = await agregar.mutateAsync({
        zonaId: zona.id,
        data: { elemento_clave: servicio, trazo_id: p.trazoId, ...(diametro ? { diametro } : {}), ...(s === undefined ? {} : { subida_m: s }) },
      });
      refrescarInstalaciones();
      p.onCambio(`Recorrido de tubería agregado a «${zona.nombre}» con la longitud de esta línea.${avisoDeLoQueDejo(nueva.dejo_de_contar, 'La línea')}`);
    } catch (err) {
      p.onError(mensaje(err, 'No se pudo tomar la línea como recorrido de tubería.'));
    }
  }
  return (
    <div className="zonas-losa__trazo" data-testid="recorrido-de-tuberia-de-la-linea">
      <div className="opciones__titulo">Recorrido de tubería</div>
      <p className="text-mute text-xs">
        La longitud de esta línea (con la escala del plano) es el largo medido; solo cuenta el exceso sobre el tubo que ya trae cada salida conectada (las salidas se conectan en el panel de la
        zona). Sin mano de obra por ml. Un trazo mide una sola instalación.
      </p>
      <label className="mct__campo">
        Zona
        <select className="input" aria-label="Zona del recorrido de la línea" value={zona.id} onChange={(e) => setZonaId(e.target.value)}>
          {p.zonas.map((z) => (
            <option key={z.id} value={z.id}>
              {z.nombre}
            </option>
          ))}
        </select>
      </label>
      <label className="mct__campo">
        Instalación
        <select className="input" aria-label="Instalación del recorrido de la línea" value={servicio} onChange={(e) => { setServicio(e.target.value as 'REC-HID' | 'REC-SAN'); setDiametro(''); }}>
          <option value="REC-HID">Hidráulica (CPVC)</option>
          <option value="REC-SAN">Sanitaria (PVC)</option>
        </select>
      </label>
      <label className="mct__campo">
        Diámetro (pulgadas)
        <select className="input" aria-label="Diámetro del recorrido de la línea" value={diametro} onChange={(e) => setDiametro(e.target.value)}>
          <option value="">{String(ficha?.parametros_por_defecto.diametro ?? '')}″ (por omisión)</option>
          {ficha?.diametros.map((d) => (
            <option key={d} value={d}>
              {d}″
            </option>
          ))}
        </select>
      </label>
      <label className="mct__campo">
        Subida a Planta Alta (m)
        <input className="input" inputMode="decimal" aria-label="Subida del recorrido de la línea" placeholder="0" value={subida} onChange={(e) => setSubida(e.target.value)} />
      </label>
      <button type="button" className="btn btn--sm" disabled={agregar.isPending} onClick={() => void medir()}>
        Medir un recorrido con esta línea
      </button>
    </div>
  );
}
