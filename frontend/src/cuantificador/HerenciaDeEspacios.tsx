/**
 * Espacios por prototipo (0149, B-113): lo que cada casa hereda del prototipo y cómo lo decide.
 *
 * - Cada espacio base del prototipo se ve en la obra como «hereda del prototipo», «propio (desvinculado)», «esta casa no lo hereda» o «aún sin heredar».
 * - Control de obra puede **desvincular** (copia propia ajustable que ya no sigue al prototipo), **volver a heredar** (descarta los ajustes) o **no heredar** y, si quiere,
 *   crear un espacio nuevo en su lugar. Las dos últimas descartan algo de la obra: antes se muestra lo que se pierde y se pide confirmar.
 * - Los avisos de la herencia (el prototipo cambió, se heredó un espacio, una rama no tiene equivalente…) se leen y se marcan como leídos.
 * - Control de obra también dibuja aquí el espacio base del prototipo: crea, cambia o borra; las casas lo reciben con la versión que se publica y se actualizan a mano.
 *
 * No calcula nada: pinta lo que responde el servidor.
 */

import { useState } from 'react';

import type { ErrorApi } from '@/api/cliente';
import { queryClient } from '@/app/queryClient';
import {
  useAvisosDeEspaciosApiV1ObrasObraIdEspaciosAvisosGet,
  useBorrarEspacioBaseApiV1EspaciosBasePlantillaIdDelete,
  useCambiarEspacioBaseApiV1EspaciosBasePlantillaIdPut,
  useCrearEspacioBaseApiV1PrototiposPrototipoIdEspaciosPost,
  useDesvincularEspacioApiV1EspaciosEspacioIdDesvincularPost,
  useEspaciosDelPrototipoApiV1PrototiposPrototipoIdEspaciosGet,
  useHerenciaDeLaObraApiV1ObrasObraIdEspaciosHerenciaGet,
  useHeredarEspacioBaseApiV1ObrasObraIdEspaciosHerenciaPlantillaIdHeredarPost,
  useImpactoDeLaHerenciaApiV1EspaciosEspacioIdHerenciaImpactoGet,
  useMarcarAvisosDeEspaciosApiV1ObrasObraIdEspaciosAvisosLeidosPost,
  useNoHeredarEspacioApiV1EspaciosEspacioIdNoHeredarPost,
  useVolverAHeredarEspacioApiV1EspaciosEspacioIdVolverAHeredarPost,
} from '@/api/generado/espacios-por-prototipo/espacios-por-prototipo';
import type { EspacioBase, PlantillaEnLaObra } from '@/api/generado/modelo';

import { VersionDeLaObra, VersionesDelPrototipo } from './VersionesDePrototipo';
import { nombreDelTipo, opcionesDeTipo } from './tiposDeEspacio';
import { useTiposDeEspacio } from './useTiposDeEspacio';
import {
  AYUDA_DEL_ESTADO,
  NOMBRE_DEL_ESTADO,
  areaTecleada,
  resumenDeCasas,
  textoDeLaConfirmacion,
} from './herenciaDeEspacios';

function mensaje(err: unknown, defecto: string): string {
  return err instanceof Error ? err.message : defecto;
}

/** Todo lo que cambia al tocar la herencia: los espacios, la herencia, los trazos, las zonas y lo medido. */
function refrescar() {
  for (const parte of ['/espacios', '/prototipos', '/trazos', 'zonas-de-losa', '/cuantificacion']) {
    void queryClient.invalidateQueries({ predicate: (q) => JSON.stringify(q.queryKey).includes(parte) });
  }
}

interface Comunes {
  readonly puedeEditar: boolean;
  readonly onCambio: (aviso: string) => void;
  readonly onError: (mensaje: string) => void;
}

interface Pendiente {
  readonly accion: 'volver_a_heredar' | 'no_heredar';
  readonly plantilla: PlantillaEnLaObra;
}

