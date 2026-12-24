/**
 * Lo que interviene en el artefacto, con su cantidad: la mampostería y cada elemento (castillos, cadenas…) con el concepto del catálogo que lo
 * paga, la cantidad en un muro de muestra y la fórmula que la produce. Es la zona central de la pestaña «Artefacto».
 *
 * No calcula nada aquí: manda la plantilla que se está tecleando (guardada o en borrador) y el muro de muestra a
 * `/muro-artefacto/composicion` y dibuja lo que responde, la misma cuenta que hace el muro trazado. Al cambiar un parámetro (columna derecha)
 * se vuelve a pedir y las cantidades se ven recalculadas. Una parte sin concepto en el catálogo se avisa.
 *
 * A quien puede ver precios el servidor le manda además el costo: precio e importe por concepto, el total y el costo por m² del muro de muestra.
 * Sin ese permiso `costo` llega en `null` y no aparece nada de precios (ni columnas vacías).
 */

import { useEffect, useMemo, useRef, useState } from 'react';

import type { ErrorApi } from '@/api/cliente';
import { useComposicionDelArtefactoApiV1MuroArtefactoComposicionPost as useComponer } from '@/api/generado/artefacto-de-muros/artefacto-de-muros';
import type { ComposicionDelArtefacto, ComposicionPeticion } from '@/api/generado/modelo';
import { fmtMXN, fmtNum } from '@/lib/formato';

import { type Borrador, peticionDe } from './plantillaDeMuro';

export interface MuestraDeMuro {
  readonly largo: string;
  readonly alto: string;
  readonly nivel: string;
}

interface Props {
  readonly borrador: Borrador;
  readonly muestra: MuestraDeMuro;
  readonly obraId?: string;
  /** Lo que el servidor respondió (o rechazó), para quien muestra parte de ello junto a lo que se edita. */
  readonly onMedicion?: (medicion: MedicionDeMuestra) => void;
}

export interface MedicionDeMuestra {
  readonly composicion: ComposicionDelArtefacto | null;
  readonly error: string | null;
}

const RANURA: Readonly<Record<string, string>> = { acero: 'acero', colado: 'colado y cimbra', completo: 'completo' };

const ORIGEN: Readonly<Record<string, string>> = { obra: 'de la obra', catalogo: 'del catálogo' };

interface Precio {
  readonly precio?: string | null;
  readonly importe?: string | null;
  readonly origen_precio?: string | null;
}

/** Las celdas «Precio» e «Importe» de un concepto; sin precio se dice, nunca $0.00. */
function CeldasDePrecio({ de }: { readonly de: Precio }) {
  return (
    <>
      <td className="n" data-celda="precio">
        {de.precio != null ? (
          <>
            {fmtMXN(de.precio)}
            <div className="text-mute text-xs">{ORIGEN[de.origen_precio ?? ''] ?? ''}</div>
          </>
        ) : (
          <span className="text-mute text-xs">Sin precio</span>
        )}
      </td>
      <td className="n" data-celda="importe">
        {de.importe != null ? fmtMXN(de.importe) : <span className="text-mute">—</span>}
      </td>
    </>
  );
}

/** La marca de lo que le falta al costo para estar completo, y cuáles son. */
export function faltantesDelCosto(c: { readonly sin_precio: readonly string[]; readonly no_admitidos: readonly string[] }): string {
  return [
    c.sin_precio.length > 0 ? `${c.sin_precio.length} sin precio (${c.sin_precio.join(', ')})` : '',
    c.no_admitidos.length > 0 ? `${c.no_admitidos.length} con unidad no admitida (${c.no_admitidos.join(', ')})` : '',
  ]
    .filter(Boolean)
    .join(' · ');
}

function aNumero(t: string): number | null {
  const n = Number(t.replace(',', '.'));
  return Number.isFinite(n) && n > 0 ? n : null;
}

/** Los acabados de la muestra por cara y concepto, sumando sus lados: las filas que hacen que el total cuadre. */
function acabadosPorCara(capas: ComposicionDelArtefacto['capas'] = []) {
  const filas = new Map<string, NonNullable<ComposicionDelArtefacto['capas']>[number]>();
  const suma = (a: string | null | undefined, b: string | null | undefined) => (a == null || b == null ? null : String(Number(a) + Number(b)));
  for (const c of capas) {
    const llave = `${c.cara}:${c.uid}:${c.concepto_clave}`;
    const ya = filas.get(llave);
    filas.set(llave, ya ? { ...ya, cantidad: String(Number(ya.cantidad) + Number(c.cantidad)), importe: suma(ya.importe, c.importe) } : c);
  }
  return [...filas.values()];
}

