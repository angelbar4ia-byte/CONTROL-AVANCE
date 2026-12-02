/**
 * La tarjeta del muro de concreto armado de la biblioteca (MUR-CONCRETO): una línea del plano con su altura, su espesor y su parrilla de varillas.
 * Simple a propósito: los parámetros arriba, lo que sale abajo. **No calcula nada**: cada cambio se manda al servidor
 * (`/biblioteca-de-elementos/muro-de-concreto/{clave}/calcular`) y se muestra lo que responde.
 *
 * Se capturan el largo, la altura y los vanos de un tramo de ejemplo, el espesor (12 cm por omisión, editable) y la parrilla: una o dos parrillas, y número y separación de
 * las varillas verticales y horizontales. Sale el área neta, el volumen de concreto, el acero, la cimbra y los **dos conceptos nuevos propuestos que lo pagan**, como los
 * castillos: el concreto (EJ-850, m³) y el acero con cimbra (EJ-851, m²). Son claves provisionales, sin precio ni destajo: solo Control de obra las autoriza. Los pendientes
 * se muestran. Los muros de una zona real del plano (con su línea, su espacio y su partida) están en el panel de zonas de la pestaña Trazos.
 */

import { useEffect, useMemo, useRef, useState } from 'react';

import type { ErrorApi } from '@/api/cliente';
import type { CalculoDelMuroDeConcretoPeticion, MuroDeConcretoCalculado } from '@/api/generado/modelo';
import {
  useCalcularElMuroDeConcretoApiV1BibliotecaDeElementosMuroDeConcretoClaveCalcularPost,
  useDefinicionDelMuroDeConcretoApiV1BibliotecaDeElementosMuroDeConcretoClaveGet,
  useProponerConceptosDelMuroDeConcretoApiV1BibliotecaDeElementosMuroDeConcretoClavePropuestasConceptoPost,
  usePropuestasDelMuroDeConcretoApiV1BibliotecaDeElementosMuroDeConcretoClavePropuestasGet,
} from '@/api/generado/muros-de-concreto/muros-de-concreto';
import { queryClient } from '@/app/queryClient';

import { PropuestaDeConceptoNuevo } from './PropuestaDeConceptoNuevo';

function num(n: number | null | undefined, dec = 2): string {
  return n === null || n === undefined || !Number.isFinite(n)
    ? '—'
    : n.toLocaleString('es-MX', { minimumFractionDigits: dec, maximumFractionDigits: dec });
}

const unidadVisible = (u: string) => (u === 'm3' ? 'm³' : u === 'm2' ? 'm²' : u);
export const NOMBRE_DE_PARTE_DEL_MURO_DE_CONCRETO: Record<string, string> = { concreto: 'Concreto', acero: 'Acero', cimbra: 'Cimbra' };

/** Un número con mínimo: lo que no es un número válido anula el cálculo (`null`). */
function numero(texto: string, minimo: number, maximo = Number.POSITIVE_INFINITY): number | null {
  const n = Number(texto.trim().replace(',', '.'));
  return texto.trim() !== '' && Number.isFinite(n) && n >= minimo && n <= maximo ? n : null;
}

interface Props {
  readonly clave: string;
  readonly rol?: string | null;
}