/** La advertencia previa a una acción destructiva: pide al servidor qué se pierde y qué se conserva, y exige confirmar. */
function Confirmacion({
  pendiente,
  onCancelar,
  onConfirmar,
  ocupado,
}: {
  readonly pendiente: Pendiente;
  readonly onCancelar: () => void;
  readonly onConfirmar: (nuevo: { nombre: string } | null) => void;
  readonly ocupado: boolean;
}) {
  const { accion, plantilla } = pendiente;
  const impacto = useImpactoDeLaHerenciaApiV1EspaciosEspacioIdHerenciaImpactoGet(
    plantilla.espacio_id ?? '',
    { accion },
    { query: { enabled: plantilla.espacio_id !== null } },
  );
  const [nuevo, setNuevo] = useState('');
  const datos = impacto.data;
  const titulo = accion === 'volver_a_heredar' ? `Volver a heredar «${plantilla.nombre}»` : `No heredar «${plantilla.nombre}»`;
  return (
    <div
      className="zonas-losa__form"
      role="alertdialog"
      aria-label={titulo}
      data-testid="confirmar-herencia"
      data-destructivo={datos?.destructivo ? 'si' : 'no'}
    >
      <strong>{titulo}</strong>
      {!datos && <span className="text-mute text-sm">Calculando lo que se pierde…</span>}
      {datos && (
        <p className="text-sm" data-testid="que-se-pierde">
          {datos.destructivo ? '⚠ ' : ''}
          {textoDeLaConfirmacion(datos.pierde, datos.conserva)}
        </p>
      )}
      {accion === 'no_heredar' && (
        <label className="mct__campo">
          Espacio nuevo en su lugar (opcional)
          <input className="input" aria-label="Nombre del espacio nuevo" value={nuevo} onChange={(e) => setNuevo(e.target.value)} />
        </label>
      )}
      <div className="row" style={{ gap: 6 }}>
        <button
          type="button"
          className="btn btn--sm btn--primary"
          disabled={!datos || ocupado}
          onClick={() => onConfirmar(accion === 'no_heredar' && nuevo.trim() !== '' ? { nombre: nuevo.trim() } : null)}
        >
          {accion === 'volver_a_heredar' ? 'Confirmar: volver a heredar' : 'Confirmar: no heredar'}
        </button>
        <button type="button" className="btn btn--sm" onClick={onCancelar}>
          Cancelar
        </button>
      </div>
    </div>
  );
}

function AvisosDeLaHerencia({ obraId, onError }: { readonly obraId: string; readonly onError: (m: string) => void }) {
  const avisos = useAvisosDeEspaciosApiV1ObrasObraIdEspaciosAvisosGet(obraId, { solo_sin_leer: true });
  const marcar = useMarcarAvisosDeEspaciosApiV1ObrasObraIdEspaciosAvisosLeidosPost<ErrorApi>();
  const lista = avisos.data ?? [];
  if (lista.length === 0) return null;
  async function leidos() {
    try {
      await marcar.mutateAsync({ obraId, data: {} });
      refrescar();
    } catch (err) {
      onError(mensaje(err, 'No se pudieron marcar los avisos.'));
    }
  }
  return (
    <div className="zonas-losa__trazo" role="status" data-testid="avisos-de-herencia">
      <div className="opciones__titulo">Avisos del prototipo ({lista.length})</div>
      <ul className="text-sm" style={{ margin: 0, paddingLeft: 18 }}>
        {lista.map((a) => (
          <li key={a.id} data-aviso={a.tipo}>
            {a.mensaje}
          </li>
        ))}
      </ul>
      <button type="button" className="btn btn--sm" disabled={marcar.isPending} onClick={() => void leidos()}>
        Marcar avisos como leídos
      </button>
    </div>
  );
}

