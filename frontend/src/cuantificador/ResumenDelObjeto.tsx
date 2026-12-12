/**
 * El encabezado del panel del objeto elegido (fase 3.1): qué es lo que se eligió en el plano y qué conceptos alimenta,
 * con su cantidad. Lo que antes eran menús «Usar como…» sueltos ahora se ve aquí: el concepto vive en el elemento y el
 * panel solo lo muestra; cambiarlo se hace con «Reemplazar» en la tabla de enlaces de abajo.
 */

/** Cómo se llama el objeto por su geometría: una línea con grosor es un muro. */
export function nombreDelObjeto(geometria: string, conGrosor: boolean): string {
  if (geometria === 'LineString') return conGrosor ? 'Muro' : 'Línea';
  if (geometria === 'Polygon') return 'Área';
  if (geometria === 'Point') return 'Punto';
  return 'Trazo';
}

interface Props {
  readonly tipo: string;
  readonly conceptos: readonly { readonly nombre: string; readonly cantidad: string }[];
}

export function ResumenDelObjeto({ tipo, conceptos }: Props) {
  return (
    <div className="objeto__resumen" data-testid="resumen-del-objeto">
      <span className="objeto__tipo">{tipo}</span>
      {conceptos.length === 0 ? (
        <span className="text-mute text-xs">Sin concepto: no suma ninguna cantidad.</span>
      ) : (
        <ul style={{ margin: 0, padding: 0, listStyle: 'none' }}>
          {conceptos.map((c, i) => (
            <li key={`${c.nombre}-${i}`} className="text-sm">
              {c.nombre} · <span className="mono">{c.cantidad}</span>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
