/**
 * La tarjeta de la zapata corrida de la biblioteca (ZAP-CORRIDA): una línea del plano con ancho, peralte y desplante. Simple a propósito: los parámetros arriba, lo que sale abajo.
 * **No calcula nada**: cada cambio se manda al servidor (`/biblioteca-de-elementos/zapata-corrida/{clave}/calcular`) y se muestra lo que responde.
 *
 * Se capturan el largo de un tramo de ejemplo, la cota de desplante (el fondo de la zapata) y la del terreno (de donde arranca la excavación), el ancho y el peralte (60 × 20 cm por
 * omisión, a confirmar), la holgura de la zanja (20 cm por omisión) y el acero (varilla y separación en los dos sentidos). Sale la profundidad de la zanja, el concreto, la cimbra, el
 * acero, la **excavación y el relleno de la zanja (incluidos en el elemento, sin concepto aparte)** y el **concepto nuevo propuesto que la paga** (EJ-860, por metro, clave provisional,
 * sin precio ni destajo): solo Control de obra lo autoriza. Las fórmulas y los pendientes se muestran. Las zapatas de una zona real del plano (con su línea, su espacio y su partida)
 * están en el panel de zonas de la pestaña Trazos.
 */

import { useEffect, useMemo, useRef, useState } from 'react';

import type { ErrorApi } from '@/api/cliente';
import type { CalculoDeLaZapataCorridaPeticion, ZapataCorridaCalculada } from '@/api/generado/modelo';
import {
  useCalcularLaZapataCorridaApiV1BibliotecaDeElementosZapataCorridaClaveCalcularPost,
  useDefinicionDeLaZapataCorridaApiV1BibliotecaDeElementosZapataCorridaClaveGet,
  useProponerConceptoDeLaZapataCorridaApiV1BibliotecaDeElementosZapataCorridaClavePropuestasConceptoPost,
  usePropuestasDeLaZapataCorridaApiV1BibliotecaDeElementosZapataCorridaClavePropuestasGet,
} from '@/api/generado/zapatas-corridas/zapatas-corridas';
import { queryClient } from '@/app/queryClient';

import { PropuestaDeConceptoNuevo } from './PropuestaDeConceptoNuevo';

function num(n: number | null | undefined, dec = 2): string {
  return n === null || n === undefined || !Number.isFinite(n)
    ? '—'
    : n.toLocaleString('es-MX', { minimumFractionDigits: dec, maximumFractionDigits: dec });
}

const unidadVisible = (u: string) => (u === 'm3' ? 'm³' : u === 'm2' ? 'm²' : u);
export const NOMBRE_DE_PARTE_DE_LA_ZAPATA_CORRIDA: Record<string, string> = { concreto: 'Concreto', acero: 'Acero', cimbra: 'Cimbra' };

/** Un número con rango: lo que no es un número válido anula el cálculo (`null`). */
function numero(texto: string, minimo: number, maximo = Number.POSITIVE_INFINITY): number | null {
  const n = Number(texto.trim().replace(',', '.'));
  return texto.trim() !== '' && Number.isFinite(n) && n >= minimo && n <= maximo ? n : null;
}

/** Un campo opcional: vacío = el de omisión del elemento (`undefined`); lo que no es un número válido anula el cálculo (`null`). */
function opcional(texto: string, minimo: number, maximo: number): number | undefined | null {
  return texto.trim() === '' ? undefined : numero(texto, minimo, maximo);
}

interface Props {
  readonly clave: string;
  readonly rol?: string | null;
}

