/**
 * El programa de la hoja (0234): cuándo se hace cada cosa, cuánto cuesta cada periodo y qué insumos pide.
 *
 * Se programa en semanas completas contadas desde la primera. Lo que nadie coloca se hace en las semanas de su partida y, si ella
 * tampoco las tiene, durante toda la obra.
 */

import { useState } from 'react';

import type { ErrorApi } from '@/api/cliente';
import type { Cada, HojaRespuesta, ProgramaDeHojaRespuesta, RenglonDeHojaRespuesta, RenglonProgramadoRespuesta } from '@/api/generado/modelo';
import {
  archivoDelProgramaApiV1HojasDePresupuestoHojaIdProgramaArchivoGet as pedirArchivo,
  programarHojaApiV1HojasDePresupuestoHojaIdProgramaPatch as programarHoja,
  programarRenglonApiV1HojasDePresupuestoHojaIdRenglonesRenglonIdProgramaPut as programarRenglon,
  useProgramaDeHojaApiV1HojasDePresupuestoHojaIdProgramaGet,
} from '@/api/generado/programa-de-hoja/programa-de-hoja';
import { CampoQueGuarda } from '@/lib/CampoQueGuarda';
import { ErrorBanner } from '@/lib/ErrorBanner';
import { fmtFecha, fmtMXN } from '@/lib/formato';
import { PdfOExcel } from '@/lib/PdfOExcel';
import { acumulado, CADA, cuandoSeHace, enSuCampo, fmtPct, leerSemanas, lugarDe, nombreDe, numeroEntre, type Hacer } from './reglas';
import { Suministros } from './Suministros';
import { TablaDePeriodos } from './TablaDePeriodos';

interface Props {
  readonly hoja: HojaRespuesta;
  /** Sin lo que va dentro de una partida cerrada. */
  readonly visibles: readonly RenglonDeHojaRespuesta[];
  readonly cerradas: ReadonlySet<string>;
  readonly onAlternar: (partidaId: string) => void;
  readonly edita: boolean;
  readonly hacer: Hacer;
}

export function ProgramaDeLaHoja(props: Props) {
  const { hoja, edita, hacer } = props;
  const [cada, setCada] = useState<Cada>('mes');
  const [viendo, setViendo] = useState<'programa' | 'suministros'>('programa');
  if (hoja.semanas == null) {
    return (
      <div className="empty">
        <div className="empty-title">¿Cuánto dura la obra?</div>
        <div className="empty-sub">Con eso se reparte el costo directo y se sabe cuánto se necesita de cada insumo, y cuándo.</div>
        {edita ? <PrimeraDuracion onProgramar={(semanas) => void hacer(() => programarHoja(hoja.id, { semanas }))} /> : <div className="empty-sub">Todavía nadie lo ha dicho.</div>}
      </div>
    );
  }
  return (
    <div className="col gap-12">
      <div className="filterbar filterbar--suelta" style={{ gap: 16 }}>
        <DuracionDeLaObra hoja={hoja} edita={edita} hacer={hacer} />
        <Arranque hoja={hoja} edita={edita} hacer={hacer} />
        <label className="row gap-4 text-sm" style={{ alignItems: 'center' }}>
          Ver por
          <select className="select" style={{ width: 'auto' }} value={cada} onChange={(e) => setCada(e.target.value as Cada)}>
            {(Object.keys(CADA) as Cada[]).map((c) => (
              <option key={c} value={c}>
                {CADA[c].toLowerCase()}
              </option>
            ))}
          </select>
        </label>
        <div style={{ marginLeft: 'auto' }}>
          <PdfOExcel impedido={hoja.renglones.length === 0} pedir={(formato) => pedirArchivo(hoja.id, { formato, cada })} />
        </div>
      </div>
      <div className="row gap-8" role="group" aria-label="Qué ver">
        {(
          [
            ['programa', 'Cuándo se hace'],
            ['suministros', 'Insumos por periodo'],
          ] as const
        ).map(([clave, etiqueta]) => (
          <button key={clave} type="button" className={`chip${viendo === clave ? ' is-active' : ''}`} aria-pressed={viendo === clave} onClick={() => setViendo(clave)}>
            {etiqueta}
          </button>
        ))}
      </div>
      {viendo === 'programa' ? <Calendario {...props} semanas={hoja.semanas} cada={cada} /> : <Suministros hojaId={hoja.id} cada={cada} />}
    </div>
  );
}

