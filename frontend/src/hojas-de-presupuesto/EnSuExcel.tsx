/**
 * Devolverle al cliente su propio Excel con los precios de una cotización (0235).
 *
 * Se llena el archivo con que empezó el presupuesto o el que se suba. Antes de bajarlo se ve en qué columnas van los precios y qué no
 * coincide con lo cotizado. No guarda nada.
 */

import { useMutation, useQuery } from '@tanstack/react-query';
import { useState, type ReactNode } from 'react';

import { guardarArchivo, type ArchivoDescargado, type ErrorApi } from '@/api/cliente';
import {
  descargarExcelDelClienteApiV1CotizacionesDeHojaCotizacionIdExcelDelClienteArchivoPost as llenar,
  revisarExcelDelClienteApiV1CotizacionesDeHojaCotizacionIdExcelDelClientePost as revisar,
} from '@/api/generado/cotizaciones-de-hoja/cotizaciones-de-hoja';
import type { CotizacionDeHojaRespuesta, ExcelDelClienteRespuesta } from '@/api/generado/modelo';
import { enMemoria } from '@/lib/archivos';
import { ErrorBanner } from '@/lib/ErrorBanner';
import { fmtMXN } from '@/lib/formato';
import { Sheet } from '@/lib/Sheet';
import { FilasVirtuales, useTablaVirtual } from '@/lib/tablaVirtual';
import { fmtCantidad } from './reglas';

/** En el orden en que se leen en un catálogo. */
const DATOS = [
  ['precio', 'Precio unitario'],
  ['letra', 'Precio con letra'],
  ['importe', 'Importe'],
] as const;
type Dato = (typeof DATOS)[number][0];

export function EnSuExcel({ cotizacion: c, onCerrar }: { readonly cotizacion: CotizacionDeHojaRespuesta; readonly onCerrar: () => void }) {
  const [otro, setOtro] = useState<File | null>(null);
  const [hoja, setHoja] = useState<string>();
  /** Solo las que se cambiaron: las demás van donde lo dice su encabezado. */
  const [columnas, setColumnas] = useState<Partial<Record<Dato, string>>>({});
  const [nuestras, setNuestras] = useState(false);
  /** La última que salió bien: si la siguiente falla, con ella se puede volver a elegir. */
  const [ultima, setUltima] = useState<ExcelDelClienteRespuesta>();

  const opciones = { hoja, ...columnas, nuestras_cantidades: nuestras };
  const pedido = { ...opciones, archivo: otro as unknown as string | null };
  const revision = useQuery<ExcelDelClienteRespuesta, ErrorApi>({
    queryKey: [`/api/v1/cotizaciones-de-hoja/${c.id}/excel-del-cliente`, otro && [otro.name, otro.size, otro.lastModified], opciones],
    queryFn: ({ signal }) => revisar(c.id, pedido, undefined, signal),
    enabled: otro !== null || c.con_excel_del_cliente,
    staleTime: Infinity, // Ni la cotización ni el archivo cambian.
    retry: false,
  });
  if (revision.data && revision.data !== ultima) setUltima(revision.data);

  const empezarCon = (archivo: File | null) => {
    setOtro(archivo);
    setHoja(undefined);
    setColumnas({});
    setNuestras(false);
    setUltima(undefined);
  };
  const elegir = useMutation<File, Error, File>({ mutationFn: enMemoria, onSuccess: empezarCon });
  const bajar = useMutation<void, ErrorApi>({ mutationFn: async () => guardarArchivo((await llenar(c.id, pedido)) as unknown as ArchivoDescargado) });

  const deEstaHoja = hoja === undefined || ultima?.hoja === hoja;
  const vista = revision.error || !deEstaHoja ? undefined : ultima;

  return (
    <Sheet titulo={`${c.folio} en el Excel del cliente`} subtitulo={c.cliente} ancho={900} onCerrar={onCerrar}>
      <div className="sheet__body col gap-12">
        {[revision.error, elegir.error, bajar.error].map((error) => error && <ErrorBanner key={error.message} mensaje={error.message} />)}
        <div className="text-sm">
          {otro || c.con_excel_del_cliente ? (
            <>
              Se llena {ultima ? <strong>{ultima.archivo}</strong> : 'su archivo'} con los precios de esta cotización. Su formato, sus fórmulas y sus otras hojas se quedan como están.
            </>
          ) : (
            'Este presupuesto no empezó con un Excel del cliente. Sube el que te mandó y se llena con los precios de esta cotización.'
          )}
        </div>
        <div className="row gap-12" style={{ flexWrap: 'wrap', alignItems: 'flex-end' }}>
          <label className="field" style={{ flex: 1, minWidth: 240 }}>
            <span className="field__label">{c.con_excel_del_cliente ? 'Usar otro Excel (opcional)' : 'Excel del cliente'}</span>
            <input
              // Al volver al suyo, el campo ya no dice el nombre del otro.
              key={otro === null ? 'el suyo' : 'otro'}
              className="input"
              type="file"
              accept=".xlsx,.xlsm"
              onClick={(e) => (e.currentTarget.value = '')}
              onChange={(e) => {
                const archivo = e.target.files?.[0];
                if (archivo) elegir.mutate(archivo);
              }}
            />
          </label>
          {otro && c.con_excel_del_cliente && (
            <button type="button" className="btn" onClick={() => empezarCon(null)}>
              Volver al que se importó
            </button>
          )}
          {ultima && ultima.hojas.length > 1 && (
            <label className="field" style={{ minWidth: 180 }}>
              <span className="field__label">Hoja del Excel</span>
              <select
                className="select"
                value={hoja ?? ultima.hoja}
                onChange={(e) => {
                  setHoja(e.target.value);
                  setColumnas({});
                }}
              >
                {ultima.hojas.map((h) => (
                  <option key={h}>{h}</option>
                ))}
              </select>
            </label>
          )}
        </div>
        {ultima && deEstaHoja && (
          <div className="row gap-12" style={{ flexWrap: 'wrap' }} role="group" aria-label="En qué columna va cada dato">
            {DATOS.map(([dato, etiqueta]) => (
              <label key={dato} className="field" style={{ flex: 1, minWidth: 180 }}>
                <span className="field__label">{etiqueta}</span>
                <select className="select" value={columnas[dato] ?? ultima[dato]} onChange={(e) => setColumnas({ ...columnas, [dato]: e.target.value })}>
                  {ultima.columnas.map(({ letra, encabezado }) => (
                    <option key={letra} value={letra}>
                      {encabezado ? `${letra} · ${encabezado}` : `${letra} (sin encabezado)`}
                    </option>
                  ))}
                  <option value="nueva">Agregar una columna</option>
                  {dato !== 'precio' && <option value="ninguna">No ponerlo</option>}
                </select>
              </label>
            ))}
          </div>
        )}
        {revision.isFetching && (
          <div className="text-sm text-mute" role="status">
            Leyendo su Excel y buscando cada concepto…
          </div>
        )}
        {vista && (
          <div className="col gap-12" style={{ opacity: revision.isFetching ? 0.6 : 1 }}>
            {vista.con_precio === 0 ? (
              <div className="text-sm" role="alert">
                <span className="badge badge--danger">Sin precios</span> Ningún concepto de este Excel está en la cotización. ¿Es el de este cliente?
              </div>
            ) : (
              <Revision r={vista} nuestras={nuestras} onNuestras={setNuestras} />
            )}
          </div>
        )}
      </div>
      <div className="sheet__footer" style={{ alignItems: 'center' }}>
        <span className="text-xs text-mute" style={{ flex: 1 }}>
          Ábrelo en Excel y guárdalo antes de mandárselo: así quedan calculadas todas sus fórmulas.
        </span>
        <button type="button" className="btn btn--primary" disabled={!revision.data?.con_precio || bajar.isPending} onClick={() => bajar.mutate()}>
          {bajar.isPending ? 'Preparando el archivo…' : 'Descargar su Excel'}
        </button>
      </div>
    </Sheet>
  );
}

