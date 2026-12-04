/** Pestaña «Elementos»: la biblioteca de elementos. Su pantalla está en el área de trabajo. */

import { PanelDeBiblioteca } from '../elementos/PanelDeBiblioteca';

interface Props {
  readonly elegido: string | null;
  readonly onElegir: (clave: string) => void;
}

export function PestanaElementos({ elegido, onElegir }: Props) {
  return <PanelDeBiblioteca elegida={elegido} onElegir={onElegir} />;
}