/** Dibujar el espacio base del prototipo: Control de obra crea, cambia o borra; es un borrador hasta publicar una versión. */
function EspaciosBaseDelPrototipo({ prototipoId, puedeEditar, onCambio, onError }: Comunes & { readonly prototipoId: string }) {
  const lista = useEspaciosDelPrototipoApiV1PrototiposPrototipoIdEspaciosGet(prototipoId);
  const crear = useCrearEspacioBaseApiV1PrototiposPrototipoIdEspaciosPost<ErrorApi>();
  const cambiar = useCambiarEspacioBaseApiV1EspaciosBasePlantillaIdPut<ErrorApi>();
  const borrar = useBorrarEspacioBaseApiV1EspaciosBasePlantillaIdDelete<ErrorApi>();
  const [editando, setEditando] = useState<string | 'nuevo' | null>(null);
  const [borrando, setBorrando] = useState<EspacioBase | null>(null);
  const [nombre, setNombre] = useState('');
  const catalogo = useTiposDeEspacio();
  const [tipo, setTipo] = useState('recamara');
  const [area, setArea] = useState('');
  const bases = lista.data ?? [];

  function abrir(b: EspacioBase | null) {
    setNombre(b?.nombre ?? '');
    setTipo(b?.tipo ?? 'recamara');
    setArea(b?.area_m2 ? String(Number(b.area_m2)) : '');
    setEditando(b ? b.id : 'nuevo');
  }

  async function guardar() {
    const limpio = nombre.trim();
    const m2 = areaTecleada(area);
    if (limpio === '') return onError('Captura el nombre del espacio base.');
    if (m2 === undefined) return onError('Los m² van de más de 0 a 100000.');
    try {
      const datos = { nombre: limpio, tipo, area_m2: m2 };
      const r =
        editando === 'nuevo'
          ? await crear.mutateAsync({ prototipoId, data: datos })
          : await cambiar.mutateAsync({ plantillaId: editando ?? '', data: datos });
      setEditando(null);
      refrescar();
      void r;
      onCambio(`Espacio base «${limpio}» guardado como borrador: llega a las casas al publicar una versión y actualizarlas.`);
    } catch (err) {
      onError(mensaje(err, 'No se pudo guardar el espacio base.'));
    }
  }

  async function quitar(b: EspacioBase) {
    try {
      const r = await borrar.mutateAsync({ plantillaId: b.id });
      setBorrando(null);
      refrescar();
      onCambio(`Espacio base «${b.nombre}» borrado: ${r.hereda} casa(s) lo conservan como espacio propio.`);
    } catch (err) {
      onError(mensaje(err, 'No se pudo borrar el espacio base.'));
    }
  }

  return (
    <details data-testid="espacios-base-del-prototipo">
      <summary className="text-sm">Espacios base del prototipo ({bases.length})</summary>
      {bases.length === 0 && (
        <div className="text-mute text-sm">El prototipo no tiene espacios base: lo que dibujes aquí llega a las casas con la próxima versión.</div>
      )}
      {bases.map((b) => (
        <div
          key={b.id}
          className="row"
          style={{ gap: 6, flexWrap: 'wrap', alignItems: 'center' }}
          data-testid="espacio-base"
          data-espacio-base={b.nombre}
        >
          <strong>{b.nombre}</strong>
          <span className="badge badge--outline">{nombreDelTipo(b.tipo, catalogo)}</span>
          <span className="text-mute text-xs">
            v{b.version} · {resumenDeCasas(b)}
          </span>
          {puedeEditar && (
            <>
              <button type="button" className="btn btn--sm" aria-label={`Editar el espacio base ${b.nombre}`} onClick={() => abrir(b)}>
                Editar
              </button>
              <button type="button" className="btn btn--sm" aria-label={`Borrar el espacio base ${b.nombre}`} onClick={() => setBorrando(b)}>
                Borrar
              </button>
            </>
          )}
        </div>
      ))}
      {borrando && (
        <div className="zonas-losa__form" role="alertdialog" aria-label={`Borrar el espacio base ${borrando.nombre}`} data-testid="confirmar-borrar-base">
          <p className="text-sm">
            ⚠ Borrar «{borrando.nombre}» del prototipo: las {borrando.hereda} casa(s) que lo heredan lo siguen teniendo en su versión y, al actualizarse a una versión sin él, lo conservan como espacio propio, con todo lo asignado, y reciben un
            aviso. Las {borrando.desvinculadas} desvinculadas no cambian.
          </p>
          <div className="row" style={{ gap: 6 }}>
            <button type="button" className="btn btn--sm btn--primary" disabled={borrar.isPending} onClick={() => void quitar(borrando)}>
              Confirmar: borrar el espacio base
            </button>
            <button type="button" className="btn btn--sm" onClick={() => setBorrando(null)}>
              Cancelar
            </button>
          </div>
        </div>
      )}
      {puedeEditar && editando === null && (
        <button type="button" className="btn btn--sm" onClick={() => abrir(null)}>
          Agregar espacio base
        </button>
      )}
      {puedeEditar && editando !== null && (
        <div className="zonas-losa__form" role="group" aria-label={editando === 'nuevo' ? 'Nuevo espacio base' : 'Editar espacio base'}>
          <label className="mct__campo">
            Nombre del espacio base
            <input className="input" aria-label="Nombre del espacio base" value={nombre} onChange={(e) => setNombre(e.target.value)} />
          </label>
          <label className="mct__campo">
            Tipo
            <select className="input" aria-label="Tipo del espacio base" value={tipo} onChange={(e) => setTipo(e.target.value)}>
              {opcionesDeTipo(catalogo, tipo).map((t) => (
                <option key={t.clave} value={t.clave}>
                  {t.nombre}
                </option>
              ))}
            </select>
          </label>
          <label className="mct__campo">
            m² (opcional)
            <input className="input" inputMode="decimal" aria-label="m² del espacio base" value={area} onChange={(e) => setArea(e.target.value)} />
          </label>
          <p className="text-mute text-xs">
            Es un borrador: llega a las casas con la próxima versión que publiques, y cada casa se actualiza a mano. Las ya asignadas no cambian solas.
          </p>
          <div className="row" style={{ gap: 6 }}>
            <button type="button" className="btn btn--sm btn--primary" disabled={crear.isPending || cambiar.isPending} onClick={() => void guardar()}>
              Guardar espacio base
            </button>
            <button type="button" className="btn btn--sm" onClick={() => setEditando(null)}>
              Cancelar
            </button>
          </div>
        </div>
      )}
    </details>
  );
}

