/** Pestaña «Planos»: el navegador de planos de la obra. */

import type { PlanoDetalleRespuesta } from '@/api/generado/modelo';

import { NavegadorDePlanos } from '../NavegadorDePlanos';
import type { FilaDeNivel } from '../niveles';
import { ListaDeNivelesDeLaObra, useNivelesDeLaObra } from '../NivelesDePisoATecho';

interface Props {
  readonly planos: readonly PlanoDetalleRespuesta[];
  readonly cargando: boolean;
  readonly planoElegido: string;
  /** Elegir otro plano: el llamador suelta el borrador y la selección. */
  readonly onElegirPlano: (planoId: string) => void;
  readonly onSubir: () => void;
  readonly niveles: readonly FilaDeNivel[];
  readonly puedeAsignarNivel: boolean;
  readonly onAsignarNivel: (planoId: string, nivelDeObraId: string | null) => void;
  readonly onCotas: (fila: FilaDeNivel) => void;
  /** Los niveles por altura de piso a techo se ven y se editan aquí igual que en el Trazo. */
  readonly obraId: string;
  readonly onCotasDeLaPlanta: (plantaId: string) => void;
  readonly onAgregarNivel: () => void;
  readonly onAviso: (texto: string) => void;
}

export function PestanaPlanos({
  planos,
  cargando,
  planoElegido,
  onElegirPlano,
  onSubir,
  niveles,
  puedeAsignarNivel,
  onAsignarNivel,
  onCotas,
  obraId,
  onCotasDeLaPlanta,
  onAgregarNivel,
  onAviso,
}: Props) {
  const clavesCortas = Object.fromEntries((useNivelesDeLaObra(obraId).data?.plantas ?? []).map((p) => [p.id, p.clave_corta]));
  return (
    <div className="planos-pestana">
    <NavegadorDePlanos
      planos={planos}
      cargando={cargando}
      activoId={planoElegido}
      onElegir={onElegirPlano}
      onSubir={onSubir}
      niveles={niveles}
      puedeAsignarNivel={puedeAsignarNivel}
      onAsignarNivel={onAsignarNivel}
      onCotas={onCotas}
      clavesCortas={clavesCortas}
    />
    {obraId !== '' && (
      <ListaDeNivelesDeLaObra obraId={obraId} puedeEditar={puedeAsignarNivel} onPlanta={onCotasDeLaPlanta} onAviso={onAviso} onAgregar={onAgregarNivel} />
    )}
    </div>
  );
}
