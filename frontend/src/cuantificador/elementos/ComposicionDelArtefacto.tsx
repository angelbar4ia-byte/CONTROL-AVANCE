/**
 * Lo que interviene en el artefacto, con su cantidad: la mampostería y cada elemento (castillos, cadenas…) con el concepto del catálogo que lo
 * paga, la cantidad en un muro de muestra y la fórmula que la produce. Es la zona central de la pestaña «Artefacto».
 *
 * No calcula nada aquí: manda la plantilla que se está tecleando (guardada o en borrador) y el muro de muestra a
 * `/muro-artefacto/composicion` y dibuja lo que responde, la misma cuenta que hace el muro trazado. Al cambiar un parámetro (columna derecha)
 * se vuelve a pedir y las cantidades se ven recalculadas. Una parte sin concepto en el catálogo se avisa.
 */

import { useEffect, useMemo, useRef, useState } from 'react';

import type { ErrorApi } from '@/api/cliente';
import { useComposicionDelArtefactoApiV1MuroArtefactoComposicionPost as useComponer } from '@/api/generado/artefacto-de-muros/artefacto-de-muros';
import type { ComposicionDelArtefacto, ComposicionPeticion } from '@/api/generado/modelo';
import { fmtNum } from '@/lib/formato';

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
}

const RANURA: Readonly<Record<string, string>> = { acero: 'acero', colado: 'colado y cimbra', completo: 'completo' };

function aNumero(t: string): number | null {
  const n = Number(t.replace(',', '.'));
  return Number.isFinite(n) && n > 0 ? n : null;
}

export function ComposicionDelArtefacto({ borrador, muestra, obraId = '' }: Props) {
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

  const motivo = peticion.motivo ?? null;
  const m = composicion?.mamposteria;
  const sinConcepto = (composicion?.elementos ?? []).filter((e) => e.conceptos.length === 0);

  return (
    <section className="mct__bloque artefacto__composicion" aria-label="Elementos y conceptos que intervienen" data-testid="composicion-del-artefacto">
      <h3>Elementos y conceptos que intervienen</h3>
      <p className="text-mute text-xs">
        Cantidades en un muro de muestra de {muestra.largo || '—'} m de largo y {muestra.alto ? `${muestra.alto} m` : 'la altura base'} de alto: son las mismas que da el muro trazado. Cambia un parámetro de la derecha y se recalculan.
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
      {composicion && m && (
        <div className="mct__tabla-caja">
          <table className="mct__tabla" aria-label="Composición del artefacto">
            <thead>
              <tr>
                <th>Elemento</th>
                <th>Concepto del catálogo</th>
                <th className="n">Cantidad</th>
                <th>Fórmula</th>
              </tr>
            </thead>
            <tbody>
              <tr data-fila="mamposteria">
                <td>
                  <strong>Mampostería</strong>
                  <div className="text-mute text-xs">{m.material_nombre ?? m.material}</div>
                </td>
                <td data-testid="concepto-de-mamposteria">
                  {m.concepto_clave ? <span className="mono">{m.concepto_clave}</span> : <span className="badge badge--warn">Sin concepto en el catálogo</span>}
                </td>
                <td className="n">
                  {fmtNum(m.cantidad)} m²
                </td>
                <td className="text-xs">{m.formula}</td>
              </tr>
              {composicion.elementos.map((e) => (
                <tr key={e.uid} data-fila={e.uid} data-elemento={e.uid}>
                  <td>
                    <strong className="mono">{e.uid}</strong> <span className="badge badge--outline">{e.clase}</span>
                    <div className="text-mute text-xs">{e.nombre}</div>
                  </td>
                  <td>
                    {e.conceptos.length === 0 ? (
                      <span className="badge badge--warn" data-testid={`sin-concepto-de-${e.uid}`}>
                        Sin concepto para este contexto
                      </span>
                    ) : (
                      <ul style={{ listStyle: 'none', margin: 0, padding: 0, display: 'grid', gap: 2 }}>
                        {e.conceptos.map((c) => (
                          <li key={`${c.ranura}-${c.clave}`} data-concepto={c.clave} data-cuenta={c.cuenta ? 'si' : 'no'} className="text-xs">
                            <span className="mono">{c.clave}</span>
                            {c.descripcion ? ` · ${c.descripcion}` : ''}
                            {c.ranura ? ` (${RANURA[c.ranura] ?? c.ranura})` : ''}
                            {!c.cuenta && <span className="mct__aviso"> · no cuenta: {c.aviso ?? c.estado}</span>}
                          </li>
                        ))}
                      </ul>
                    )}
                  </td>
                  <td className="n">
                    {e.conceptos.length === 0
                      ? `${fmtNum(e.metros)} ml`
                      : e.conceptos.map((c) => (
                          <div key={`${c.ranura}-${c.clave}`} className="text-xs">
                            {fmtNum(c.cantidad)} {c.unidad}
                          </div>
                        ))}
                  </td>
                  <td className="text-xs">{e.formula}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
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
