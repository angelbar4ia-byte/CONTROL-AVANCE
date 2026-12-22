import type { FilaSinSumar, MotivoSinSumar } from '@/api/generado/modelo';

export interface GrupoSinSumar {
  readonly motivo: MotivoSinSumar;
  readonly titulo: string;
  readonly queHacer: string;
  readonly filas: readonly FilaSinSumar[];
}

/** Lo que no suma, por motivo y en el orden en que llega (el servidor ya lo ordena por motivo). */
export function agruparPorMotivo(filas: readonly FilaSinSumar[]): GrupoSinSumar[] {
  const grupos = new Map<MotivoSinSumar, FilaSinSumar[]>();
  for (const f of filas) {
    const grupo = grupos.get(f.motivo);
    if (grupo) grupo.push(f);
    else grupos.set(f.motivo, [f]);
  }
  return [...grupos].map(([motivo, delGrupo]) => ({ motivo, titulo: delGrupo[0]!.titulo, queHacer: delGrupo[0]!.que_hacer, filas: delGrupo }));
}
