/** Pestaña «Presupuesto»: el árbol del presupuesto medido contra la base; es donde se elige el concepto que se mide. */

import type { ComponentProps, Dispatch, SetStateAction } from "react";

import { ErrorBanner } from "@/lib/ErrorBanner";

import { ArbolPresupuesto } from "../ArbolPresupuesto";
import { DisenoDePrototipo } from "./DisenoDePrototipo";
import { PartesDelPresupuesto } from "./PartesDelPresupuesto";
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
}: Props) {
  return (
    <>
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
