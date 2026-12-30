/**
 * De dónde salen los indirectos y el financiamiento de la hoja (0234), como en Opus y Neodata.
 *
 * Los indirectos son lo que cuesta llevar la obra más lo que le toca de la oficina central; el financiamiento sale de cuándo se gasta y
 * cuándo paga el cliente. Calcularlos no mueve el precio de venta: eso lo hace el botón, con el mismo guardado del sobrecosto.
 */

import { useRef, useState, type ReactNode } from 'react';

import type { ErrorApi } from '@/api/cliente';
import {
  agregarGastoDeCampoApiV1HojasDePresupuestoHojaIdGastosDeCampoPost as agregarDeCampo,
  agregarGastoDeOficinaApiV1OficinaCentralGastosPost as agregarDeOficina,
  archivoDeIndirectosApiV1HojasDePresupuestoHojaIdIndirectosArchivoGet as pedirArchivo,
  cambiarGastoDeCampoApiV1HojasDePresupuestoHojaIdGastosDeCampoGastoIdPatch as cambiarDeCampo,
  cambiarGastoDeOficinaApiV1OficinaCentralGastosGastoIdPatch as cambiarDeOficina,
  fijarCondicionesDePagoApiV1HojasDePresupuestoHojaIdCondicionesDePagoPatch as fijarCondiciones,
  fijarCostoDirectoAnualApiV1OficinaCentralCostoAnualPut as fijarCostoAnual,
  quitarGastoDeCampoApiV1HojasDePresupuestoHojaIdGastosDeCampoGastoIdDelete as quitarDeCampo,
  quitarGastoDeOficinaApiV1OficinaCentralGastosGastoIdDelete as quitarDeOficina,
  useIndirectosDeHojaApiV1HojasDePresupuestoHojaIdIndirectosGet,
} from '@/api/generado/indirectos-de-hoja/indirectos-de-hoja';
import type { Cada, CondicionesDePagoPeticion, FinanciamientoRespuesta, HojaRespuesta, IndirectosDeHojaRespuesta, SobrecostoPeticion } from '@/api/generado/modelo';
import { puedePreparar } from '@/catalogo-global/reglas';
import { CampoQueGuarda, ListaQueGuarda } from '@/lib/CampoQueGuarda';
import { ErrorBanner } from '@/lib/ErrorBanner';
import { fmtMXN } from '@/lib/formato';
import { PdfOExcel } from '@/lib/PdfOExcel';
import type { Rol } from '@/shell/navegacion';
import { AvisoDelMinimo, DesgloseDeVenta } from './PrecioDeVenta';
import { DuracionDeLaObra } from './Programa';
import { CADA, enSuCampo, fmtPct, leerPesos, leerVeces, numeroEntre, quedaBajoElMinimo, type Hacer } from './reglas';

interface Props {
  readonly hoja: HojaRespuesta;
  readonly rol: Rol;
  readonly edita: boolean;
  readonly ocupado: boolean;
  readonly hacer: Hacer;
  readonly onUsar: (sobrecosto: SobrecostoPeticion) => void;
}

interface Seccion {
  readonly calculo: IndirectosDeHojaRespuesta;
  readonly edita: boolean;
  readonly hacer: Hacer;
}

export function Indirectos({ hoja, rol, edita, ocupado, hacer, onUsar }: Props) {
  const consulta = useIndirectosDeHojaApiV1HojasDePresupuestoHojaIdIndirectosGet<IndirectosDeHojaRespuesta, ErrorApi>(hoja.id);
  if (consulta.error) return <ErrorBanner mensaje={consulta.error.message} />;
  const calculo = consulta.data;
  if (!calculo) return <div className="text-mute text-sm">Cargando…</div>;
  return (
    <div className="col gap-12">
      <div className="filterbar filterbar--suelta" style={{ gap: 16 }}>
        <DuracionDeLaObra hoja={hoja} edita={edita} hacer={hacer} />
        <div style={{ marginLeft: 'auto' }}>
          <PdfOExcel pedir={(formato) => pedirArchivo(hoja.id, { formato })} />
        </div>
      </div>
      <AsiQueda hoja={hoja} calculo={calculo} edita={edita} autoriza={rol === 'control_obra'} ocupado={ocupado} onUsar={onUsar} />
      <GastosDeLaObra hojaId={hoja.id} calculo={calculo} edita={edita} hacer={hacer} />
      <OficinaCentral calculo={calculo} edita={puedePreparar(rol)} hacer={hacer} />
      <Financiamiento hojaId={hoja.id} calculo={calculo} edita={edita} hacer={hacer} />
    </div>
  );
}