interface Props extends Comunes {
  readonly obraId: string;
}

export function HerenciaDeEspacios({ obraId, puedeEditar, onCambio, onError }: Props) {
  const consulta = useHerenciaDeLaObraApiV1ObrasObraIdEspaciosHerenciaGet(obraId, { query: { enabled: obraId !== '' } });
  const desvincular = useDesvincularEspacioApiV1EspaciosEspacioIdDesvincularPost<ErrorApi>();
  const volver = useVolverAHeredarEspacioApiV1EspaciosEspacioIdVolverAHeredarPost<ErrorApi>();
  const noHeredar = useNoHeredarEspacioApiV1EspaciosEspacioIdNoHeredarPost<ErrorApi>();
  const heredar = useHeredarEspacioBaseApiV1ObrasObraIdEspaciosHerenciaPlantillaIdHeredarPost<ErrorApi>();
  const [pendiente, setPendiente] = useState<Pendiente | null>(null);
  const datos = consulta.data;
  if (!datos || datos.prototipo_id === null) return null;
  const prototipoId = datos.prototipo_id;

  async function hacer(accion: () => Promise<unknown>, aviso: string, falla: string) {
    try {
      await accion();
      setPendiente(null);
      refrescar();
      onCambio(aviso);
    } catch (err) {
      onError(mensaje(err, falla));
    }
  }

  const ocupado = desvincular.isPending || volver.isPending || noHeredar.isPending || heredar.isPending;

  function confirmar(nuevo: { nombre: string } | null) {
    if (!pendiente || pendiente.plantilla.espacio_id === null) return;
    const { accion, plantilla } = pendiente;
    const espacioId = plantilla.espacio_id as string;
    if (accion === 'volver_a_heredar') {
      void hacer(
        () => volver.mutateAsync({ espacioId, data: { confirmar: true } }),
        `«${plantilla.nombre}» vuelve a seguir al prototipo.`,
        'No se pudo volver a heredar.',
      );
    } else {
      void hacer(
        () => noHeredar.mutateAsync({ espacioId, data: { confirmar: true, nuevo: nuevo ? { nombre: nuevo.nombre } : null } }),
        `Esta casa ya no hereda «${plantilla.nombre}»${nuevo ? `; nació «${nuevo.nombre}» en su lugar` : ''}.`,
        'No se pudo dejar de heredar el espacio.',
      );
    }
  }

  return (
    <section className="zonas-losa" aria-label="Espacios del prototipo" data-testid="herencia-de-espacios">
      <div className="estacion__subencabezado">
        <span className="estacion__subtitulo">Espacios del prototipo {datos.prototipo_clave}</span>
      </div>
      <p className="text-mute text-xs">
        Cada espacio del prototipo llega a esta casa con la versión que tomó. Puedes dejarlo que la siga (hereda), ajustarlo por tu cuenta (desvincular) o no tenerlo y crear uno nuevo.
        {datos.arbol_propio && ' Esta obra usa su propio árbol: las ramas del espacio se llevan a él por posición.'}
        {!puedeEditar && ' Solo Control de obra lo decide.'}
      </p>
      <VersionDeLaObra obraId={obraId} puedeEditar={puedeEditar} onCambio={onCambio} onError={onError} />
      <AvisosDeLaHerencia obraId={obraId} onError={onError} />
      {datos.plantillas.length === 0 && <div className="text-mute text-sm">El prototipo no tiene espacios base.</div>}
      {datos.plantillas.map((p) => (
        <div
          key={p.plantilla_id}
          className="row"
          style={{ gap: 6, flexWrap: 'wrap', alignItems: 'center' }}
          data-testid="espacio-del-prototipo"
          data-espacio={p.nombre}
          data-estado={p.estado}
        >
          <strong>{p.nombre}</strong>
          <span className={p.estado === 'hereda' ? 'badge badge--ok' : 'badge badge--outline'} title={AYUDA_DEL_ESTADO[p.estado]}>
            {NOMBRE_DEL_ESTADO[p.estado]}
          </span>
          {p.desfasado && (
            <span className="badge badge--warn" title="El prototipo cambió después de que esta copia se desvinculó; no se actualiza sola.">
              El prototipo cambió (v{p.version})
            </span>
          )}
          {p.motivo_omitido === 'nombre_repetido' && <span className="text-mute text-xs">ya hay uno con ese nombre en la obra</span>}
          {puedeEditar && p.estado === 'hereda' && p.espacio_id && (
            <>
              <button
                type="button"
                className="btn btn--sm"
                aria-label={`Desvincular ${p.nombre}`}
                disabled={ocupado}
                onClick={() =>
                  void hacer(
                    () => desvincular.mutateAsync({ espacioId: p.espacio_id as string }),
                    `«${p.nombre}» ya no sigue al prototipo: ahora se ajusta aquí.`,
                    'No se pudo desvincular.',
                  )
                }
              >
                Desvincular
              </button>
              <button
                type="button"
                className="btn btn--sm"
                aria-label={`No heredar ${p.nombre}`}
                disabled={ocupado}
                onClick={() => setPendiente({ accion: 'no_heredar', plantilla: p })}
              >
                No heredar
              </button>
            </>
          )}
          {puedeEditar && p.estado === 'desvinculado' && p.espacio_id && (
            <>
              <button
                type="button"
                className="btn btn--sm"
                aria-label={`Volver a heredar ${p.nombre}`}
                disabled={ocupado}
                onClick={() => setPendiente({ accion: 'volver_a_heredar', plantilla: p })}
              >
                Volver a heredar
              </button>
              <button
                type="button"
                className="btn btn--sm"
                aria-label={`No heredar ${p.nombre}`}
                disabled={ocupado}
                onClick={() => setPendiente({ accion: 'no_heredar', plantilla: p })}
              >
                No heredar
              </button>
            </>
          )}
          {puedeEditar && (p.estado === 'omitido' || p.estado === 'sin_heredar') && (
            <button
              type="button"
              className="btn btn--sm"
              aria-label={`Heredar ${p.nombre}`}
              disabled={ocupado}
              onClick={() =>
                void hacer(
                  () => heredar.mutateAsync({ obraId, plantillaId: p.plantilla_id }),
                  `Esta casa hereda «${p.nombre}».`,
                  'No se pudo heredar el espacio.',
                )
              }
            >
              Heredar
            </button>
          )}
        </div>
      ))}
      {pendiente && <Confirmacion pendiente={pendiente} ocupado={ocupado} onCancelar={() => setPendiente(null)} onConfirmar={confirmar} />}
      <EspaciosBaseDelPrototipo prototipoId={prototipoId} puedeEditar={puedeEditar} onCambio={onCambio} onError={onError} />
      <VersionesDelPrototipo prototipoId={prototipoId} puedeEditar={puedeEditar} onCambio={onCambio} onError={onError} />
    </section>
  );
}
