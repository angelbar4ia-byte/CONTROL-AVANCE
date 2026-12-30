/** Mientras se traza una línea principal: cuánto mide ya la línea completa contra lo que cubre lo que contaría. */

import { useAlcanceDelArtefactoGeneralApiV1ArtefactosArtefactoIdAlcanceGet } from '@/api/generado/artefactos/artefactos';

import { metros, metrosQueCubre } from './reglas';

interface Props {
  readonly artefactoId: string;
  readonly planoId: string;
  readonly tipo: string;
  /** Lo que lleva el tramo que se está dibujando, en metros. */
  readonly enCursoM: number;
}

export function LargoDeLaLinea({ artefactoId, planoId, tipo, enCursoM }: Props) {
  const alcance = useAlcanceDelArtefactoGeneralApiV1ArtefactosArtefactoIdAlcanceGet(artefactoId, { plano_id: planoId, ...(tipo ? { tipo } : {}) });
  const linea = alcance.data?.conceptos.find((c) => c.linea)?.linea;
  if (!linea) return null;
  const total = linea.largo_m + enCursoM;
  // El servidor las manda de menor a mayor: cuenta la primera que cubra y, si ninguna, la última.
  const cuenta = linea.opciones.find((o) => o.cubre_m >= total - 1e-9) ?? linea.opciones[linea.opciones.length - 1];
  if (!cuenta) return null;
  const faltan = total - cuenta.cubre_m;
  return (
    <span className="mono" data-testid="largo-de-la-linea">
      {metros(total)} de {metrosQueCubre(cuenta.cubre_m)} m
      {faltan > 1e-9 && <strong className="badge badge--warn" style={{ marginLeft: 6 }}>Faltan {metros(faltan)} m por cubrir</strong>}
    </span>
  );
}
