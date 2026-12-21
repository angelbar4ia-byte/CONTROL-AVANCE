/**
 * Aviso con enlace en la línea de ampliación: si la obra no tiene precio por m² pactado, la
 * cotización de referencia salió del de la organización o del de lista, y quien puede pactarlo
 * (Control de obra y Costos) llega a la pantalla con un clic.
 */

import { Link } from 'react-router-dom';

import type { ErrorApi } from '@/api/cliente';
import type { PrecioM2Respuesta } from '@/api/generado/modelo';
import { useVerPrecioM2ApiV1ObrasObraIdPrecioM2Get } from '@/api/generado/precio-m2-de-la-obra/precio-m2-de-la-obra';
import { useSesion } from '@/app/sesion';
import { direccionDelPrecioM2, faltaPrecioPactado, puedeFijarPrecioM2 } from './precioM2';

export function EnlaceAlPrecioM2({ obraId }: { readonly obraId: string }) {
  const { sesion } = useSesion();
  const puede = sesion !== null && puedeFijarPrecioM2(sesion.rol);
  const consulta = useVerPrecioM2ApiV1ObrasObraIdPrecioM2Get<PrecioM2Respuesta, ErrorApi>(obraId, {
    query: { enabled: puede },
  });
  if (!puede || !faltaPrecioPactado(consulta.data?.origen)) return null;
  return (
    <div className="row gap-8 text-xs" style={{ alignItems: 'center', flexWrap: 'wrap' }} data-testid="sin-precio-pactado">
      <span className="text-mute">Esta obra no tiene precio por m² pactado.</span>
      <Link className="btn btn--ghost btn--sm" data-testid="ir-al-precio-m2" to={direccionDelPrecioM2(obraId)}>
        Fijar el precio por m²
      </Link>
    </div>
  );
}
