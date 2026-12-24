/**
 * Preparar el precio de una versión: se cambia la matriz o se captura el precio a mano.
 *
 * El precio definitivo lo calcula el servidor (una matriz dentro de otra se explota allá); aquí se enseña el total de lo que ya se
 * sabe. Costos guarda un borrador o lo manda a autorizar; lo que guarda Control de obra entra en vigor.
 */

import { useMutation } from '@tanstack/react-query';
import { useMemo, useState } from 'react';

import type { ErrorApi } from '@/api/cliente';
import { prepararPrecioApiV1CatalogoGlobalConceptoIdVersionesPost } from '@/api/generado/catalogo-global/catalogo-global';
import { useListarInsumosApiV1InsumosGet, useListarUnidadesApiV1UnidadesGet } from '@/api/generado/catalogos/catalogos';
import type {
  ConceptoConVersionesRespuesta,
  ConceptoGlobalRespuesta,
  InsumoRespuesta,
  UnidadRespuesta,
  VersionDelCatalogoRespuesta,
} from '@/api/generado/modelo';
import { ErrorBanner } from '@/lib/ErrorBanner';
import { fmtMXN } from '@/lib/formato';
import {
  aEditables,
  aPeticion,
  costoDe,
  faltaEn,
  renglonDeInsumo,
  renglonDeMatriz,
  totalPrevio,
  type FormularioDePrecio,
  type RenglonEditable,
} from './reglas';

interface Props {
  readonly concepto: ConceptoConVersionesRespuesta;
  /** `null`: el concepto no tiene versiones; se estrena. */
  readonly version: VersionDelCatalogoRespuesta | null;
  readonly principal: VersionDelCatalogoRespuesta | undefined;
  readonly autoriza: boolean;
  readonly catalogo: readonly ConceptoGlobalRespuesta[];
  readonly onCancelar: () => void;
  readonly onGuardado: (aviso: string) => void;
}

