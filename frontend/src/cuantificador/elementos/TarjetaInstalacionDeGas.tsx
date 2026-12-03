/**
 * La tarjeta de un elemento de la instalación de gas de la biblioteca: la **salida** de un aparato (SAL-GAS) o el **recorrido** de tubería de gas (REC-GAS). **No calcula nada**: cada
 * cambio se manda al servidor (`/biblioteca-de-elementos/instalacion-de-gas/{clave}/calcular`) y se muestra lo que responde. No valida valores de norma: el gas solo se cuantifica con el catálogo.
 *
 * - Salida: se elige el aparato, la variante (cuando el catálogo trae más de una), la ranura en muro y el equipo (estufa, asador, tanque). Salen los conceptos del catálogo vigente que toma y el tubo que ya trae.
 * - Recorrido: se captura el largo, el diámetro, la subida a Planta Alta y las salidas que alimenta. **Solo cuenta el exceso**: sale el largo medido, **la resta del tubo de cada salida
 *   conectada** y el exceso que paga el concepto nuevo por ml (EJ-880, clave provisional, sin precio, sin destajo ni mano de obra); solo Control de obra lo autoriza.
 *
 * Las salidas y recorridos de una zona real del plano (con su punto o línea, su espacio y su partida) están en el panel de zonas de la pestaña Trazos.
 */

import { useEffect, useMemo, useRef, useState } from 'react';

import type { ErrorApi } from '@/api/cliente';
import {
  useCalcularLaInstalacionDeGasApiV1BibliotecaDeElementosInstalacionDeGasClaveCalcularPost,
  useDefinicionDeLaInstalacionDeGasApiV1BibliotecaDeElementosInstalacionDeGasClaveGet,
  useProponerConceptoDeLaInstalacionDeGasApiV1BibliotecaDeElementosInstalacionDeGasClavePropuestasConceptoPost,
  usePropuestasDeLaInstalacionDeGasApiV1BibliotecaDeElementosInstalacionDeGasClavePropuestasGet,
} from '@/api/generado/instalaciones-de-gas/instalaciones-de-gas';
import type { CalculoDeLaInstalacionDeGasPeticion, InstalacionDeGasCalculada } from '@/api/generado/modelo';
import { queryClient } from '@/app/queryClient';

import { PropuestaDeConceptoNuevo } from './PropuestaDeConceptoNuevo';

function num(n: number | null | undefined, dec = 2): string {
  return n === null || n === undefined || !Number.isFinite(n)
    ? '—'
    : n.toLocaleString('es-MX', { minimumFractionDigits: dec, maximumFractionDigits: dec });
}

export const NOMBRE_DE_PARTE_DE_LA_INSTALACION_DE_GAS: Record<string, string> = { salida: 'Salida (CIM)', ranura: 'Ranura y conexión en muro', mueble: 'Equipo', recorrido: 'Exceso de tubería' };

interface Props {
  readonly clave: string;
  readonly rol?: string | null;
}

interface SalidaDelRecorrido {
  readonly aparato: string;
  readonly variante?: string;
}

