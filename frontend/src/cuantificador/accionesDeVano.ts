/**
 * Lo que se le puede hacer a un vano ya colocado desde el plano o desde su panel: correrlo por el muro, cambiarle el
 * ancho (la versión del catálogo sigue al ancho), las piezas, la hoja de una puerta, o quitarlo. Todo se puede
 * deshacer y rehacer; al deshacer un «quitar» el vano nace con id nuevo y `vigente` lleva del viejo al nuevo.
 */

import { useRef } from 'react';

import type { ErrorApi } from '@/api/cliente';
import {
  usePonerArtefactoEnVanoApiV1VanosVanoIdArtefactoPut,
  usePonerEnLosQueYaEstanApiV1ObrasObraIdVanosArtefactoPost,
  useQuitarArtefactoDelVanoApiV1VanosVanoIdArtefactoDelete,
  useQuitarDeVanosApiV1ObrasObraIdVanosArtefactoQuitarPost,
} from '@/api/generado/artefactos/artefactos';
import {
  useCambiarAnchoDelVanoApiV1VanosVanoIdAnchoPatch,
  useCambiarConceptoDelVanoApiV1VanosVanoIdConceptoPatch,
  useCambiarJambasDelVanoApiV1VanosVanoIdJambasPatch,
  useCambiarPiezasDelVanoApiV1VanosVanoIdPiezasPatch,
  useColocarVanoApiV1TrazosTrazoIdVanosPost,
  useFijarHojaDelVanoApiV1VanosVanoIdHojaPut,
  useMoverVanoApiV1VanosVanoIdPosicionPatch,
  useQuitarVanoApiV1VanosVanoIdDelete,
} from '@/api/generado/cuantificacion/cuantificacion';
import type { ArtefactoColocado, VanoEnPlanoRespuesta, VanoPeticion } from '@/api/generado/modelo';
import { queryClient } from '@/app/queryClient';

import { ES_DE_ARTEFACTOS } from './artefactos/EditorDeArtefacto';
import { estadoDe, peticionDelVano, type EstadoDelArtefacto } from './artefactosDelVano';
import type { Historial } from './historial';
import type { TipoDeVano } from './vanos';

export type CambioDeHoja = Partial<{ bisagra: number; lado_hoja: number; apertura_grados: number }>;

interface Entradas {
  readonly historial: Historial;
  readonly alCambiarHistorial: () => void;
  readonly avisar: (mensaje: string) => void;
  /** Cambió lo que miden los trazos: volver a leerlos. */
  readonly alCambiarMedidas: () => void;
  readonly vanos: readonly VanoEnPlanoRespuesta[];
  /** Los artefactos puestos en la hoja: deshacer un «quitar» devuelve el vano con el suyo. */
  readonly colocados: readonly ArtefactoColocado[];
}

const num = (x: unknown): number => Number(x);
const redondear = (x: number) => Number(x.toFixed(3));

