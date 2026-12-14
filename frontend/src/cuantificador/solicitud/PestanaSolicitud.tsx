/**
 * Pestaña «Solicitud» del Cuantificador (fase S2 de la solicitud de cambio; D-660).
 *
 * Con esta pestaña abierta el Cuantificador está en modo Solicitud: el residente elige **qué pide** (más cantidad de una actividad, una partida del catálogo que
 * faltaba o un trabajo fuera de catálogo) y lo **marca sobre el plano** con el trazo simple de siempre. Las marcas van al borrador de la solicitud; el proyecto no
 * cambia hasta que Control de obra autoriza. Aquí se ve la diferencia contra el proyecto, el aviso de una parte ya autorizada, y se envía.
 */

import { useEffect, useMemo, useState } from "react";

import type { ErrorApi } from "@/api/cliente";
import type {
  ActividadRespuesta,
  MarcaDelPlanoRespuesta,
  SolicitudEnPlanoRespuesta,
} from "@/api/generado/modelo";
import {
  useActualizarBorradorApiV1SolicitudesCambioSolicitudIdBorradorPatch,
  useDescartarBorradorApiV1SolicitudesCambioSolicitudIdBorradorDelete,
  useEnviarBorradorApiV1SolicitudesCambioSolicitudIdEnviarPost,
  useQuitarMarcaDeSolicitudApiV1MarcasDeSolicitudMarcaIdDelete,
} from "@/api/generado/solicitud-en-plano/solicitud-en-plano";
import { useCatalogoParaSolicitarApiV1SolicitudesCambioCatalogoGet } from "@/api/generado/solicitudes-cambio/solicitudes-cambio";
import { fmtNum } from "@/lib/formato";
import { CAUSAS, etiquetaTipoDeLinea } from "@/solicitud-de-cambio/reglas";

import {
  alturaTecleada,
  faltaParaEnviar,
  faltaParaMarcar,
  type ObjetivoElegido,
  TIPOS_DESDE_PLANO,
  TITULO_DEL_AVISO,
  type TipoDesdePlano,
  OBJETIVO_VACIO,
} from "./reglas";

interface Props {
  readonly actividades: readonly ActividadRespuesta[];
  readonly objetivo: ObjetivoElegido;
  readonly onObjetivo: (o: ObjetivoElegido) => void;
  readonly alturaTexto: string;
  readonly onAltura: (texto: string) => void;
  readonly borrador: SolicitudEnPlanoRespuesta | null | undefined;
  readonly cargando: boolean;
  /** Las marcas del borrador sobre el plano que se ve. */
  readonly marcasDelPlano: readonly MarcaDelPlanoRespuesta[];
  readonly setAviso: (mensaje: string) => void;
  /** Vuelve a leer el borrador y sus marcas. */
  readonly alCambiar: () => void;
}

