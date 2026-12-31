/** La paleta de instalaciones: cargar los muebles, validarlos, los juegos y los muebles por grupo. Elegir uno lo deja listo: cada clic en el plano pone uno. */

import { useQueryClient } from '@tanstack/react-query';
import { useState } from 'react';

import type { ErrorApi } from '@/api/cliente';
import {
  useBorrarJuegoApiV1JuegosJuegoIdDelete,
  useCargarMueblesApiV1ArtefactosMueblesPost,
  useListarArtefactosApiV1ArtefactosGet,
  useListarJuegosApiV1JuegosGet,
} from '@/api/generado/artefactos/artefactos';
import type { Artefacto, CargaDeMuebles, Juego } from '@/api/generado/modelo';
import { useSesion } from '@/app/sesion';
import { ErrorBanner } from '@/lib/ErrorBanner';

import { ES_DE_ARTEFACTOS } from './EditorDeArtefacto';
import { esLineaPrincipal, porGrupo, sePuedePoner } from './instalaciones';
import { claseDeLinea } from './marcas';
import { ValidarMuebles } from './ValidarMuebles';
import { SimboloDelMueble } from './SimboloDelMueble';

interface Props {
  readonly elegido: string | null;
  readonly juegoElegido: string | null;
  readonly onElegir: (artefacto: Artefacto) => void;
  readonly onElegirJuego: (juego: Juego) => void;
}

export function PaletaDeInstalaciones({ elegido, juegoElegido, onElegir, onElegirJuego }: Props) {
  const qc = useQueryClient();
  const { sesion } = useSesion();
  const lista = useListarArtefactosApiV1ArtefactosGet();
  const juegos = useListarJuegosApiV1JuegosGet();
  const cargar = useCargarMueblesApiV1ArtefactosMueblesPost<ErrorApi>();
  const borrarJuego = useBorrarJuegoApiV1JuegosJuegoIdDelete<ErrorApi>();
  const [carga, setCarga] = useState<CargaDeMuebles | null>(null);
  const [validando, setValidando] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const puedeCargar = sesion?.rol === 'control_obra' || sesion?.rol === 'costos';
  const puedeValidar = sesion?.rol === 'control_obra';
  const refrescar = () => void qc.invalidateQueries({ predicate: (q) => ES_DE_ARTEFACTOS(q.queryKey) || JSON.stringify(q.queryKey).includes('juegos') });

  async function hacer(accion: () => Promise<unknown>) {
    setError(null);
    try {
      await accion();
      refrescar();
    } catch (e) {
      setError(e instanceof Error ? e.message : 'No se pudo.');
    }
  }

  if (lista.isLoading) return <p className="text-mute text-sm">Cargando las instalaciones…</p>;
  if (lista.isError)
    return (
      <p className="text-sm" role="alert">
        No se pudieron cargar las instalaciones.
      </p>
    );
  const grupos = porGrupo(lista.data ?? []);
  const sinValidar = grupos.flatMap((g) => g.muebles).filter((a) => !sePuedePoner(a));
  return (
    <div className="instalaciones" data-testid="paleta-de-instalaciones">
      <div className="row instalaciones__acciones">
        {puedeCargar && (
          <button type="button" className="btn btn--sm" disabled={cargar.isPending} onClick={() => void hacer(async () => setCarga(await cargar.mutateAsync()))}>
            {cargar.isPending ? 'Cargando…' : 'Cargar muebles de instalación'}
          </button>
        )}
        {puedeValidar && sinValidar.length > 0 && (
          <button type="button" className="btn btn--sm btn--primary" onClick={() => setValidando(true)}>
            {sinValidar.some(esLineaPrincipal) ? 'Validar muebles y líneas' : 'Validar muebles'} ({sinValidar.length})
          </button>
        )}
      </div>
      {error && <ErrorBanner mensaje={error} />}
      {carga && (
        <div className="instalaciones__carga text-xs" role="status">
          <p>
            {carga.creados.length === 1 ? '1 artefacto nuevo' : `${carga.creados.length} artefactos nuevos`}
            {carga.existentes > 0 && ` · ${carga.existentes} ya estaban`}
          </p>
          {carga.omitidos.length > 0 && (
            // La lista puede ser larga (un catálogo a medias): plegada, para no empujar la paleta.
            <details>
              <summary>{carga.omitidos.length === 1 ? '1 cosa no entró' : `${carga.omitidos.length} cosas no entraron`}: ver por qué</summary>
              <ul>
                {carga.omitidos.map((o) => (
                  <li key={`${o.mueble}-${o.elemento ?? ''}`}>
                    {o.mueble}
                    {o.elemento ? ` · ${o.elemento}` : ''}: {o.motivo}
                  </li>
                ))}
              </ul>
            </details>
          )}
        </div>
      )}
      {grupos.length === 0 && <p className="text-mute text-sm">Todavía no hay muebles de instalación en tu catálogo.</p>}
      {(juegos.data?.length ?? 0) > 0 && (
        <section aria-label="Juegos de muebles">
          <h4 className="instalaciones__grupo">Juegos</h4>
          <ul className="instalaciones__lista">
            {juegos.data!.map((j) => (
              <li key={j.id}>
                <button type="button" className="instalaciones__mueble" aria-pressed={juegoElegido === j.id} disabled={!j.listo} onClick={() => onElegirJuego(j)}>
                  <span className="instalaciones__simbolo">{j.piezas.length}</span>
                  <span>
                    {j.nombre}
                    {!j.listo && <span className="instalaciones__falta">Falta validar: {j.faltan.join(', ')}</span>}
                  </span>
                </button>
                {puedeCargar && (
                  <button
                    type="button"
                    className="btn btn--ghost btn--sm instalaciones__quitar"
                    aria-label={`Borrar el juego ${j.nombre}`}
                    onClick={() => {
                      if (window.confirm(`¿Borrar el juego «${j.nombre}»? Lo ya puesto en los planos se queda.`))
                        void hacer(() => borrarJuego.mutateAsync({ juegoId: j.id }));
                    }}
                  >
                    ×
                  </button>
                )}
              </li>
            ))}
          </ul>
        </section>
      )}
      {grupos.map((g) => (
        <section key={g.grupo} aria-label={g.grupo}>
          <h4 className="instalaciones__grupo">{g.grupo}</h4>
          <ul className="instalaciones__lista">
            {g.muebles.map((a) => (
              <li key={a.id}>
                <button
                  type="button"
                  className="instalaciones__mueble"
                  aria-pressed={elegido === a.id}
                  disabled={!sePuedePoner(a)}
                  onClick={() => onElegir(a)}
                >
                  <span className={esLineaPrincipal(a) ? `instalaciones__simbolo is-linea-principal is-linea-${claseDeLinea(a.simbolo)}` : 'instalaciones__simbolo'}>
                    <SimboloDelMueble nombre={a.nombre} simbolo={a.simbolo} linea={esLineaPrincipal(a)} />
                  </span>
                  <span>
                    {a.nombre}
                    {!sePuedePoner(a) && <span className="instalaciones__falta">{a.autorizacion.aviso ?? 'Falta validarlo.'}</span>}
                  </span>
                </button>
              </li>
            ))}
          </ul>
        </section>
      ))}
      {validando && (
        <ValidarMuebles
          muebles={sinValidar}
          onCerrar={() => setValidando(false)}
          onValidados={() => {
            setValidando(false);
            refrescar();
          }}
        />
      )}
    </div>
  );
}
