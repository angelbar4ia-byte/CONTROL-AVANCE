/**
 * La mampostería del artefacto (sillar amarillo y cantera rosa): lo que fija la plantilla de muro para su mampostería y lo que lee de los drivers.
 * No calcula nada: manda el material, el muro puesto a mano y su junta a `/muro-artefacto/mamposteria/calcular` y dibuja lo que responde (piezas y mezcla por m²,
 * espesor de la pieza, junta con su fuente y el desperdicio del driver `desperdicio_mamposteria`). El tabique rojo se calcula con su elemento y el block hueco no tiene concepto.
 */

import { useEffect, useMemo, useRef, useState } from 'react';

import type { ErrorApi } from '@/api/cliente';
import { useCalcularLaMamposteriaApiV1MuroArtefactoMamposteriaCalcularPost as useCalcular } from '@/api/generado/artefacto-de-muros/artefacto-de-muros';
import type { CalculoDeLaMamposteriaDelArtefacto, MamposteriaDelArtefactoPeticion } from '@/api/generado/modelo';

import { numeroTecleado } from '../volumen';
import { DriversUsadosDelCalculo } from './DriversUsadosDelCalculo';
import type { ElementoBorrador } from './plantillaDeMuro';

const MUROS_DE_SILLAR = ['BAP-01010', 'EJ-840'];
const MATERIALES_DEL_ARTEFACTO = ['sillar_amarillo', 'cantera_rosa'];

export function esMuroDeSillar(ref: string): boolean {
  return MUROS_DE_SILLAR.includes(ref.toUpperCase());
}

function num(n: number | null | undefined, dec: number): string {
  return n === null || n === undefined || !Number.isFinite(n) ? '—' : n.toLocaleString('es-MX', { minimumFractionDigits: dec, maximumFractionDigits: dec });
}

interface Props {
  readonly material: string;
  readonly elementos: readonly ElementoBorrador[];
  readonly obraId?: string;
}

export function MamposteriaDelArtefacto({ material, elementos, obraId = '' }: Props) {
  const muro = elementos.find((e) => e.clase === 'muro');
  const aplica = muro ? esMuroDeSillar(muro.ref) : MATERIALES_DEL_ARTEFACTO.includes(material);
  const calcular = useCalcular<ErrorApi>();
  const [calculo, setCalculo] = useState<CalculoDeLaMamposteriaDelArtefacto | null>(null);
  const [error, setError] = useState<string | null>(null);
  const turno = useRef(0);

  const peticion = useMemo<MamposteriaDelArtefactoPeticion | null>(() => {
    if (!aplica) return null;
    const juntaTecleada = muro?.junta.trim() ?? '';
    const junta = juntaTecleada === '' ? null : numeroTecleado(juntaTecleada);
    if (junta !== null && !(junta >= 0 && junta <= 10)) return null;
    const base: MamposteriaDelArtefactoPeticion = { material, cantidad: 1, junta_cm: junta };
    if (muro) base.elemento_ref = muro.ref;
    if (obraId !== '') base.obra_id = obraId;
    return base;
  }, [aplica, material, muro, obraId]);

  const { mutateAsync } = calcular;
  useEffect(() => {
    if (peticion === null) return;
    const mio = ++turno.current;
    const espera = setTimeout(() => {
      mutateAsync({ data: peticion })
        .then((r) => {
          if (mio !== turno.current) return;
          setCalculo(r);
          setError(null);
        })
        .catch((e: unknown) => {
          if (mio !== turno.current) return;
          setError(e instanceof Error ? e.message : 'No se pudo calcular la mampostería.');
        });
    }, 200);
    return () => clearTimeout(espera);
  }, [peticion, mutateAsync]);

  if (material === 'block_hueco' && !muro) {
    return (
      <section className="mct__bloque" aria-label="Mampostería del artefacto" data-testid="mamposteria-del-artefacto">
        <h3>Mampostería del artefacto</h3>
        <p className="text-sm" data-testid="mamposteria-bloquea">
          El block hueco no tiene concepto en el catálogo (por capturar): la mampostería no se calcula y la plantilla no se puede validar.
        </p>
      </section>
    );
  }
  if (!aplica) return null;
  const a = calculo?.artefacto;
  return (
    <section className="mct__bloque" aria-label="Mampostería del artefacto" data-testid="mamposteria-del-artefacto">
      <h3>Mampostería del artefacto</h3>
      <p className="text-mute text-xs">
        La pieza, la junta y el mortero los fija el artefacto; el desperdicio lo lee del driver del Paramétrico (no se guarda aquí). Resultado por m² de muro.
      </p>
      {error && (
        <p role="alert" className="text-sm">
          {error}
        </p>
      )}
      {calculo && a && (
        <>
          <dl className="mct__parametros" style={{ margin: 0 }}>
            <div>
              <dt className="text-mute text-xs">Tipo de mampostería</dt>
              <dd data-testid="mamposteria-elemento">
                {calculo.nombre} · {a.elemento}
                {a.concepto_propuesto ? ' · concepto propuesto' : ''}
              </dd>
            </div>
            <div>
              <dt className="text-mute text-xs">Espesor</dt>
              <dd data-testid="mamposteria-espesor">{num(a.espesor_cm, 1)} cm</dd>
            </div>
            <div>
              <dt className="text-mute text-xs">Junta</dt>
              <dd data-testid="mamposteria-junta" data-fuente={a.junta_fuente}>
                {num(a.junta_cm, 1)} cm · {a.junta_fuente === 'artefacto' ? 'propia del artefacto' : 'la del elemento'}
              </dd>
            </div>
            <div>
              <dt className="text-mute text-xs">Mortero</dt>
              <dd data-testid="mamposteria-mortero">{a.mortero}</dd>
            </div>
            <div>
              <dt className="text-mute text-xs">Piezas por m²</dt>
              <dd data-testid="mamposteria-piezas">{num(calculo.piezas.por_unidad, 2)} pza</dd>
            </div>
            <div>
              <dt className="text-mute text-xs">Mezcla por m²</dt>
              <dd data-testid="mamposteria-mezcla">{num(calculo.mezcla.por_unidad, 4)} m³</dd>
            </div>
          </dl>
          <DriversUsadosDelCalculo usados={calculo.drivers_usados} hayObra={obraId !== ''} />
        </>
      )}
    </section>
  );
}
