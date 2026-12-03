/**
 * El muro confinado (primer artefacto muro): los castillos K-1 a K-8, los aparentes y las cadenas con sus conceptos por contexto y escalón de
 * altura. Aquí se carga la semilla (idempotente: solo suma lo que falta) y se ve qué concepto se PROPONE para cada cadena, siempre por confirmar:
 * ningún driver numérico del Paramétrico nombra un concepto, así que el valor propuesto sale de la ranura de la cadena (con su fuente y su pregunta).
 * Se cambia con un enlace de ranura de la obra. Costos y Control de obra cargan; el servidor lo vuelve a exigir.
 */

import { useState } from 'react';

import type { ErrorApi } from '@/api/cliente';
import {
  getVerSemillaApiV1SemillaDeConfinadoGetQueryKey,
  useCargarSemillaApiV1SemillaDeConfinadoPost,
  useVerSemillaApiV1SemillaDeConfinadoGet,
} from '@/api/generado/elementos-parametricos/elementos-parametricos';
import type { SemillaCargada } from '@/api/generado/modelo';
import { queryClient } from '@/app/queryClient';

interface Props {
  readonly puedeEditar: boolean;
}

export function SemillaDeConfinado({ puedeEditar }: Props) {
  const vista = useVerSemillaApiV1SemillaDeConfinadoGet();
  const cargar = useCargarSemillaApiV1SemillaDeConfinadoPost<ErrorApi>();
  const [resultado, setResultado] = useState<SemillaCargada | null>(null);
  const [error, setError] = useState<string | null>(null);

  const elementos = vista.data?.elementos ?? [];
  const cadenas = vista.data?.cadenas ?? [];
  const cargados = elementos.filter((e) => e.existe).length;
  const sinConcepto = elementos.reduce((n, e) => n + e.conceptos.filter((c) => !c.esta).length, 0);

  async function cargarLaSemilla() {
    setError(null);
    try {
      setResultado(await cargar.mutateAsync());
    } catch (e) {
      setError(e instanceof Error ? e.message : 'No se pudo cargar la semilla.');
    }
    await queryClient.invalidateQueries({ queryKey: getVerSemillaApiV1SemillaDeConfinadoGetQueryKey() });
  }

  return (
    <section className="mct__bloque" aria-label="Muro confinado: elementos y cadenas" data-semilla-de-confinado>
      <h3>Muro confinado · castillos y cadenas</h3>
      <p className="text-mute text-xs">
        Carga K-1 a K-8, los aparentes y las cadenas CE-1, CE-2 y CD-1 con sus conceptos por nivel y escalón de altura. Los conceptos que el catálogo
        de la organización ya trae se enlazan; los que no, quedan propuestos (sin precio) y se enlazan solos cuando el catálogo los traiga.
      </p>
      <p className="text-sm" aria-live="polite" data-estado-de-la-semilla>
        {vista.isLoading
          ? 'Revisando la semilla…'
          : `${cargados} de ${elementos.length} elementos cargados${sinConcepto > 0 ? `; faltan ${sinConcepto} conceptos por cargar` : ''}.`}
      </p>
      {error && (
        <p className="mct__error" role="alert">
          {error}
        </p>
      )}
      {resultado && (
        <p className="mct__aviso" aria-live="polite" data-resultado-de-la-semilla>
          {resultado.creados.length} elementos nuevos, {resultado.conceptos.agregados} conceptos enlazados, {resultado.conceptos.propuestos.length}{' '}
          propuestos, {resultado.conceptos.existentes} que ya estaban.
        </p>
      )}
      {puedeEditar && (
        <button type="button" className="btn btn--sm" disabled={cargar.isPending} onClick={() => void cargarLaSemilla()}>
          Cargar elementos y conceptos del muro confinado
        </button>
      )}
      {cadenas.length > 0 && (
        <div className="mct__tabla-caja">
          <table className="mct__tabla" aria-label="Concepto propuesto de cada cadena">
            <thead>
              <tr>
                <th>Cadena</th>
                <th>Ranura</th>
                <th>Concepto propuesto</th>
                <th>De dónde sale y qué falta confirmar</th>
              </tr>
            </thead>
            <tbody>
              {cadenas.map((c) => (
                <tr key={c.ranura} data-cadena={c.elemento}>
                  <td>
                    {c.elemento} · {c.posicion}
                  </td>
                  <td className="mono text-xs">{c.ranura}</td>
                  <td>
                    <b className="mono">{c.concepto}</b> <span className="badge badge--warn">por confirmar</span>
                  </td>
                  <td className="text-xs">
                    {c.fuente}
                    <div className="mct__aviso">{c.pregunta}</div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}