export function EditorDePrecio({ concepto, version, principal, autoriza, catalogo, onCancelar, onGuardado }: Props) {
  // Una versión que solo cambió de parámetros no tiene matriz propia: se parte de la que rige, y el primer precio de la composición que ya tenga.
  const deInicio = version?.renglones ?? principal?.renglones ?? concepto.composicion_sin_precio ?? [];
  const [form, setForm] = useState<FormularioDePrecio>(() => ({
    modo: deInicio.length > 0 || version === null ? 'matriz' : 'captura',
    renglones: aEditables(deInicio),
    precio: version && Number(version.precio_unitario) > 0 ? String(Number(version.precio_unitario)) : '',
    destajo: version?.precio_destajo != null ? String(Number(version.precio_destajo)) : '',
    motivo: version?.estado === 'borrador' || version?.estado === 'por_autorizar' ? (version.motivo_precio ?? '') : '',
  }));
  const guardar = useMutation<unknown, ErrorApi, boolean>({
    mutationFn: (enviar) =>
      prepararPrecioApiV1CatalogoGlobalConceptoIdVersionesPost(concepto.concepto_id, aPeticion(form, version?.id ?? null, enviar)),
    onSuccess: (_, enviar) =>
      onGuardado(
        !enviar ? 'Borrador guardado.' : autoriza ? 'El precio ya está en vigor.' : 'Se mandó a Control de obra para que lo autorice.',
      ),
  });

  const falta = faltaEn(form);
  const previo = totalPrevio(form.renglones);
  const cambiar = (llave: string, cambio: Partial<RenglonEditable>) =>
    setForm({ ...form, renglones: form.renglones.map((r) => (r.llave === llave ? { ...r, ...cambio } : r)) });
  const hayCostosDistintos = form.renglones.some((r) => !r.esMatriz && r.costo !== '' && r.costoDeCatalogo !== null && Number(r.costo) !== Number(r.costoDeCatalogo));

  return (
    <form
      className="col gap-12"
      aria-label="Preparar el precio"
      onSubmit={(e) => {
        e.preventDefault();
        guardar.mutate(true);
      }}
    >
      <div>
        <strong>{version ? `Precio de la versión ${version.version}` : 'Primer precio'}</strong>
        {version && (version.estado === 'activa' || version.estado === 'retirada') && (
          <div className="text-xs text-mute">Se guarda como una versión nueva; la {version.version} conserva su precio.</div>
        )}
      </div>
      {guardar.error && <ErrorBanner mensaje={guardar.error.message} />}

      <div className="row gap-12" role="radiogroup" aria-label="Cómo se forma el precio">
        {(
          [
            ['matriz', 'Con su matriz'],
            ['captura', 'Capturar el precio'],
          ] as const
        ).map(([modo, etiqueta]) => (
          <label key={modo} className="row gap-4 text-sm" style={{ alignItems: 'center' }}>
            <input type="radio" name="modo" checked={form.modo === modo} onChange={() => setForm({ ...form, modo })} />
            {etiqueta}
          </label>
        ))}
      </div>

      {form.modo === 'captura' ? (
        <div className="row gap-12">
          <label className="field">
            <span className="field__label">Precio unitario</span>
            <input className="input mono" inputMode="decimal" value={form.precio} onChange={(e) => setForm({ ...form, precio: e.target.value })} />
          </label>
          <label className="field">
            <span className="field__label">De eso, destajo</span>
            <input className="input mono" inputMode="decimal" value={form.destajo} onChange={(e) => setForm({ ...form, destajo: e.target.value })} />
          </label>
        </div>
      ) : (
        <>
          <div className="table-scroll">
            <table className="table">
              <thead>
                <tr>
                  <th>Insumo o matriz</th>
                  <th>Unidad</th>
                  <th className="is-num">Cantidad</th>
                  <th className="is-num">Costo</th>
                  <th className="is-num">Importe</th>
                  <th className="cell-actions">Quitar</th>
                </tr>
              </thead>
              <tbody>
                {form.renglones.map((r) => {
                  const costo = costoDe(r);
                  return (
                    <tr key={r.llave}>
                      <td>
                        <span className="mono text-sm">{r.clave}</span>
                        <div className="text-xs text-mute">{r.descripcion}</div>
                      </td>
                      <td className="text-sm">{r.unidad || '—'}</td>
                      <td className="is-num">
                        <input
                          className="input mono"
                          style={{ width: 96, textAlign: 'right' }}
                          inputMode="decimal"
                          aria-label={`Cantidad de ${r.clave}`}
                          value={r.cantidad}
                          onChange={(e) => cambiar(r.llave, { cantidad: e.target.value })}
                        />
                      </td>
                      <td className="is-num">
                        {r.esMatriz ? (
                          <span className="mono" title="El costo de una matriz se calcula de la suya">
                            {costo === null ? 'Sin precio' : fmtMXN(costo)}
                          </span>
                        ) : (
                          <input
                            className="input mono"
                            style={{ width: 104, textAlign: 'right' }}
                            inputMode="decimal"
                            aria-label={`Costo de ${r.clave}`}
                            placeholder={r.costoDeCatalogo === null ? 'Sin precio' : String(Number(r.costoDeCatalogo))}
                            value={r.costo}
                            onChange={(e) => cambiar(r.llave, { costo: e.target.value })}
                          />
                        )}
                      </td>
                      <td className="is-num mono">{costo === null ? '—' : fmtMXN((Number(r.cantidad) || 0) * costo)}</td>
                      <td className="cell-actions">
                        <button
                          type="button"
                          className="btn btn--ghost btn--sm"
                          aria-label={`Quitar ${r.clave}`}
                          onClick={() => setForm({ ...form, renglones: form.renglones.filter((x) => x.llave !== r.llave) })}
                        >
                          ✕
                        </button>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
          <div className="row gap-12" style={{ alignItems: 'center', flexWrap: 'wrap' }}>
            <span className="text-sm">
              Total <strong className="mono">{fmtMXN(previo.total)}</strong>
              {previo.faltan.length > 0 && <> · Sin precio: {previo.faltan.join(', ')}</>}
            </span>
            {hayCostosDistintos && (
              <button
                type="button"
                className="btn btn--sm"
                onClick={() =>
                  setForm({
                    ...form,
                    renglones: form.renglones.map((r) => (r.esMatriz || r.costoDeCatalogo === null ? r : { ...r, costo: String(Number(r.costoDeCatalogo)) })),
                  })
                }
              >
                Usar los costos de hoy
              </button>
            )}
          </div>
          <AgregarRenglon
            catalogo={catalogo.filter((c) => c.concepto_id !== concepto.concepto_id)}
            onAgregar={(r) => setForm({ ...form, renglones: [...form.renglones, r] })}
          />
        </>
      )}

      <label className="field">
        <span className="field__label">Por qué cambia</span>
        <input
          className="input"
          maxLength={300}
          placeholder="Por ejemplo: subió el block en diciembre"
          value={form.motivo}
          onChange={(e) => setForm({ ...form, motivo: e.target.value })}
        />
      </label>

      <div className="row gap-8" style={{ alignItems: 'center', flexWrap: 'wrap' }}>
        <button type="submit" className="btn btn--primary" disabled={falta !== null || guardar.isPending}>
          {autoriza ? 'Guardar y poner en vigor' : 'Mandar a autorizar'}
        </button>
        <button type="button" className="btn" disabled={falta !== null || guardar.isPending} onClick={() => guardar.mutate(false)}>
          Guardar borrador
        </button>
        <button type="button" className="btn btn--ghost" onClick={onCancelar}>
          Cancelar
        </button>
        {falta && <span className="text-xs text-mute">{falta}</span>}
      </div>
    </form>
  );
}

const MAXIMO = 12;

function AgregarRenglon({
  catalogo,
  onAgregar,
}: {
  readonly catalogo: readonly ConceptoGlobalRespuesta[];
  readonly onAgregar: (r: RenglonEditable) => void;
}) {
  const [texto, setTexto] = useState('');
  const insumos = useListarInsumosApiV1InsumosGet<InsumoRespuesta[], ErrorApi>();
  const unidades = useListarUnidadesApiV1UnidadesGet<UnidadRespuesta[], ErrorApi>();
  const encontrados = useMemo(() => {
    const t = texto.trim().toLowerCase();
    if (t.length < 2) return [];
    const casa = (x: { clave: string; descripcion: string }) => `${x.clave} ${x.descripcion}`.toLowerCase().includes(t);
    const unidad = new Map((unidades.data ?? []).map((u) => [u.id, u.clave]));
    return [
      ...(insumos.data ?? []).filter(casa).map((i) => renglonDeInsumo(i, unidad.get(i.unidad_id ?? '') ?? '')),
      ...catalogo.filter(casa).map(renglonDeMatriz),
    ].slice(0, MAXIMO);
  }, [texto, insumos.data, unidades.data, catalogo]);

  return (
    <div className="col gap-4">
      <input
        type="search"
        className="input"
        placeholder="Agregar un insumo o una matriz: busca por clave o descripción"
        aria-label="Agregar un insumo o una matriz"
        value={texto}
        onChange={(e) => setTexto(e.target.value)}
      />
      {insumos.error && <ErrorBanner mensaje={insumos.error.message} />}
      {texto.trim().length >= 2 && encontrados.length === 0 && (
        <span className="text-xs text-mute">{insumos.isLoading ? 'Buscando…' : 'No hay ninguno con ese nombre.'}</span>
      )}
      {encontrados.length > 0 && (
        <ul style={{ listStyle: 'none', margin: 0, padding: 0 }} aria-label="Resultados">
          {encontrados.map((r) => {
            const costo = costoDe(r);
            return (
              <li key={`${String(r.esMatriz)}-${r.clave}`}>
                <button
                  type="button"
                  className="btn btn--ghost btn--sm"
                  style={{ width: '100%', justifyContent: 'flex-start' }}
                  onClick={() => {
                    onAgregar({ ...r, llave: `${r.llave}-${Math.random()}` });
                    setTexto('');
                  }}
                >
                  <span className="mono">{r.clave}</span>
                  <span className="truncate">{r.descripcion}</span>
                  <span className="text-mute">{costo === null ? 'Sin precio' : fmtMXN(costo)}</span>
                </button>
              </li>
            );
          })}
        </ul>
      )}
    </div>
  );
}
