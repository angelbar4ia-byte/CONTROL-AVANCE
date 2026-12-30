/** «Buscar los iguales» para un mueble: los propuestos se ven en el plano, no cuentan hasta aceptarlos y se quitan de uno en uno con un clic. */

interface Props {
  readonly nombre: string;
  readonly cuantos: number;
  readonly ocupado: boolean;
  readonly onAceptar: () => void;
  readonly onDescartar: () => void;
}

export function PropuestosDeMueble({ nombre, cuantos, ocupado, onAceptar, onDescartar }: Props) {
  return (
    <div className="badge badge--warn row instalaciones__barra" role="status" data-testid="muebles-propuestos">
      <span>
        {cuantos === 1 ? `1 propuesto de «${nombre}»` : `${cuantos} propuestos de «${nombre}»`} · no cuentan hasta aceptarlos · clic en uno para quitarlo
      </span>
      <button type="button" className="btn btn--sm btn--primary" style={{ minHeight: 44 }} disabled={ocupado || cuantos === 0} onClick={onAceptar}>
        {ocupado ? 'Guardando…' : 'Aceptar'}
      </button>
      <button type="button" className="btn btn--sm" style={{ minHeight: 44 }} disabled={ocupado} onClick={onDescartar}>
        Descartar
      </button>
    </div>
  );
}
