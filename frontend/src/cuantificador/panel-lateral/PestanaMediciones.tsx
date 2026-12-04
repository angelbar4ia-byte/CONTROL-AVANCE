/** Pestaña «Mediciones»: las mediciones del plano (la capa sombra) y su destino. */

import {
  getListarElementosApiV1ElementosGetQueryKey,
  getListarMedicionesApiV1PlanosPlanoIdMedicionesGetQueryKey,
} from '@/api/generado/mediciones/mediciones';
import type { ActividadRespuesta, ElementoRespuesta, MedicionRespuesta } from '@/api/generado/modelo';
import { queryClient } from '@/app/queryClient';

import { PanelDeMediciones } from '../PanelDeMediciones';
import type { MatrizActiva } from './pestanas';

interface Props {
  readonly planoElegido: string;
  readonly mediciones: readonly MedicionRespuesta[];
  readonly cargando: boolean;
  readonly actividades: readonly ActividadRespuesta[];
  readonly elementos: readonly ElementoRespuesta[];
  readonly conceptoEnFoco: string | undefined;
  readonly matrizActiva: MatrizActiva | null;
  readonly actividadDeFoco: ActividadRespuesta | undefined;
  readonly unidadEnFoco: string | null | undefined;
  /** Las actividades aún se están leyendo: sin su unidad no se sabe si la medición se asigna sola. */
  readonly actividadesCargando: boolean;
  readonly medicionActivaId: string | null;
  readonly onActivarMedicion: (medicion: MedicionRespuesta | null) => void;
  readonly onPedirDestino: () => void;
  readonly setAviso: (mensaje: string) => void;
  /** Vuelve a leer los trazos del plano y lo que depende de ellos. */
  readonly invalidarTrazos: () => void;
}

export function PestanaMediciones({
  planoElegido,
  mediciones,
  cargando,
  actividades,
  elementos,
  conceptoEnFoco,
  matrizActiva,
  actividadDeFoco,
  unidadEnFoco,
  actividadesCargando,
  medicionActivaId,
  onActivarMedicion,
  onPedirDestino,
  setAviso,
  invalidarTrazos,
}: Props) {
  return (
    <PanelDeMediciones
      planoId={planoElegido}
      mediciones={mediciones}
      cargando={cargando}
      actividades={actividades}
      elementos={elementos}
      conceptoEnFoco={conceptoEnFoco}
      destino={
        conceptoEnFoco
          ? {
              actividadId: conceptoEnFoco,
              ...(matrizActiva ? { matrizId: matrizActiva.id } : {}),
              nombre: matrizActiva
                ? `${matrizActiva.clave}`
                : `${actividadDeFoco?.concepto_clave ?? ''} ${actividadDeFoco?.descripcion ?? ''}`.trim(),
              unidad: unidadEnFoco ?? null,
            }
          : null
      }
      destinoCargando={!!conceptoEnFoco && !matrizActiva && !actividadDeFoco && actividadesCargando}
      onPedirDestino={onPedirDestino}
      activaId={medicionActivaId}
      onActivar={onActivarMedicion}
      onCambio={(aviso) => {
        if (aviso) setAviso(aviso);
        void queryClient.invalidateQueries({
          queryKey: getListarMedicionesApiV1PlanosPlanoIdMedicionesGetQueryKey(planoElegido),
        });
        void queryClient.invalidateQueries({ queryKey: getListarElementosApiV1ElementosGetQueryKey() });
        invalidarTrazos();
      }}
      onError={(mensaje) => setAviso(mensaje)}
    />
  );
}