export function ComposicionDelArtefacto({ borrador, muestra, obraId = '', onMedicion }: Props) {
  const componer = useComponer<ErrorApi>();
  const [composicion, setComposicion] = useState<ComposicionDelArtefacto | null>(null);
  const [error, setError] = useState<string | null>(null);
  const turno = useRef(0);

  const peticion = useMemo((): { motivo: string; data?: undefined } | { data: ComposicionPeticion; motivo?: undefined } => {
    const r = peticionDe({ ...borrador, nombre: borrador.nombre.trim() || 'Borrador' });
    if (!('peticion' in r)) return { motivo: r.motivo };
    const largo = aNumero(muestra.largo);
    if (largo === null) return { motivo: 'Pon un largo de muestra mayor que cero.' };
    const alto = aNumero(muestra.alto);
    const nivel = aNumero(muestra.nivel);
    return {
      data: {
        plantilla: r.peticion,
        largo_m: largo,
        altura_m: alto,
        nivel: nivel === null ? null : Math.trunc(nivel),
        obra_id: obraId === '' ? null : obraId,
      },
    };
  }, [borrador, muestra, obraId]);

  const { mutateAsync } = componer;
  useEffect(() => {
    const cuerpo = peticion.data;
    if (cuerpo === undefined) return;
    const mio = ++turno.current;
    const espera = setTimeout(() => {
      mutateAsync({ data: cuerpo })
        .then((r) => {
          if (mio !== turno.current) return;
          setComposicion(r);
          setError(null);
        })
        .catch((e: unknown) => {
          if (mio !== turno.current) return;
          setError(e instanceof Error ? e.message : 'No se pudo calcular lo que lleva el artefacto.');
        });
    }, 250);
    return () => clearTimeout(espera);
  }, [peticion, mutateAsync]);

  useEffect(() => {
    onMedicion?.({ composicion, error });
  }, [composicion, error, onMedicion]);

  const motivo = peticion.motivo ?? null;
  const m = composicion?.mamposteria;
  const sinConcepto = (composicion?.elementos ?? []).filter((e) => e.conceptos.length === 0);
  const costo = composicion?.costo ?? null;
  const conUbicados = (composicion?.elementos ?? []).some((e) => e.modo === 'ubicado');

  return (
    <section className="mct__bloque artefacto__composicion" aria-label="Elementos y conceptos que intervienen" data-testid="composicion-del-artefacto">
      <h3>Elementos y conceptos que intervienen</h3>
      <p className="text-mute text-xs" data-testid="nota-de-la-composicion">
        Cantidades en un muro de muestra de {muestra.largo || '—'} m de largo y {muestra.alto ? `${muestra.alto} m` : 'la altura base'} de alto, sin vanos, como las de una línea trazada con el artefacto. Con «Trazar muro» los castillos los ponen las reglas de la hoja: castillos y mampostería pueden diferir.
        {conUbicados && ' Los castillos ubicados cuentan en el plano al colocarlos, y ahí restan de la mampostería (aquí no).'}
      </p>
      {motivo && (
        <p className="text-sm mct__aviso" role="status">
          {motivo}
        </p>
      )}
      {error && (
        <p className="text-sm mct__error" role="alert">
          {error}
        </p>
      )}
      {composicion && costo && (
        <p className="artefacto__costo" data-testid="costo-por-m2">
          <span>
            Costo por m² de muro: <strong>{costo.costo_m2 != null ? fmtMXN(costo.costo_m2) : 'sin precios'}</strong>
          </span>
          {!costo.completo && (
            <span className="badge badge--warn" data-testid="costo-incompleto">
              Incompleto: {faltantesDelCosto(costo) || 'sin conceptos'}
            </span>
          )}
          <span className="text-mute text-xs">P.U. sin desglose de IVA</span>
        </p>
      )}
      {composicion && m && (
        <div className="mct__tabla-caja">
          <table className="mct__tabla" aria-label="Composición del artefacto">
            <thead>
              <tr>
                <th>Elemento</th>
                <th>Concepto del catálogo</th>
                <th className="n">Cantidad</th>
                {costo && <th className="n">Precio</th>}
                {costo && <th className="n">Importe</th>}
                {!costo && <th>Fórmula</th>}
              </tr>
            </thead>
            <tbody data-fila="mamposteria">
              <tr>
                <td>
                  <strong>Mampostería</strong>
                  <div className="text-mute text-xs">{m.material_nombre ?? m.material}</div>
                  {costo && <div className="text-xs">{m.formula}</div>}
                </td>
                <td data-testid="concepto-de-mamposteria">
                  {m.concepto_clave ? <span className="mono">{m.concepto_clave}</span> : <span className="badge badge--warn">Sin concepto en el catálogo</span>}
                </td>
                <td className="n">
                  {fmtNum(m.cantidad)} m²
                </td>
                {costo && <CeldasDePrecio de={m} />}
                {!costo && <td className="text-xs">{m.formula}</td>}
              </tr>
            </tbody>
            {composicion.elementos.map((e) => {
              const filas = e.conceptos.length === 0 ? [null] : e.conceptos;
              return (
                <tbody key={e.uid} data-fila={e.uid} data-elemento={e.uid}>
                  {filas.map((c, n) => (
                    <tr key={c === null ? 'sin' : `${c.ranura}-${c.clave}`}>
                      {n === 0 && (
                        <td rowSpan={filas.length}>
                          <strong className="mono">{e.uid}</strong> <span className="badge badge--outline">{e.clase}</span>
                          <div className="text-mute text-xs">{e.nombre}</div>
                          {costo && <div className="text-xs">{e.formula}</div>}
                        </td>
                      )}
                      {c === null ? (
                        <td>
                          <span className="badge badge--warn" data-testid={`sin-concepto-de-${e.uid}`}>
                            Sin concepto para este contexto
                          </span>
                        </td>
                      ) : (
                        <td className="text-xs" data-concepto={c.clave} data-cuenta={c.cuenta ? 'si' : 'no'}>
                          <span className="mono">{c.clave}</span>
                          {c.descripcion ? ` · ${c.descripcion}` : ''}
                          {c.ranura ? ` (${RANURA[c.ranura] ?? c.ranura})` : ''}
                          {!c.cuenta && c.estado !== 'sin_obra' && <span className="mct__aviso"> · no cuenta: {c.aviso ?? c.estado}</span>}
                        </td>
                      )}
                      <td className="n">{c === null ? `${fmtNum(e.metros)} ml` : `${fmtNum(c.cantidad)} ${c.unidad}`}</td>
                      {costo && (c === null ? <CeldasDePrecio de={{}} /> : <CeldasDePrecio de={c} />)}
                      {!costo && n === 0 && (
                        <td className="text-xs" rowSpan={filas.length}>
                          {e.formula}
                        </td>
                      )}
                    </tr>
                  ))}
                </tbody>
              );
            })}
            {acabadosPorCara(composicion.capas).length > 0 && (
              <tbody data-fila="acabados">
                {acabadosPorCara(composicion.capas).map((c) => (
                  <tr key={`${c.cara}-${c.uid}-${c.concepto_clave}`}>
                    <td>
                      <strong>{c.nombre}</strong>
                      <div className="text-mute text-xs">{c.cara === 'fachada' ? 'Fachada' : 'Interior'}</div>
                    </td>
                    <td className="text-xs" data-concepto={c.concepto_clave}>
                      <span className="mono">{c.concepto_clave}</span>
                      {c.descripcion ? ` · ${c.descripcion}` : ''}
                    </td>
                    <td className="n">
                      {fmtNum(c.cantidad)} {c.unidad}
                    </td>
                    {costo && <CeldasDePrecio de={c} />}
                    {!costo && <td />}
                  </tr>
                ))}
              </tbody>
            )}
            {costo && (
              <tfoot>
                <tr data-testid="total-del-costo">
                  <th colSpan={4} scope="row">
                    Total del muro de muestra ({fmtNum(composicion.area_m2)} m²){costo.completo ? '' : ', incompleto'}
                  </th>
                  <td className="n">
                    <strong>{costo.total != null ? fmtMXN(costo.total) : '—'}</strong>
                  </td>
                </tr>
              </tfoot>
            )}
          </table>
        </div>
      )}
      {costo?.avisos.map((a) => (
        <p key={a} className="text-xs mct__aviso" role="status">
          {a}
        </p>
      ))}
      {composicion?.avisos.map((a) => (
        <p key={a} className="text-xs mct__aviso" role="status">
          {a}
        </p>
      ))}
      {sinConcepto.length > 0 && (
        <p className="text-xs mct__aviso" role="status" data-testid="aviso-sin-concepto">
          {sinConcepto.map((e) => e.uid).join(', ')}: sin concepto en el catálogo para este nivel o ubicación; esa parte no se paga hasta que se enlace uno.
        </p>
      )}
    </section>
  );
}
