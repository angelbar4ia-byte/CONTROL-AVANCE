/**
 * La tarjeta de un elemento de la instalación eléctrica de la biblioteca: la **salida** (SAL-ELE: contacto, apagador, luminaria, TV, acometida, centro de carga…), el **recorrido de ducto**
 * (REC-DUC: poliducto o poliflex con diámetro) o el **recorrido de cableado** (REC-CAB: por calibre). **No calcula nada**: cada cambio se manda al servidor
 * (`/biblioteca-de-elementos/instalacion-electrica/{clave}/calcular`) y se muestra lo que responde.
 *
 * - Salida: se elige la salida, el ducto (variante), el tipo, la ranura en muro, el cableado y la placa o luminaria. Salen los conceptos del catálogo vigente que toma y el ducto y el cable que ya trae.
 * - Recorrido: se captura el largo, el tipo y diámetro (o el calibre y los conductores), la subida a Planta Alta y las salidas que alimenta. **Solo cuenta el exceso**: sale lo medido, **la resta de
 *   lo que ya trae cada salida conectada** y el exceso que paga el concepto nuevo por ml (EJ-890…898, clave provisional, sin precio, sin destajo ni mano de obra); solo Control de obra lo autoriza.
 *
 * Las salidas y recorridos de una zona real del plano (con su punto o línea, su espacio y su partida) están en el panel de zonas de la pestaña Trazos.
 */

import { useEffect, useMemo, useRef, useState } from 'react';

import type { ErrorApi } from '@/api/cliente';
import {
  useCalcularLaInstalacionElectricaApiV1BibliotecaDeElementosInstalacionElectricaClaveCalcularPost,
  useDefinicionDeLaInstalacionElectricaApiV1BibliotecaDeElementosInstalacionElectricaClaveGet,
  useProponerConceptoDeLaInstalacionElectricaApiV1BibliotecaDeElementosInstalacionElectricaClavePropuestasConceptoPost,
  usePropuestasDeLaInstalacionElectricaApiV1BibliotecaDeElementosInstalacionElectricaClavePropuestasGet,
} from '@/api/generado/instalaciones-electricas/instalaciones-electricas';
import type { CalculoDeLaInstalacionElectricaPeticion, InstalacionElectricaCalculada } from '@/api/generado/modelo';
import { queryClient } from '@/app/queryClient';

import { PropuestaDeConceptoNuevo } from './PropuestaDeConceptoNuevo';

function num(n: number | null | undefined, dec = 2): string {
  return n === null || n === undefined || !Number.isFinite(n)
    ? '—'
    : n.toLocaleString('es-MX', { minimumFractionDigits: dec, maximumFractionDigits: dec });
}

export const NOMBRE_DE_PARTE_ELECTRICA: Record<string, string> = {
  salida: 'Salida con ducto (losa)',
  ranura: 'Ranura y conexión en muro',
  cableado: 'Cableado',
  mecanismo: 'Placa, tapa o luminaria',
  recorrido: 'Exceso de ducto o cable',
};

interface Props {
  readonly clave: string;
  readonly rol?: string | null;
}

interface SalidaDelRecorrido {
  readonly aparato: string;
  readonly tipo?: string;
}

