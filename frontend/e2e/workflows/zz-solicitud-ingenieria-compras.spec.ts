import { readFile } from 'node:fs/promises';
import { inflateRawSync } from 'node:zlib';

import { entrarComo, expect, llamarApi, solicitarApi, test } from '../infraestructura';

/**
 * Ingeniería de la diferencia para compras (fase S4, D-660).
 *
 *  1. El **residente** pide tres líneas: una partida del catálogo CON composición (cemento con
 *     proveedor, arena sin proveedor, mano de obra), un trabajo fuera de catálogo y más cantidad de
 *     una actividad cuyo concepto no tiene APU.
 *  2. **Control de obra** autoriza todo. Se calcula la ingeniería de lo **adicional**: la lista de
 *     insumos (composición × 25 m²) y la requisición por proveedor (borrador, con folio por obra,
 *     la arena en «Sin proveedor»). Lo fuera de catálogo no inventa insumos: sale con su importe.
 *  3. En la solicitud, la sección «Ingeniería para compras» muestra la lista y la requisición, baja
 *     las dos a CSV, las baja juntas en **un Excel** (hojas «Insumos» y «Requisiciones»: la lista para
 *     compras es solo descarga) y se puede recalcular sin duplicar nada (mismos folios).
 *  4. Autorizar dos veces no duplica. Costos ve la ingeniería pero no recalcula ni autoriza; el
 *     residente no la ve.
 *
 * Es una obra nueva por corrida; el catálogo (E2E-ICP) es de solo lectura, así que repetir el spec
 * o correrlo en paralelo no se estorba.
 */