function AsiQueda({ hoja, calculo: c, edita, autoriza, ocupado, onUsar }: Omit<Props, 'rol' | 'hacer'> & { readonly calculo: IndirectosDeHojaRespuesta; readonly autoriza: boolean }) {
  const p = c.propuesta;
  const salen = [c.indirectos.pct != null && `indirectos ${fmtPct(c.indirectos.pct)}`, c.financiamiento && `financiamiento ${fmtPct(c.financiamiento.pct)}`].filter(Boolean);
  const sinCapturar = c.indirectos.pct == null ? null : c.campo.length === 0 ? 'gastos de la obra' : c.central.length === 0 ? 'gastos de la oficina central' : null;
  const debajo = p != null && quedaBajoElMinimo(Number(p.sobrecosto_pct), autoriza ? hoja.venta.minimo_de_la_organizacion_pct : hoja.venta.minimo_pct);
  return (
    <section className="card" aria-label="Así queda el precio de venta">
      <Encabezado titulo="Así queda el precio de venta">
        Con lo capturado aquí abajo. {!c.ya_se_usa && (edita ? 'Nada cambia hasta que lo uses.' : 'Todavía no se usa.')}
      </Encabezado>
      <div className="card__body col gap-12" style={{ maxWidth: 660 }}>
        {p && <DesgloseDeVenta costo={hoja.total} venta={p.total_venta} desglose={p} />}
        {c.no_cabe && (
          <div className="text-sm">
            <span className="badge badge--warn">No cabe</span> Salen {salen.join(' y ')}. {c.no_cabe}
          </div>
        )}
        <Falta para="los indirectos" que={c.indirectos.falta} />
        <Falta para="el financiamiento" que={c.falta_para_financiar} />
        {sinCapturar && (
          <div className="text-sm">
            <span className="badge badge--warn">Sin {sinCapturar}</span> Los indirectos no los incluyen.
          </div>
        )}
        {c.sin_precio > 0 && (
          <div className="text-sm">
            <span className="badge badge--danger">{c.sin_precio} sin precio</span> No {c.sin_precio === 1 ? 'suma' : 'suman'} al costo directo, y los porcentajes salen más altos.
          </div>
        )}
        {c.ya_se_usa ? (
          <div className="text-sm">El precio de venta ya usa estos porcentajes.</div>
        ) : (
          p &&
          edita && (
            <>
              {debajo && <AvisoDelMinimo autoriza={autoriza} />}
              <div className="row gap-12" style={{ flexWrap: 'wrap', alignItems: 'center' }}>
                <button
                  type="button"
                  className="btn btn--primary"
                  disabled={ocupado || (debajo && !autoriza)}
                  onClick={() => onUsar({ modo: p.modo, factor: p.factor, ajusta: p.ajusta, ...p.capturados })}
                >
                  {debajo && autoriza ? 'Usar y autorizar' : 'Usar en el precio de venta'}
                </button>
                <span className="text-sm text-mute">
                  {p.total_venta === hoja.total_venta ? 'El precio de venta no cambia: solo se reparte distinto.' : `Hoy el precio de venta es ${fmtMXN(hoja.total_venta)}.`}
                </span>
              </div>
            </>
          )
        )}
      </div>
    </section>
  );
}

function Falta({ para, que }: { readonly para: string; readonly que: readonly string[] }) {
  if (que.length === 0) return null;
  return (
    <div className="text-sm">
      Para calcular {para} falta:
      <ul style={{ margin: '4px 0 0', paddingLeft: 18 }}>
        {que.map((x) => (
          <li key={x}>{x}</li>
        ))}
      </ul>
    </div>
  );
}