function PrimeraDuracion({ onProgramar }: { readonly onProgramar: (semanas: number) => void }) {
  const [texto, setTexto] = useState('');
  const semanas = leerSemanas(texto);
  return (
    <form
      className="row gap-8"
      style={{ marginTop: 8, alignItems: 'center' }}
      onSubmit={(e) => {
        e.preventDefault();
        if (semanas) onProgramar(Number(semanas));
      }}
    >
      <input
        className="input mono"
        style={{ width: 72, textAlign: 'right' }}
        inputMode="numeric"
        aria-label="Semanas que dura la obra"
        aria-invalid={semanas === undefined}
        value={texto}
        onChange={(e) => setTexto(e.target.value)}
      />
      <span className="text-sm">semanas</span>
      <button type="submit" className="btn btn--primary" disabled={!semanas}>
        Programar
      </button>
    </form>
  );
}

/** También va donde se calculan los indirectos: de ella depende cuántos meses se paga lo que cuesta llevar la obra. */
export function DuracionDeLaObra({ hoja, edita, hacer }: Pick<Props, 'hoja' | 'edita' | 'hacer'>) {
  if (!edita) return <span className="text-sm">{hoja.semanas == null ? 'Sin duración' : `La obra dura ${hoja.semanas === 1 ? 'una semana' : `${hoja.semanas} semanas`}`}</span>;
  return (
    <label className="row gap-4 text-sm" style={{ alignItems: 'center' }}>
      La obra dura
      <CampoQueGuarda
        className="input mono"
        style={{ width: 60, textAlign: 'right' }}
        inputMode="numeric"
        aria-label="Semanas que dura la obra"
        title="De 1 a 260 semanas"
        valor={enSuCampo(hoja.semanas)}
        leer={(texto) => leerSemanas(texto) ?? undefined}
        onGuardar={(semanas) => hacer(() => programarHoja(hoja.id, { semanas: Number(semanas) }))}
      />
      semanas
    </label>
  );
}

function Arranque({ hoja, edita, hacer }: Pick<Props, 'hoja' | 'edita' | 'hacer'>) {
  const arranque = hoja.arranque ?? null;
  if (!edita) return arranque && <span className="text-sm">Empieza el {fmtFecha(arranque)}</span>;
  return (
    <label className="row gap-4 text-sm" style={{ alignItems: 'center' }} title="Opcional: solo dice en qué día cae cada periodo">
      Empieza
      <input
        key={arranque}
        type="date"
        className="input"
        style={{ width: 'auto' }}
        aria-label="Cuándo empieza la obra"
        min="2000-01-01"
        max="2099-12-31"
        defaultValue={arranque ?? ''}
        // Al salir y no a cada tecla: mientras se escribe el año ya es una fecha, la del año 2 o la del 20.
        onBlur={(e) => {
          const dia = e.target.value || null;
          if (e.target.validity.valid && dia !== arranque) void hacer(() => programarHoja(hoja.id, { arranque: dia }));
        }}
      />
    </label>
  );
}

function Calendario({ hoja, visibles, cerradas, onAlternar, edita, hacer, semanas, cada }: Props & { readonly semanas: number; readonly cada: Cada }) {
  const consulta = useProgramaDeHojaApiV1HojasDePresupuestoHojaIdProgramaGet<ProgramaDeHojaRespuesta, ErrorApi>(hoja.id, { cada });
  if (consulta.error) return <ErrorBanner mensaje={consulta.error.message} />;
  const p = consulta.data;
  if (!p) return <div className="text-mute text-sm">Cargando…</div>;
  const programados = new Map(p.renglones.map((r) => [r.id, r]));
  const total = Number(hoja.total);

  return (
    <>
      {p.sin_programar > 0 && (
        <div className="text-sm">
          <span className="badge badge--warn">{p.sin_programar} sin programar</span> Se reparten en toda la obra mientras no digas cuándo se hacen.
        </div>
      )}
      <TablaDePeriodos
        etiqueta="Programa del presupuesto"
        fijas={[300, 128, 80, 80]}
        periodos={p.periodos}
        titulos={
          <>
            <th>Concepto</th>
            <th className="is-num">Importe</th>
            <th className="is-num" title="La semana en que empieza">
              Empieza
            </th>
            <th className="is-num" title="Cuántas semanas dura">
              Dura
            </th>
          </>
        }
        pie={
          <>
            <tr>
              <td>Costo directo</td>
              <td className="is-num mono">{fmtMXN(hoja.total)}</td>
              <td colSpan={2} />
              {p.costo.map((c, i) => (
                <td key={i} className="is-num mono">
                  {fmtMXN(c)}
                </td>
              ))}
            </tr>
            <tr>
              <td>Acumulado</td>
              <td colSpan={3} />
              {acumulado(p.costo).map((c, i) => (
                <td key={i} className="is-num mono">
                  {fmtMXN(c)}
                  {total > 0 && <div className="text-xs text-mute">{fmtPct((c / total) * 100)}</div>}
                </td>
              ))}
            </tr>
          </>
        }
      >
        {visibles.length === 0 && (
          <tr>
            <td colSpan={4 + p.periodos.length} className="text-mute text-sm">
              La hoja está vacía.
            </td>
          </tr>
        )}
        {visibles.map((r) => {
          // Uno recién agregado llega con la hoja antes que con el programa.
          const programado = programados.get(r.id);
          return (
            programado && (
              <Renglon
                key={r.id}
                renglon={r}
                programado={programado}
                semanas={semanas}
                cada={cada}
                periodos={p.periodos.length}
                arranque={p.arranque ?? null}
                cerrada={cerradas.has(r.id)}
                onAlternar={() => onAlternar(r.id)}
                onColocar={edita ? (cuando) => hacer(() => programarRenglon(hoja.id, r.id, cuando)) : null}
              />
            )
          );
        })}
      </TablaDePeriodos>
    </>
  );
}

