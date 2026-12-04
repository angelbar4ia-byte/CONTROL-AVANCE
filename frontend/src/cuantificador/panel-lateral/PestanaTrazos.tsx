/** Pestaña «Trazos»: la lista de trazos del plano y los paneles que se usan sobre ellos (elementos, zonas, fachada, paramétricos, vanos). */

import type { ComponentProps } from 'react';

import type { ElementoRespuesta, VanoEnPlanoRespuesta } from '@/api/generado/modelo';
import type { Herramienta } from '../geometria';

import { PanelDeElementos } from '../PanelDeElementos';
import { PanelDeFachadaPorBandas } from '../FachadaPorBandas';
import { PanelDeParametricos } from '../PanelDeParametricos';
import { TrazosDelPlano } from '../TrazosDelPlano';
import { VanosDelPlano } from '../VanosDelPlano';
import { PanelDeZonasDeLosa, type PorColocar } from '../ZonasDeLosa';

interface Props {
  readonly planoElegido: string;
  readonly obraId: string;
  readonly rol: string | null;
  readonly puedePonerPeso: boolean;
  // La lista de trazos.
  readonly trazos: ComponentProps<typeof TrazosDelPlano>['trazos'];
  readonly trazoElegidoId: string | null;
  readonly opcionesDeLaLista: ComponentProps<typeof TrazosDelPlano>['opciones'];
  readonly onElegirTrazo: (trazoId: string) => void;
  // Elementos con peso.
  readonly elementos: readonly ElementoRespuesta[];
  readonly onRecargarElementos: () => void;
  // Zonas de losa: «Dibujar losa», «Colocar punto de nivel», bajadas y pendientes.
  readonly zonaPorColocar: PorColocar | null;
  readonly setZonaPorColocar: (zona: PorColocar | null) => void;
  readonly setElementoPorColocar: (elemento: null) => void;
  readonly cambiarHerramienta: (herramienta: Herramienta) => void;
  // Paramétricos.
  readonly elementoPorColocarId: string | null;
  readonly elementoAVer: string | null;
  readonly onColocarElemento: NonNullable<ComponentProps<typeof PanelDeParametricos>['onColocar']>;
  // Fachada por bandas: se recalcula cuando cambian los trazos o los vanos.
  readonly huellaDeLaFachada: string;
  // Vanos colocados.
  readonly vanos: readonly VanoEnPlanoRespuesta[];
  readonly vanoElegidoId: string | null;
  readonly nombreDeTrazoPorId: (trazoId: string) => string;
  readonly elegirVano: (id: string | null) => void;
  // Avisos y recarga.
  readonly setAviso: (mensaje: string) => void;
  readonly invalidarTrazos: () => void;
}

export function PestanaTrazos({
  planoElegido,
  obraId,
  rol,
  puedePonerPeso,
  trazos,
  trazoElegidoId,
  opcionesDeLaLista,
  onElegirTrazo,
  elementos,
  onRecargarElementos,
  zonaPorColocar,
  setZonaPorColocar,
  setElementoPorColocar,
  cambiarHerramienta,
  elementoPorColocarId,
  elementoAVer,
  onColocarElemento,
  huellaDeLaFachada,
  vanos,
  vanoElegidoId,
  nombreDeTrazoPorId,
  elegirVano,
  setAviso,
  invalidarTrazos,
}: Props) {
  return (
    <>
      <TrazosDelPlano trazos={trazos} elegidoId={trazoElegidoId} opciones={opcionesDeLaLista} onElegir={onElegirTrazo} />
      <PanelDeElementos
        elementos={elementos}
        puedePonerPeso={puedePonerPeso}
        onCambio={(aviso) => {
          onRecargarElementos();
          if (aviso) setAviso(aviso);
        }}
        onError={(m) => setAviso(m)}
      />
      <PanelDeZonasDeLosa
        planoId={planoElegido}
        obraId={obraId}
        puedeEditar={rol === 'control_obra'}
        rol={rol}
        colocando={zonaPorColocar}
        onColocar={(c) => {
          setZonaPorColocar(c);
          if (c) {
            setElementoPorColocar(null);
            cambiarHerramienta(c.tipo === 'losa' ? 'rectangulo' : c.tipo === 'pendiente' ? 'linea' : 'punto');
            setAviso(
              c.tipo === 'losa'
                ? `Traza el área de la losa de «${c.nombre}». Esc termina.`
                : c.tipo === 'bajada'
                  ? 'Un clic en el plano por cada bajada pluvial del relleno. Esc termina.'
                  : c.tipo === 'pendiente'
                    ? 'Traza la línea de pendiente hacia la bajada (de lo alto a la bajada). Esc termina.'
                    : 'Un clic en el plano por cada punto de nivel exterior. Esc termina.',
            );
          }
        }}
        onCambio={(a) => {
          setAviso(a);
          invalidarTrazos();
        }}
        onError={(m) => setAviso(m)}
      />
      <PanelDeFachadaPorBandas planoId={planoElegido} huella={huellaDeLaFachada} />
      <PanelDeParametricos
        planoId={planoElegido}
        puedeDefinir={puedePonerPeso}
        puedeAutorizar={rol === 'control_obra'}
        onCambio={(aviso) => {
          if (aviso) setAviso(aviso);
        }}
        onError={(m) => setAviso(m)}
        onColocar={onColocarElemento}
        colocandoId={elementoPorColocarId}
        abrirId={elementoAVer}
      />
      <VanosDelPlano
        vanos={vanos}
        elegidoId={vanoElegidoId}
        nombreDelMuro={nombreDeTrazoPorId}
        onElegir={(id) => {
          cambiarHerramienta('seleccionar');
          elegirVano(id);
        }}
      />
    </>
  );
}