export function useAccionesDeVano({ historial, alCambiarHistorial, avisar, alCambiarMedidas, vanos, colocados }: Entradas) {
  const mover = useMoverVanoApiV1VanosVanoIdPosicionPatch<ErrorApi>();
  const ancho = useCambiarAnchoDelVanoApiV1VanosVanoIdAnchoPatch<ErrorApi>();
  const piezas = useCambiarPiezasDelVanoApiV1VanosVanoIdPiezasPatch<ErrorApi>();
  const hoja = useFijarHojaDelVanoApiV1VanosVanoIdHojaPut<ErrorApi>();
  const concepto = useCambiarConceptoDelVanoApiV1VanosVanoIdConceptoPatch<ErrorApi>();
  const jambas = useCambiarJambasDelVanoApiV1VanosVanoIdJambasPatch<ErrorApi>();
  const quitarMut = useQuitarVanoApiV1VanosVanoIdDelete<ErrorApi>();
  const colocar = useColocarVanoApiV1TrazosTrazoIdVanosPost<ErrorApi>();
  const ponerArtefacto = usePonerArtefactoEnVanoApiV1VanosVanoIdArtefactoPut<ErrorApi>();
  const quitarArtefacto = useQuitarArtefactoDelVanoApiV1VanosVanoIdArtefactoDelete<ErrorApi>();
  const ponerEnVarios = usePonerEnLosQueYaEstanApiV1ObrasObraIdVanosArtefactoPost<ErrorApi>();
  const quitarEnVarios = useQuitarDeVanosApiV1ObrasObraIdVanosArtefactoQuitarPost<ErrorApi>();
  const alias = useRef(new Map<string, string>());

  const vigente = (id: string): string => {
    let actual = id;
    while (alias.current.has(actual)) actual = alias.current.get(actual) as string;
    return actual;
  };
  const refrescar = () => {
    void queryClient.invalidateQueries({ predicate: (q) => JSON.stringify(q.queryKey).includes('/vanos') || ES_DE_ARTEFACTOS(q.queryKey) });
    alCambiarMedidas();
  };
  const falla = (que: string, err: unknown) => avisar(`No se pudo ${que}: ${err instanceof Error ? err.message : 'error'}`);

  const posicionDe = (v: VanoEnPlanoRespuesta) => num(v.posicion_m ?? 0);
  const hojaDe = (v: VanoEnPlanoRespuesta) => ({
    bisagra: (v.bisagra ?? 1) === -1 ? -1 : 1,
    lado_hoja: (v.lado_hoja ?? 1) === -1 ? -1 : 1,
    apertura_grados: v.apertura_grados ?? 90,
  });

  async function fijarPosicion(id: string, metros: number) {
    await mover.mutateAsync({ vanoId: vigente(id), data: { posicion_m: redondear(Math.max(0, metros)) } });
  }
  async function fijarAncho(id: string, metros: number) {
    return ancho.mutateAsync({ vanoId: vigente(id), data: { ancho_m: redondear(Math.max(0.1, metros)) } });
  }

  /** Correrlo por su muro: `metros` desde el inicio de la línea. No cambia lo que mide. */
  async function moverA(v: VanoEnPlanoRespuesta, metros: number) {
    const antes = posicionDe(v);
    const despues = redondear(Math.max(0, metros));
    if (Math.abs(despues - antes) < 1e-6) return;
    try {
      await fijarPosicion(v.id, despues);
      historial.registrar({
        etiqueta: 'vano movido',
        deshacer: () => fijarPosicion(v.id, antes).then(refrescar),
        rehacer: () => fijarPosicion(v.id, despues).then(refrescar),
      });
      alCambiarHistorial();
      refrescar();
      avisar(`${v.clave} movido sobre el muro: ${despues.toFixed(2)} m desde el inicio.`);
    } catch (err) {
      falla('mover el vano', err);
    }
  }

  /** Cambiarle el ancho. La versión sigue al ancho; `corrimientoM` desplaza el centro (el extremo contrario queda fijo). */
  async function cambiarAncho(v: VanoEnPlanoRespuesta, metros: number, corrimientoM = 0) {
    const antesAncho = num(v.ancho_m);
    const antesPos = posicionDe(v);
    const despuesAncho = redondear(Math.max(0.1, metros));
    const despuesPos = redondear(Math.max(0, antesPos + corrimientoM));
    if (Math.abs(despuesAncho - antesAncho) < 1e-6) return;
    try {
      const r = await fijarAncho(v.id, despuesAncho);
      if (Math.abs(despuesPos - antesPos) > 1e-6) await fijarPosicion(v.id, despuesPos);
      historial.registrar({
        etiqueta: 'vano redimensionado',
        deshacer: async () => {
          await fijarAncho(v.id, antesAncho);
          await fijarPosicion(v.id, antesPos);
          refrescar();
        },
        rehacer: async () => {
          await fijarAncho(v.id, despuesAncho);
          await fijarPosicion(v.id, despuesPos);
          refrescar();
        },
      });
      alCambiarHistorial();
      refrescar();
      const cambioDeVersion =
        r.clave && r.clave !== v.clave ? (r.version_nueva ? ` Versión nueva ${r.clave} en el catálogo.` : ` Corresponde a la versión ${r.clave}.`) : '';
      avisar(`${r.clave ?? v.clave}: ahora de ${despuesAncho} m de ancho.${cambioDeVersion}`);
    } catch (err) {
      falla('cambiar el ancho', err);
    }
  }

  async function cambiarPiezas(v: VanoEnPlanoRespuesta, cuantas: number) {
    const antes = v.piezas;
    if (!Number.isInteger(cuantas) || cuantas < 1 || cuantas === antes) return;
    const poner = (n: number) => piezas.mutateAsync({ vanoId: vigente(v.id), data: { piezas: n } }).then(refrescar);
    try {
      await poner(cuantas);
      historial.registrar({ etiqueta: 'piezas del vano', deshacer: () => poner(antes), rehacer: () => poner(cuantas) });
      alCambiarHistorial();
      avisar(`${v.clave}: ${cuantas} ${cuantas === 1 ? 'pieza' : 'piezas idénticas'}; lo que descuenta se recalculó.`);
    } catch (err) {
      falla('cambiar las piezas', err);
    }
  }

  /** Teclear dónde va: a `distancia` metros de un nodo del tramo (del borde del vano al nodo), como se dice en obra. */
  async function moverAlNodo(v: VanoEnPlanoRespuesta, distancia: number, desde: 'ini' | 'fin') {
    const antes = posicionDe(v);
    try {
      await mover.mutateAsync({ vanoId: vigente(v.id), data: { distancia_m: redondear(Math.max(0, distancia)), desde } });
      refrescar();
      historial.registrar({ etiqueta: 'vano movido', deshacer: () => fijarPosicion(v.id, antes).then(refrescar), rehacer: () => mover.mutateAsync({ vanoId: vigente(v.id), data: { distancia_m: redondear(Math.max(0, distancia)), desde } }).then(refrescar) });
      alCambiarHistorial();
      avisar(`${v.clave}: a ${distancia} m del nodo ${desde === 'ini' ? 'inicial' : 'final'}.`);
    } catch (err) {
      falla('mover el vano', err);
    }
  }

  /** El concepto por pieza de ESTE vano (distinto del de su tipo); `null` lo devuelve al de su tipo. Cambia lo que cuenta cada concepto. */
  async function cambiarConcepto(v: VanoEnPlanoRespuesta, conceptoId: string | null) {
    const antes = v.concepto_propio_id ?? null;
    if (conceptoId === antes) return;
    const poner = (c: string | null) => concepto.mutateAsync({ vanoId: vigente(v.id), data: { concepto_id: c } }).then(refrescar);
    try {
      await poner(conceptoId);
      historial.registrar({ etiqueta: 'concepto del vano', deshacer: () => poner(antes), rehacer: () => poner(conceptoId) });
      alCambiarHistorial();
      avisar(conceptoId === null ? `${v.clave}: vuelve al concepto de su tipo.` : `${v.clave}: concepto propio fijado.`);
    } catch (err) {
      falla('cambiar el concepto del vano', err);
    }
  }

  /** Castillos de jamba de ESTE vano: `true` sí, `false` no, `null` los de su tipo. */
  async function cambiarJambas(v: VanoEnPlanoRespuesta, valor: boolean | null) {
    const antes = v.jambas_propias ?? null;
    if (valor === antes) return;
    const poner = (j: boolean | null) => jambas.mutateAsync({ vanoId: vigente(v.id), data: { jambas: j } }).then(refrescar);
    try {
      await poner(valor);
      historial.registrar({ etiqueta: 'jambas del vano', deshacer: () => poner(antes), rehacer: () => poner(valor) });
      alCambiarHistorial();
      avisar(`${v.clave}: ${valor === null ? 'las jambas siguen a su tipo' : valor ? 'lleva castillos en las jambas' : 'sin castillos en las jambas'}.`);
    } catch (err) {
      falla('cambiar las jambas del vano', err);
    }
  }

  /** La hoja de una puerta: bisagra, lado y apertura. Es dibujo: no cambia lo que descuenta. */
  async function cambiarHoja(v: VanoEnPlanoRespuesta, cambio: CambioDeHoja, etiqueta = 'hoja de la puerta') {
    const antes = hojaDe(v);
    const despues = { ...antes, ...cambio };
    const poner = (h: typeof antes) =>
      hoja
        .mutateAsync({
          vanoId: vigente(v.id),
          data: { bisagra: h.bisagra === -1 ? -1 : 1, lado_hoja: h.lado_hoja === -1 ? -1 : 1, apertura_grados: h.apertura_grados },
        })
        .then(refrescar);
    try {
      await poner(despues);
      historial.registrar({ etiqueta, deshacer: () => poner(antes), rehacer: () => poner(despues) });
      alCambiarHistorial();
      avisar(`${v.clave}: hoja actualizada.`);
    } catch (err) {
      falla('cambiar la hoja', err);
    }
  }

  async function quitar(v: VanoEnPlanoRespuesta) {
    const datos = {
      clave: v.clave,
      tipo: v.tipo as TipoDeVano,
      ancho_m: num(v.ancho_m),
      alto_m: num(v.alto_m),
      antepecho_m: num(v.antepecho_m ?? 0),
      piezas: v.piezas,
      posicion_m: posicionDe(v),
      lado_muro: (v.lado_muro ?? 0) as -1 | 0 | 1,
      // Un castillo sembrado con su elemento lo conserva al deshacer.
      elemento_ref: v.tipo === 'castillo' ? (v.elemento_uid ?? null) : null,
      // Deshacer un «quitar» devuelve también su tipo, su concepto propio y sus jambas.
      version_id: v.version_id ?? null,
      concepto_id: v.concepto_propio_id ?? null,
      jambas: v.jambas_propias ?? null,
    };
    const hojaAntes = hojaDe(v);
    const puesto = colocados.find((c) => c.vano_id === v.id);
    const suyo = puesto ? estadoDe(puesto) : null;
    const recrear = async () => {
      const r = await colocar.mutateAsync({ trazoId: v.trazo_id, data: { ...datos, ...peticionDelVano(suyo) } });
      alias.current.set(v.id, r.vano_id);
      if (v.tipo === 'puerta') {
        await hoja.mutateAsync({ vanoId: r.vano_id, data: hojaAntes as { bisagra: -1 | 1; lado_hoja: -1 | 1; apertura_grados: number } });
      }
      refrescar();
    };
    try {
      await quitarMut.mutateAsync({ vanoId: vigente(v.id) });
      historial.registrar({
        etiqueta: 'vano quitado',
        deshacer: recrear,
        rehacer: async () => {
          await quitarMut.mutateAsync({ vanoId: vigente(v.id) });
          refrescar();
        },
      });
      alCambiarHistorial();
      refrescar();
      avisar(`${v.clave} quitado: el muro vuelve a medir ese descuento. Se puede deshacer.`);
    } catch (err) {
      falla('quitar el vano', err);
    }
  }

  /** Un vano recién colocado: deshacer lo quita y rehacer lo vuelve a poner como se pidió. */
  function colocado(trazoId: string, datos: VanoPeticion, vanoId: string) {
    historial.registrar({
      etiqueta: 'vano colocado',
      deshacer: async () => {
        await quitarMut.mutateAsync({ vanoId: vigente(vanoId) });
        refrescar();
      },
      rehacer: async () => {
        const r = await colocar.mutateAsync({ trazoId, data: datos });
        alias.current.set(vigente(vanoId), r.vano_id);
        refrescar();
      },
    });
    alCambiarHistorial();
  }

  async function fijarArtefacto(vanoId: string, estado: EstadoDelArtefacto | null) {
    if (estado) await ponerArtefacto.mutateAsync({ vanoId: vigente(vanoId), data: { ...estado, restaurar: true } });
    else await quitarArtefacto.mutateAsync({ vanoId: vigente(vanoId) });
    refrescar();
  }

  /** El artefacto de un vano cambió (tipo, un elemento, se quitó) desde su panel: se puede deshacer. */
  function artefactoCambiado(vanoId: string, antes: EstadoDelArtefacto, despues: EstadoDelArtefacto | null) {
    historial.registrar({
      etiqueta: despues ? 'artefacto del vano' : 'artefacto quitado',
      deshacer: () => fijarArtefacto(vanoId, antes),
      rehacer: () => fijarArtefacto(vanoId, despues),
    });
    alCambiarHistorial();
  }

  /** A las puertas y ventanas sin artefacto, el de su tipo. */
  async function ponerEnLosQueEstan(obraId: string, tipo: string | null) {
    try {
      const r = await ponerEnVarios.mutateAsync({ obraId, data: { tipo } });
      const ids = r.vanos.map((v) => v.vano_id);
      if (ids.length > 0) {
        historial.registrar({
          etiqueta: 'artefactos puestos',
          deshacer: async () => {
            await quitarEnVarios.mutateAsync({ obraId, data: { vano_ids: ids.map(vigente) } });
            refrescar();
          },
          rehacer: async () => {
            await ponerEnVarios.mutateAsync({ obraId, data: { vano_ids: ids.map(vigente), tipo } });
            refrescar();
          },
        });
        alCambiarHistorial();
      }
      refrescar();
      const faltan = r.sin_validar > 0 ? ` ${r.sin_validar} esperan a que se valide el suyo.` : '';
      avisar(`${ids.length === 1 ? 'Se puso en 1 puerta o ventana' : `Se puso en ${ids.length} puertas y ventanas`}.${faltan}`);
    } catch (err) {
      falla('poner el artefacto', err);
    }
  }

  const buscar = (id: string) => vanos.find((x) => x.id === id);
  return { colocado, artefactoCambiado, ponerEnLosQueEstan, moverA, moverAlNodo, cambiarAncho, cambiarPiezas, cambiarConcepto, cambiarJambas, cambiarHoja, quitar, buscar, vigente };
}
