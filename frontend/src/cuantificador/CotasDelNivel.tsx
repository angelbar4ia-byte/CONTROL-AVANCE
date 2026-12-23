/**
 * El engrane del nivel: sus cotas (piso, entrepiso, espesor de la losa), su tipo y el número de nivel del catálogo (fase 3.2).
 *
 * Es el único lugar donde se editan, con dos accesos: el engrane de cada pestaña de la barra de niveles y el botón «Cotas del nivel» de la
 * pestaña Planos. Las cotas son del nivel y no de la hoja. Solo Control de obra escribe; los demás roles las leen.
 */

import { useState, type FormEvent } from 'react';

import type { ErrorApi } from '@/api/cliente';
import { useGuardarNivelDeObraApiV1ObrasObraIdNivelesNivelIdPut } from '@/api/generado/niveles-de-obra/niveles-de-obra';
import { useFijarNumeroDeNivelApiV1NivelesNivelIdNumeroDeNivelPut } from '@/api/generado/parametrico/parametrico';
import { queryClient } from '@/app/queryClient';
import { ErrorBanner } from '@/lib/ErrorBanner';
import { Sheet } from '@/lib/Sheet';
import { fmtNum } from '@/lib/formato';
import {
  alturaLibreDelBorrador,
  borradorDeNivel,
  NOMBRE_DE_TIPO_DE_NIVEL,
  peticionDeNivel,
  type BorradorDeNivel,
  type FilaDeNivel,
} from './niveles';
import { tituloDeCotas } from './nivelesDePisoATecho';
import type { TipoDeNivel } from './paletas';

interface Props {
  readonly obraId: string;
  readonly fila: FilaDeNivel;
  readonly puedeEditar: boolean;
  readonly onCerrar: () => void;
  readonly onGuardado: (aviso: string) => void;
}

/** Lo que cambia al guardar un nivel: sus hojas, la altura de los muros, las zonas y las cantidades que dependen de ellas. */
export function refrescarNiveles(): void {
  void queryClient.invalidateQueries({
    predicate: (q) => /niveles|planos|zonas-de-losa|cuantificacion|trazos|actividades/.test(JSON.stringify(q.queryKey)),
  });
}

