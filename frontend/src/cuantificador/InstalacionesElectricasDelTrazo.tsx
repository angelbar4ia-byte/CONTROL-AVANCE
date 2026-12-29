/**
 * Asignación de un trazo a la instalación eléctrica en el detalle de un trazo: un **punto** se mide como la **salida** de un contacto, un apagador, una luminaria, la TV, la acometida o el centro de
 * carga; una **línea** como el **recorrido** de ducto (poliducto o poliflex, con diámetro) o de cableado (por calibre). La longitud del recorrido sale de la línea y de la escala; las
 * salidas que alimenta se conectan después en el panel de la zona. Un punto o una línea mide una sola instalación. No calcula nada: manda lo capturado al servidor.
 */

import { useState } from 'react';

import type { ErrorApi } from '@/api/cliente';
import {
  useAgregarInstalacionElectricaApiV1ZonasDeLosaZonaIdInstalacionesElectricasPost,
  useDefinicionDeLaInstalacionElectricaApiV1BibliotecaDeElementosInstalacionElectricaClaveGet,
} from '@/api/generado/instalaciones-electricas/instalaciones-electricas';
import type { ZonaDeLosa } from '@/api/generado/modelo';

import { avisoDelAutotrazo, refrescarAutotrazo } from './salidas/autotrazo';
import { avisoDeLoQueDejo } from './salidas/unaSolaVez';
import { refrescarInstalacionesElectricas } from './InstalacionesElectricasDeLaZona';

function mensaje(err: unknown, defecto: string): string {
  return err instanceof Error ? err.message : defecto;
}

interface Props {
  readonly trazoId: string;
  readonly zonas: readonly ZonaDeLosa[];
  readonly onCambio: (aviso: string) => void;
  readonly onError: (mensaje: string) => void;
}

/** En el detalle de un punto: medirlo como una salida eléctrica. */
export function SalidaElectricaDelPunto(p: Props) {
  const agregar = useAgregarInstalacionElectricaApiV1ZonasDeLosaZonaIdInstalacionesElectricasPost<ErrorApi>();
  const [zonaId, setZonaId] = useState('');
  const [aparato, setAparato] = useState('contacto');
  const [variante, setVariante] = useState('');
  const [tipo, setTipo] = useState('');
  const ficha = useDefinicionDeLaInstalacionElectricaApiV1BibliotecaDeElementosInstalacionElectricaClaveGet('SAL-ELE').data;
  const zona = p.zonas.find((z) => z.id === zonaId) ?? p.zonas[0];
  if (!zona) return null;
  const elegido = ficha?.aparatos.find((a) => a.clave === aparato);
  async function medir() {
    if (!zona) return;
    if (!elegido) {
      p.onError('Elige la salida eléctrica.');
      return;
    }
    try {
      const nueva = await agregar.mutateAsync({
        zonaId: zona.id,
        data: {
          elemento_clave: 'SAL-ELE',
          trazo_id: p.trazoId,
          aparato: elegido.clave,
          ...(variante && elegido.variantes.some((v) => v.clave === variante) ? { variante } : {}),
          ...(tipo && elegido.tipos.some((t) => t.clave === tipo) ? { tipo } : {}),
        },
      });
      refrescarInstalacionesElectricas();
      refrescarAutotrazo();
      p.onCambio(`Salida de ${elegido.nombre} agregada a «${zona.nombre}» con este punto.${avisoDeLoQueDejo(nueva.dejo_de_contar, 'El punto')}${avisoDelAutotrazo(nueva.autotrazo)}`);
    } catch (err) {
      p.onError(mensaje(err, 'No se pudo tomar el punto como salida eléctrica.'));
    }
  }
  return (
    <div className="zonas-losa__trazo" data-testid="salida-electrica-del-punto">
      <div className="opciones__titulo">Salida eléctrica</div>
      <p className="text-mute text-xs">
        Cada salida toma del catálogo vigente su salida con ducto, su ranura en muro, su cableado y su placa o luminaria, cada uno en la partida de su espacio. Un punto mide una sola instalación.
      </p>
      <label className="mct__campo">
        Zona
        <select className="input" aria-label="Zona de la salida eléctrica del punto" value={zona.id} onChange={(e) => setZonaId(e.target.value)}>
          {p.zonas.map((z) => (
            <option key={z.id} value={z.id}>
              {z.nombre}
            </option>
          ))}
        </select>
      </label>
      <label className="mct__campo">
        Salida
        <select className="input" aria-label="Aparato de la salida eléctrica del punto" value={aparato} onChange={(e) => { setAparato(e.target.value); setVariante(''); setTipo(''); }}>
          {ficha?.aparatos.map((a) => (
            <option key={a.clave} value={a.clave}>
              {a.nombre}
            </option>
          ))}
        </select>
      </label>
      {(elegido?.variantes.length ?? 0) > 1 && (
        <label className="mct__campo">
          Ducto
          <select className="input" aria-label="Variante de la salida eléctrica del punto" value={variante} onChange={(e) => setVariante(e.target.value)}>
            <option value="">La de tu presupuesto</option>
            {elegido?.variantes.map((v) => (
              <option key={v.clave} value={v.clave}>
                {v.clave} · {v.etiqueta}
              </option>
            ))}
          </select>
        </label>
      )}
      {(elegido?.tipos.length ?? 0) > 1 && (
        <label className="mct__campo">
          Tipo
          <select className="input" aria-label="Tipo de la salida eléctrica del punto" value={tipo || elegido?.tipos[0]?.clave || ''} onChange={(e) => setTipo(e.target.value)}>
            {elegido?.tipos.map((t) => (
              <option key={t.clave} value={t.clave}>
                {t.etiqueta}
              </option>
            ))}
          </select>
        </label>
      )}
      <button type="button" className="btn btn--sm" disabled={agregar.isPending} onClick={() => void medir()}>
        Medir una salida eléctrica con este punto
      </button>
    </div>
  );
}