export function TarjetaMuroConcreto({ clave, rol }: Props) {
  const definicion = useDefinicionDelMuroDeConcretoApiV1BibliotecaDeElementosMuroDeConcretoClaveGet(clave);
  const calcular = useCalcularElMuroDeConcretoApiV1BibliotecaDeElementosMuroDeConcretoClaveCalcularPost<ErrorApi>();
  const propuestas = usePropuestasDelMuroDeConcretoApiV1BibliotecaDeElementosMuroDeConcretoClavePropuestasGet(clave);
  const proponer = useProponerConceptosDelMuroDeConcretoApiV1BibliotecaDeElementosMuroDeConcretoClavePropuestasConceptoPost<ErrorApi>();
  const d = definicion.data;
  const [largo, setLargo] = useState('4');
  const [altura, setAltura] = useState('3');
  const [vanos, setVanos] = useState('0');
  const [espesor, setEspesor] = useState('');
  const [parrillas, setParrillas] = useState('');
  const [varV, setVarV] = useState('');
  const [sepV, setSepV] = useState('');
  const [varH, setVarH] = useState('');
  const [sepH, setSepH] = useState('');
  const [calculo, setCalculo] = useState<MuroDeConcretoCalculado | null>(null);
  const [error, setError] = useState<string | null>(null);
  const turno = useRef(0);

  // Al cambiar de elemento, la tarjeta vuelve a los valores del elemento.
  useEffect(() => {
    if (!d) return;
    setLargo('4');
    setAltura('3');
    setVanos('0');
    for (const poner of [setEspesor, setParrillas, setVarV, setSepV, setVarH, setSepH]) poner('');
    setCalculo(null);
    setError(null);
  }, [d]);

  const peticion = useMemo<CalculoDelMuroDeConcretoPeticion | null>(() => {
    if (!d) return null;
    const l = numero(largo, 0.001, 100_000);
    const a = numero(altura, 0.001, 30);
    const v = numero(vanos, 0);
    const es = espesor.trim() === '' ? undefined : numero(espesor, 8, 100);
    const sv = sepV.trim() === '' ? undefined : numero(sepV, 5, 60);
    const sh = sepH.trim() === '' ? undefined : numero(sepH, 5, 60);
    if (l === null || a === null || v === null || es === null || sv === null || sh === null) return null;
    return {
      tramos: [{ longitud_m: l, altura_m: a, vanos_m2: v }],
      ...(es === undefined ? {} : { espesor_cm: es }),
      ...(parrillas === '' ? {} : { parrillas: parrillas === '2' ? 2 : 1 }),
      ...(varV === '' ? {} : { varilla_vertical: Number(varV) }),
      ...(sv === undefined ? {} : { separacion_vertical_cm: sv }),
      ...(varH === '' ? {} : { varilla_horizontal: Number(varH) }),
      ...(sh === undefined ? {} : { separacion_horizontal_cm: sh }),
    };
  }, [d, largo, altura, vanos, espesor, parrillas, varV, sepV, varH, sepH]);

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
          setError(e instanceof Error ? e.message : 'No se pudo calcular el muro de concreto.');
        });
    }, 200);
    return () => clearTimeout(espera);
  }, [clave, peticion, mutateAsync]);

  if (definicion.isLoading) return <p className="text-mute text-sm">Cargando el muro de concreto…</p>;
  if (!d) return <p className="text-sm">No se pudo cargar el elemento {clave}.</p>;

  const defecto = d.parametros_por_defecto;
  const lista = propuestas.data ?? [];
  const proponerConceptos = () =>
    void proponer.mutateAsync({ clave }).then(
      () => queryClient.invalidateQueries(),
      (e: unknown) => window.alert(e instanceof Error ? e.message : 'No se pudieron proponer los conceptos del muro de concreto.'),
    );

  return (
    <article className="mct" aria-label={`${d.clave} ${d.nombre}`} data-muro-de-concreto={d.clave}>
      <header className="mct__cabecera">
        <div>
          <h2 className="mct__titulo">
            <span className="mono">{d.clave}</span> · {d.nombre}
          </h2>
          <div className="text-mute text-xs">
            {d.categoria.nombre} › {d.subcategoria.nombre} · se mide por {d.se_mide_por}
          </div>
        </div>
        <span className="badge badge--warn" title="Dos conceptos nuevos propuestos: concreto y acero con cimbra">
          {d.concepto_de_concreto.clave} + {d.concepto_de_acero_y_cimbra.clave} · propuestos
        </span>
      </header>

      <section className="mct__parametros" aria-label="Medidas y parrilla del muro de concreto">
        <label className="mct__campo" title="El largo de un tramo del muro (la línea del plano).">
          <span>Largo (m)</span>
          <input className="input" inputMode="decimal" aria-label="Largo del muro en metros" value={largo} onChange={(e) => setLargo(e.target.value)} />
        </label>
        <label className="mct__campo" title="En el plano la altura sale de la cadena de alturas de los muros: trazo, zona de losa, plantilla y 3.00 m.">
          <span>Altura (m)</span>
          <input className="input" inputMode="decimal" aria-label="Altura del muro en metros" value={altura} onChange={(e) => setAltura(e.target.value)} />
        </label>
        <label className="mct__campo" title="Puertas, ventanas y pasos que restan (no el castillo).">
          <span>Vanos que restan (m²)</span>
          <input className="input" inputMode="decimal" aria-label="Vanos del muro en metros cuadrados" value={vanos} onChange={(e) => setVanos(e.target.value)} />
        </label>
        <label className="mct__campo" title="Editable por muro. Valor de referencia conservador (pendiente M1).">
          <span>Espesor (cm)</span>
          <input className="input" inputMode="decimal" aria-label="Espesor del muro en centímetros" placeholder={String(defecto.espesor_cm)} value={espesor} onChange={(e) => setEspesor(e.target.value)} />
        </label>
        <label className="mct__campo" title="Una parrilla centrada o una por cara.">
          <span>Parrillas</span>
          <select className="input" aria-label="Parrillas del muro" value={parrillas} onChange={(e) => setParrillas(e.target.value)}>
            <option value="">{defecto.parrillas} (por omisión)</option>
            <option value="1">1 (centrada)</option>
            <option value="2">2 (una por cara)</option>
          </select>
        </label>
        <label className="mct__campo" title="Número de varilla: 3 = 3/8″, 4 = 1/2″, 5 = 5/8″, 6 = 3/4″.">
          <span>Varilla vertical</span>
          <select className="input" aria-label="Varilla vertical del muro" value={varV} onChange={(e) => setVarV(e.target.value)}>
            <option value="">no. {defecto.varilla_vertical} (por omisión)</option>
            {d.varillas.map((v) => (
              <option key={v.numero} value={v.numero}>
                no. {v.numero} · {v.descripcion}
              </option>
            ))}
          </select>
        </label>
        <label className="mct__campo">
          <span>Separación vertical (cm)</span>
          <input className="input" inputMode="decimal" aria-label="Separación de las varillas verticales en centímetros" placeholder={String(defecto.separacion_vertical_cm)} value={sepV} onChange={(e) => setSepV(e.target.value)} />
        </label>
        <label className="mct__campo">
          <span>Varilla horizontal</span>
          <select className="input" aria-label="Varilla horizontal del muro" value={varH} onChange={(e) => setVarH(e.target.value)}>
            <option value="">no. {defecto.varilla_horizontal} (por omisión)</option>
            {d.varillas.map((v) => (
              <option key={v.numero} value={v.numero}>
                no. {v.numero} · {v.descripcion}
              </option>
            ))}
          </select>
        </label>
        <label className="mct__campo">
          <span>Separación horizontal (cm)</span>
          <input className="input" inputMode="decimal" aria-label="Separación de las varillas horizontales en centímetros" placeholder={String(defecto.separacion_horizontal_cm)} value={sepH} onChange={(e) => setSepH(e.target.value)} />
        </label>
      </section>

      {error && (
        <p className="text-sm" role="alert">
          {error}
        </p>
      )}

      {calculo && (
        <>
          <section className="mct__bloque" aria-label="Resumen del muro de concreto" data-resumen-del-muro-de-concreto>
            <h3>Resumen</h3>
            <p className="text-sm" data-testid="muro-de-concreto-area">
              {num(calculo.area_bruta_m2)} m² brutos − {num(calculo.vanos_m2)} m² de vanos = {num(calculo.area_neta_m2)} m² netos
            </p>
            <p className="text-sm" data-testid="muro-de-concreto-volumen">
              Concreto {num(calculo.volumen_m3, 3)} m³ ({num(calculo.parametros.espesor_cm, 1)} cm de espesor) · cimbra {num(calculo.cimbra_m2)} m² a dos caras
            </p>
            <p className="text-sm" data-testid="muro-de-concreto-acero">
              {calculo.acero.parrillas === 1 ? 'Una parrilla' : 'Dos parrillas'} · {num(calculo.acero.metros, 1)} m de varilla ({num(calculo.acero.kg, 1)} kg) ·{' '}
              {num(calculo.acero.alambre_kg, 2)} kg de alambre de amarre
            </p>
          </section>

          <section className="mct__bloque" aria-label="Conceptos del muro de concreto" data-conceptos-del-muro-de-concreto>
            <h3>Conceptos que paga el muro</h3>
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

          <section className="mct__bloque" aria-label="Insumos del muro de concreto">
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
                      <td>{NOMBRE_DE_PARTE_DEL_MURO_DE_CONCRETO[i.parte] ?? i.parte}</td>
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

          <p className="text-mute text-xs" data-testid="muro-de-concreto-sin-mano-de-obra">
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

      <section className="mct__bloque" aria-label="Conceptos nuevos del muro de concreto" data-conceptos-nuevos-del-muro-de-concreto>
        <h3>Conceptos nuevos (regla F7)</h3>
        <p className="text-xs">
          El catálogo no trae un concepto de muro de concreto. Se pagan con dos conceptos nuevos, como los castillos: el concreto por m³ y el acero con cimbra por m² de muro. Se
          proponen con clave provisional, sin destajo ni precio, y solo Control de obra los autoriza. Mientras no estén autorizados y en el catálogo, sus cantidades se informan pero no se
          escriben en ninguna partida.
        </p>
        <PropuestaDeConceptoNuevo
          conceptoClave={d.concepto_de_concreto.clave}
          lista={lista}
          rol={rol}
          textoDelBoton="Proponer los conceptos del muro de concreto"
          proponiendo={proponer.isPending}
          onProponer={proponerConceptos}
        />
        <PropuestaDeConceptoNuevo
          conceptoClave={d.concepto_de_acero_y_cimbra.clave}
          lista={lista}
          rol={rol}
          textoDelBoton="Proponer los conceptos del muro de concreto"
          proponiendo={proponer.isPending}
          onProponer={proponerConceptos}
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
