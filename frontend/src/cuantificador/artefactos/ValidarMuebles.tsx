/** Validar varios muebles de una vez: Control de obra ve los avisos de cada uno, pone o corrige su clave y valida los elegidos. Todos o ninguno. */

import { useEffect, useState } from 'react';

import type { ErrorApi } from '@/api/cliente';
import { useRevisarVariosApiV1ArtefactosRevisionesPost, useValidarVariosApiV1ArtefactosValidacionesPost } from '@/api/generado/artefactos/artefactos';
import type { Artefacto, RevisionParaValidar } from '@/api/generado/modelo';
import { ErrorBanner } from '@/lib/ErrorBanner';
import { Sheet } from '@/lib/Sheet';

import { esLineaPrincipal } from './instalaciones';
import { metrosQueCubre } from './reglas';

/** «27 m IHD-02002 · 48 m IHD-02003»: lo que puede contar una línea principal, de menor a mayor. */
function loQueCubre(artefacto: Artefacto | undefined): string {
  return (artefacto?.elementos ?? [])
    .filter((e) => e.regla === 'por_largo')
    .flatMap((e) => [...e.conceptos].sort((a, b) => Number(a.cubre_m) - Number(b.cubre_m)))
    .map((c) => `${metrosQueCubre(c.cubre_m ?? 0)} m ${c.clave}`)
    .join(' · ');
}

interface Props {
  readonly muebles: readonly Artefacto[];
  readonly onCerrar: () => void;
  readonly onValidados: () => void;
}

export function ValidarMuebles({ muebles, onCerrar, onValidados }: Props) {
  const revisar = useRevisarVariosApiV1ArtefactosRevisionesPost<ErrorApi>();
  const validar = useValidarVariosApiV1ArtefactosValidacionesPost<ErrorApi>();
  const [revision, setRevision] = useState<readonly RevisionParaValidar[] | null>(null);
  const [elegidos, setElegidos] = useState<ReadonlySet<string>>(new Set());
  const [claves, setClaves] = useState<Record<string, string>>({});
  const [aceptar, setAceptar] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const ids = muebles.slice(0, 200).map((m) => m.id);
  const pedir = revisar.mutateAsync;

  useEffect(() => {
    pedir({ data: { ids } })
      .then((r) => {
        setRevision(r);
        setElegidos(new Set(r.filter((x) => x.bloqueos.length === 0).map((x) => x.artefacto_id)));
        setClaves(Object.fromEntries(r.map((x) => [x.artefacto_id, x.clave ?? x.clave_propuesta ?? ''])));
      })
      .catch((e: unknown) => setError(e instanceof Error ? e.message : 'No se pudo revisar.'));
    // Se revisa al abrir; lo abierto no cambia.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const conAvisos = (revision ?? []).filter((x) => elegidos.has(x.artefacto_id) && x.avisos.length > 0).length;

  async function mandar() {
    setError(null);
    try {
      await validar.mutateAsync({
        data: { artefactos: [...elegidos].map((id) => ({ id, clave: claves[id]?.trim() || null })), aceptar_avisos: aceptar },
      });
      onValidados();
    } catch (e) {
      setError(e instanceof Error ? e.message : 'No se pudo validar.');
    }
  }

  const alternar = (id: string, va: boolean) => {
    const siguientes = new Set(elegidos);
    if (va) siguientes.add(id);
    else siguientes.delete(id);
    setElegidos(siguientes);
  };

  return (
    <Sheet titulo={muebles.some(esLineaPrincipal) ? 'Validar muebles y líneas' : 'Validar muebles'} subtitulo="Con su clave; si uno no puede, no se valida ninguno" onCerrar={onCerrar} ancho={560}>
      <div className="sheet__body col gap-12">
        {error && <ErrorBanner mensaje={error} />}
        {!revision && !error && <p className="text-sm">Revisando…</p>}
        <ul className="instalaciones__validar" aria-label="Muebles por validar">
          {(revision ?? []).map((x) => {
            const cubre = loQueCubre(muebles.find((m) => m.id === x.artefacto_id));
            return (
              <li key={x.artefacto_id} data-mueble={x.nombre}>
                <label className="artefacto-general__casilla">
                  <input
                    type="checkbox"
                    checked={elegidos.has(x.artefacto_id)}
                    disabled={x.bloqueos.length > 0}
                    onChange={(e) => alternar(x.artefacto_id, e.target.checked)}
                  />
                  <span>{x.nombre}</span>
                </label>
                <input
                  className="input instalaciones__clave"
                  aria-label={`Clave de ${x.nombre}`}
                  value={claves[x.artefacto_id] ?? ''}
                  maxLength={40}
                  onChange={(e) => setClaves({ ...claves, [x.artefacto_id]: e.target.value })}
                />
                {cubre && <p className="text-xs text-mute instalaciones__cubre">{cubre}</p>}
                {[...x.bloqueos, ...x.avisos].map((t) => (
                  <p key={t} className="artefactos-lista__aviso text-xs">
                    {t}
                  </p>
                ))}
              </li>
            );
          })}
        </ul>
        {conAvisos > 0 && (
          <label className="artefacto-general__casilla">
            <input type="checkbox" checked={aceptar} onChange={(e) => setAceptar(e.target.checked)} />
            <span>
              Vi los avisos de {conAvisos === 1 ? '1 artefacto' : `${conAvisos} artefactos`} y quiero validar así
            </span>
          </label>
        )}
      </div>
      <div className="sheet__footer">
        <button type="button" className="btn" onClick={onCerrar}>
          Cancelar
        </button>
        <button type="button" className="btn btn--primary" disabled={elegidos.size === 0 || (conAvisos > 0 && !aceptar) || validar.isPending} onClick={() => void mandar()}>
          {validar.isPending ? 'Validando…' : `Validar ${elegidos.size}`}
        </button>
      </div>
    </Sheet>
  );
}