function GastosDeLaObra({ hojaId, calculo: { campo, indirectos }, edita, hacer }: Seccion & { readonly hojaId: string }) {
  return (
    <section className="card" aria-label="Gastos de la obra">
      <Encabezado titulo="Gastos de la obra">Lo que cuesta llevarla y no es de ningún concepto.</Encabezado>
      <TablaDeGastos
        etiqueta="Gastos de la obra"
        ejemplo="Residente, velador, bodega, fianzas…"
        opciones={['mes', 'semana', 'obra']}
        conVeces
        titulo="Total"
        gastos={campo.map((g) => ({ ...g, suma: g.total }))}
        edita={edita}
        onAgregar={(gasto) => hacer(() => agregarDeCampo(hojaId, gasto))}
        onCambiar={(id, cambio) => hacer(() => cambiarDeCampo(hojaId, id, cambio))}
        onQuitar={(id, aviso) => void hacer(() => quitarDeCampo(hojaId, id), aviso)}
      />
      {campo.length > 0 && (
        <div className="card__body text-sm">
          {indirectos.campo == null ? (
            'Para sumarlos falta cuántas semanas dura la obra.'
          ) : (
            <>
              Suman <strong className="mono">{fmtMXN(indirectos.campo)}</strong>
              {indirectos.campo_pct != null && `: ${fmtPct(indirectos.campo_pct)} del costo directo`}.
            </>
          )}
        </div>
      )}
    </section>
  );
}

function OficinaCentral({ calculo: { central, indirectos, costo_directo_anual }, edita, hacer }: Seccion) {
  return (
    <section className="card" aria-label="Oficina central">
      <Encabezado titulo="Oficina central">
        Es de la empresa y vale para todos los presupuestos. {!edita && 'La capturan Costos y Control de obra.'}
      </Encabezado>
      <TablaDeGastos
        etiqueta="Gastos de la oficina central"
        ejemplo="Renta, sueldos de oficina, contabilidad…"
        opciones={['mes', 'anio']}
        titulo="Al año"
        gastos={central.map((g) => ({ ...g, suma: g.al_anio }))}
        edita={edita}
        onAgregar={(gasto) => hacer(() => agregarDeOficina(gasto))}
        onCambiar={(id, cambio) => hacer(() => cambiarDeOficina(id, cambio))}
        onQuitar={(id, aviso) => void hacer(() => quitarDeOficina(id), aviso)}
      />
      <div className="card__body col gap-8 text-sm">
        <label className="row gap-8" style={{ alignItems: 'center', flexWrap: 'wrap' }}>
          La empresa construye al año
          <CampoQueGuarda
            className="input mono"
            style={{ width: 150, textAlign: 'right' }}
            inputMode="decimal"
            aria-label="Costo directo que la empresa construye al año"
            placeholder="Sin capturar"
            disabled={!edita}
            valor={enSuCampo(costo_directo_anual)}
            leer={leerPesos}
            onGuardar={(costo) => hacer(() => fijarCostoAnual({ costo_directo_anual: costo }))}
          />
          a costo directo
        </label>
        {central.length > 0 && (
          <span>
            La oficina gasta <strong className="mono">{fmtMXN(indirectos.central_al_anio)}</strong> al año
            {indirectos.central_pct != null && (
              <>
                : {fmtPct(indirectos.central_pct)} del costo directo
                {indirectos.central != null && <>. A esta obra le tocan {fmtMXN(indirectos.central)}</>}
              </>
            )}
            .
          </span>
        )}
      </div>
    </section>
  );
}

function Encabezado({ titulo, children }: { readonly titulo: string; readonly children: ReactNode }) {
  return (
    <div className="card__header">
      <div>
        <h2 className="card__title">{titulo}</h2>
        <div className="card__sub">{children}</div>
      </div>
    </div>
  );
}

