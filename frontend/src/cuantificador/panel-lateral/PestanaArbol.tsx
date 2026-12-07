/** Pestaña «Árbol»: los conceptos de la obra (alta, peso, cambio de unidad). Solo quien pone peso. */

import { getEstadoDeCuantificacionApiV1ObrasObraIdCuantificacionGetQueryKey } from '@/api/generado/cuantificacion/cuantificacion';
import { getActividadesDeObraApiV1ObrasObraIdActividadesGetQueryKey } from '@/api/generado/torre/torre';
import type { ActividadRespuesta } from '@/api/generado/modelo';
import { queryClient } from '@/app/queryClient';

import { AltaDeConcepto } from '../AltaDeConcepto';
import { capituloSugerido } from '../capituloSugerido';
import { PanelDelArbol } from '../PanelDelArbol';

interface Props {
  readonly obraId: string;
  readonly actividades: readonly ActividadRespuesta[];
  readonly medidaPorActividad: ReadonlyMap<string, string | number | null | undefined>;
  readonly setAviso: (mensaje: string) => void;
}

export function PestanaArbol({ obraId, actividades, medidaPorActividad, setAviso }: Props) {
  return (
    <>
      <div className="estacion__subencabezado">
        <span className="estacion__subtitulo">Conceptos de la obra</span>
        <AltaDeConcepto
          capitulo={capituloSugerido(actividades.map((a) => a.concepto_clave))}
          onError={(m) => setAviso(m)}
          onPropuesto={(descripcion) => setAviso(`Concepto «${descripcion}» propuesto: queda pendiente en la bandeja de Control de obra.`)}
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
