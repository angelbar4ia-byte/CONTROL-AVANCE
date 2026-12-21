/**
 * Entrega al ERP externo (S6, D-660).
 *
 * El sistema que lleva el control de cambios y extraordinarios es **externo** y no se puede
 * modificar. ObraCtrl **entrega** un archivo con lo que ya autorizaron las solicitudes de cambio;
 * no escribe en ese sistema ni lo llama.
 *
 * ## Qué hace la pantalla
 *
 *  1. Eliges obra y filtros (fechas de autorización, tipos, «solo lo no entregado»).
 *  2. La **vista previa** dice qué saldría: una fila por línea autorizada, cuántas son nuevas y
 *     cuántas ya se entregaron. No registra nada.
 *  3. **Generar y descargar** registra la entrega (quién, cuándo, filtros, hash, filas), marca las
 *     líneas y baja el archivo. Volver a entregar lo ya entregado pide confirmarlo.
 *  4. La **bitácora** lista las entregas y permite bajar el mismo contenido otra vez, en cualquier formato.
 *  5. El **diccionario de campos** explica cada columna.
 *
 * Entregan Control de obra, Costos y el Super intendente. Control y el Super intendente la ven como una
 * pestaña de «Solicitud de cambio»; Costos, que no resuelve solicitudes, la tiene como pantalla propia.
 */

import { useMemo, useState } from "react";

import {
  descargarEntregaApiV1EntregasErpEntregaIdDescargarGet,
  useBitacoraDeEntregasApiV1ObrasObraIdEntregasErpGet,
  useDiccionarioDeLaEntregaApiV1EntregaErpDiccionarioGet,
  useGenerarEntregaAlErpApiV1ObrasObraIdEntregasErpPost,
  useVistaPreviaDeLaEntregaApiV1ObrasObraIdEntregaErpVistaPreviaGet,
} from "@/api/generado/entrega-erp/entrega-erp";
import type {
  EntregaRespuesta,
  VistaPreviaRespuesta,
} from "@/api/generado/modelo";
import {
  guardarArchivo,
  type ArchivoDescargado,
  type ErrorApi,
} from "@/api/cliente";
import { useSesion } from "@/app/sesion";
import { ErrorBanner } from "@/lib/ErrorBanner";
import { SelectorObra } from "@/lib/SelectorObra";
import { fmtEntero, fmtFecha } from "@/lib/formato";
import {
  avisoDeReexportacion,
  etiquetaQuienPaga,
  etiquetaTipoDeEntrega,
  FILTROS_INICIALES,
  FORMATOS,
  hashCorto,
  nombreDeFormato,
  paramsDeFiltros,
  pideConfirmarReexportacion,
  puedeEntregar,
  puedeGenerar,
  rangoValido,
  resumenDeFiltros,
  TIPOS_DE_ENTREGA,
  type FormatoEntrega,
  type TipoEntrega,
} from "./entregaAlErp";
import { etiquetaCausa } from "./reglas";

const texto = (valor: unknown): string =>
  valor === undefined || valor === null ? "" : String(valor);

/** Pantalla completa para quien no tiene la bandeja de solicitudes (Costos). */
type HojaDescargable =
  | "lineas"
  | "insumos_compras"
  | "requisiciones"
  | "diccionario";

const HOJAS_DE_COMPRAS: { hoja: HojaDescargable; nombre: string }[] = [
  { hoja: "insumos_compras", nombre: "Insumos (CSV)" },
  { hoja: "requisiciones", nombre: "Requisiciones (CSV)" },
];

export default function EntregaAlErpPagina() {
  const { sesion } = useSesion();
  if (!sesion) return null;
  return (
    <div className="page">
      <div className="page__header">
        <div className="page__titlewrap">
          <div className="page__eyebrow mono">
            {sesion.rol === 'super_intendente' ? 'Super intendente' : sesion.rol === 'control_obra' ? 'Control de obra' : 'Costos'}
          </div>
          <h1 className="page__title">Entrega al ERP</h1>
        </div>
      </div>
      <EntregaAlErp />
    </div>
  );
}

