/**
 * Pestaña «Árbol»: la estructura del presupuesto de la obra (nivel → etapa → partida). Ya no lleva cotas ni número de nivel (viven en el
 * engrane del nivel, en Planos), ni trazos, espacios ni elementos. Se queda con el alta de conceptos y el cambio de unidad mientras no se
 * decida dónde van (pregunta P1 del plan). Solo quien pone peso.
 */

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