/** Las partes de un .xlsx (un zip) por nombre, sin dependencias: lee el directorio central y descomprime. */
function partesDelZip(zip: Buffer): Map<string, string> {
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

test.describe('Solicitud de cambio · ingeniería para compras', () => {
  test.setTimeout(120_000);

  test('lo adicional autorizado deja su lista de insumos y su requisición por proveedor', async ({ browser, request }) => {
    const clave = `ICP-${Date.now().toString(36).toUpperCase()}`;
    const clusters = await llamarApi<{ id: string; clave: string }[]>(request, 'control', 'GET', '/clusters');
    const prototipos = await llamarApi<{ id: string; clave: string }[]>(request, 'control', 'GET', '/prototipos');
    const usuarios = await llamarApi<{ id: string; nombre: string }[]>(request, 'control', 'GET', '/usuarios');
    const unidades = await llamarApi<{ id: string; clave: string }[]>(request, 'control', 'GET', '/unidades');
    const obra = await llamarApi<{ id: string }>(request, 'control', 'POST', '/obras', {
      cluster_id: clusters.find((c) => c.clave === 'CLU-E2E')!.id,
      prototipo_id: prototipos.find((p) => p.clave === 'CAS-E2E')!.id,
      residente_id: usuarios.find((u) => u.nombre === 'Rosa Residente')!.id,
      clave,
    });
    type Actividad = { id: string; concepto_clave: string | null };
    const actividades = await llamarApi<Actividad[]>(request, 'control', 'GET', `/obras/${obra.id}/actividades`);
    const excavacion = actividades.find((a) => a.concepto_clave === 'E2E-EXC')!;
    const catalogo = await llamarApi<{ conceptos: { id: string; clave: string }[] }>(
      request, 'residente', 'GET', '/solicitudes-cambio/catalogo',
    );
    const conInsumos = catalogo.conceptos.find((c) => c.clave === 'E2E-ICP')!;

    // --- 1. El residente pide ------------------------------------------------------------
    const pedida = await solicitarApi(request, 'residente', 'POST', `/obras/${obra.id}/solicitudes-cambio`, {
      motivo: 'Cambios de la semana en la obra',
      causa_propuesta: 'omision_de_proyecto',
      lineas: [
        { tipo: 'alta_catalogo', concepto_id: conInsumos.id, cantidad: '25', justificacion: 'El plano de acabados lo pedía' },
        {
          tipo: 'fuera_catalogo',
          descripcion: 'Demoler muro que el proyecto no traía',
          unidad_id: unidades.find((u) => u.clave === 'm2')!.id,
          cantidad: '12.5',
          justificacion: 'Apareció al descubrir',
        },
        // El proyecto trae 100 y el techo queda en 150: el adicional son 50, de un concepto sin APU.
        { tipo: 'extra_catalogo', actividad_id: excavacion.id, cantidad: '150', justificacion: 'Falta el eje 3' },
      ],
    });
    expect(pedida.status()).toBe(201);
    const solicitudId = (await pedida.json()).id as string;
    const lineas = await llamarApi<{ id: string; tipo: string }[]>(
      request, 'control', 'GET', `/solicitudes-cambio/${solicitudId}/lineas`,
    );

    // El residente no ve la ingeniería para compras (no es suya).
    const negada = await solicitarApi(request, 'residente', 'GET', `/solicitudes-cambio/${solicitudId}/ingenieria`);
    expect(negada.status()).toBe(403);

    // --- 2. Control autoriza (el diálogo ya lo cubren los specs de la solicitud) ----------
    const autorizar = () =>
      solicitarApi(request, 'control', 'POST', `/solicitudes-cambio/${solicitudId}/resolver`, {
        autorizada: true,
        causa: 'omision_de_proyecto',
        impacto: 'Sube el costo final; lo paga la empresa',
        orden_cambio: 'OC-E2E-ICP-1',
        lineas: lineas.map((l) => ({
          linea_id: l.id,
          autorizada: true,
          ...(l.tipo === 'fuera_catalogo' ? { precio_unitario: '410' } : {}),
        })),
      });
    expect((await autorizar()).status()).toBe(200);
    // Autorizar dos veces no duplica nada.
    expect((await autorizar()).status()).toBe(404);

    // --- 3. La solicitud muestra su ingeniería para compras ---------------------------------
    const control = await (await browser.newContext({ acceptDownloads: true })).newPage();
    await entrarComo(control, 'control');
    await control.goto('/solicitudes-cambio');
    await control.getByRole('tab', { name: 'Autorizadas' }).click();
    const fila = control.getByRole('row', { name: new RegExp(`${clave}.*Cambios de la semana`) });
    await fila.getByRole('button', { name: /^Líneas de/ }).click();
    await control.getByTestId('tab-ingenieria-para-compras').click();
    const ingenieria = control.getByTestId('ingenieria-para-compras');

    // Lista de insumos: composición × 25 (lo adicional), con el proveedor del catálogo.
    const filas = ingenieria.getByTestId('fila-de-insumo');
    await expect(filas).toHaveCount(3);
    const cemento = filas.filter({ hasText: 'ICP-CEM' });
    await expect(cemento).toContainText('Material');
    await expect(cemento).toContainText('12.50'); // 0.5 × 25
    await expect(cemento).toContainText('Cementos E2E');
    const arena = filas.filter({ hasText: 'ICP-ARE' });
    await expect(arena).toContainText('2.50'); // 0.1 × 25
    await expect(arena).toContainText('Sin proveedor');
    const oficial = filas.filter({ hasText: 'ICP-OFI' });
    await expect(oficial).toContainText('Mano de obra');
    await expect(oficial).toContainText('25.00');
    await expect(oficial).toContainText('—'); // la mano de obra no se pide a un proveedor
    await expect(ingenieria.getByTestId('total-de-insumos')).toHaveText('$15,750.00'); // 2,500 + 750 + 12,500

    // Lo que no produce insumos se dice y no se inventa.
    const sin = ingenieria.getByTestId('linea-sin-insumos');
    await expect(sin).toHaveCount(2);
    await expect(sin.filter({ hasText: 'Demoler muro' })).toContainText('$5,125.00'); // 12.5 × 410 que fijó Control
    await expect(sin.filter({ hasText: 'Demoler muro' })).toContainText('No se inventan insumos');
    await expect(sin.filter({ hasText: 'Excavación de cepas' })).toContainText('50.00');
    await expect(sin.filter({ hasText: 'Excavación de cepas' })).toContainText('APU');

    // Requisición por proveedor: borrador, folio por obra, la arena en «Sin proveedor».
    await ingenieria.getByTestId('ingenieria-tab-requisiciones').click();
    const requisiciones = ingenieria.getByTestId('requisicion');
    await expect(requisiciones).toHaveCount(2);
    await expect(requisiciones.nth(0).getByTestId('folio-de-requisicion')).toHaveText('REQ-0001');
    await expect(requisiciones.nth(0)).toContainText('Cementos E2E');
    await expect(requisiciones.nth(0)).toContainText('Borrador');
    await expect(requisiciones.nth(0)).toContainText('OC-E2E-ICP-1');
    await expect(requisiciones.nth(0).getByTestId('renglon-de-requisicion')).toHaveCount(1);
    await expect(requisiciones.nth(0)).toContainText('12.50');
    await expect(requisiciones.nth(1).getByTestId('folio-de-requisicion')).toHaveText('REQ-0002');
    await expect(requisiciones.nth(1)).toContainText('Sin proveedor');
    await expect(requisiciones.nth(1)).toContainText('ICP-ARE');

    // Recalcular no duplica: mismos renglones, mismos folios.
    await ingenieria.getByTestId('ingenieria-recalcular').click();
    await ingenieria.getByTestId('ingenieria-recalcular').click();
    await expect(requisiciones).toHaveCount(2);
    await expect(requisiciones.nth(0).getByTestId('folio-de-requisicion')).toHaveText('REQ-0001');
    await expect(requisiciones.nth(1).getByTestId('folio-de-requisicion')).toHaveText('REQ-0002');
    await ingenieria.getByTestId('ingenieria-tab-insumos').click();
    await expect(filas).toHaveCount(3);

    // CSV de las dos salidas (el puente hacia el ERP externo).
    const [descargaRequisiciones] = await Promise.all([
      control.waitForEvent('download'),
      (async () => {
        await ingenieria.getByTestId('ingenieria-tab-requisiciones').click();
        await ingenieria.getByTestId('ingenieria-csv').click();
      })(),
    ]);
    expect(descargaRequisiciones.suggestedFilename()).toMatch(/^ingenieria-requisiciones-.*\.csv$/);
    const requisicionesCsv = (await readFile((await descargaRequisiciones.path())!, 'utf8')).replace(/^\uFEFF/, '');
    expect(requisicionesCsv.split('\r\n')[0]).toContain('FOLIO');
    expect(requisicionesCsv).toContain('REQ-0001');
    expect(requisicionesCsv).toContain('Cementos E2E');
    expect(requisicionesCsv).toContain('SIN PROVEEDOR');
    expect(requisicionesCsv).toContain('OC-E2E-ICP-1');

    const [descargaInsumos] = await Promise.all([
      control.waitForEvent('download'),
      (async () => {
        await ingenieria.getByTestId('ingenieria-tab-insumos').click();
        await ingenieria.getByTestId('ingenieria-csv').click();
      })(),
    ]);
    expect(descargaInsumos.suggestedFilename()).toMatch(/^ingenieria-insumos-.*\.csv$/);
    const insumosCsv = (await readFile((await descargaInsumos.path())!, 'utf8')).replace(/^\uFEFF/, '');
    expect(insumosCsv.trim().split('\r\n')).toHaveLength(1 + 3); // cabecera + tres insumos
    expect(insumosCsv).toContain('ICP-OFI');

    // Un solo Excel con las dos hojas (la lista para compras es solo descarga).
    const [descargaExcel] = await Promise.all([
      control.waitForEvent('download'),
      ingenieria.getByTestId('ingenieria-excel').click(),
    ]);
    expect(descargaExcel.suggestedFilename()).toMatch(/^ingenieria-compras-.*\.xlsx$/);
    const libro = partesDelZip(await readFile((await descargaExcel.path())!));
    const hojas = [...(libro.get('xl/workbook.xml') ?? '').matchAll(/<sheet [^>]*name="([^"]+)"/g)].map((m) => m[1]);
    expect(hojas).toEqual(['Insumos', 'Requisiciones']);
    // Las cadenas van en línea en cada hoja (`inlineStr`): hoja 1 = Insumos, hoja 2 = Requisiciones.
    const hojaInsumos = libro.get('xl/worksheets/sheet1.xml') ?? '';
    const hojaRequisiciones = libro.get('xl/worksheets/sheet2.xml') ?? '';
    for (const esperado of ['CLAVE_INSUMO', 'ICP-OFI', 'ICP-CEM', 'ICP-ARE', 'OC-E2E-ICP-1']) {
      expect(hojaInsumos).toContain(esperado);
    }
    for (const esperado of ['FOLIO', 'REQ-0001', 'REQ-0002', 'Cementos E2E', 'SIN PROVEEDOR', 'OC-E2E-ICP-1']) {
      expect(hojaRequisiciones).toContain(esperado);
    }
    expect(hojaInsumos).not.toContain('REQ-0001');

    // --- 4. Costos ve la ingeniería; no la recalcula ni autoriza ---------------------------------
    const costos = await (await browser.newContext()).newPage();
    await entrarComo(costos, 'costos');
    await costos.goto('/solicitudes-cambio');
    await expect(costos.getByRole('button', { name: 'Autorizar' })).toHaveCount(0);
    await expect(costos.getByRole('button', { name: 'Nueva solicitud' })).toHaveCount(0);
    await costos.getByRole('tab', { name: 'Autorizadas' }).click();
    await costos.getByRole('row', { name: new RegExp(`${clave}.*Cambios de la semana`) })
      .getByRole('button', { name: /^Líneas de/ }).click();
    await costos.getByTestId('tab-ingenieria-para-compras').click();
    await expect(costos.getByTestId('fila-de-insumo')).toHaveCount(3);
    await expect(costos.getByTestId('ingenieria-recalcular')).toHaveCount(0);
    await expect(costos.getByTestId('ingenieria-csv')).toBeVisible();
    await expect(costos.getByTestId('ingenieria-excel')).toBeVisible();

    // --- el residente ve su solicitud, pero no la ingeniería para compras ----------------------
    const residente = await (await browser.newContext()).newPage();
    await entrarComo(residente, 'residente');
    await residente.goto('/solicitudes-cambio');
    await residente.getByRole('tab', { name: 'Autorizadas' }).click();
    await residente.getByRole('row', { name: new RegExp(`${clave}.*Cambios de la semana`) })
      .getByRole('button', { name: /^Líneas de/ }).click();
    await expect(residente.getByTestId('linea-de-solicitud')).toHaveCount(3);
    await expect(residente.getByTestId('tab-ingenieria-para-compras')).toHaveCount(0);
  });
});