type CadaGasto = 'semana' | 'mes' | 'obra' | 'anio';
const CADA_GASTO: Record<CadaGasto, string> = { semana: 'Semana', mes: 'Mes', obra: 'Obra', anio: 'Año' };

interface Gasto<C> {
  readonly descripcion: string;
  readonly importe: string;
  readonly cada: C;
}

function TablaDeGastos<C extends CadaGasto>({
  etiqueta,
  ejemplo,
  opciones,
  conVeces = false,
  titulo,
  gastos,
  edita,
  onAgregar,
  onCambiar,
  onQuitar,
}: {
  readonly etiqueta: string;
  readonly ejemplo: string;
  readonly opciones: readonly C[];
  /** Se puede decir cuántas semanas o meses, en vez de lo que dure la obra. */
  readonly conVeces?: boolean;
  /** Qué es lo que suma cada uno. */
  readonly titulo: string;
  readonly gastos: readonly (Gasto<C> & { readonly id: string; readonly veces?: string | null; readonly veces_en_la_obra?: string | null; readonly suma?: string | null })[];
  readonly edita: boolean;
  readonly onAgregar: (gasto: Gasto<C>) => Promise<boolean>;
  readonly onCambiar: (id: string, cambio: Partial<Gasto<C>> & { readonly veces?: string | null }) => Promise<boolean>;
  readonly onQuitar: (id: string, aviso: string) => void;
}) {
  return (
    <>
      <div className="table-scroll">
        <table className="table" aria-label={etiqueta}>
          <thead>
            <tr>
              <th className="cell-larga">Gasto</th>
              <th className="is-num">Importe</th>
              <th>Cada</th>
              {conVeces && <th className="is-num">Veces</th>}
              <th className="is-num">{titulo}</th>
              {edita && <th className="cell-actions">Acciones</th>}
            </tr>
          </thead>
          <tbody>
            {gastos.length === 0 && (
              <tr>
                <td colSpan={4 + Number(conVeces) + Number(edita)} className="text-mute text-sm">
                  Sin gastos capturados.
                </td>
              </tr>
            )}
            {gastos.map((g) => (
              <tr key={g.id} aria-label={g.descripcion}>
                <td className="cell-larga">
                  {edita ? (
                    <CampoQueGuarda
                      className="input"
                      style={{ width: '100%' }}
                      maxLength={500}
                      aria-label={`Descripción de ${g.descripcion}`}
                      valor={g.descripcion}
                      leer={(texto) => texto.trim() || undefined}
                      onGuardar={(descripcion) => onCambiar(g.id, { descripcion: descripcion! })}
                    />
                  ) : (
                    <div className="truncate" title={g.descripcion}>
                      {g.descripcion}
                    </div>
                  )}
                </td>
                <td className="is-num mono">
                  {edita ? (
                    <CampoQueGuarda
                      className="input mono"
                      style={{ width: 120, textAlign: 'right' }}
                      inputMode="decimal"
                      aria-label={`Importe de ${g.descripcion}`}
                      valor={enSuCampo(g.importe)}
                      leer={(texto) => leerPesos(texto) ?? undefined}
                      onGuardar={(importe) => onCambiar(g.id, { importe: importe! })}
                    />
                  ) : (
                    fmtMXN(g.importe)
                  )}
                </td>
                <td>
                  {edita ? (
                    // Las veces estaban en la otra medida: seis meses no son seis semanas.
                    <ElegirCada etiqueta={`Cada cuándo se paga ${g.descripcion}`} opciones={opciones} cada={g.cada} onCada={(cada) => onCambiar(g.id, { cada, ...(conVeces && { veces: null }) })} />
                  ) : (
                    CADA_GASTO[g.cada]
                  )}
                </td>
                {conVeces && (
                  <td className="is-num mono">
                    {edita ? (
                      <CampoQueGuarda
                        className="input mono"
                        style={{ width: 72, textAlign: 'right' }}
                        inputMode="decimal"
                        aria-label={`Veces de ${g.descripcion}`}
                        title={g.cada === 'obra' ? 'Vacío: una vez' : 'Vacío: todo lo que dure la obra'}
                        placeholder={enSuCampo(g.veces_en_la_obra)}
                        valor={enSuCampo(g.veces)}
                        leer={leerVeces}
                        onGuardar={(veces) => onCambiar(g.id, { veces })}
                      />
                    ) : (
                      enSuCampo(g.veces_en_la_obra) || '—'
                    )}
                  </td>
                )}
                <td className="is-num mono">{g.suma == null ? <span className="badge badge--warn">Falta la duración</span> : fmtMXN(g.suma)}</td>
                {edita && (
                  <td className="cell-actions">
                    <button
                      type="button"
                      className="btn btn--ghost btn--sm"
                      aria-label={`Quitar ${g.descripcion}`}
                      // Con lo que decía, por si se quitó sin querer.
                      onClick={() => onQuitar(g.id, `Se quitó «${g.descripcion}»: ${fmtMXN(g.importe)} por ${CADA_GASTO[g.cada].toLowerCase()}.`)}
                    >
                      Quitar
                    </button>
                  </td>
                )}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {edita && <GastoNuevo de={etiqueta} ejemplo={ejemplo} opciones={opciones} onAgregar={onAgregar} />}
    </>
  );
}

function ElegirCada<C extends CadaGasto>({ etiqueta, opciones, cada, onCada }: { readonly etiqueta: string; readonly opciones: readonly C[]; readonly cada: C; readonly onCada: (cada: C) => Promise<boolean> | void }) {
  return (
    <ListaQueGuarda className="select" style={{ width: 'auto' }} aria-label={etiqueta} valor={cada} onGuardar={onCada}>
      {opciones.map((c) => (
        <option key={c} value={c}>
          {CADA_GASTO[c]}
        </option>
      ))}
    </ListaQueGuarda>
  );
}

function GastoNuevo<C extends CadaGasto>({
  de,
  ejemplo,
  opciones,
  onAgregar,
}: {
  readonly de: string;
  readonly ejemplo: string;
  readonly opciones: readonly C[];
  readonly onAgregar: (gasto: Gasto<C>) => Promise<boolean>;
}) {
  const [descripcion, setDescripcion] = useState('');
  const [texto, setTexto] = useState('');
  const [cada, setCada] = useState<C>(opciones[0]!);
  const [agregando, setAgregando] = useState(false);
  const primero = useRef<HTMLInputElement>(null);
  const importe = leerPesos(texto);
  const listo = descripcion.trim() !== '' && importe != null && !agregando;
  return (
    <form
      className="card__body row gap-8"
      style={{ flexWrap: 'wrap', borderTop: '1px solid var(--c-line-soft)' }}
      aria-label={`Agregar a ${de.toLowerCase()}`}
      onSubmit={async (e) => {
        e.preventDefault();
        if (!listo) return;
        setAgregando(true);
        const agregado = await onAgregar({ descripcion: descripcion.trim(), importe, cada });
        setAgregando(false);
        if (!agregado) return;
        setDescripcion('');
        setTexto('');
        // Para seguir con el que sigue.
        primero.current?.focus();
      }}
    >
      <input
        ref={primero}
        className="input"
        style={{ flex: 1, minWidth: 220 }}
        maxLength={500}
        aria-label="Gasto nuevo"
        placeholder={ejemplo}
        value={descripcion}
        onChange={(e) => setDescripcion(e.target.value)}
      />
      <input
        className="input mono"
        style={{ width: 120, textAlign: 'right' }}
        inputMode="decimal"
        aria-label="Importe del gasto nuevo"
        aria-invalid={importe === undefined}
        placeholder="$0.00"
        value={texto}
        onChange={(e) => setTexto(e.target.value)}
      />
      <ElegirCada etiqueta="Cada cuándo se paga el gasto nuevo" opciones={opciones} cada={cada} onCada={setCada} />
      <button type="submit" className="btn" disabled={!listo}>
        Agregar
      </button>
    </form>
  );
}

function Financiamiento({ hojaId, calculo: { condiciones: c, financiamiento: f }, edita, hacer }: Seccion & { readonly hojaId: string }) {
  const fijar = (cambio: CondicionesDePagoPeticion) => hacer(() => fijarCondiciones(hojaId, cambio));
  const campo = (etiqueta: string, vacio: string, valor: string | number | null | undefined, leer: ReturnType<typeof numeroEntre>, onGuardar: (valor: string | null) => Promise<boolean>) => (
    <label className="field">
      <span className="field__label">{etiqueta}</span>
      <CampoQueGuarda className="input mono" style={{ width: 130, textAlign: 'right' }} inputMode="decimal" aria-label={etiqueta} placeholder={vacio} disabled={!edita} valor={enSuCampo(valor)} leer={leer} onGuardar={onGuardar} />
    </label>
  );
  return (
    <section className="card" aria-label="Financiamiento">
      <Encabezado titulo="Financiamiento">Lo que cuesta poner el dinero mientras el cliente paga.</Encabezado>
      <div className="card__body col gap-12">
        <div className="row gap-16" style={{ flexWrap: 'wrap' }}>
          {campo('Anticipo (%)', 'Sin anticipo', c.anticipo_pct, numeroEntre(0, 100, 2), (anticipo_pct) => fijar({ anticipo_pct }))}
          <label className="field">
            <span className="field__label">Se estima cada</span>
            <ListaQueGuarda<Cada | ''>
              className="select"
              style={{ width: 130 }}
              disabled={!edita}
              valor={c.estimaciones_cada ?? ''}
              onGuardar={(cada) => fijar({ estimaciones_cada: cada || null })}
            >
              <option value="">Sin capturar</option>
              {(Object.keys(CADA) as Cada[]).map((k) => (
                <option key={k} value={k}>
                  {CADA[k]}
                </option>
              ))}
            </ListaQueGuarda>
          </label>
          {campo('Días que tarda en pagar', 'Sin capturar', c.dias_de_cobro, numeroEntre(0, 365), (dias) => fijar({ dias_de_cobro: dias === null ? null : Number(dias) }))}
          {campo('Tasa anual (%)', 'Sin capturar', c.tasa_anual_pct, numeroEntre(0, 200, 4), (tasa_anual_pct) => fijar({ tasa_anual_pct }))}
        </div>
        {f && (
          <>
            <div className="text-sm">
              {f.pone_en
                ? `La empresa llega a poner ${fmtMXN(f.pone)} de su bolsa, en ${f.pone_en}. Los intereses suman ${fmtMXN(f.interes)}: ${fmtPct(f.pct)} del costo directo más indirectos.`
                : 'La empresa nunca pone de su bolsa: no hay nada que financiar.'}
            </div>
            <Flujo flujo={f.flujo} />
            <div className="text-xs text-mute">Sin IVA. El anticipo entra en el primer periodo y se descuenta parejo de cada estimación.</div>
          </>
        )}
      </div>
    </section>
  );
}

const DEL_FLUJO = [
  ['costo', 'Costo directo'],
  ['indirectos', 'Indirectos'],
  ['estimado', 'Estimado'],
  ['cobrado', 'Cobrado'],
  ['saldo', 'Saldo'],
  ['interes', 'Interés'],
] as const;

function Flujo({ flujo }: Pick<FinanciamientoRespuesta, 'flujo'>) {
  return (
    <div className="table-wrap">
      <div className="table-scroll" style={{ maxHeight: 420 }}>
        <table className="table" aria-label="Flujo de la obra">
          <thead>
            <tr>
              <th>Periodo</th>
              {DEL_FLUJO.map(([clave, titulo]) => (
                <th key={clave} className="is-num">
                  {titulo}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {flujo.map((p) => (
              <tr key={p.etiqueta}>
                <td className="text-sm">{p.etiqueta}</td>
                {DEL_FLUJO.map(([clave]) => (
                  <td key={clave} className="is-num mono" style={clave === 'saldo' && Number(p.saldo) < 0 ? { color: 'var(--c-danger)' } : undefined}>
                    {fmtMXN(p[clave])}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}
