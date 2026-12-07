/** Pestaña «Elementos»: la biblioteca de elementos. Su pantalla está en el área de trabajo. */

import { PanelDeBiblioteca } from '../elementos/PanelDeBiblioteca';

interface Props {
  readonly elegido: string | null;
  readonly onElegir: (clave: string) => void;
  readonly rol?: string | null;
}

export function PestanaElementos({ elegido, onElegir, rol }: Props) {
  return <PanelDeBiblioteca elegida={elegido} onElegir={onElegir} rol={rol} />;
}