type Cuando = Parameters<typeof programarRenglon>[2];

function Renglon({
  renglon: r,
  programado: v,
  semanas,
  cada,
  periodos,
  arranque,
  cerrada,
  onAlternar,
  onColocar,
}: {
  readonly renglon: RenglonDeHojaRespuesta;
  readonly programado: RenglonProgramadoRespuesta;
  readonly semanas: number;
  readonly cada: Cada;
  readonly periodos: number;
  readonly arranque: string | null;
  readonly cerrada: boolean;
  readonly onAlternar: () => void;
  /** Nulo: solo se consulta. */
  readonly onColocar: ((cuando: Cuando) => Promise<boolean>) | null;
}) {
  const partida = r.tipo === 'partida';
  const nombre = nombreDe(r);
  const campo = (que: 'semana' | 'semanas', etiqueta: string) =>
    onColocar ? (
      <CampoQueGuarda
        className="input mono"
        style={{ width: 56, textAlign: 'right' }}
        inputMode="numeric"
        aria-label={`${etiqueta} ${nombre}`}
        title={`De 1 a ${semanas}. Vacío: ${r.parent_id ? 'las semanas de su partida' : 'toda la obra'}`}
        placeholder={String(v[que])}
        valor={enSuCampo(v.propia?.[que])}
        leer={numeroEntre(1, semanas)}
        onGuardar={(n) => onColocar({ semana: null, semanas: null, ...(n !== null && { [que]: Number(n) }) })}
      />
    ) : (
      <span className="mono">{v[que]}</span>
    );
  return (
    <tr aria-label={`${r.numero} ${nombre}`}>
      <td>
        <div style={{ paddingLeft: r.nivel * 12 }}>
          {partida ? (
            <button type="button" className="btn btn--ghost btn--sm" style={{ maxWidth: '100%', paddingLeft: 0 }} aria-expanded={!cerrada} title={r.descripcion} onClick={onAlternar}>
              {cerrada ? '▸' : '▾'} <span className="mono text-mute">{r.numero}</span> <strong className="truncate">{r.descripcion}</strong>
            </button>
          ) : (
            <>
              <span className="mono text-mute">{r.numero}</span> <span className="mono">{r.clave ?? 'Fuera de catálogo'}</span>
              <div className="text-xs text-mute truncate" title={r.descripcion}>
                {r.descripcion}
              </div>
            </>
          )}
        </div>
      </td>
      <td className="is-num mono">{r.importe != null ? fmtMXN(r.importe) : partida ? '—' : <span className="badge badge--danger">Sin precio</span>}</td>
      <td className="is-num">{campo('semana', 'Semana en que empieza')}</td>
      <td className="is-num">{campo('semanas', 'Semanas que dura')}</td>
      <td colSpan={periodos} className="tabla-periodos__linea" style={{ backgroundSize: `${100 / periodos}% 100%` }} title={cuandoSeHace(v, arranque)}>
        <span className={`tabla-periodos__barra ${partida ? 'es-partida' : v.de_quien === 'obra' ? 'es-toda-la-obra' : ''}`} style={lugarDe(v, periodos, cada)} />
      </td>
    </tr>
  );
}
