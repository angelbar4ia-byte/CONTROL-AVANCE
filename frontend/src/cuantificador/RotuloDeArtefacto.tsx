/**
 * El artefacto con que se traza, siempre visible en el pie de la paleta Construir (aunque el panel de opciones esté plegado):
 * «Trazando con: Muro confinado tipo I · v2 · validada · Nivel 1 · Obra gris». Sin plantilla se dice en ámbar y se avisa que el muro no
 * sumará castillos ni cadenas. Un clic abre la plantilla en la pestaña «Artefacto».
 */

import { type DatosDeArtefacto, rotuloDeTrazo } from './elementos/nombreDelArtefacto';

interface Props {
  readonly artefacto: DatosDeArtefacto | null;
  readonly nivel: string | null;
  readonly etapa: string | null;
  readonly onAbrir: () => void;
}

export function RotuloDeArtefacto({ artefacto, nivel, etapa, onAbrir }: Props) {
  const sin = artefacto === null;
  return (
    <div className={sin ? 'paleta__artefacto is-sin-plantilla' : 'paleta__artefacto'} data-testid="rotulo-de-artefacto" data-con-plantilla={sin ? 'no' : 'si'}>
      <button
        type="button"
        className="paleta__artefacto-boton"
        title={sin ? 'Elegir una plantilla en la pestaña Artefacto' : 'Abrir esta plantilla en la pestaña Artefacto'}
        onClick={onAbrir}
      >
        {rotuloDeTrazo(artefacto, nivel, etapa)}
      </button>
      {sin && (
        <span className="text-xs" data-testid="aviso-sin-plantilla">
          Sin plantilla el muro no suma castillos ni cadenas.
        </span>
      )}
    </div>
  );
}