export function PestanaSolicitud({
  actividades,
  objetivo,
  onObjetivo,
  alturaTexto,
  onAltura,
  borrador,
  cargando,
  marcasDelPlano,
  setAviso,
  alCambiar,
}: Props) {
  const catalogo = useCatalogoParaSolicitarApiV1SolicitudesCambioCatalogoGet({
    query: { staleTime: 60_000 },
  }).data;
  const [motivo, setMotivo] = useState("");
  const [causa, setCausa] = useState("");
  const [justificaciones, setJustificaciones] = useState<
    Readonly<Record<string, string>>
  >({});

  const solicitudId = borrador?.solicitud.id ?? null;
  // Lo ya guardado en el borrador se carga una sola vez por borrador (no pisa lo que se está tecleando).
  useEffect(() => {
    if (!borrador) {
      setMotivo("");
      setCausa("");
      setJustificaciones({});
      return;
    }
    setMotivo(borrador.solicitud.motivo ?? "");
    setCausa(borrador.solicitud.causa_propuesta ?? "");
    setJustificaciones(
      Object.fromEntries(
        borrador.renglones.map((r) => [r.id, r.justificacion ?? ""]),
      ),
    );
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [solicitudId]);

  const actividadesAbiertas = useMemo(
    () => actividades.filter((a) => a.estatus !== "concluida"),
    [actividades],
  );
  const renglones = borrador?.renglones ?? [];
  const conAviso = renglones.filter((r) => r.aviso_de_parte);
  const falta = faltaParaMarcar(objetivo);
  const alturaValida = alturaTecleada(alturaTexto) !== null;

  const alError = (err: ErrorApi) => setAviso(err.message);
  const quitar =
    useQuitarMarcaDeSolicitudApiV1MarcasDeSolicitudMarcaIdDelete<ErrorApi>({
      mutation: { onSuccess: () => alCambiar(), onError: alError },
    });
  const actualizar =
    useActualizarBorradorApiV1SolicitudesCambioSolicitudIdBorradorPatch<ErrorApi>(
      {
        mutation: { onError: alError },
      },
    );
  const enviar =
    useEnviarBorradorApiV1SolicitudesCambioSolicitudIdEnviarPost<ErrorApi>({
      mutation: {
        onSuccess: () => {
          setAviso(
            "Solicitud enviada a Control de obra. El proyecto no cambia hasta que la autorice.",
          );
          alCambiar();
        },
        onError: alError,
      },
    });
  const descartar =
    useDescartarBorradorApiV1SolicitudesCambioSolicitudIdBorradorDelete<ErrorApi>(
      {
        mutation: {
          onSuccess: () => {
            setAviso("Borrador descartado: no se pidió nada.");
            alCambiar();
          },
          onError: alError,
        },
      },
    );

  const faltaEnvio = faltaParaEnviar(
    motivo,
    renglones.map((r) => ({
      justificacion: justificaciones[r.id] ?? "",
      descripcion: r.descripcion,
    })),
  );

  function guardarEncabezado(): void {
    if (!solicitudId) return;
    actualizar.mutate({
      solicitudId,
      data: {
        motivo,
        cambia_causa: true,
        causa_propuesta: causa === "" ? null : causa,
        lineas: renglones.map((r) => ({
          linea_id: r.id,
          justificacion: justificaciones[r.id] ?? "",
        })),
      },
    });
  }

  async function enviarSolicitud(): Promise<void> {
    if (!solicitudId || faltaEnvio) return;
    try {
      await actualizar.mutateAsync({
        solicitudId,
        data: {
          motivo,
          cambia_causa: true,
          causa_propuesta: causa === "" ? null : causa,
          lineas: renglones.map((r) => ({
            linea_id: r.id,
            justificacion: justificaciones[r.id] ?? "",
          })),
        },
      });
      enviar.mutate({ solicitudId });
    } catch {
      // el error ya se avisó en `onError` de la mutación
    }
  }

  return (
    <div
      className="col gap-8"
      id="panel-solicitud"
      role="tabpanel"
      aria-labelledby="pestana-solicitud"
      style={{ padding: 8 }}
    >
      <div className="aviso" data-testid="banner-modo-solicitud">
        <strong>Modo Solicitud.</strong> Lo que marcas en el plano se{" "}
        <em>pide</em>; no cambia el proyecto hasta que Control de obra lo
        autoriza.
      </div>

      <fieldset className="col gap-2" style={{ border: "none", padding: 0 }}>
        <legend className="field__label">1. Qué pides</legend>
        <select
          className="select"
          aria-label="Qué se pide"
          value={objetivo.tipo}
          onChange={(e) =>
            onObjetivo({
              ...OBJETIVO_VACIO,
              tipo: e.target.value as TipoDesdePlano,
            })
          }
        >
          {TIPOS_DESDE_PLANO.map((t) => (
            <option key={t.valor} value={t.valor}>
              {t.etiqueta}
            </option>
          ))}
        </select>

        {objetivo.tipo === "extra_catalogo" && (
          <select
            className="select"
            aria-label="Actividad de la que pides más"
            value={objetivo.actividadId}
            onChange={(e) =>
              onObjetivo({ ...objetivo, actividadId: e.target.value })
            }
          >
            <option value="">Elige la actividad…</option>
            {actividadesAbiertas.map((a) => (
              <option key={a.id} value={a.id}>
                {[
                  a.concepto_clave,
                  a.descripcion ?? a.concepto_descripcion_corta,
                  a.unidad ? `(${a.unidad})` : "",
                ]
                  .filter(Boolean)
                  .join(" ")}
              </option>
            ))}
          </select>
        )}
        {objetivo.tipo === "alta_catalogo" && (
          <select
            className="select"
            aria-label="Concepto del catálogo"
            value={objetivo.conceptoId}
            onChange={(e) =>
              onObjetivo({ ...objetivo, conceptoId: e.target.value })
            }
          >
            <option value="">Elige el concepto…</option>
            {(catalogo?.conceptos ?? []).map((c) => (
              <option key={c.id} value={c.id}>
                {[
                  c.clave,
                  c.descripcion,
                  c.unidad_clave ? `(${c.unidad_clave})` : "",
                ]
                  .filter(Boolean)
                  .join(" ")}
              </option>
            ))}
          </select>
        )}
        {objetivo.tipo === "fuera_catalogo" && (
          <>
            <input
              className="input"
              aria-label="Descripción del trabajo fuera de catálogo"
              placeholder="Qué trabajo es (Control de obra le da clave)"
              value={objetivo.descripcion}
              onChange={(e) =>
                onObjetivo({ ...objetivo, descripcion: e.target.value })
              }
            />
            <select
              className="select"
              aria-label="Unidad del trabajo"
              value={objetivo.unidadId}
              onChange={(e) =>
                onObjetivo({ ...objetivo, unidadId: e.target.value })
              }
            >
              <option value="">Elige la unidad…</option>
              {(catalogo?.unidades ?? []).map((u) => (
                <option key={u.id} value={u.id}>
                  {u.clave}
                  {u.nombre ? ` · ${u.nombre}` : ""}
                </option>
              ))}
            </select>
          </>
        )}

        <label className="field__label" htmlFor="solicitud-altura">
          Altura del muro (m): una línea sobre algo en m² se pide como muro de
          esta altura
        </label>
        <input
          id="solicitud-altura"
          className="input"
          inputMode="decimal"
          value={alturaTexto}
          aria-invalid={!alturaValida}
          onChange={(e) => onAltura(e.target.value)}
        />
        <div className="text-sm text-mute" data-testid="estado-del-objetivo">
          {falta ??
            "Listo: dibuja en el plano con Polígono, Rectángulo, Línea o Punto."}
        </div>
      </fieldset>

      <section aria-label="Diferencia contra el proyecto">
        <div className="field__label">2. Lo pedido contra el proyecto</div>
        {cargando ? (
          <div className="text-mute text-sm">Cargando…</div>
        ) : renglones.length === 0 ? (
          <div className="text-mute text-sm">Aún no marcas nada.</div>
        ) : (
          <table className="table" data-testid="diferencia-de-solicitud">
            <thead>
              <tr>
                <th>Qué</th>
                <th className="is-num">Proyecto</th>
                <th className="is-num">Agrega</th>
                <th className="is-num">Con solicitud</th>
              </tr>
            </thead>
            <tbody>
              {renglones.map((r) => (
                <tr key={r.id}>
                  <td>
                    <div>{[r.concepto_clave, r.descripcion].filter(Boolean).join(" ")}</div>
                    <div className="text-mute text-sm">
                      {etiquetaTipoDeLinea(r.tipo)} · {r.marcas}{" "}
                      {r.marcas === 1 ? "marca" : "marcas"}
                      {r.unidad_clave ? ` · ${r.unidad_clave}` : ""}
                    </div>
                    {r.aviso_de_parte && (
                      <div className="badge badge--warn" role="note">
                        {TITULO_DEL_AVISO}: {r.aviso_de_parte.texto}
                      </div>
                    )}
                    <input
                      className="input mt-8"
                      aria-label={`Por qué: ${r.descripcion}`}
                      placeholder="Por qué se pide esto"
                      value={justificaciones[r.id] ?? ""}
                      onChange={(e) =>
                        setJustificaciones({
                          ...justificaciones,
                          [r.id]: e.target.value,
                        })
                      }
                      onBlur={guardarEncabezado}
                    />
                  </td>
                  <td className="is-num">
                    {r.nueva ? "—" : fmtNum(r.proyecto)}
                  </td>
                  <td className="is-num">+{fmtNum(r.agrega)}</td>
                  <td className="is-num">{fmtNum(r.con_solicitud)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
        {conAviso.length > 0 && (
          <div className="text-sm mt-8" data-testid="aviso-de-partes">
            {conAviso.length === 1
              ? "Una línea toca"
              : `${conAviso.length} líneas tocan`}{" "}
            una parte ya autorizada: la solicitud convive con lo aceptado y no
            lo reabre.
          </div>
        )}
      </section>

      {marcasDelPlano.length > 0 && (
        <section aria-label="Marcas de este plano">
          <div className="field__label">Marcas en este plano</div>
          <ul
            className="col gap-2"
            style={{ listStyle: "none", margin: 0, padding: 0 }}
          >
            {marcasDelPlano.map((m, i) => (
              <li
                key={m.id}
                className="row gap-8"
                style={{ justifyContent: "space-between" }}
              >
                <span className="text-sm">
                  Marca {i + 1}: {fmtNum(m.cantidad)}
                </span>
                <button
                  type="button"
                  className="btn btn--ghost btn--sm"
                  disabled={quitar.isPending}
                  onClick={() => quitar.mutate({ marcaId: m.id })}
                >
                  Quitar
                </button>
              </li>
            ))}
          </ul>
        </section>
      )}

      {solicitudId && (
        <section className="col gap-2" aria-label="Enviar la solicitud">
          <div className="field__label">3. Envía a Control de obra</div>
          <textarea
            className="input"
            rows={2}
            aria-label="Por qué hace falta"
            placeholder="Por qué hace falta (Control de obra no estuvo y es todo lo que tiene)"
            value={motivo}
            onChange={(e) => setMotivo(e.target.value)}
            onBlur={guardarEncabezado}
          />
          <select
            className="select"
            aria-label="Causa propuesta"
            value={causa}
            onChange={(e) => setCausa(e.target.value)}
            onBlur={guardarEncabezado}
          >
            <option value="">Causa: que decida Control de obra</option>
            {CAUSAS.map((c) => (
              <option key={c.valor} value={c.valor}>
                {c.etiqueta}
              </option>
            ))}
          </select>
          {faltaEnvio && <div className="text-mute text-sm">{faltaEnvio}</div>}
          <div className="row gap-8">
            <button
              type="button"
              className="btn btn--primary"
              disabled={
                faltaEnvio !== null || enviar.isPending || actualizar.isPending
              }
              onClick={() => void enviarSolicitud()}
            >
              Enviar a Control de obra
            </button>
            <button
              type="button"
              className="btn"
              disabled={descartar.isPending}
              onClick={() => descartar.mutate({ solicitudId })}
            >
              Descartar borrador
            </button>
          </div>
        </section>
      )}
    </div>
  );
}
