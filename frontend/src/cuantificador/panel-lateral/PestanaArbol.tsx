/** Pestaña «Árbol»: los conceptos de la obra (alta, peso, cambio de unidad). Solo quien pone peso. */

import { getEstadoDeCuantificacionApiV1ObrasObraIdCuantificacionGetQueryKey } from '@/api/generado/cuantificacion/cuantificacion';
import { getActividadesDeObraApiV1ObrasObraIdActividadesGetQueryKey } from '@/api/generado/torre/torre';
import type { ActividadRespuesta } from '@/api/generado/modelo';
import { queryClient } from '@/app/queryClient';

import { AltaDeConcepto } from '../AltaDeConcepto';
import { PanelDelArbol } from '../PanelDelArbol';
import type { MatrizActiva } from './pestanas';

interface Props {
  readonly obraId: string;
  readonly actividades: readonly ActividadRespuesta[];
  readonly medidaPorActividad: ReadonlyMap<string, string | number | null | undefined>;
  readonly setAviso: (mensaje: string) => void;
  readonly setMatrizActiva: (matriz: MatrizActiva | null) => void;
  readonly setConceptoActivo: (actividadId: string) => void;
}

export function PestanaArbol({ obraId, actividades, medidaPorActividad, setAviso, setMatrizActiva, setConceptoActivo }: Props) {
  return (
    <>
      <div className="estacion__subencabezado">
        <span className="estacion__subtitulo">Conceptos de la obra</span>
        <AltaDeConcepto
          obraId={obraId}
          onError={(m) => setAviso(m)}
          onCreado={(actividadId, claveNueva) => {
            void queryClient.invalidateQueries({
              queryKey: getEstadoDeCuantificacionApiV1ObrasObraIdCuantificacionGetQueryKey(obraId),
            });
            void queryClient.invalidateQueries({
              queryKey: getActividadesDeObraApiV1ObrasObraIdActividadesGetQueryKey(obraId),
            });
            setMatrizActiva(null);
            setConceptoActivo(actividadId);
            setAviso(`Concepto ${claveNueva} creado: llega sin cantidad, se mide en el plano.`);
          }}
        />
      </div>
      <PanelDelArbol
        obraId={obraId}
        actividades={actividades}
        medidaPorActividad={medidaPorActividad}
        onCambio={(aviso) => {
          setAviso(aviso);
          void queryClient.invalidateQueries({
            queryKey: getActividadesDeObraApiV1ObrasObraIdActividadesGetQueryKey(obraId),
          });
          void queryClient.invalidateQueries({
            queryKey: getEstadoDeCuantificacionApiV1ObrasObraIdCuantificacionGetQueryKey(obraId),
          });
        }}
        onError={(m) => setAviso(m)}
      />
    </>
  );
}
