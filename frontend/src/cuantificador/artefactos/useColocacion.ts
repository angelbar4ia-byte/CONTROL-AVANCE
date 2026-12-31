/** Colocar artefactos en el plano: cuál está activo («Trazando con»), cuántos se han puesto, y lo puesto en la hoja. */

import { useQueryClient } from '@tanstack/react-query';
import { useCallback, useEffect, useRef, useState } from 'react';

import type { ErrorApi } from '@/api/cliente';
import {
  useArtefactosDelPlanoApiV1PlanosPlanoIdArtefactosGet,
  useColocarArtefactosApiV1PlanosPlanoIdArtefactosPost,
  useColocarJuegoApiV1PlanosPlanoIdJuegosPost,
  useQuitarArtefactoDelVanoApiV1VanosVanoIdArtefactoDelete,
  verArtefactoApiV1ArtefactosArtefactoIdGet,
  usePonerArtefactoEnVanoApiV1VanosVanoIdArtefactoPut,
} from '@/api/generado/artefactos/artefactos';
import type { Artefacto, ArtefactoColocado, ColocarArtefactosPeticion, FuenteTrazo, Juego, JuegoColocado } from '@/api/generado/modelo';
import { esperaLaPrimera } from '../dibujo/espera';
import type { Punto } from '../geometria';

import { ES_DE_ARTEFACTOS } from './EditorDeArtefacto';

/** La lista mientras no llega: siempre la misma, para que lo que depende de ella no se rehaga en cada pintada. */
const SIN_COLOCADOS: readonly ArtefactoColocado[] = [];