export function TarjetaInstalacionDeGas({ clave, rol }: Props) {
  const definicion = useDefinicionDeLaInstalacionDeGasApiV1BibliotecaDeElementosInstalacionDeGasClaveGet(clave);
  const calcular = useCalcularLaInstalacionDeGasApiV1BibliotecaDeElementosInstalacionDeGasClaveCalcularPost<ErrorApi>();
  const propuestas = usePropuestasDeLaInstalacionDeGasApiV1BibliotecaDeElementosInstalacionDeGasClavePropuestasGet(clave);
  const proponer = useProponerConceptoDeLaInstalacionDeGasApiV1BibliotecaDeElementosInstalacionDeGasClavePropuestasConceptoPost<ErrorApi>();
  const d = definicion.data;
  const esSalida = d?.forma === 'salida';
  const [aparato, setAparato] = useState('');
  const [variante, setVariante] = useState('');
  const [ranura, setRanura] = useState(true);
  const [mueble, setMueble] = useState(false);
  const [largo, setLargo] = useState('10');
  const [diametro, setDiametro] = useState('');
  const [subida, setSubida] = useState('');
  const [salidas, setSalidas] = useState<readonly SalidaDelRecorrido[]>([]);
  const [nueva, setNueva] = useState('');
  const [calculo, setCalculo] = useState<InstalacionDeGasCalculada | null>(null);
  const [error, setError] = useState<string | null>(null);
  const turno = useRef(0);

  // Al cambiar de elemento, la tarjeta vuelve a los valores del elemento.
  useEffect(() => {
    if (!d) return;
    setAparato(d.forma === 'salida' ? (d.aparatos.find((a) => a.clave === 'estufa') ?? d.aparatos[0])?.clave ?? '' : '');
    setVariante('');
    setRanura(true);
    setMueble(false);
    setLargo('10');
    setDiametro('');
    setSubida('');
    setSalidas([]);
    setNueva(d.forma === 'recorrido' ? 'estufa' : '');
    setCalculo(null);
    setError(null);
  }, [d]);

  const aparatoActual = d?.aparatos.find((a) => a.clave === aparato);

  const peticion = useMemo<CalculoDeLaInstalacionDeGasPeticion | null>(() => {
    if (!d) return null;
    if (d.forma === 'salida') {
      if (aparato === '') return null;
      return {
        aparato,
        ...(variante === '' ? {} : { variante }),
        con_ranura: (ranura || aparatoActual?.salida === null) && aparatoActual?.ranura !== null,
        con_mueble: mueble && aparatoActual?.mueble !== null,
      };
    }
    const l = Number(largo.trim().replace(',', '.'));
    const s = subida.trim() === '' ? undefined : Number(subida.trim().replace(',', '.'));
    if (!Number.isFinite(l) || l <= 0 || l > 100_000 || (s !== undefined && !(Number.isFinite(s) && s >= 0 && s <= 30))) return null;
    return {
      largo_m: l,
      ...(diametro === '' ? {} : { diametro }),
      ...(s === undefined ? {} : { subida_m: s }),
      salidas: salidas.map((x) => ({ aparato: x.aparato, ...(x.variante ? { variante: x.variante } : {}) })),
    };
  }, [d, aparato, variante, ranura, mueble, aparatoActual, largo, diametro, subida, salidas]);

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
          setError(e instanceof Error ? e.message : 'No se pudo calcular la instalación.');
        });
    }, 200);
    return () => clearTimeout(espera);
  }, [clave, peticion, mutateAsync]);

  if (definicion.isLoading) return <p className="text-mute text-sm">Cargando el elemento…</p>;
  if (!d) return <p className="text-sm">No se pudo cargar el elemento {clave}.</p>;

  const lista = propuestas.data ?? [];
  const conceptoActual = d.conceptos_nuevos.find((c) => c.diametro === (diametro || d.parametros_por_defecto.diametro));

  return (
    <article className="mct" aria-label={`${d.clave} ${d.nombre}`} data-instalacion-de-gas={d.clave} data-forma={d.forma}>
      <header className="mct__cabecera">
        <div>
          <h2 className="mct__titulo">
            <span className="mono">{d.clave}</span> · {d.nombre}
          </h2>
          <div className="text-mute text-xs">
            {d.categoria.nombre} › {d.subcategoria.nombre} · se mide por {d.se_mide_por}
          </div>
        </div>
        {d.forma === 'recorrido' && (
          <span className="badge badge--warn" title="Concepto nuevo propuesto por ml (clave provisional, sin precio ni destajo)">
            {d.conceptos_nuevos[0]?.clave} · ml · propuesto
          </span>
        )}
      </header>

      {esSalida ? (
        <section className="mct__parametros" aria-label="Parámetros de la salida">
          <label className="mct__campo">
            <span>Aparato</span>
            <select className="input" aria-label="Aparato de la salida" value={aparato} onChange={(e) => { setAparato(e.target.value); setVariante(''); }}>
              {d.aparatos.map((a) => (
                <option key={a.clave} value={a.clave}>
                  {a.nombre}
                </option>
              ))}
            </select>
          </label>
          {(aparatoActual?.variantes.length ?? 0) > 0 && (
            <label className="mct__campo" title="La variante elige la clave exacta del catálogo (desarrollo y conexiones).">
              <span>Variante</span>
              <select className="input" aria-label="Variante de la salida" value={variante || aparatoActual?.variantes[0]?.clave || ''} onChange={(e) => setVariante(e.target.value)}>
                {aparatoActual?.variantes.map((v) => (
                  <option key={v.clave} value={v.clave}>
                    {v.clave} · {v.etiqueta} · {num(v.tubo_m)} m de tubo (desarrollo {num(v.desarrollo_m)} m)
                  </option>
                ))}
              </select>
            </label>
          )}
          <label className="mct__campo" title={aparatoActual?.ranura ? aparatoActual.ranura.descripcion : 'El catálogo vigente no trae ranura de este aparato.'}>
            <span>
              <input type="checkbox" aria-label="Ranura y conexión en muro" disabled={aparatoActual?.ranura === null || aparatoActual?.salida === null} checked={(ranura || aparatoActual?.salida === null) && aparatoActual?.ranura !== null} onChange={(e) => setRanura(e.target.checked)} /> Ranura y conexión en muro
            </span>
          </label>
          <label className="mct__campo" title={aparatoActual?.mueble ? aparatoActual.mueble.descripcion : 'El catálogo no trae equipo de este aparato (el calentador lo cobra la instalación hidráulica).'}>
            <span>
              <input type="checkbox" aria-label="Equipo" disabled={aparatoActual?.mueble === null} checked={mueble && aparatoActual?.mueble !== null} onChange={(e) => setMueble(e.target.checked)} /> Equipo (estufa, asador o tanque)
            </span>
          </label>
        </section>
      ) : (
        <section className="mct__parametros" aria-label="Medidas del recorrido">
          <label className="mct__campo" title="El largo de la línea en el plano.">
            <span>Largo medido (m)</span>
            <input className="input" inputMode="decimal" aria-label="Largo del recorrido en metros" value={largo} onChange={(e) => setLargo(e.target.value)} />
          </label>
          <label className="mct__campo">
            <span>Diámetro (pulgadas)</span>
            <select className="input" aria-label="Diámetro del recorrido" value={diametro} onChange={(e) => setDiametro(e.target.value)}>
              <option value="">{String(d.parametros_por_defecto.diametro)}″ (por omisión)</option>
              {d.diametros.map((x) => (
                <option key={x} value={x}>
                  {x}″
                </option>
              ))}
            </select>
          </label>
          <label className="mct__campo" title="El tubo que sube a Planta Alta o a la azotea y no se ve en la planta.">
            <span>Subida a Planta Alta o azotea (m)</span>
            <input className="input" inputMode="decimal" aria-label="Subida del recorrido en metros" placeholder="0" value={subida} onChange={(e) => setSubida(e.target.value)} />
          </label>
          <div className="mct__campo">
            <span>Salidas que alimenta (su tubo se resta)</span>
            <div className="row" style={{ gap: 6 }}>
              <select className="input" aria-label="Aparato de la salida que alimenta" value={nueva} onChange={(e) => setNueva(e.target.value)}>
                {d.aparatos.map((a) => (
                  <option key={a.clave} value={a.clave}>
                    {a.nombre}
                  </option>
                ))}
              </select>
              <button type="button" className="btn btn--sm" aria-label="Agregar una salida que alimenta" disabled={nueva === ''} onClick={() => setSalidas((prev) => [...prev, { aparato: nueva }])}>
                Agregar salida
              </button>
            </div>
            <ul className="text-xs" aria-label="Salidas que alimenta el recorrido">
              {salidas.map((s, i) => (
                <li key={`${s.aparato}-${i}`}>
                  {s.aparato}{' '}
                  <button type="button" className="btn btn--sm" aria-label={`Quitar la salida ${i + 1}`} onClick={() => setSalidas((prev) => prev.filter((_, j) => j !== i))}>
                    Quitar
                  </button>
                </li>
              ))}
            </ul>
          </div>
        </section>
      )}

      {error && (
        <p className="text-sm" role="alert">
          {error}
        </p>
      )}

      {calculo && (
        <>
          {calculo.forma === 'salida' && (
            <section className="mct__bloque" aria-label="Resumen de la salida" data-resumen-de-la-salida>
              <h3>Resumen</h3>
              <p className="text-sm" data-testid="salida-tubo">
                {calculo.aparato?.nombre} · {calculo.salida ? `salida ${calculo.salida.clave}: ${calculo.salida.descripcion} (desarrollo ${num(calculo.salida.desarrollo_m)} m)` : 'sin salida en el catálogo (solo ranura)'}. Ya incluye {num(calculo.tubo_incluido_m)} m de tubo
                {(calculo.tubo_incluido?.length ?? 0) > 0 && ` (${calculo.tubo_incluido?.map((t) => `${num(t.metros)} m de PE-AL-PE de ${t.diametro}″`).join(' + ')})`}: un recorrido
                conectado solo cuenta lo que pase de ahí.
              </p>
            </section>
          )}
          {calculo.forma === 'recorrido' && (
            <section className="mct__bloque" aria-label="Resumen del recorrido" data-resumen-del-recorrido>
              <h3>Resumen</h3>
              <p className="text-sm" data-testid="recorrido-medido">
                Medido {num(calculo.medido_m)} m ({num(calculo.largo_de_la_linea_m)} de la línea + {num(calculo.subida_m)} de subida) · {calculo.material?.nombre} de {calculo.parametros.diametro}″
              </p>
              <p className="text-sm" data-testid="recorrido-resta">
                − tubo que ya traen las {calculo.restas?.length ?? 0} salidas conectadas: {num(calculo.resta_m)} m
                {(calculo.restas?.length ?? 0) > 0 && ` (${calculo.restas?.map((r) => `${r.aparato} ${num(r.tubo_m)} m`).join(' + ')})`}
              </p>
              <p className="text-sm" data-testid="recorrido-exceso">
                = <strong>exceso {num(calculo.exceso_m)} ml</strong> {calculo.suma === false && <span className="badge badge--warn">no suma</span>}
              </p>
            </section>
          )}

          <section className="mct__bloque" aria-label="Conceptos de la instalación" data-conceptos-de-la-instalacion>
            <h3>{calculo.forma === 'salida' ? 'Conceptos que toma la salida' : 'Concepto que paga el recorrido'}</h3>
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
                    <tr key={`${c.parte}-${c.concepto.clave}`} data-concepto={c.concepto.clave} data-estado={c.concepto.estado} data-parte={c.parte}>
                      <td>
                        <strong>{NOMBRE_DE_PARTE_DE_LA_INSTALACION_DE_GAS[c.parte] ?? c.parte}</strong> · <span className="mono">{c.concepto.clave}</span>{' '}
                        <span className={c.concepto.estado === 'propuesto' ? 'badge badge--warn' : 'badge badge--ok'}>
                          {c.concepto.estado === 'propuesto' ? 'propuesto · clave provisional' : 'del catálogo'}
                        </span>
                        <div className="text-mute text-xs">{c.concepto.descripcion}</div>
                        <div className="text-mute text-xs">{c.nota}</div>
                      </td>
                      <td className="n">
                        {num(c.cantidad, c.unidad === 'ml' ? 2 : 0)} {c.unidad}
                      </td>
                      <td>{c.toma.join(', ')}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </section>

          {calculo.insumos.length > 0 && (
            <section className="mct__bloque" aria-label="Insumos de la instalación">
              <h3>Insumos</h3>
              <ul className="text-xs">
                {calculo.insumos.map((i) => (
                  <li key={`${i.parte}-${i.clave}`} data-insumo={i.clave}>
                    <span className="mono">{i.clave}</span> {i.descripcion}: {num(i.cantidad, 3)} {i.unidad} <span className="text-mute">{i.nota}</span>
                  </li>
                ))}
              </ul>
            </section>
          )}

          <p className="text-mute text-xs" data-testid="instalacion-mano-de-obra">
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

      <section className="mct__bloque" aria-label="Fórmulas de la instalación">
        <h3>Fórmulas</h3>
        <ul className="text-xs">
          {d.formulas.map((f) => (
            <li key={f}>{f}</li>
          ))}
        </ul>
      </section>

      {d.forma === 'recorrido' && conceptoActual && (
        <section className="mct__bloque" aria-label="Concepto nuevo del recorrido" data-concepto-del-recorrido={conceptoActual.clave}>
          <h3>Concepto nuevo (regla F7)</h3>
          <p className="text-xs">
            El catálogo no trae tubería de gas por metro lineal. Se propone un concepto por ml (el único diámetro del catálogo es 3/8″), con clave provisional, solo el tubo como insumo, sin destajo ni precio;
            solo Control de obra lo autoriza. Mientras no estén autorizados y en el catálogo, su cantidad se informa pero no se escribe en ninguna partida.
          </p>
          <PropuestaDeConceptoNuevo
            conceptoClave={conceptoActual.clave}
            lista={lista}
            rol={rol}
            textoDelBoton="Proponer el concepto de tubería de gas"
            proponiendo={proponer.isPending}
            onProponer={() =>
              void proponer.mutateAsync({ clave }).then(
                () => queryClient.invalidateQueries(),
                (e: unknown) => window.alert(e instanceof Error ? e.message : 'No se pudo proponer el concepto de tubería de gas.'),
              )
            }
          />
        </section>
      )}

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
