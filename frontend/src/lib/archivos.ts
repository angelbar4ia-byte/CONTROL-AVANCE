/** Una copia en memoria: aunque lo cambien en Excel mientras se revisa, se manda el que se revisó. */
export async function enMemoria(archivo: File): Promise<File> {
  return new File([await archivo.arrayBuffer()], archivo.name, { type: archivo.type, lastModified: archivo.lastModified });
}
