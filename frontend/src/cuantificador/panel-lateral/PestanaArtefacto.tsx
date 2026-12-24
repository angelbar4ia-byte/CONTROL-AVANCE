/** Pestañas «Artefacto» (plantillas de muro) y «Paramétrico» (sus modelos, en el área de trabajo). */

import { PanelDePlantillas } from '../elementos/PanelDePlantillas';
import type { Pestana } from './pestanas';

interface Props {
  readonly pestana: Extract<Pestana, 'artefacto' | 'parametrico'>;
  readonly plantillaElegida: string | null;
  readonly onElegirPlantilla: (id: string) => void;
  readonly puedeCrearPlantillas: boolean;
  readonly obraId: string;
}

export function PestanaArtefacto({ pestana, plantillaElegida, onElegirPlantilla, puedeCrearPlantillas, obraId }: Props) {
  return pestana === 'artefacto' ? (
    <PanelDePlantillas elegida={plantillaElegida} onElegir={onElegirPlantilla} puedeCrear={puedeCrearPlantillas} obraId={obraId} />
  ) : (
    <p className="text-mute text-sm" style={{ padding: 10, margin: 0 }}>
      Paramétrico: los modelos paramétricos de la obra. Su pantalla está en el área de trabajo.
    </p>
  );
}