export function TarjetaInstalacionElectrica({ clave, rol }: Props) {
  const definicion = useDefinicionDeLaInstalacionElectricaApiV1BibliotecaDeElementosInstalacionElectricaClaveGet(clave);
  const calcular = useCalcularLaInstalacionElectricaApiV1BibliotecaDeElementosInstalacionElectricaClaveCalcularPost<ErrorApi>();
  const propuestas = usePropuestasDeLaInstalacionElectricaApiV1BibliotecaDeElementosInstalacionElectricaClavePropuestasGet(clave);
  const proponer = useProponerConceptoDeLaInstalacionElectricaApiV1BibliotecaDeElementosInstalacionElectricaClavePropuestasConceptoPost<ErrorApi>();
  const d = definicion.data;
  const esSalida = d?.forma === 'salida';
  const esCable = d?.familia === 'cable';
  const [aparato, setAparato] = useState('');
  const [variante, setVariante] = useState('');
  const [tipo, setTipo] = useState('');
  const [ranura, setRanura] = useState(true);
  const [cableado, setCableado] = useState(true);
  const [mecanismo, setMecanismo] = useState(true);
  const [largo, setLargo] = useState('10');
  const [tipoDeDucto, setTipoDeDucto] = useState('poliducto');
  const [diametro, setDiametro] = useState('');
  const [calibre, setCalibre] = useState('');
  const [conductores, setConductores] = useState('');
  const [subida, setSubida] = useState('');
  const [salidas, setSalidas] = useState<readonly SalidaDelRecorrido[]>([]);
  const [nueva, setNueva] = useState('');
  const [calculo, setCalculo] = useState<InstalacionElectricaCalculada | null>(null);
  const [error, setError] = useState<string | null>(null);
  const turno = useRef(0);

  // Al cambiar de elemento, la tarjeta vuelve a los valores del elemento.
  useEffect(() => {
    if (!d) return;
    setAparato(d.forma === 'salida' ? (d.aparatos.find((a) => a.clave === 'contacto') ?? d.aparatos[0])?.clave ?? '' : '');
    setVariante('');
    setTipo('');
    setRanura(true);
    setCableado(true);
    setMecanismo(true);
    setLargo('10');
    setTipoDeDucto('poliducto');
    setDiametro('');
    setCalibre('');
    setConductores('');
    setSubida('');
    setSalidas([]);
    setNueva('apagador');
    setCalculo(null);
    setError(null);
  }, [d]);

  const aparatoActual = d?.aparatos.find((a) => a.clave === aparato);
  const tipoActual = aparatoActual?.tipos.find((t) => t.clave === (tipo || aparatoActual.tipos[0]?.clave));
  const diametros = d?.tipos_de_ducto.find((t) => t.clave === tipoDeDucto)?.diametros ?? [];

  const peticion = useMemo<CalculoDeLaInstalacionElectricaPeticion | null>(() => {
    if (!d) return null;
    if (d.forma === 'salida') {
      if (aparato === '') return null;
      return {
        aparato,
        ...(variante === '' ? {} : { variante }),
        ...(tipo === '' ? {} : { tipo }),
        con_ranura: ranura && aparatoActual?.ranura !== null,
        con_cableado: cableado && tipoActual?.cableado !== null,
        con_mecanismo: mecanismo && tipoActual?.mecanismo !== null,
      };
    }
    const l = Number(largo.trim().replace(',', '.'));
    const s = subida.trim() === '' ? undefined : Number(subida.trim().replace(',', '.'));
    const n = conductores.trim() === '' ? undefined : Number(conductores.trim());
    if (!Number.isFinite(l) || l <= 0 || l > 100_000 || (s !== undefined && !(Number.isFinite(s) && s >= 0 && s <= 30))) return null;
    if (d.familia === 'cable' && n !== undefined && !(Number.isInteger(n) && n >= 1 && n <= 6)) return null;
    return {
      largo_m: l,
      ...(d.familia === 'ducto' ? { tipo_de_ducto: tipoDeDucto as 'poliducto' | 'poliflex', ...(diametro === '' ? {} : { diametro }) } : {}),
      ...(d.familia === 'cable' ? { ...(calibre === '' ? {} : { calibre: calibre as '14' | '12' | '10' | '8' }), ...(n === undefined ? {} : { conductores: n }) } : {}),
      ...(s === undefined ? {} : { subida_m: s }),
      salidas: salidas.map((x) => ({ aparato: x.aparato, ...(x.tipo ? { tipo: x.tipo } : {}) })),
    };
  }, [d, aparato, variante, tipo, ranura, cableado, mecanismo, aparatoActual, tipoActual, largo, tipoDeDucto, diametro, calibre, conductores, subida, salidas]);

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
          setError(e instanceof Error ? e.message : 'No se pudo calcular la instalación eléctrica.');
        });
    }, 200);
    return () => clearTimeout(espera);
  }, [clave, peticion, mutateAsync]);

  if (definicion.isLoading) return <p className="text-mute text-sm">Cargando el elemento…</p>;
  if (!d) return <p className="text-sm">No se pudo cargar el elemento {clave}.</p>;

  const lista = propuestas.data ?? [];
  const conceptoActual = esCable
    ? d.conceptos_nuevos.find((c) => c.variante === (calibre || String(d.parametros_por_defecto.calibre ?? '14')))
    : d.conceptos_nuevos.find((c) => c.variante === `${tipoDeDucto}:${diametro || String(d.parametros_por_defecto.diametro ?? '1/2')}`);
  const unidadMedida = esCable ? 'm de conductor' : 'm';

  return (
    <article className="mct" aria-label={`${d.clave} ${d.nombre}`} data-instalacion-electrica={d.clave} data-forma={d.forma}>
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
          <span className="badge badge--warn" title="Conceptos nuevos propuestos por ml">
            {d.conceptos_nuevos[0]?.clave}…{d.conceptos_nuevos[d.conceptos_nuevos.length - 1]?.clave} · ml · propuestos
          </span>
        )}
      </header>

      {esSalida ? (
        <section className="mct__parametros" aria-label="Parámetros de la salida eléctrica">
          <label className="mct__campo">
            <span>Salida</span>
            <select className="input" aria-label="Aparato de la salida eléctrica" value={aparato} onChange={(e) => { setAparato(e.target.value); setVariante(''); setTipo(''); }}>
              {d.aparatos.map((a) => (
                <option key={a.clave} value={a.clave}>
                  {a.nombre}
                </option>
              ))}
            </select>
          </label>
          {(aparatoActual?.variantes.length ?? 0) > 1 && (
            <label className="mct__campo" title="La variante elige la clave exacta del catálogo (ducto y desarrollo).">
              <span>Ducto</span>
              <select className="input" aria-label="Variante de la salida eléctrica" value={variante || aparatoActual?.variantes[0]?.clave || ''} onChange={(e) => setVariante(e.target.value)}>
                {aparatoActual?.variantes.map((v) => (
                  <option key={v.clave} value={v.clave}>
                    {v.clave} · {v.etiqueta} · {num(v.tubo_m)} m de ducto
                  </option>
                ))}
              </select>
            </label>
          )}
          {(aparatoActual?.tipos.length ?? 0) > 1 && (
            <label className="mct__campo" title="El tipo elige el cableado y la placa o luminaria del catálogo.">
              <span>Tipo</span>
              <select className="input" aria-label="Tipo de la salida eléctrica" value={tipo || aparatoActual?.tipos[0]?.clave || ''} onChange={(e) => setTipo(e.target.value)}>
                {aparatoActual?.tipos.map((t) => (
                  <option key={t.clave} value={t.clave}>
                    {t.etiqueta}
                  </option>
                ))}
              </select>
            </label>
          )}
          <label className="mct__campo" title={aparatoActual?.ranura ? aparatoActual.ranura.descripcion : 'El catálogo vigente no trae ranura en muro de este aparato.'}>
            <span>
              <input type="checkbox" aria-label="Ranura y conexión en muro" disabled={aparatoActual?.ranura === null} checked={ranura && aparatoActual?.ranura !== null} onChange={(e) => setRanura(e.target.checked)} /> Ranura y conexión en muro
            </span>
          </label>
          <label className="mct__campo" title={tipoActual?.cableado ? tipoActual.cableado.descripcion : 'El catálogo vigente no trae cableado de este tipo.'}>
            <span>
              <input type="checkbox" aria-label="Cableado" disabled={tipoActual?.cableado === null} checked={cableado && tipoActual?.cableado !== null} onChange={(e) => setCableado(e.target.checked)} /> Cableado
            </span>
          </label>
          <label className="mct__campo" title={tipoActual?.mecanismo ? tipoActual.mecanismo.descripcion : 'El catálogo vigente no trae placa, tapa o luminaria de este tipo.'}>
            <span>
              <input type="checkbox" aria-label="Placa, tapa o luminaria" disabled={tipoActual?.mecanismo === null} checked={mecanismo && tipoActual?.mecanismo !== null} onChange={(e) => setMecanismo(e.target.checked)} /> Placa, tapa o luminaria
            </span>
          </label>
        </section>
      ) : (
        <section className="mct__parametros" aria-label="Medidas del recorrido eléctrico">
          <label className="mct__campo" title="El largo de la línea en el plano.">
            <span>Largo medido (m)</span>
            <input className="input" inputMode="decimal" aria-label="Largo del recorrido en metros" value={largo} onChange={(e) => setLargo(e.target.value)} />
          </label>
          {esCable ? (
            <>
              <label className="mct__campo">
                <span>Calibre</span>
                <select className="input" aria-label="Calibre del recorrido" value={calibre} onChange={(e) => setCalibre(e.target.value)}>
                  <option value="">{String(d.parametros_por_defecto.calibre ?? '14')} (por omisión)</option>
                  {d.calibres.map((x) => (
                    <option key={x} value={x}>
                      {x}
                    </option>
                  ))}
                </select>
              </label>
              <label className="mct__campo" title="Cuántos conductores corren por la línea: los metros de conductor son largo × conductores.">
                <span>Conductores</span>
                <input className="input" inputMode="numeric" aria-label="Conductores del recorrido" placeholder="2" value={conductores} onChange={(e) => setConductores(e.target.value)} />
              </label>
            </>
          ) : (
            <>
              <label className="mct__campo">
                <span>Tipo de ducto</span>
                <select className="input" aria-label="Tipo de ducto del recorrido" value={tipoDeDucto} onChange={(e) => { setTipoDeDucto(e.target.value); setDiametro(''); }}>
                  {d.tipos_de_ducto.map((t) => (
                    <option key={t.clave} value={t.clave}>
                      {t.clave === 'poliducto' ? 'Poliducto reforzado' : 'Poliflex'}
                    </option>
                  ))}
                </select>
              </label>
              <label className="mct__campo">
                <span>Diámetro (pulgadas)</span>
                <select className="input" aria-label="Diámetro del recorrido" value={diametro} onChange={(e) => setDiametro(e.target.value)}>
                  <option value="">{String(d.parametros_por_defecto.diametro ?? '1/2')}″ (por omisión)</option>
                  {diametros.map((x) => (
                    <option key={x} value={x}>
                      {x}″
                    </option>
                  ))}
                </select>
              </label>
            </>
          )}
          <label className="mct__campo" title="Lo que sube a Planta Alta y no se ve en la planta.">
            <span>Subida a Planta Alta (m)</span>
            <input className="input" inputMode="decimal" aria-label="Subida del recorrido en metros" placeholder="0" value={subida} onChange={(e) => setSubida(e.target.value)} />
          </label>
          <div className="mct__campo">
            <span>Salidas que alimenta (su {esCable ? 'cable' : 'ducto'} se resta)</span>
            <div className="row" style={{ gap: 6 }}>
              <select className="input" aria-label="Aparato de la salida que alimenta" value={nueva} onChange={(e) => setNueva(e.target.value)}>
                {/* Los aparatos de la ficha de la salida no vienen en la del recorrido: la lista es la del catálogo de la biblioteca. */}
                {['apagador', 'contacto', 'timbre', 'zumbador', 'tv', 'tv_aerea', 'voz_y_datos', 'acometida', 'paneles_solares', 'centro', 'arbotante', 'spot_plafon', 'spot_escalera', 'mini_split', 'centro_de_carga'].map((a) => (
                  <option key={a} value={a}>
                    {a.replace(/_/g, ' ')}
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
                  {s.aparato.replace(/_/g, ' ')}{' '}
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
            <section className="mct__bloque" aria-label="Resumen de la salida eléctrica" data-resumen-de-la-salida>
              <h3>Resumen</h3>
              <p className="text-sm" data-testid="salida-ducto">
                {calculo.aparato?.nombre} · salida {calculo.salida?.clave}: {calculo.salida?.descripcion}. Ya incluye {num(calculo.tubo_incluido_m)} m de ducto y {num(calculo.cable_incluido_m)} m de conductor
                {(calculo.tubo_incluido?.length ?? 0) > 0 && ` (${calculo.tubo_incluido?.map((t) => `${num(t.metros)} m de ${t.material === 'cable' ? 'cable cal.' : t.material} ${t.material === 'cable' ? t.diametro : `de ${t.diametro}″`}`).join(' + ')})`}: un
                recorrido conectado solo cuenta lo que pase de ahí.
              </p>
            </section>
          )}
          {calculo.forma === 'recorrido' && (
            <section className="mct__bloque" aria-label="Resumen del recorrido eléctrico" data-resumen-del-recorrido>
              <h3>Resumen</h3>
              <p className="text-sm" data-testid="recorrido-medido">
                Medido {num(calculo.medido_m)} {unidadMedida} ({num(calculo.largo_de_la_linea_m)} de la línea + {num(calculo.subida_m)} de subida
                {esCable ? ` × ${calculo.conductores ?? 1} conductores` : ''}) · {calculo.material?.nombre}
                {calculo.parametros.diametro ? ` de ${calculo.parametros.diametro}″` : ''}
              </p>
              <p className="text-sm" data-testid="recorrido-resta">
                − lo que ya traen las {calculo.restas?.length ?? 0} salidas conectadas: {num(calculo.resta_m)} m
                {(calculo.restas?.length ?? 0) > 0 && ` (${calculo.restas?.map((r) => `${r.aparato} ${num(r.tubo_m)} m`).join(' + ')})`}
              </p>
              <p className="text-sm" data-testid="recorrido-exceso">
                = <strong>exceso {num(calculo.exceso_m)} ml</strong> {calculo.suma === false && <span className="badge badge--warn">no suma</span>}
              </p>
            </section>
          )}

          <section className="mct__bloque" aria-label="Conceptos de la instalación eléctrica" data-conceptos-de-la-instalacion>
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
                        <strong>{NOMBRE_DE_PARTE_ELECTRICA[c.parte] ?? c.parte}</strong> · <span className="mono">{c.concepto.clave}</span>{' '}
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
            <section className="mct__bloque" aria-label="Insumos de la instalación eléctrica">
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

      <section className="mct__bloque" aria-label="Fórmulas de la instalación eléctrica">
        <h3>Fórmulas</h3>
        <ul className="text-xs">
          {d.formulas.map((f) => (
            <li key={f}>{f}</li>
          ))}
        </ul>
      </section>

      {d.forma === 'recorrido' && conceptoActual && (
        <section className="mct__bloque" aria-label="Conceptos nuevos del recorrido eléctrico" data-concepto-del-recorrido={conceptoActual.clave}>
          <h3>Concepto nuevo (regla F7)</h3>
          <p className="text-xs">
            El catálogo no trae ducto ni cable por metro lineal. Se proponen conceptos por ml, uno por tipo y diámetro (o por calibre), con clave provisional, solo el ducto o el cable como insumo, sin
            destajo ni precio; solo Control de obra los autoriza. Mientras no estén autorizados y en el catálogo, su cantidad se informa pero no se escribe en ninguna partida.
          </p>
          <PropuestaDeConceptoNuevo
            conceptoClave={conceptoActual.clave}
            lista={lista}
            rol={rol}
            textoDelBoton="Proponer los conceptos de ducto y cableado"
            proponiendo={proponer.isPending}
            onProponer={() =>
              void proponer.mutateAsync({ clave }).then(
                () => queryClient.invalidateQueries(),
                (e: unknown) => window.alert(e instanceof Error ? e.message : 'No se pudieron proponer los conceptos de ducto y cableado.'),
              )
            }
          />
        </section>
      )}

      {d.forma === 'salida' && d.anomalias.length > 0 && (
        <section className="mct__bloque" aria-label="Anomalías del catálogo" data-anomalias-del-catalogo>
          <h3>Anomalías del catálogo (las revisa el usuario)</h3>
          <p className="text-mute text-xs">El elemento no depende de ellas ni propone correcciones: solo las anota para que se revisen.</p>
          <ul className="text-xs">
            {d.anomalias.map((a) => (
              <li key={a.claves.join('-')}>
                <span className="mono">{a.claves.join(', ')}</span>: {a.texto}
              </li>
            ))}
          </ul>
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