export function TarjetaZapataCorrida({ clave, rol }: Props) {
  const definicion = useDefinicionDeLaZapataCorridaApiV1BibliotecaDeElementosZapataCorridaClaveGet(clave);
  const calcular = useCalcularLaZapataCorridaApiV1BibliotecaDeElementosZapataCorridaClaveCalcularPost<ErrorApi>();
  const propuestas = usePropuestasDeLaZapataCorridaApiV1BibliotecaDeElementosZapataCorridaClavePropuestasGet(clave);
  const proponer = useProponerConceptoDeLaZapataCorridaApiV1BibliotecaDeElementosZapataCorridaClavePropuestasConceptoPost<ErrorApi>();
  const d = definicion.data;
  const [largo, setLargo] = useState('10');
  const [desplante, setDesplante] = useState('-0.8');
  const [terreno, setTerreno] = useState('0');
  const [ancho, setAncho] = useState('');
  const [peralte, setPeralte] = useState('');
  const [holgura, setHolgura] = useState('');
  const [encima, setEncima] = useState('');
  const [varT, setVarT] = useState('');
  const [sepT, setSepT] = useState('');
  const [varL, setVarL] = useState('');
  const [sepL, setSepL] = useState('');
  const [calculo, setCalculo] = useState<ZapataCorridaCalculada | null>(null);
  const [error, setError] = useState<string | null>(null);
  const turno = useRef(0);

  // Al cambiar de elemento, la tarjeta vuelve a los valores del elemento.
  useEffect(() => {
    if (!d) return;
    setLargo('10');
    setDesplante('-0.8');
    setTerreno('0');
    for (const poner of [setAncho, setPeralte, setHolgura, setEncima, setVarT, setSepT, setVarL, setSepL]) poner('');
    setCalculo(null);
    setError(null);
  }, [d]);

  const peticion = useMemo<CalculoDeLaZapataCorridaPeticion | null>(() => {
    if (!d) return null;
    const l = numero(largo, 0.001, 100_000);
    const de = numero(desplante, -30, 100);
    const te = numero(terreno, -30, 100);
    const an = opcional(ancho, 20, 300);
    const pe = opcional(peralte, 10, 100);
    const ho = opcional(holgura, 0, 100);
    const en = opcional(encima, 0, 100);
    const st = opcional(sepT, 5, 60);
    const sl = opcional(sepL, 5, 60);
    if (l === null || de === null || te === null || [an, pe, ho, en, st, sl].includes(null)) return null;
    return {
      longitud_m: l,
      cota_desplante_m: de,
      cota_terreno_m: te,
      ...(an === undefined ? {} : { ancho_cm: an as number }),
      ...(pe === undefined ? {} : { peralte_cm: pe as number }),
      ...(ho === undefined ? {} : { holgura_zanja_cm: ho as number }),
      ...(en === undefined ? {} : { ancho_de_lo_que_desplanta_cm: en as number }),
      ...(varT === '' ? {} : { varilla_transversal: Number(varT) }),
      ...(st === undefined ? {} : { separacion_transversal_cm: st as number }),
      ...(varL === '' ? {} : { varilla_longitudinal: Number(varL) }),
      ...(sl === undefined ? {} : { separacion_longitudinal_cm: sl as number }),
    };
  }, [d, largo, desplante, terreno, ancho, peralte, holgura, encima, varT, sepT, varL, sepL]);

  const { mutateAsync } = calcular;
  useEffect(() => {
    if (peticion === null) return;
    const mio = ++turno.current;
    const espera = setTimeout(() => {
      mutateAsync({ clave, data: peticion })
        .then((r) => {
          if (mio !== turno.current) return;
          setCalculo(r);
          setError(null);
        })
        .catch((e: unknown) => {
          if (mio !== turno.current) return;
          setCalculo(null);
          setError(e instanceof Error ? e.message : 'No se pudo calcular la zapata corrida.');
        });
    }, 200);
    return () => clearTimeout(espera);
  }, [clave, peticion, mutateAsync]);

  if (definicion.isLoading) return <p className="text-mute text-sm">Cargando la zapata corrida…</p>;
  if (!d) return <p className="text-sm">No se pudo cargar el elemento {clave}.</p>;

  const defecto = d.parametros_por_defecto;
  const v = calculo?.volumenes;

  return (
    <article className="mct" aria-label={`${d.clave} ${d.nombre}`} data-zapata-corrida={d.clave}>
      <header className="mct__cabecera">
        <div>
          <h2 className="mct__titulo">
            <span className="mono">{d.clave}</span> · {d.nombre}
          </h2>
          <div className="text-mute text-xs">
            {d.categoria.nombre} › {d.subcategoria.nombre} · se mide por {d.se_mide_por}
          </div>
        </div>
        <span className="badge badge--warn" title="Concepto nuevo propuesto, por metro, con excavación y relleno incluidos">
          {d.concepto.clave} · {d.concepto.unidad} · propuesto
        </span>
      </header>

      <section className="mct__parametros" aria-label="Medidas, cotas y acero de la zapata corrida">
        <label className="mct__campo" title="El largo de un tramo (la línea del plano).">
          <span>Largo (m)</span>
          <input className="input" inputMode="decimal" aria-label="Largo de la zapata en metros" value={largo} onChange={(e) => setLargo(e.target.value)} />
        </label>
        <label className="mct__campo" title="Cota del fondo de la zapata, relativa al piso terminado de PB = 0 (negativa bajo el piso).">
          <span>Cota de desplante (m)</span>
          <input className="input" inputMode="decimal" aria-label="Cota de desplante de la zapata en metros" value={desplante} onChange={(e) => setDesplante(e.target.value)} />
        </label>
        <label className="mct__campo" title="De dónde arranca la excavación. En el plano, por omisión el piso de la zona.">
          <span>Cota del terreno (m)</span>
          <input className="input" inputMode="decimal" aria-label="Cota del terreno en metros" value={terreno} onChange={(e) => setTerreno(e.target.value)} />
        </label>
        <label className="mct__campo" title="Valor de referencia: el de la zapata aislada Z-1 (pendiente Z1).">
          <span>Ancho (cm)</span>
          <input className="input" inputMode="decimal" aria-label="Ancho de la zapata en centímetros" placeholder={String(defecto.ancho_cm)} value={ancho} onChange={(e) => setAncho(e.target.value)} />
        </label>
        <label className="mct__campo" title="Valor de referencia: el de la zapata aislada Z-1 (pendiente Z1).">
          <span>Peralte (cm)</span>
          <input className="input" inputMode="decimal" aria-label="Peralte de la zapata en centímetros" placeholder={String(defecto.peralte_cm)} value={peralte} onChange={(e) => setPeralte(e.target.value)} />
        </label>
        <label className="mct__campo" title="Holgura TOTAL de la zanja sobre el ancho de la zapata (pendiente Z2).">
          <span>Holgura de la zanja (cm)</span>
          <input className="input" inputMode="decimal" aria-label="Holgura de la zanja en centímetros" placeholder={String(defecto.holgura_zanja_cm)} value={holgura} onChange={(e) => setHolgura(e.target.value)} />
        </label>
        <label className="mct__campo" title="Ancho de lo que se levanta sobre la zapata dentro de la zanja: descuenta del relleno (0 = nada).">
          <span>Lo que desplanta encima (cm)</span>
          <input className="input" inputMode="decimal" aria-label="Ancho de lo que desplanta sobre la zapata en centímetros" placeholder={String(defecto.ancho_de_lo_que_desplanta_cm)} value={encima} onChange={(e) => setEncima(e.target.value)} />
        </label>
        <label className="mct__campo" title="Número de varilla: 3 = 3/8″ … 6 = 3/4″.">
          <span>Varilla transversal</span>
          <select className="input" aria-label="Varilla transversal de la zapata" value={varT} onChange={(e) => setVarT(e.target.value)}>
            <option value="">no. {defecto.varilla_transversal} (por omisión)</option>
            {d.varillas.map((x) => (
              <option key={x.numero} value={x.numero}>
                no. {x.numero} · {x.descripcion}
              </option>
            ))}
          </select>
        </label>
        <label className="mct__campo">
          <span>Separación transversal (cm)</span>
          <input className="input" inputMode="decimal" aria-label="Separación de las varillas transversales en centímetros" placeholder={String(defecto.separacion_transversal_cm)} value={sepT} onChange={(e) => setSepT(e.target.value)} />
        </label>
        <label className="mct__campo">
          <span>Varilla longitudinal</span>
          <select className="input" aria-label="Varilla longitudinal de la zapata" value={varL} onChange={(e) => setVarL(e.target.value)}>
            <option value="">no. {defecto.varilla_longitudinal} (por omisión)</option>
            {d.varillas.map((x) => (
              <option key={x.numero} value={x.numero}>
                no. {x.numero} · {x.descripcion}
              </option>
            ))}
          </select>
        </label>
        <label className="mct__campo">
          <span>Separación longitudinal (cm)</span>
          <input className="input" inputMode="decimal" aria-label="Separación de las varillas longitudinales en centímetros" placeholder={String(defecto.separacion_longitudinal_cm)} value={sepL} onChange={(e) => setSepL(e.target.value)} />
        </label>
      </section>

      {error && (
        <p className="text-sm" role="alert">
          {error}
        </p>
      )}

      {calculo && v && (
        <>
          <section className="mct__bloque" aria-label="Resumen de la zapata corrida" data-resumen-de-la-zapata-corrida>
            <h3>Resumen</h3>
            <p className="text-sm" data-testid="zapata-seccion">
              Sección {num(calculo.seccion.ancho_m * 100, 0)} × {num(calculo.seccion.peralte_m * 100, 0)} cm · desplante {num(calculo.cotas.desplante_m)} m · zanja de{' '}
              {num(calculo.seccion.ancho_de_la_zanja_m * 100, 0)} cm de ancho y {num(calculo.cotas.profundidad_m)} m de profundidad
            </p>
            <p className="text-sm" data-testid="zapata-volumenes">
              Concreto {num(v.concreto_m3, 3)} m³ · cimbra {num(v.cimbra_m2)} m² · excavación {num(v.excavacion_m3, 3)} m³ · relleno {num(v.relleno_m3, 3)} m³
            </p>
            <p className="text-sm" data-testid="zapata-acero">
              {calculo.acero.transversales} varillas transversales y {calculo.acero.longitudinales} longitudinales · {num(calculo.acero.metros, 1)} m de varilla ({num(calculo.acero.kg, 1)} kg) ·{' '}
              {num(calculo.acero.alambre_kg, 2)} kg de alambre de amarre
            </p>
          </section>

          <section className="mct__bloque" aria-label="Concepto de la zapata corrida" data-conceptos-de-la-zapata-corrida>
            <h3>Concepto que paga la zapata</h3>
            <div className="mct__tabla-caja">
              <table className="mct__tabla">
                <thead>
                  <tr>
                    <th>Concepto</th>
                    <th className="n">Cantidad</th>
                    <th>Toma</th>
                  </tr>
                </thead>
                <tbody>
                  {calculo.conceptos.map((c) => (
                    <tr key={c.concepto.clave} data-concepto={c.concepto.clave} data-estado={c.concepto.estado}>
                      <td>
                        <span className="mono">{c.concepto.clave}</span>{' '}
                        <span className={c.concepto.estado === 'propuesto' ? 'badge badge--warn' : 'badge badge--ok'}>
                          {c.concepto.estado === 'propuesto' ? 'propuesto · clave provisional' : 'del catálogo'}
                        </span>
                        <div className="text-mute text-xs">{c.concepto.descripcion}</div>
                        <div className="text-mute text-xs">{c.nota}</div>
                      </td>
                      <td className="n">
                        {num(c.cantidad, 3)} {unidadVisible(c.unidad)}
                      </td>
                      <td>{c.toma.join(', ')}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </section>

          <section className="mct__bloque" aria-label="Insumos de la zapata corrida">
            <h3>Insumos</h3>
            <div className="mct__tabla-caja">
              <table className="mct__tabla">
                <thead>
                  <tr>
                    <th>Parte</th>
                    <th>Insumo</th>
                    <th className="n">Cantidad</th>
                  </tr>
                </thead>
                <tbody>
                  {calculo.insumos.map((i) => (
                    <tr key={`${i.parte}-${i.clave}`} data-insumo={i.clave} data-parte={i.parte}>
                      <td>{NOMBRE_DE_PARTE_DE_LA_ZAPATA_CORRIDA[i.parte] ?? i.parte}</td>
                      <td>
                        <span className="mono">{i.clave}</span> {i.descripcion}
                        <div className="text-mute text-xs">{i.nota}</div>
                      </td>
                      <td className="n">
                        {num(i.cantidad, 3)} {unidadVisible(i.unidad)}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </section>

          <p className="text-mute text-xs" data-testid="zapata-sin-mano-de-obra">
            {calculo.mano_de_obra.nota}
          </p>
          {calculo.no_incluye.length > 0 && (
            <ul className="text-mute text-xs" aria-label="Lo que no incluye">
              {calculo.no_incluye.map((x) => (
                <li key={x.clave}>{x.texto}</li>
              ))}
            </ul>
          )}
          {calculo.advertencias.length > 0 && (
            <ul className="mct__advertencias" aria-label="Advertencias">
              {calculo.advertencias.map((a) => (
                <li key={a}>{a}</li>
              ))}
            </ul>
          )}
        </>
      )}

      <section className="mct__bloque" aria-label="Fórmulas de la zapata corrida">
        <h3>Fórmulas</h3>
        <ul className="text-xs">
          {d.formulas.map((f) => (
            <li key={f}>{f}</li>
          ))}
        </ul>
      </section>

      <section className="mct__bloque" aria-label="Concepto nuevo de la zapata corrida" data-concepto-de-la-zapata-corrida={d.concepto.clave}>
        <h3>Concepto nuevo (regla F7)</h3>
        <p className="text-xs">
          El catálogo no trae un concepto de zapata corrida (solo la zapata aislada Z-1, por pieza). Se propone un concepto por metro con clave provisional, sin destajo ni precio, que incluye la
          excavación y el relleno de la zanja; solo Control de obra lo autoriza. Mientras no esté autorizado y en el catálogo, su cantidad se informa pero no se escribe en ninguna partida.
        </p>
        <PropuestaDeConceptoNuevo
          conceptoClave={d.concepto.clave}
          lista={propuestas.data ?? []}
          rol={rol}
          textoDelBoton="Proponer el concepto de la zapata corrida"
          proponiendo={proponer.isPending}
          onProponer={() =>
            void proponer.mutateAsync({ clave }).then(
              () => queryClient.invalidateQueries(),
              (e: unknown) => window.alert(e instanceof Error ? e.message : 'No se pudo proponer el concepto de la zapata corrida.'),
            )
          }
        />
      </section>

      <section className="mct__bloque mct__pendientes" aria-label="Pendientes por confirmar">
        <h3>Pendientes por confirmar</h3>
        <ul>
          {d.pendientes.map((p) => (
            <li key={p.clave}>
              <span className="badge badge--outline">{p.clave}</span> {p.texto}
            </li>
          ))}
        </ul>
      </section>
    </article>
  );
}
