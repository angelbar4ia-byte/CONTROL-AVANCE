/** Pestaña «Presupuesto»: el árbol del presupuesto medido contra la base; es donde se elige el concepto que se mide. */

import type { ComponentProps, Dispatch, SetStateAction } from "react";

import { ErrorBanner } from "@/lib/ErrorBanner";

import { ArbolPresupuesto } from "../ArbolPresupuesto";
import { DisenoDePrototipo } from "./DisenoDePrototipo";
import { PartesDelPresupuesto } from "./PartesDelPresupuesto";
import type { ElementoATrazar, EstadoDelTrazoPorElemento } from "../elementos/porElemento";
import type { MatrizActiva } from "./pestanas";

interface Props {
  readonly obraId: string;
  readonly arbol: ComponentProps<typeof ArbolPresupuesto>["arbol"];
  /** El error al leer el estado de cuantificación, si lo hubo. */
  readonly errorDelEstado: { readonly message: string } | null;
  readonly elegidos: ReadonlySet<string>;
  readonly onLimpiarElegidos: () => void;
  readonly onElegirConceptos: (ids: readonly string[], marcar: boolean) => void;
  readonly conceptoEnFoco: string | undefined;
  readonly conceptoActivo: string | null;
  readonly matrizActiva: MatrizActiva | null;
  readonly setConceptoActivo: Dispatch<SetStateAction<string | null>>;
  readonly setMatrizActiva: (matriz: MatrizActiva | null) => void;
  readonly puedeSolicitarConcepto: boolean;
  /** Abre la guía para elegir del catálogo completo o pedir un concepto nuevo. */
  readonly onElegirConcepto: (modo: "catalogo" | "crear") => void;
  /** Reasignar el concepto de una partida «por reasignar» (solicitud rechazada). */
  readonly onReasignar?: ComponentProps<typeof ArbolPresupuesto>["onReasignar"];
  /** Manera 3 (por elemento): el elemento elegido en Elementos, los conceptos que toman de él (se marcan en la tabla) y qué falta para trazar. */
  readonly elementoATrazar?: ElementoATrazar | null;
  readonly delElemento?: ReadonlySet<string>;
  readonly estadoPorElemento?: EstadoDelTrazoPorElemento | null;
  readonly onSoltarElemento?: () => void;
}

export function PestanaPresupuesto({
  obraId,
  arbol,
  errorDelEstado,
  elegidos,
  onLimpiarElegidos,
  onElegirConceptos,
  conceptoEnFoco,
  conceptoActivo,
  matrizActiva,
  setConceptoActivo,
  setMatrizActiva,
  puedeSolicitarConcepto,
  onElegirConcepto,
  onReasignar,
  elementoATrazar = null,
  delElemento,
  estadoPorElemento = null,
  onSoltarElemento,
}: Props) {
  return (
    <>
      {elementoATrazar && (
        // Alto fijo: dos líneas de una sola fila cada una, haya o no concepto elegido. Si el aviso cambiara de alto, la tabla se movería bajo el puntero en
        // medio de un doble clic (el que abre la matriz) y el segundo clic caería en otra fila.
        <div
          role="status"
          data-testid="elemento-a-trazar"
          title="Los conceptos de la raya verde son los que toman de este elemento. Un clic elige el concepto; doble clic abre su matriz."
          style={{ display: "grid", gap: 2, margin: "0 8px 6px", padding: "4px 8px", borderLeft: "3px solid var(--c-ok, var(--c-accent))", fontSize: "var(--fs-xs)" }}
        >
          <div className="row" style={{ gap: 6, minWidth: 0, flexWrap: "nowrap" }}>
            <span style={{ flex: 1, minWidth: 0, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>
              Elemento a trazar: <strong className="mono">{elementoATrazar.clave}</strong>
              {elementoATrazar.nombre ? ` · ${elementoATrazar.nombre}` : ""}
            </span>
            {onSoltarElemento && (
              <button type="button" className="btn btn--ghost btn--sm" style={{ flex: "none" }} onClick={onSoltarElemento}>
                Soltar
              </button>
            )}
          </div>
          <span className="text-mute" style={{ overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>
            {estadoPorElemento?.tipo === "listo" ? `Concepto: ${estadoPorElemento.clave}` : "Concepto: elige uno de la raya verde"}
          </span>
        </div>
      )}
      <div className="estacion__subencabezado">
        <span className="estacion__subtitulo">
          {elegidos.size === 0
            ? "Medido contra la base"
            : `${elegidos.size} ${elegidos.size === 1 ? "elegido" : "elegidos"}`}
        </span>
        {elegidos.size > 0 && (
          <button
            type="button"
            className="btn btn--ghost btn--sm"
            style={{ marginLeft: "auto" }}
            onClick={onLimpiarElegidos}
          >
            Limpiar
          </button>
        )}
      </div>
      <div
        className="row"
        style={{ gap: 6, padding: "0 8px 6px", flexWrap: "wrap" }}
      >
        <button
          type="button"
          className="btn btn--sm"
          onClick={() => onElegirConcepto("catalogo")}
        >
          Elegir del catálogo
        </button>
        {puedeSolicitarConcepto && (
          <button
            type="button"
            className="btn btn--sm"
            onClick={() => onElegirConcepto("crear")}
          >
            Crear concepto
          </button>
        )}
      </div>
      {/* En un bloque aparte: el árbol no se encoge dentro del panel (sus filas desbordaban sobre lo que sigue). */}
      <div style={{ flex: "none" }}>
        {errorDelEstado ? (
          <div style={{ padding: 8 }}>
            <ErrorBanner mensaje={errorDelEstado.message} />
          </div>
        ) : arbol.length === 0 ? (
          <div className="text-mute text-sm" style={{ padding: 10 }}>
            La obra todavía no tiene actividades: genérala para empezar a medir.
          </div>
        ) : (
          <ArbolPresupuesto
            memoriaId={obraId}
            arbol={arbol}
            elegidos={elegidos}
            onElegir={onElegirConceptos}
            actividadFocoId={conceptoEnFoco}
            onActivar={(id) => {
              setMatrizActiva(null);
              setConceptoActivo((actual) =>
                actual === id && !matrizActiva ? null : id,
              );
            }}
            matrizActivaId={matrizActiva?.id ?? null}
            delElemento={delElemento}
            onReasignar={onReasignar}
            onActivarMatriz={(actividadId, m) => {
              if (matrizActiva?.id === m.id && conceptoActivo === actividadId) {
                setMatrizActiva(null);
                return;
              }
              setConceptoActivo(actividadId);
              setMatrizActiva(m);
            }}
          />
        )}
        <DisenoDePrototipo obraId={obraId} />
        <PartesDelPresupuesto obraId={obraId} />
      </div>
    </>
  );
}