export function EntregaAlErp() {
  const { sesion } = useSesion();
  const [obraId, setObraId] = useState("");
  const [filtros, setFiltros] = useState(FILTROS_INICIALES);
  const [formato, setFormato] = useState<FormatoEntrega>("csv");
  const [nota, setNota] = useState("");
  const [confirmado, setConfirmado] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [aviso, setAviso] = useState<string | null>(null);
  const [verDiccionario, setVerDiccionario] = useState(false);

  const habilitada = obraId !== "" && rangoValido(filtros);
  const params = useMemo(() => paramsDeFiltros(filtros), [filtros]);

  const vista =
    useVistaPreviaDeLaEntregaApiV1ObrasObraIdEntregaErpVistaPreviaGet<
      VistaPreviaRespuesta,
      ErrorApi
    >(obraId, params, {
      query: { enabled: habilitada },
    });
  const bitacora = useBitacoraDeEntregasApiV1ObrasObraIdEntregasErpGet(obraId, {
    query: { enabled: obraId !== "" },
  });
  const diccionario = useDiccionarioDeLaEntregaApiV1EntregaErpDiccionarioGet({
    query: { enabled: verDiccionario },
  });

  async function bajar(
    entregaId: string,
    fmt: FormatoEntrega,
    hoja?: HojaDescargable,
  ) {
    setError(null);
    try {
      const archivo =
        (await descargarEntregaApiV1EntregasErpEntregaIdDescargarGet(
          entregaId,
          {
            formato: fmt,
            ...(hoja ? { hoja } : {}),
          },
        )) as unknown as ArchivoDescargado;
      guardarArchivo(archivo);
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "No se pudo bajar el archivo.",
      );
    }
  }

  const generar =
    useGenerarEntregaAlErpApiV1ObrasObraIdEntregasErpPost<ErrorApi>({
      mutation: {
        onSuccess: async (entrega) => {
          setError(null);
          setConfirmado(false);
          setAviso(
            `Entrega ${entrega.numero} registrada: ${entrega.filas} línea(s)` +
              (entrega.filas_reexportadas > 0
                ? `, ${entrega.filas_reexportadas} ya entregada(s) antes`
                : "") +
              `. Huella ${hashCorto(entrega.hash_contenido)}.`,
          );
          await bajar(entrega.id, entrega.formato as FormatoEntrega);
          void vista.refetch();
          void bitacora.refetch();
        },
        onError: (err) => setError(err.message),
      },
    });

  if (!sesion || !puedeEntregar(sesion.rol)) return null;

  const datos = vista.data;
  const cambiar = (c: Partial<typeof filtros>) => {
    setFiltros({ ...filtros, ...c });
    setConfirmado(false);
    setAviso(null);
  };
  const alternarTipo = (tipo: TipoEntrega) =>
    cambiar({
      tipos: filtros.tipos.includes(tipo)
        ? filtros.tipos.filter((t) => t !== tipo)
        : [...filtros.tipos, tipo],
    });
  const generable =
    puedeGenerar(datos, filtros, confirmado) && !generar.isPending;

  return (
    <section
      aria-label="Entrega al ERP"
      data-testid="entrega-al-erp"
      className="col gap-8"
    >
      <p className="text-mute text-sm">
        El ERP que lleva el control de cambios y extraordinarios es externo y no
        se modifica: ObraCtrl <strong>entrega un archivo</strong> con lo que ya
        se autorizó. No escribe en ese sistema ni lo llama. Cada entrega queda
        registrada y marca sus líneas para no entregar dos veces lo mismo sin
        saberlo.
      </p>

      {error && <ErrorBanner mensaje={error} />}
      {aviso && (
        <div role="status" data-testid="aviso-entrega">
          <span className="badge badge--ok">Listo</span> {aviso}
        </div>
      )}

      <div className="card">
        <div className="card__body col gap-8">
          <div
            className="row gap-8"
            style={{ flexWrap: "wrap", alignItems: "flex-end" }}
          >
            <SelectorObra
              id="erp-obra"
              etiqueta="Obra"
              valor={obraId}
              onCambio={(id) => {
                setObraId(id);
                setConfirmado(false);
                setAviso(null);
              }}
            />
            <div className="field">
              <label className="field__label" htmlFor="erp-desde">
                Autorizadas desde
              </label>
              <input
                id="erp-desde"
                type="date"
                className="input"
                value={filtros.desde}
                onChange={(e) => cambiar({ desde: e.target.value })}
              />
            </div>
            <div className="field">
              <label className="field__label" htmlFor="erp-hasta">
                Hasta
              </label>
              <input
                id="erp-hasta"
                type="date"
                className="input"
                value={filtros.hasta}
                onChange={(e) => cambiar({ hasta: e.target.value })}
              />
            </div>
            <div className="field">
              <label className="field__label" htmlFor="erp-formato">
                Formato
              </label>
              <select
                id="erp-formato"
                className="select"
                value={formato}
                onChange={(e) => setFormato(e.target.value as FormatoEntrega)}
              >
                {FORMATOS.map((f) => (
                  <option key={f.valor} value={f.valor}>
                    {f.etiqueta}
                  </option>
                ))}
              </select>
            </div>
          </div>
          {!rangoValido(filtros) && (
            <ErrorBanner mensaje="«Desde» no puede ser posterior a «Hasta»." />
          )}

          <fieldset
            className="row gap-8"
            style={{ flexWrap: "wrap", border: 0, padding: 0, margin: 0 }}
          >
            <legend className="field__label">
              Tipos de línea (ninguno = todos)
            </legend>
            {TIPOS_DE_ENTREGA.map((t) => (
              <label
                key={t.valor}
                className="row gap-2 text-sm"
                style={{ alignItems: "center" }}
              >
                <input
                  type="checkbox"
                  checked={filtros.tipos.includes(t.valor)}
                  onChange={() => alternarTipo(t.valor)}
                />
                {t.etiqueta}
              </label>
            ))}
          </fieldset>

          <label className="row gap-2 text-sm" style={{ alignItems: "center" }}>
            <input
              type="checkbox"
              checked={filtros.soloNoExportado}
              onChange={(e) => cambiar({ soloNoExportado: e.target.checked })}
            />
            Solo lo que aún no se ha entregado
          </label>

          <div className="field">
            <label className="field__label" htmlFor="erp-nota">
              Nota de la entrega (opcional)
            </label>
            <input
              id="erp-nota"
              className="input"
              maxLength={500}
              value={nota}
              onChange={(e) => setNota(e.target.value)}
              placeholder="Para qué o para quién se entrega"
            />
          </div>
        </div>
      </div>

      {obraId === "" ? (
        <div className="empty">
          <div className="empty-title">Elige una obra</div>
          <div className="empty-sub">
            La vista previa muestra lo autorizado que saldría en la entrega.
          </div>
        </div>
      ) : vista.isLoading ? (
        <div className="text-mute text-sm" style={{ padding: 24 }}>
          Cargando…
        </div>
      ) : vista.error ? (
        <ErrorBanner mensaje={vista.error.message} />
      ) : datos ? (
        <div className="card">
          <div className="card__header">
            <h2 className="card__title">Vista previa</h2>
            <span
              className="text-xs text-mute mono"
              title="Huella del contenido (SHA-256)"
            >
              esquema {datos.esquema_version} ·{" "}
              {hashCorto(datos.hash_contenido)}
            </span>
          </div>
          <div className="card__body col gap-8">
            <div
              className="row gap-8"
              style={{ flexWrap: "wrap" }}
              data-testid="conteo-de-entrega"
            >
              <span className="badge">
                Líneas{" "}
                <strong className="tnum">{fmtEntero(datos.total)}</strong>
              </span>
              <span className="badge badge--ok">
                Nuevas{" "}
                <strong className="tnum">{fmtEntero(datos.nuevas)}</strong>
              </span>
              <span
                className={`badge${datos.ya_exportadas > 0 ? " badge--warn" : ""}`}
              >
                Ya entregadas{" "}
                <strong className="tnum">
                  {fmtEntero(datos.ya_exportadas)}
                </strong>
              </span>
              <span
                className="badge"
                title="Hoja insumos_compras (ingeniería para compras)"
              >
                Insumos para compras{" "}
                <strong className="tnum">
                  {fmtEntero(datos.filas_por_hoja?.insumos_compras ?? 0)}
                </strong>
              </span>
              <span className="badge" title="Hoja requisiciones (en borrador)">
                Requisiciones{" "}
                <strong className="tnum">
                  {fmtEntero(datos.filas_por_hoja?.requisiciones ?? 0)}
                </strong>
              </span>
            </div>

            {datos.total === 0 ? (
              <div className="text-mute text-sm">
                No hay líneas autorizadas por entregar con estos filtros.
              </div>
            ) : (
              <div className="table-wrap">
                <div className="table-scroll">
                  <table className="table" style={{ minWidth: "max-content" }}>
                    <thead>
                      <tr>
                        <th>Folio</th>
                        <th className="is-num">Línea</th>
                        <th>Tipo</th>
                        <th>Concepto</th>
                        <th>Unidad</th>
                        <th className="is-num">Cantidad autorizada</th>
                        <th className="is-num">Delta</th>
                        <th className="is-num">Importe</th>
                        <th>Causa</th>
                        <th>Quién paga</th>
                        <th>Orden de cambio</th>
                        <th>Autorizó</th>
                        <th>Estado</th>
                      </tr>
                    </thead>
                    <tbody>
                      {datos.filas.map((f) => (
                        <tr
                          key={texto(f.id_linea)}
                          data-testid="fila-de-entrega"
                        >
                          <td className="mono text-xs">
                            {texto(f.folio_solicitud)}
                          </td>
                          <td className="is-num tnum">
                            {texto(f.numero_linea)}
                          </td>
                          <td>{etiquetaTipoDeEntrega(texto(f.tipo_linea))}</td>
                          <td>
                            {texto(f.concepto_clave) && (
                              <span className="mono text-xs">
                                {texto(f.concepto_clave)} ·{" "}
                              </span>
                            )}
                            {texto(f.concepto_descripcion)}
                          </td>
                          <td>{texto(f.unidad)}</td>
                          <td className="is-num tnum">
                            {texto(f.cantidad_autorizada)}
                          </td>
                          <td className="is-num tnum">
                            {texto(f.cantidad_delta)}
                          </td>
                          <td className="is-num tnum">
                            {texto(f.importe) || "—"}
                          </td>
                          <td>{etiquetaCausa(texto(f.causa))}</td>
                          <td>{etiquetaQuienPaga(texto(f.quien_paga))}</td>
                          <td className="mono text-xs">
                            {texto(f.orden_cambio)}
                          </td>
                          <td className="text-xs">
                            {texto(f.autorizado_por)} ·{" "}
                            {fmtFecha(texto(f.autorizado_en))}
                          </td>
                          <td>
                            {f.ya_exportada ? (
                              <span className="badge badge--warn">
                                Entregada #{texto(f.ultima_entrega)}
                              </span>
                            ) : (
                              <span className="badge badge--ok">Nueva</span>
                            )}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
                {datos.total > datos.filas.length && (
                  <div className="text-xs text-mute" style={{ padding: 8 }}>
                    Se muestran las primeras {datos.filas.length} de{" "}
                    {datos.total}; el archivo trae todas.
                  </div>
                )}
              </div>
            )}

            {pideConfirmarReexportacion(datos) && (
              <label
                className="row gap-2 text-sm"
                style={{ alignItems: "center" }}
                data-testid="confirmar-reexportacion"
              >
                <input
                  type="checkbox"
                  checked={confirmado}
                  onChange={(e) => setConfirmado(e.target.checked)}
                />
                {avisoDeReexportacion(datos)} Confirmo que quiero volver a
                entregarlas.
              </label>
            )}

            <div className="row gap-8">
              <button
                type="button"
                className="btn btn--primary"
                disabled={!generable}
                onClick={() =>
                  generar.mutate({
                    obraId,
                    data: {
                      ...params,
                      formato,
                      nota: nota.trim() || undefined,
                      confirmar_reexportacion: confirmado,
                    },
                  })
                }
              >
                {generar.isPending ? "Generando…" : "Generar y descargar"}
              </button>
              <button
                type="button"
                className="btn"
                onClick={() => setVerDiccionario(!verDiccionario)}
                aria-expanded={verDiccionario}
              >
                {verDiccionario
                  ? "Ocultar diccionario"
                  : "Diccionario de campos"}
              </button>
            </div>
          </div>
        </div>
      ) : null}

      {verDiccionario && (
        <div className="card" data-testid="diccionario-de-campos">
          <div className="card__header">
            <h2 className="card__title">Diccionario de campos</h2>
            <span className="text-xs text-mute mono">
              esquema {diccionario.data?.esquema_version ?? "…"}
            </span>
          </div>
          <div className="card__body">
            <div className="table-wrap">
              <div className="table-scroll">
                <table className="table" style={{ minWidth: "max-content" }}>
                  <thead>
                    <tr>
                      <th>Hoja</th>
                      <th>Campo</th>
                      <th>Tipo</th>
                      <th>Obligatorio</th>
                      <th>Valores</th>
                      <th>Descripción</th>
                    </tr>
                  </thead>
                  <tbody>
                    {Object.entries(diccionario.data?.hojas ?? {}).flatMap(
                      ([hoja, campos]) =>
                        campos.map((c) => (
                          <tr key={`${hoja}.${c.campo}`}>
                            <td className="mono text-xs">{hoja}</td>
                            <td className="mono text-xs">{c.campo}</td>
                            <td>{c.tipo}</td>
                            <td>{c.obligatorio}</td>
                            <td className="text-xs">{c.valores}</td>
                            <td className="text-xs">{c.descripcion}</td>
                          </tr>
                        )),
                    )}
                  </tbody>
                </table>
              </div>
            </div>
          </div>
        </div>
      )}

      {obraId !== "" && (
        <div className="card">
          <div className="card__header">
            <h2 className="card__title">Bitácora de entregas</h2>
          </div>
          <div className="card__body">
            {(bitacora.data ?? []).length === 0 ? (
              <div className="text-mute text-sm">
                Esta obra aún no tiene entregas.
              </div>
            ) : (
              <div className="table-wrap">
                <div className="table-scroll">
                  <table className="table" style={{ minWidth: "max-content" }}>
                    <thead>
                      <tr>
                        <th className="is-num">N.º</th>
                        <th>Generada</th>
                        <th>Quién</th>
                        <th>Filtros</th>
                        <th className="is-num">Líneas</th>
                        <th className="is-num">Ya entregadas</th>
                        <th>Huella</th>
                        <th>Nota</th>
                        <th className="cell-actions">Bajar de nuevo</th>
                      </tr>
                    </thead>
                    <tbody>
                      {(bitacora.data ?? []).map((e: EntregaRespuesta) => (
                        <tr key={e.id} data-testid="entrega-de-bitacora">
                          <td className="is-num tnum">{e.numero}</td>
                          <td className="text-xs">{fmtFecha(e.generado_en)}</td>
                          <td>{e.generado_por_nombre ?? "—"}</td>
                          <td className="text-xs">
                            {resumenDeFiltros(e.filtros)}
                          </td>
                          <td className="is-num tnum">{e.filas}</td>
                          <td className="is-num tnum">
                            {e.filas_reexportadas}
                          </td>
                          <td className="mono text-xs" title={e.hash_contenido}>
                            {hashCorto(e.hash_contenido)}
                          </td>
                          <td className="text-xs">{e.nota ?? ""}</td>
                          <td>
                            <div className="row gap-2">
                              {FORMATOS.map((f) => (
                                <button
                                  key={f.valor}
                                  type="button"
                                  className="btn btn--sm btn--ghost"
                                  aria-label={`Bajar la entrega ${e.numero} en ${nombreDeFormato(f.valor)}`}
                                  onClick={() => void bajar(e.id, f.valor)}
                                >
                                  {nombreDeFormato(f.valor)}
                                </button>
                              ))}
                              {HOJAS_DE_COMPRAS.filter(
                                (h) => (e.filas_por_hoja?.[h.hoja] ?? 0) > 0,
                              ).map((h) => (
                                <button
                                  key={h.hoja}
                                  type="button"
                                  className="btn btn--sm btn--ghost"
                                  aria-label={`Bajar ${h.nombre} de la entrega ${e.numero}`}
                                  onClick={() =>
                                    void bajar(e.id, "csv", h.hoja)
                                  }
                                >
                                  {h.nombre}
                                </button>
                              ))}
                              <button
                                type="button"
                                className="btn btn--sm btn--ghost"
                                aria-label={`Bajar el diccionario de la entrega ${e.numero}`}
                                onClick={() =>
                                  void bajar(e.id, "csv", "diccionario")
                                }
                              >
                                Diccionario
                              </button>
                            </div>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>
            )}
          </div>
        </div>
      )}
    </section>
  );
}