type Lista = 'distintas' | 'sin_precio' | 'no_estan' | 'por_completar';

const LISTAS: Record<Lista, { readonly titulo: string; readonly explica: string }> = {
  distintas: { titulo: 'Con otra cantidad', explica: 'El importe se calcula con la cantidad que trae su Excel, para que le cuadre.' },
  sin_precio: { titulo: 'Sin precio', explica: 'Vienen en su Excel y se quedan en blanco.' },
  no_estan: { titulo: 'No vienen en su Excel', explica: 'Están en la cotización y no tienen un renglón donde ponerlos.' },
  por_completar: { titulo: 'Sumas por completar', explica: 'Su Excel no las calcula y se quedan como vienen: escríbelas al abrirlo.' },
};

function Revision({ r, nuestras, onNuestras }: { readonly r: ExcelDelClienteRespuesta; readonly nuestras: boolean; readonly onNuestras: (si: boolean) => void }) {
  const [elegida, setElegida] = useState<Lista | null>(null);
  const conAlgo = (Object.keys(LISTAS) as Lista[]).filter((x) => r[x].length > 0);
  const lista = elegida !== null && conAlgo.includes(elegida) ? elegida : conAlgo[0];
  const diferencia = Number(r.total) - Number(r.subtotal_cotizado);
  return (
    <>
      <div className="kpi-grid" role="status" aria-label="Cómo queda su Excel" style={{ marginBottom: 0 }}>
        <div className={r.con_precio === r.conceptos ? 'kpi' : 'kpi kpi--alert'}>
          <span className="kpi__label">Conceptos con precio</span>
          <span className="kpi__value">
            {r.con_precio} de {r.conceptos}
          </span>
          {r.ya_traian > 0 && <span className="kpi__sub">En {r.ya_traian} ya había otro precio: se cambia por el nuestro</span>}
          {r.sin_cantidad > 0 && <span className="kpi__sub">En {r.sin_cantidad} dejó la cantidad en blanco: va la cotizada</span>}
        </div>
        <div className={diferencia === 0 ? 'kpi' : 'kpi kpi--alert'}>
          <span className="kpi__label">Suma antes de IVA</span>
          <span className="kpi__value">{fmtMXN(r.total)}</span>
          <span className="kpi__sub">
            {diferencia === 0
              ? 'Igual que la cotización'
              : `${fmtMXN(Math.abs(diferencia))} ${diferencia > 0 ? 'más' : 'menos'} que la cotización, que suma ${fmtMXN(r.subtotal_cotizado)}`}
          </span>
        </div>
      </div>
      {lista && (
        <>
          <div className="tabs" role="tablist" aria-label="Lo que no coincide">
            {conAlgo.map((x) => (
              <button key={x} type="button" role="tab" aria-selected={lista === x} className={`tabs__tab ${lista === x ? 'is-active' : ''}`} onClick={() => setElegida(x)}>
                {LISTAS[x].titulo} ({r[x].length})
              </button>
            ))}
          </div>
          <div className="text-xs text-mute">{lista === 'distintas' && nuestras ? 'Se cambia la cantidad de su Excel por la cotizada.' : LISTAS[lista].explica}</div>
          {lista === 'distintas' && (
            <>
              <label className="row gap-4 text-sm">
                <input type="checkbox" checked={nuestras} onChange={(e) => onNuestras(e.target.checked)} />
                Cambiar sus cantidades por las cotizadas
              </label>
              <Tabla
                titulo={LISTAS.distintas.titulo}
                filas={r.distintas}
                columnas={[
                  FILA,
                  CONCEPTO,
                  { titulo: 'En su Excel', es: 'numero', de: (x) => `${fmtCantidad(x.suya)} ${x.unidad ?? ''}` },
                  { titulo: 'Cotizada', es: 'numero', de: (x) => `${fmtCantidad(x.cotizada)} ${x.unidad ?? ''}` },
                ]}
              />
            </>
          )}
          {lista === 'sin_precio' && <Tabla titulo={LISTAS.sin_precio.titulo} filas={r.sin_precio} columnas={[FILA, CONCEPTO, { titulo: 'Por qué', de: (x) => x.motivo }]} />}
          {lista === 'no_estan' && (
            <Tabla
              titulo={LISTAS.no_estan.titulo}
              filas={r.no_estan}
              columnas={[
                CONCEPTO,
                { titulo: 'Cantidad', es: 'numero', de: (x) => `${fmtCantidad(x.cantidad)} ${x.unidad ?? ''}` },
                { titulo: 'Importe', es: 'numero', de: (x) => fmtMXN(x.importe) },
              ]}
            />
          )}
          {lista === 'por_completar' && (
            <Tabla
              titulo={LISTAS.por_completar.titulo}
              filas={r.por_completar}
              columnas={[
                FILA,
                { titulo: 'Qué dice', es: 'texto', de: (x) => x.texto },
                { titulo: 'Importe', es: 'numero', de: (x) => (x.importe == null ? 'No se sabe qué suma' : fmtMXN(x.importe)) },
              ]}
            />
          )}
        </>
      )}
    </>
  );
}

