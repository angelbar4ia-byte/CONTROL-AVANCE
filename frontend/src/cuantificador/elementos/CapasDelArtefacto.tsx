/**
 * «Acabados» del artefacto (A1e): la pila de capas de cada cara, con su corte dibujado, sus claves y los m² por metro de muro que el servidor
 * midió en el muro de muestra. Lo que se cambia entra al borrador, como los demás campos: se guarda (y versiona) con la plantilla.
 */

import { useState } from 'react';

import { useListarCapasApiV1CapasDeAcabadoGet } from '@/api/generado/acabados-del-muro-por-capas/acabados-del-muro-por-capas';
import type { CapaDeComposicion } from '@/api/generado/modelo';
import { fmtNum } from '@/lib/formato';

import { type CapaElegida, type CapasPorCara, type CaraDeCapa, m2PorMetro } from './capas';
import { CatalogoDeCapas } from './CatalogoDeCapas';
import { CorteDeCapas } from './CorteDeCapas';
import { ListaDeCapas } from './ListaDeCapas';

interface Props {
  readonly capas: CapasPorCara;
  readonly ubicacion: string;
  readonly editable: boolean;
  readonly puedeEditarCatalogo: boolean;
  readonly onCambio: (capas: CapasPorCara) => void;
  /** Lo que el servidor midió en el muro de muestra y de qué largo es. */
  readonly medidas: readonly CapaDeComposicion[];
  readonly largoM: number;
  /** Lo que el servidor rechazó de las capas, con su motivo: se muestra aquí, donde se están editando. */
  readonly error?: string | null;
}

export function CapasDelArtefacto({ capas, ubicacion, editable, puedeEditarCatalogo, onCambio, medidas, largoM, error }: Props) {
  const catalogo = useListarCapasApiV1CapasDeAcabadoGet();
  const [verCatalogo, setVerCatalogo] = useState(false);
  // La maqueta aprobada pone la fachada a la izquierda.
  const pretil = ubicacion === 'pretil';
  // Dónde se usa cada lista: la cara de un muro la decide el plano, no el artefacto.
  const columnas: readonly { cara: CaraDeCapa; titulo: string; donde: string }[] = [
    { cara: 'fachada', titulo: 'Fachada', donde: 'En las caras que dan a la calle.' },
    pretil
      ? { cara: 'interior', titulo: 'Hacia la azotea', donde: 'En la cara que da a la azotea.' }
      : { cara: 'interior', titulo: 'Interior', donde: 'En las caras que dan a un cuarto.' },
  ];

  function detalle(cara: CaraDeCapa) {
    return (c: CapaElegida) => {
      const claves = c.conceptos.map((x) => x.clave).join(', ');
      const medida = m2PorMetro(medidas, cara, c.uid, largoM);
      let texto: string;
      if (medida) texto = medida.map((m) => `${m.clave} ${fmtNum(m.m2)} m²`).join(' · ');
      else if (medidas.length === 0) texto = `${claves} · Sin medir todavía`;
      // El muro de muestra no tiene esta cara: no hay nada que medir en ella.
      else if (!medidas.some((m) => m.cara === cara)) texto = claves;
      else texto = `${claves} · Sin medir todavía`;
      return <span className="mono">{texto}</span>;
    };
  }

  return (
    <div className="mct__bloque capas" role="group" aria-label="Acabados del artefacto">
      <div className="capas__cabecera">
        <h3>Acabados</h3>
        <button type="button" className="btn btn--ghost btn--sm" onClick={() => setVerCatalogo(true)}>
          Capas de la organización
        </button>
      </div>
      {/* Solo lo que habla de las capas: lo demás ya se dice en su sitio. */}
      {error && /capa/i.test(error) && (
        <p className="text-sm mct__error" role="alert">
          {error}
        </p>
      )}
      {catalogo.isError && (
        <p className="text-sm mct__error" role="alert">
          No se pudo leer el catálogo de capas.
        </p>
      )}
      <div className="capas__caras">
        {columnas.map(({ cara, titulo, donde }) => (
          <section key={cara} className="capas__cara" aria-label={titulo} data-cara={cara}>
            <h4>{titulo}</h4>
            <p className="text-mute text-xs">{donde}</p>
            <CorteDeCapas capas={capas[cara]} etiqueta={titulo.toLowerCase()} />
            <ListaDeCapas
              cara={cara}
              etiqueta={titulo.toLowerCase()}
              capas={capas[cara]}
              otras={capas[cara === 'interior' ? 'fachada' : 'interior']}
              catalogo={catalogo.data ?? []}
              editable={editable}
              onCambio={(nuevas) => onCambio({ ...capas, [cara]: nuevas })}
              detalle={detalle(cara)}
            />
          </section>
        ))}
      </div>
      <p className="text-mute text-xs">Metros cuadrados por cada metro de muro.</p>
      {verCatalogo && <CatalogoDeCapas puedeEditar={puedeEditarCatalogo} onCerrar={() => setVerCatalogo(false)} />}
    </div>
  );
}