/** En el detalle de una línea: medirla como el recorrido de un ducto o de un cableado. */
export function RecorridoElectricoDeLaLinea(p: Props) {
  const agregar = useAgregarInstalacionElectricaApiV1ZonasDeLosaZonaIdInstalacionesElectricasPost<ErrorApi>();
  const [zonaId, setZonaId] = useState('');
  const [elemento, setElemento] = useState<'REC-DUC' | 'REC-CAB'>('REC-DUC');
  const [tipoDeDucto, setTipoDeDucto] = useState<'poliducto' | 'poliflex'>('poliducto');
  const [diametro, setDiametro] = useState('');
  const [calibre, setCalibre] = useState('');
  const [conductores, setConductores] = useState('');
  const [subida, setSubida] = useState('');
  const ficha = useDefinicionDeLaInstalacionElectricaApiV1BibliotecaDeElementosInstalacionElectricaClaveGet(elemento).data;
  const zona = p.zonas.find((z) => z.id === zonaId) ?? p.zonas[0];
  if (!zona) return null;
  const diametros = ficha?.tipos_de_ducto.find((t) => t.clave === tipoDeDucto)?.diametros ?? [];
  async function medir() {
    if (!zona) return;
    const s = subida.trim() === '' ? undefined : Number(subida.trim().replace(',', '.'));
    if (s !== undefined && !(Number.isFinite(s) && s >= 0 && s <= 30)) {
      p.onError('La subida a Planta Alta va de 0 a 30 m.');
      return;
    }
    const n = conductores.trim() === '' ? undefined : Number(conductores.trim());
    if (elemento === 'REC-CAB' && n !== undefined && !(Number.isInteger(n) && n >= 1 && n <= 6)) {
      p.onError('Los conductores van de 1 a 6.');
      return;
    }
    try {
      const nueva = await agregar.mutateAsync({
        zonaId: zona.id,
        data: {
          elemento_clave: elemento,
          trazo_id: p.trazoId,
          ...(elemento === 'REC-DUC' ? { tipo_de_ducto: tipoDeDucto, ...(diametro && diametros.includes(diametro) ? { diametro } : {}) } : {}),
          ...(elemento === 'REC-CAB' ? { ...(calibre ? { calibre: calibre as '14' | '12' | '10' | '8' } : {}), ...(n === undefined ? {} : { conductores: n }) } : {}),
          ...(s === undefined ? {} : { subida_m: s }),
        },
      });
      refrescarInstalacionesElectricas();
      p.onCambio(`Recorrido de ${elemento === 'REC-DUC' ? 'ducto' : 'cableado'} agregado a «${zona.nombre}» con la longitud de esta línea.${avisoDeLoQueDejo(nueva.dejo_de_contar, 'La línea')}`);
    } catch (err) {
      p.onError(mensaje(err, 'No se pudo tomar la línea como recorrido eléctrico.'));
    }
  }
  return (
    <div className="zonas-losa__trazo" data-testid="recorrido-electrico-de-la-linea">
      <div className="opciones__titulo">Recorrido de ducto o de cableado</div>
      <p className="text-mute text-xs">
        La longitud de esta línea (con la escala del plano) es el largo medido; solo cuenta el exceso sobre el ducto o el cable que ya trae cada salida conectada (las salidas se conectan en el
        panel de la zona). Sin mano de obra por ml. Un trazo mide una sola instalación.
      </p>
      <label className="mct__campo">
        Zona
        <select className="input" aria-label="Zona del recorrido eléctrico de la línea" value={zona.id} onChange={(e) => setZonaId(e.target.value)}>
          {p.zonas.map((z) => (
            <option key={z.id} value={z.id}>
              {z.nombre}
            </option>
          ))}
        </select>
      </label>
      <label className="mct__campo">
        Recorrido de
        <select className="input" aria-label="Clase del recorrido eléctrico de la línea" value={elemento} onChange={(e) => setElemento(e.target.value as 'REC-DUC' | 'REC-CAB')}>
          <option value="REC-DUC">Ducto (poliducto o poliflex)</option>
          <option value="REC-CAB">Cableado (por calibre)</option>
        </select>
      </label>
      {elemento === 'REC-DUC' ? (
        <>
          <label className="mct__campo">
            Tipo de ducto
            <select className="input" aria-label="Tipo de ducto del recorrido de la línea" value={tipoDeDucto} onChange={(e) => { setTipoDeDucto(e.target.value as 'poliducto' | 'poliflex'); setDiametro(''); }}>
              <option value="poliducto">Poliducto reforzado</option>
              <option value="poliflex">Poliflex</option>
            </select>
          </label>
          <label className="mct__campo">
            Diámetro (pulgadas)
            <select className="input" aria-label="Diámetro del recorrido eléctrico de la línea" value={diametro} onChange={(e) => setDiametro(e.target.value)}>
              <option value="">{String(ficha?.parametros_por_defecto.diametro ?? '1/2')}″ (por omisión)</option>
              {diametros.map((d) => (
                <option key={d} value={d}>
                  {d}″
                </option>
              ))}
            </select>
          </label>
        </>
      ) : (
        <>
          <label className="mct__campo">
            Calibre
            <select className="input" aria-label="Calibre del recorrido de la línea" value={calibre} onChange={(e) => setCalibre(e.target.value)}>
              <option value="">{String(ficha?.parametros_por_defecto.calibre ?? '14')} (por omisión)</option>
              {ficha?.calibres.map((c) => (
                <option key={c} value={c}>
                  {c}
                </option>
              ))}
            </select>
          </label>
          <label className="mct__campo">
            Conductores
            <input className="input" inputMode="numeric" aria-label="Conductores del recorrido de la línea" placeholder="2" value={conductores} onChange={(e) => setConductores(e.target.value)} />
          </label>
        </>
      )}
      <label className="mct__campo">
        Subida a Planta Alta (m)
        <input className="input" inputMode="decimal" aria-label="Subida del recorrido eléctrico de la línea" placeholder="0" value={subida} onChange={(e) => setSubida(e.target.value)} />
      </label>
      <button type="button" className="btn btn--sm" disabled={agregar.isPending} onClick={() => void medir()}>
        Medir un recorrido eléctrico con esta línea
      </button>
    </div>
  );
}