interface ColumnaDe<T> {
  readonly titulo: string;
  /** El texto largo toma el ancho que sobra. */
  readonly es?: 'numero' | 'texto';
  readonly de: (x: T) => ReactNode;
}

const FILA: ColumnaDe<{ readonly fila: number }> = { titulo: 'Fila', es: 'numero', de: (x) => x.fila };
const CONCEPTO: ColumnaDe<{ readonly clave?: string | null; readonly descripcion: string; readonly partida?: string | null }> = {
  titulo: 'Concepto',
  es: 'texto',
  de: (x) => (
    <>
      <span className="mono text-xs text-mute">{[x.clave ?? 'Sin clave', x.partida].filter(Boolean).join(' · ')}</span>
      <div className="truncate" title={x.descripcion}>
        {x.descripcion}
      </div>
    </>
  ),
};

/** Dos líneas por renglón, todos iguales: un catálogo puede traer miles. */
const ALTO_DE_FILA = 54;

function Tabla<T>({ titulo, filas, columnas }: { readonly titulo: string; readonly filas: readonly T[]; readonly columnas: readonly ColumnaDe<T>[] }) {
  const virtual = useTablaVirtual(filas, { altoFila: ALTO_DE_FILA, altoVisible: 420 });
  const clase = { numero: 'is-num', texto: 'cell-larga' };
  return (
    <div className="table-wrap">
      <div className="table-scroll" ref={virtual.ref} style={virtual.estilo}>
        <table className="table" aria-label={titulo}>
          <thead>
            <tr>
              {columnas.map((x) => (
                <th key={x.titulo} className={x.es && clase[x.es]}>
                  {x.titulo}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            <FilasVirtuales control={virtual}>
              {(fila, i) => (
                <tr key={i} style={{ height: ALTO_DE_FILA }}>
                  {columnas.map((x) => (
                    <td key={x.titulo} className={`text-sm ${x.es ? clase[x.es] : ''}`}>
                      {x.de(fila)}
                    </td>
                  ))}
                </tr>
              )}
            </FilasVirtuales>
          </tbody>
        </table>
      </div>
    </div>
  );
}