export function useColocacion(planoId: string, onAviso: (aviso: string) => void) {
  const qc = useQueryClient();
  const [activo, setActivo] = useState<Artefacto | null>(null);
  const [puestos, setPuestos] = useState(0);
  const [juego, setJuego] = useState<Juego | null>(null);
  /** El tipo con que se ponen los siguientes (dúplex, intemperie…); vacío: el primero del artefacto. */
  const [tipo, setTipo] = useState('');
  /** Los clics que aún se están guardando: se dibujan al momento. */
  const [pendientes, setPendientes] = useState<readonly { readonly id: number; readonly punto: Punto; readonly de: Artefacto | null }[]>([]);
  const cola = useRef<Promise<unknown>>(Promise.resolve());
  const siguiente = useRef(0);
  const juegoLlamada = useColocarJuegoApiV1PlanosPlanoIdJuegosPost<ErrorApi>();
  const consulta = useArtefactosDelPlanoApiV1PlanosPlanoIdArtefactosGet(planoId, { query: { enabled: planoId !== '' } });
  const colocarLlamada = useColocarArtefactosApiV1PlanosPlanoIdArtefactosPost<ErrorApi>();
  const enVano = usePonerArtefactoEnVanoApiV1VanosVanoIdArtefactoPut<ErrorApi>();
  const quitarDeVano = useQuitarArtefactoDelVanoApiV1VanosVanoIdArtefactoDelete<ErrorApi>();
  useEffect(() => setPuestos(0), [activo?.id]);

  const refrescar = useCallback(() => void qc.invalidateQueries({ predicate: (q) => ES_DE_ARTEFACTOS(q.queryKey) }), [qc]);

  const elegir = useCallback((a: Artefacto | null) => {
    setActivo(a);
    setJuego(null);
    setTipo('');
    setPuestos(0);
  }, []);

  const elegirJuego = useCallback((j: Juego) => {
    setActivo(null);
    setJuego(j);
    setPuestos(0);
  }, []);

  /** Guarda en el orden de los clics, uno detrás de otro; el punto se ve mientras se guarda. */
  function encolar(punto: Punto, de: Artefacto | null, guardar: () => Promise<void>): void {
    const id = ++siguiente.current;
    setPendientes((p) => [...p, { id, punto, de }]);
    cola.current = cola.current
      .then(guardar)
      .catch((e: unknown) => onAviso(e instanceof Error ? e.message : 'No se pudo colocar.'))
      .finally(() => setPendientes((p) => p.filter((x) => x.id !== id)));
  }
  /** Se resuelve cuando todo lo pedido ya está guardado. */
  const esperar = () => cola.current;

  /** Un trazo con su artefacto, sin ventana. Devuelve lo puesto, o `null` si no se pudo. */
  async function colocar(
    geometriaWkt: string,
    versionPlano: number,
    con: Artefacto | null = activo,
    conTipo: string = tipo,
  ): Promise<ArtefactoColocado | null> {
    if (!con) return null;
    try {
      const [hecho] = await colocarLlamada.mutateAsync({
        planoId,
        data: {
          artefacto_id: con.autorizacion.se_traza_con_id ?? con.id,
          version_plano: versionPlano,
          instancias: [{ geometria_wkt: geometriaWkt, ...(conTipo ? { tipo: conTipo } : {}) }],
        },
      });
      setPuestos((n) => n + 1);
      refrescar();
      return hecho ?? null;
    } catch (e) {
      onAviso(e instanceof Error ? e.message : 'No se pudo colocar el artefacto.');
      return null;
    }
  }

  async function mandar(planoDestino: string, data: ColocarArtefactosPeticion): Promise<string> {
    const [hecho] = await colocarLlamada.mutateAsync({ planoId: planoDestino, data });
    refrescar();
    if (!hecho?.trazo_id) throw new Error('No se pudo colocar el artefacto.');
    return hecho.trazo_id;
  }

  /** Vuelve a poner lo que ya estaba (deshacer un borrado, rehacer): su versión, su tipo, sus elementos y su espacio. Devuelve el trazo nuevo. */
  function recolocar(planoDestino: string, puesto: ArtefactoColocado, wkt: string, versionPlano: number, fuente: FuenteTrazo): () => Promise<string> {
    const data: ColocarArtefactosPeticion = {
      artefacto_id: puesto.artefacto_id,
      version_plano: versionPlano,
      fuente,
      restaurar: true,
      instancias: [{ geometria_wkt: wkt, tipo: puesto.tipo, espacio_id: puesto.espacio_id, opciones: puesto.opciones, giro_grados: puesto.giro_grados, subida_m: puesto.subida_m ?? null }],
    };
    return () => mandar(planoDestino, data);
  }

  /**
   * Una pieza nueva como otra («Copiar en lote»): lleva la versión que hoy se traza, con el mismo tipo y lo que se le cambió, en lo que esa versión
   * conserve. La primera llamada la pone; las siguientes (rehacer) repiten exactamente la misma.
   */
  async function copiaDe(planoDestino: string, puesto: ArtefactoColocado, wkt: string, versionPlano: number): Promise<() => Promise<string>> {
    const suya = await verArtefactoApiV1ArtefactosArtefactoIdGet(puesto.artefacto_id);
    const hoy = suya.autorizacion.se_traza_con_id;
    if (!hoy) throw new Error(suya.autorizacion.aviso ?? 'Este artefacto todavía no se puede trazar.');
    const ficha = hoy === suya.id ? suya : await verArtefactoApiV1ArtefactosArtefactoIdGet(hoy);
    const opciones = Object.fromEntries(
      Object.entries(puesto.opciones).flatMap(([uid, cambio]) => {
        const elemento = ficha.elementos.find((e) => e.uid === uid);
        if (!elemento) return [];
        const sigue = elemento.conceptos.some((c) => c.concepto_id === cambio.concepto_id);
        return [[uid, sigue ? cambio : { va: cambio.va }]];
      }),
    );
    const data: ColocarArtefactosPeticion = {
      artefacto_id: hoy,
      version_plano: versionPlano,
      restaurar: true,
      instancias: [
        { geometria_wkt: wkt, tipo: ficha.tipos.some((t) => t.clave === puesto.tipo) ? puesto.tipo : null, opciones, giro_grados: puesto.giro_grados, subida_m: puesto.subida_m ?? null },
      ],
    };
    return () => mandar(planoDestino, data);
  }

  /** Pone el artefacto activo en una puerta o ventana. Devuelve cómo deshacerlo (con lo que hubiera antes) y rehacerlo, o `null` si no se pudo. */
  async function ponerEnVano(vanoId: string): Promise<{ deshacer: () => Promise<void>; rehacer: () => Promise<void> } | null> {
    if (!activo) return null;
    const antes = (consulta.data ?? []).find((c) => c.vano_id === vanoId) ?? null;
    const data = { artefacto_id: activo.autorizacion.se_traza_con_id ?? activo.id, restaurar: true };
    const poner = async () => {
      await enVano.mutateAsync({ vanoId, data });
      refrescar();
    };
    try {
      await enVano.mutateAsync({ vanoId, data: { artefacto_id: data.artefacto_id } });
      setPuestos((n) => n + 1);
      refrescar();
    } catch (e) {
      onAviso(e instanceof Error ? e.message : 'No se pudo poner el artefacto.');
      return null;
    }
    return {
      deshacer: async () => {
        if (antes) {
          await enVano.mutateAsync({
            vanoId,
            data: { artefacto_id: antes.artefacto_id, tipo: antes.tipo, espacio_id: antes.espacio_id, opciones: antes.opciones, restaurar: true },
          });
        } else await quitarDeVano.mutateAsync({ vanoId });
        setPuestos((n) => Math.max(0, n - 1));
        refrescar();
      },
      rehacer: async () => {
        await poner();
        setPuestos((n) => n + 1);
      },
    };
  }

  /** Muchos de un mismo mueble en una sola llamada (buscar los iguales): hasta 200. Devuelve sus trazos y lo que no trajo recorrido. */
  async function colocarVarios(
    planoDestino: string, con: Artefacto, puntos: readonly string[], versionPlano: number, conTipo: string,
  ): Promise<{ ids: string[]; avisos: string[] }> {
    const hechos = await colocarLlamada.mutateAsync({
      planoId: planoDestino,
      data: {
        artefacto_id: con.autorizacion.se_traza_con_id ?? con.id,
        version_plano: versionPlano,
        instancias: puntos.map((geometria_wkt) => ({ geometria_wkt, ...(conTipo ? { tipo: conTipo } : {}) })),
      },
    });
    refrescar();
    return { ids: hechos.flatMap((h) => (h.trazo_id ? [h.trazo_id] : [])), avisos: hechos.flatMap((h) => (h.aviso_de_recorrido ? [h.aviso_de_recorrido] : [])) };
  }

  /** Un juego entero, acomodado por el servidor dentro del cuarto del punto. */
  async function colocarJuego(planoDestino: string, j: Juego, punto: string, versionPlano: number): Promise<JuegoColocado> {
    const hecho = await juegoLlamada.mutateAsync({ planoId: planoDestino, data: { juego_id: j.id, version_plano: versionPlano, geometria_wkt: punto } });
    setPuestos((n) => n + 1);
    refrescar();
    return hecho;
  }

  return { juego, tipo, setTipo, elegirJuego, pendientes, encolar, esperar, colocarVarios, colocarJuego, activo, puestos, elegir, colocar, ponerEnVano, recolocar, copiaDe, colocados: consulta.data ?? SIN_COLOCADOS, cargando: consulta.isLoading, esperando: esperaLaPrimera(consulta), refrescar, descontar: () => setPuestos((n) => Math.max(0, n - 1)) };
}
