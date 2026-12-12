/**
 * Paramétrico, papel 3: el crecimiento por espacios. Todavía no existe: cuando exista, partirá de los espacios de la obra y de la
 * cantidad que cada partida ya guarda por espacio para proyectar cuánto crece el presupuesto al sumar o cambiar espacios. Por ahora es
 * solo el lugar y la explicación; no calcula nada.
 */

export function CrecimientoPorEspacios() {
  return (
    <section data-testid="parametrico-crecimiento" aria-labelledby="parametrico-crecimiento-titulo">
      <h3 id="parametrico-crecimiento-titulo">Crecimiento por espacios</h3>
      <p className="text-mute text-sm">
        Próximamente: estimar cuánto crece el presupuesto al agregar espacios (una recámara más, un baño más) a partir de las cantidades que
        cada partida ya guarda por espacio y de las tasas aprendidas.
      </p>
      <span className="badge badge--outline">Aún no disponible</span>
    </section>
  );
}
