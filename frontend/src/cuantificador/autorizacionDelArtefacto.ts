/**
 * Solo se traza con un artefacto autorizado (D-661): validado por Control de obra y con clave definitiva. El servidor es quien manda; aquí se dice a quien elige qué se puede
 * trazar, con qué versión y, si no, qué le falta, para que no tenga que adivinarlo ni toparse con el rechazo.
 */

export interface DatosDeAutorizacion {
  readonly id: string;
  readonly version: number;
  readonly validacion: string;
  readonly clave?: string | null;
  readonly autorizacion?: {
    readonly autorizado: boolean;
    readonly se_traza_con_id?: string | null;
    readonly se_traza_con_version?: number | null;
    readonly en_revision: boolean;
    readonly aviso?: string | null;
  } | null;
}

/** El artefacto se puede trazar (con alguna de sus versiones). */
export function sePuedeTrazar(p: DatosDeAutorizacion): boolean {
  if (p.autorizacion) return p.autorizacion.autorizado;
  return p.validacion === 'validada' && Boolean(p.clave);
}

/** La versión con que se traza: la última autorizada (la vigente, o la anterior mientras la nueva se aprueba). */
export function versionParaTrazar(p: DatosDeAutorizacion): { readonly id: string; readonly version: number } {
  const a = p.autorizacion;
  if (a?.autorizado && a.se_traza_con_id && a.se_traza_con_version != null) return { id: a.se_traza_con_id, version: a.se_traza_con_version };
  return { id: p.id, version: p.version };
}

/** Lo que se le dice a quien elige: por qué no se traza, o con qué versión se traza si la vigente está en revisión; `null` si no hay nada que decir. */
export function avisoDeAutorizacion(p: DatosDeAutorizacion): string | null {
  if (p.autorizacion?.aviso) return p.autorizacion.aviso;
  if (sePuedeTrazar(p)) return null;
  if (p.validacion !== 'validada') return p.clave ? 'Falta que Control de obra lo valide.' : 'Falta que Control de obra lo valide y le ponga clave.';
  return 'Falta que Control de obra le ponga clave.';
}

/** El texto de su opción en un selector: lo que no se puede trazar lo dice y no se elige. */
export function textoDeOpcion(p: DatosDeAutorizacion & { readonly nombre: string }): string {
  const v = versionParaTrazar(p);
  return sePuedeTrazar(p) ? `${p.nombre} · v${v.version}` : `${p.nombre} · v${p.version} (sin autorizar)`;
}
