/**
 * Los orígenes de instalación de una hoja (3.3): el punto de donde parte el recorrido de cada servicio (el centro de carga, la toma de agua, la bajada sanitaria, el tanque de gas).
 * Las salidas autotrazan su recorrido hacia el origen MÁS CERCANO de su servicio; sin origen la salida no trae recorrido y avisa. El origen NO se cobra (es solo un destino).
 *
 * `OrigenesDeInstalacion` lista, cambia y quita los orígenes de la hoja; `OrigenDelPunto` marca un punto del plano como origen. Solo Control de obra marca, cambia y quita; los demás leen.
 */

import { useState } from 'react';

import type { ErrorApi } from '@/api/cliente';
import {
  useCambiarOrigenApiV1OrigenesDeInstalacionOrigenIdPut,
  useMarcarOrigenApiV1PlanosPlanoIdOrigenesDeInstalacionPost,
  useOrigenesDeLaHojaApiV1PlanosPlanoIdOrigenesDeInstalacionGet,
  useQuitarOrigenApiV1OrigenesDeInstalacionOrigenIdDelete,
} from '@/api/generado/instalaciones-autotrazadas/instalaciones-autotrazadas';

import { nombreDeServicio, refrescarAutotrazo, SERVICIOS_DE_INSTALACION, type ServicioDeInstalacion } from './autotrazo';

interface Props {
  readonly planoId: string;
  readonly puedeEditar: boolean;
  readonly onCambio: (aviso: string) => void;
  readonly onError: (mensaje: string) => void;
}

const mensaje = (err: unknown, defecto: string) => (err instanceof Error ? err.message : defecto);

export function OrigenesDeInstalacion({ planoId, puedeEditar, onCambio, onError }: Props) {
  const consulta = useOrigenesDeLaHojaApiV1PlanosPlanoIdOrigenesDeInstalacionGet(planoId, { query: { enabled: planoId !== '' } });
  const cambiar = useCambiarOrigenApiV1OrigenesDeInstalacionOrigenIdPut<ErrorApi>();
  const quitar = useQuitarOrigenApiV1OrigenesDeInstalacionOrigenIdDelete<ErrorApi>();
  const origenes = consulta.data ?? [];
  if (origenes.length === 0 && !puedeEditar) return null;

  async function cambiarServicio(id: string, servicio: ServicioDeInstalacion) {
    try {
      await cambiar.mutateAsync({ origenId: id, data: { servicio } });
      refrescarAutotrazo();
      onCambio(`Origen ${nombreDeServicio(servicio).toLowerCase()}: los recorridos automáticos se rehicieron.`);
    } catch (err) {
      onError(mensaje(err, 'No se pudo cambiar el origen.'));
    }
  }

  async function quitarOrigen(id: string) {
    try {
      await quitar.mutateAsync({ origenId: id });
      refrescarAutotrazo();
      onCambio('Origen quitado: los recorridos automáticos buscaron otro origen o se quitaron.');
    } catch (err) {
      onError(mensaje(err, 'No se pudo quitar el origen.'));
    }
  }

  return (
    <section className="zonas-losa" aria-label="Orígenes de las instalaciones" data-testid="origenes-de-instalacion">
      <div className="estacion__subencabezado">
        <span className="estacion__subtitulo">Orígenes de las instalaciones</span>
      </div>
      <p className="text-mute text-xs">
        De cada salida sale su recorrido hasta el origen más cercano de su servicio: el centro de carga, la toma de agua, la bajada sanitaria o el tanque de gas. Marca el punto en el plano y
        elige «Usar como origen»; el origen no se cobra.
      </p>
      {origenes.length === 0 && <p className="text-mute text-xs">Esta hoja no tiene orígenes: las salidas no traen recorrido hasta que marques uno.</p>}
      {origenes.map((o) => (
        <div key={o.id} className="row" style={{ gap: 6, alignItems: 'center' }} data-testid="origen-de-instalacion" data-servicio={o.servicio}>
          <strong className="text-xs">{o.nombre || 'Origen'}</strong>
          <select
            className="input"
            aria-label={`Servicio del origen ${o.nombre || o.id.slice(0, 4)}`}
            disabled={!puedeEditar || cambiar.isPending}
            value={o.servicio}
            onChange={(e) => void cambiarServicio(o.id, e.target.value as ServicioDeInstalacion)}
          >
            {SERVICIOS_DE_INSTALACION.map((s) => (
              <option key={s.clave} value={s.clave}>
                {s.nombre}
              </option>
            ))}
          </select>
          {puedeEditar && (
            <button type="button" className="btn btn--sm" aria-label={`Quitar el origen ${o.nombre || o.id.slice(0, 4)}`} disabled={quitar.isPending} onClick={() => void quitarOrigen(o.id)}>
              Quitar
            </button>
          )}
        </div>
      ))}
    </section>
  );
}

interface PuntoProps {
  readonly planoId: string;
  readonly trazoId: string;
  readonly onCambio: (aviso: string) => void;
  readonly onError: (mensaje: string) => void;
}

/** En el detalle de un punto: marcarlo como el origen de un servicio. */
export function OrigenDelPunto({ planoId, trazoId, onCambio, onError }: PuntoProps) {
  const marcar = useMarcarOrigenApiV1PlanosPlanoIdOrigenesDeInstalacionPost<ErrorApi>();
  const [servicio, setServicio] = useState<ServicioDeInstalacion>('electrica');
  const [nombre, setNombre] = useState('');
  const elegido = SERVICIOS_DE_INSTALACION.find((s) => s.clave === servicio);

  async function usar() {
    try {
      await marcar.mutateAsync({ planoId, data: { servicio, trazo_id: trazoId, ...(nombre.trim() !== '' ? { nombre: nombre.trim() } : {}) } });
      refrescarAutotrazo();
      onCambio(`Origen ${nombreDeServicio(servicio).toLowerCase()} marcado: las salidas de ese servicio trazan su recorrido hasta aquí.`);
    } catch (err) {
      onError(mensaje(err, 'No se pudo marcar el origen.'));
    }
  }

  return (
    <div className="zonas-losa__trazo" data-testid="origen-del-punto">
      <div className="opciones__titulo">Usar como origen de una instalación</div>
      <p className="text-mute text-xs">
        Es hacia donde van los recorridos de las salidas de ese servicio ({elegido?.origen}). No se cobra y un punto es el origen de un solo servicio.
      </p>
      <label className="mct__campo">
        Servicio
        <select className="input" aria-label="Servicio del origen del punto" value={servicio} onChange={(e) => setServicio(e.target.value as ServicioDeInstalacion)}>
          {SERVICIOS_DE_INSTALACION.map((s) => (
            <option key={s.clave} value={s.clave}>
              {s.nombre}
            </option>
          ))}
        </select>
      </label>
      <label className="mct__campo">
        Nombre (opcional)
        <input className="input" maxLength={60} aria-label="Nombre del origen del punto" value={nombre} onChange={(e) => setNombre(e.target.value)} />
      </label>
      <button type="button" className="btn btn--sm" disabled={marcar.isPending} onClick={() => void usar()}>
        Usar este punto como origen
      </button>
    </div>
  );
}
