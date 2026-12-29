import { crc32, inflateRawSync } from 'node:zlib';

/** Las partes de un .xlsx (un zip) por nombre, sin dependencias: lee el directorio central y descomprime. */
export function partesDelXlsx(zip: Buffer): Map<string, string> {
  const partes = new Map<string, string>();
  let fin = zip.length - 22;
  while (fin >= 0 && zip.readUInt32LE(fin) !== 0x06054b50) fin -= 1;
  let cursor = zip.readUInt32LE(fin + 16);
  const entradas = zip.readUInt16LE(fin + 10);
  for (let i = 0; i < entradas; i += 1) {
    const metodo = zip.readUInt16LE(cursor + 10);
    const tamanoComprimido = zip.readUInt32LE(cursor + 20);
    const largoNombre = zip.readUInt16LE(cursor + 28);
    const largoExtra = zip.readUInt16LE(cursor + 30);
    const largoComentario = zip.readUInt16LE(cursor + 32);
    const local = zip.readUInt32LE(cursor + 42);
    const nombre = zip.subarray(cursor + 46, cursor + 46 + largoNombre).toString('utf8');
    const inicio = local + 30 + zip.readUInt16LE(local + 26) + zip.readUInt16LE(local + 28);
    const datos = zip.subarray(inicio, inicio + tamanoComprimido);
    partes.set(nombre, (metodo === 8 ? inflateRawSync(datos) : datos).toString('utf8'));
    cursor += 46 + largoNombre + largoExtra + largoComentario;
  }
  return partes;
}

/** Un .xlsx mínimo con una hoja, sin comprimir. Un texto va como texto y un número como número. */
export function xlsxCon(filas: readonly (readonly (string | number)[])[]): Buffer {
  const escapar = (texto: string) => texto.replace(/&/g, '&amp;').replace(/</g, '&lt;');
  const celda = (valor: string | number) => (typeof valor === 'number' ? `<c><v>${valor}</v></c>` : `<c t="inlineStr"><is><t>${escapar(valor)}</t></is></c>`);
  const raiz = 'http://schemas.openxmlformats.org';
  const tipo = 'application/vnd.openxmlformats-officedocument.spreadsheetml';
  const relacion = (de: string, a: string) =>
    `<Relationships xmlns="${raiz}/package/2006/relationships"><Relationship Id="r1" Type="${raiz}/officeDocument/2006/relationships/${de}" Target="${a}"/></Relationships>`;
  return zipCon({
    '[Content_Types].xml':
      `<Types xmlns="${raiz}/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>` +
      `<Override PartName="/xl/workbook.xml" ContentType="${tipo}.sheet.main+xml"/><Override PartName="/xl/hoja.xml" ContentType="${tipo}.worksheet+xml"/></Types>`,
    '_rels/.rels': relacion('officeDocument', 'xl/workbook.xml'),
    'xl/workbook.xml':
      `<workbook xmlns="${raiz}/spreadsheetml/2006/main" xmlns:r="${raiz}/officeDocument/2006/relationships">` +
      '<sheets><sheet name="Conceptos" sheetId="1" r:id="r1"/></sheets></workbook>',
    'xl/_rels/workbook.xml.rels': relacion('worksheet', 'hoja.xml'),
    'xl/hoja.xml': `<worksheet xmlns="${raiz}/spreadsheetml/2006/main"><sheetData>${filas.map((f) => `<row>${f.map(celda).join('')}</row>`).join('')}</sheetData></worksheet>`,
  });
}

function zipCon(partes: Readonly<Record<string, string>>): Buffer {
  const locales: Buffer[] = [];
  const indice: Buffer[] = [];
  let desde = 0;
  for (const [nombre, texto] of Object.entries(partes)) {
    const [ruta, datos] = [Buffer.from(nombre), Buffer.from(texto)];
    // Lo que se repite en los dos encabezados: versión, banderas, método (0: sin comprimir), hora, fecha, CRC, tamaños y largo del nombre.
    const comun = Buffer.alloc(26);
    comun.writeUInt16LE(20, 0);
    comun.writeUInt16LE(0x21, 8);
    comun.writeUInt32LE(crc32(datos), 10);
    comun.writeUInt32LE(datos.length, 14);
    comun.writeUInt32LE(datos.length, 18);
    comun.writeUInt16LE(ruta.length, 22);
    const alFinal = Buffer.alloc(14);
    alFinal.writeUInt32LE(desde, 10);
    const local = Buffer.concat([Buffer.from('PK\x03\x04'), comun, ruta, datos]);
    locales.push(local);
    indice.push(Buffer.concat([Buffer.from('PK\x01\x02\x14\x00'), comun, alFinal, ruta]));
    desde += local.length;
  }
  const directorio = Buffer.concat(indice);
  const fin = Buffer.alloc(18);
  fin.writeUInt16LE(indice.length, 4);
  fin.writeUInt16LE(indice.length, 6);
  fin.writeUInt32LE(directorio.length, 8);
  fin.writeUInt32LE(desde, 12);
  return Buffer.concat([...locales, directorio, Buffer.from('PK\x05\x06'), fin]);
}