export function CotasDelNivel({ obraId, fila, puedeEditar, onCerrar, onGuardado }: Props) {
  const [b, setB] = useState<BorradorDeNivel>(() => borradorDeNivel(fila));
  const [error, setError] = useState<string | null>(null);
  const guardarNivel = useGuardarNivelDeObraApiV1ObrasObraIdNivelesNivelIdPut<ErrorApi>();
  const fijarNumero = useFijarNumeroDeNivelApiV1NivelesNivelIdNumeroDeNivelPut<ErrorApi>();
  const ocupado = guardarNivel.isPending || fijarNumero.isPending;
  const libre = alturaLibreDelBorrador(b);
  const cambiar = (parcial: Partial<BorradorDeNivel>) => setB((x) => ({ ...x, ...parcial }));

  async function alEnviar(e: FormEvent) {
    e.preventDefault();
    if (!puedeEditar) return;
    setError(null);
    const p = peticionDeNivel(b);
    if (!p.ok) {
      setError(p.error);
      return;
    }
    try {
      // El número es del nivel del catálogo (la cimentación exige el 0 antes de darla de alta); la azotea no se captura: la numera el sistema.
      const actual = fila.deObra?.numero_de_nivel ?? fila.catalogo.numero_de_nivel ?? null;
      if (b.tipo !== 'azotea' && p.numero !== actual) {
        await fijarNumero.mutateAsync({ nivelId: fila.nivelId, data: { numero_de_nivel: p.numero } });
      }
      await guardarNivel.mutateAsync({ obraId, nivelId: fila.nivelId, data: p.datos });
      refrescarNiveles();
      onGuardado(`Planta ${fila.clave} guardada.`);
      onCerrar();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'No se pudo guardar el nivel.');
    }
  }

  const campo = (clave: keyof BorradorDeNivel, etiqueta: string, ayuda: string, deshabilitado = false) => (
    <div className="field">
      <label className="field__label" htmlFor={`nivel-${clave}`}>
        {etiqueta}
      </label>
      <input
        id={`nivel-${clave}`}
        className="input"
        inputMode="decimal"
        aria-label={etiqueta}
        value={b[clave]}
        disabled={!puedeEditar || deshabilitado}
        onChange={(e) => cambiar({ [clave]: e.target.value })}
      />
      <div className="field__hint">{ayuda}</div>
    </div>
  );

  return (
    <Sheet titulo={tituloDeCotas(fila.clave, fila.descripcion)} subtitulo={fila.descripcion} onCerrar={onCerrar}>
      <form onSubmit={(e) => void alEnviar(e)} data-testid="cotas-del-nivel">
        <div className="sheet__body col gap-12">
          {error && <ErrorBanner mensaje={error} />}
          {!puedeEditar && <p className="text-mute text-sm">Solo Control de obra cambia las cotas de la planta.</p>}
          <p className="text-mute text-xs">
            Las cotas son de la planta, no de la hoja: una planta tiene varias hojas (arquitectónica, estructural, instalaciones). Los niveles de la planta heredan de
            ellas lo que no ajustan. Metros, con el piso terminado de planta baja en 0.
          </p>
          <div className="field">
            <label className="field__label" htmlFor="nivel-tipo">
              Tipo de planta
            </label>
            <select
              id="nivel-tipo"
              className="select"
              aria-label="Tipo de planta"
              value={b.tipo}
              disabled={!puedeEditar || fila.deObra?.tipo === 'azotea'}
              onChange={(e) => cambiar({ tipo: e.target.value as TipoDeNivel })}
            >
              {(Object.keys(NOMBRE_DE_TIPO_DE_NIVEL) as TipoDeNivel[]).map((t) => (
                <option key={t} value={t}>
                  {NOMBRE_DE_TIPO_DE_NIVEL[t]}
                </option>
              ))}
            </select>
            <div className="field__hint">Cimentación = planta 0; azotea = la planta después de la última. Solo la planta da altura a un muro bajo losa.</div>
          </div>
          {b.tipo === 'azotea' ? (
            <p className="text-sm" data-testid="numero-de-azotea">
              Número de planta: <b>{fila.deObra?.numero_de_nivel ?? 'lo asigna el sistema'}</b> (la última planta + 1; no se captura).
            </p>
          ) : (
            campo(
              'numero',
              'Número de planta',
              b.tipo === 'cimentacion' ? 'La cimentación es siempre la planta 0.' : 'Planta baja = 1, primer piso = 2… Con él se eligen los conceptos de lo que se coloca.',
              b.tipo === 'cimentacion',
            )
          )}
          {campo('cotaPiso', 'Cota del piso (m)', 'Piso terminado de planta baja = 0; la cimentación queda por debajo.')}
          {campo('alturaEntrepiso', 'Altura de entrepiso (m)', 'De su piso al piso del nivel de arriba.')}
          {campo('espesorLosa', 'Espesor de la losa (m)', 'De la losa que cubre esta planta.')}
          <p className="text-sm" data-testid="altura-libre-del-nivel">
            Altura libre (la que toma un muro bajo losa si su nivel de piso a techo no trae la suya): <b>{libre === null ? 'falta el entrepiso o el espesor' : `${fmtNum(libre)} m`}</b>
          </p>
          {fila.deObra && (
            <p className="text-mute text-xs">
              {fila.deObra.n_hojas === 0 ? 'Ninguna hoja apunta a esta planta.' : `${fila.deObra.n_hojas} ${fila.deObra.n_hojas === 1 ? 'hoja apunta' : 'hojas apuntan'} a esta planta.`}
            </p>
          )}
        </div>
        <div className="sheet__footer row gap-8" style={{ padding: 12, justifyContent: 'flex-end' }}>
          <button type="button" className="btn btn--ghost" onClick={onCerrar}>
            Cancelar
          </button>
          {puedeEditar && (
            <button type="submit" className="btn btn--primary" disabled={ocupado}>
              {ocupado ? 'Guardando…' : fila.deObra ? 'Guardar la planta' : 'Dar de alta la planta'}
            </button>
          )}
        </div>
      </form>
    </Sheet>
  );
}
