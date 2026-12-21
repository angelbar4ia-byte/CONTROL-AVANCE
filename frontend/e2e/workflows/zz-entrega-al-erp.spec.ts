import { readFileSync } from 'node:fs';

import { entrarComo, expect, llamarApi, medidasPropias, solicitarApi, test } from '../infraestructura';

/**
 * Entrega al ERP externo (fase S6, D-660).
 *
 * El ERP que lleva el control de cambios y extraordinarios es externo y no se modifica: ObraCtrl
 * **entrega un archivo** con lo ya autorizado. Este spec recorre lo que ve la gente:
 *
 *  1. Una solicitud con dos líneas (más cantidad y un trabajo fuera de catálogo con cantidad única
 *     de `medidasPropias()`), autorizada por Control de obra.
 *  2. **Control** abre «Entrega al ERP» en la pantalla de solicitudes, elige la obra y ve la **vista
 *     previa**: dos líneas nuevas, el delta y el precio de Control en la de fuera de catálogo.
 *  3. **Generar y descargar** baja un CSV UTF-8 con BOM, coma y los encabezados fijos; la entrega
 *     queda en la bitácora con su huella, y la vista previa ya no ofrece lo entregado.
 *  4. **Re-exportar** pide confirmar («ya se entregaron antes»), la segunda entrega lleva la misma huella
 *     (mismo contenido), y de la bitácora se baja el JSON con su `esquema_version`.
 *  5. **Costos** entrega desde su propia pantalla y ve la misma bitácora; el **residente** no ve la sección
 *     ni la API le responde 403.
 *  6. El **Super intendente** (decisión del usuario) tiene entrada propia «Entrega al ERP» en su menú, ve la
 *     bitácora y exporta; **no** gana
 *     nada más: no puede autorizar una ampliación (eso sigue siendo de Control de obra).
 *
 * Es una obra nueva por corrida: no consume obras de la semilla.
 */

test.describe('Entrega al ERP externo', () => {
  test.setTimeout(150_000);

  test('vista previa, descarga con bitácora, re-exportación con aviso y roles', async ({ browser, request }) => {
    const clave = `ERP-${Date.now().toString(36).toUpperCase()}`;
    const { a: cantidadUnica } = medidasPropias();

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
    const excavacion = (await llamarApi<Actividad[]>(request, 'control', 'GET', `/obras/${obra.id}/actividades`)).find(
      (a) => a.concepto_clave === 'E2E-EXC',
    )!;

    // --- 1. Se pide y se autoriza (por API: la pantalla de solicitudes ya la cubren sus specs) ----
    const pedida = await solicitarApi(request, 'residente', 'POST', `/obras/${obra.id}/solicitudes-cambio`, {
      motivo: `Entrega al ERP ${clave}`,
      causa_propuesta: 'peticion_nueva_del_cliente',
      lineas: [
        { tipo: 'extra_catalogo', actividad_id: excavacion.id, cantidad: '130', justificacion: 'Falta el eje 3' },
        {
          tipo: 'fuera_catalogo',
          descripcion: `Registro pluvial ${clave}`,
          unidad_id: unidades.find((u) => u.clave === 'm2')!.id,
          cantidad: String(cantidadUnica),
          justificacion: 'Apareció al descubrir',
        },
      ],
    });
    expect(pedida.status()).toBe(201);
    const solicitudId = (await pedida.json()).id as string;
    const lineas = await llamarApi<{ id: string; tipo: string }[]>(
      request,
      'control',
      'GET',
      `/solicitudes-cambio/${solicitudId}/lineas`,
    );
    const resolver = await solicitarApi(request, 'control', 'POST', `/solicitudes-cambio/${solicitudId}/resolver`, {
      autorizada: true,
      causa: 'peticion_nueva_del_cliente',
      impacto: 'Sube el costo final; lo paga el cliente',
      orden_cambio: `OC-${clave}`,
      lineas: lineas
        .filter((l) => l.tipo === 'fuera_catalogo')
        .map((l) => ({ linea_id: l.id, autorizada: true, precio_unitario: '350.50' })),
    });
    expect(resolver.status(), await resolver.text()).toBe(200);

    // --- 2. Control: pestaña «Entrega al ERP» y vista previa ----------------------------------------
    const control = await (await browser.newContext({ acceptDownloads: true })).newPage();
    await entrarComo(control, 'control');
    await control.goto('/solicitudes-cambio');
    await control.getByRole('tab', { name: 'Entrega al ERP' }).click();
    const seccion = control.getByTestId('entrega-al-erp');
    await seccion.getByLabel('Obra').selectOption(obra.id);

    const filas = seccion.getByTestId('fila-de-entrega');
    await expect(filas).toHaveCount(2);
    const conteo = seccion.getByTestId('conteo-de-entrega');
    await expect(conteo).toContainText('Líneas 2');
    await expect(conteo).toContainText('Nuevas 2');
    await expect(conteo).toContainText('Ya entregadas 0');
    // Las hojas de compras (S4) viajan en el paquete; sin composición del catálogo salen vacías.
    await expect(conteo).toContainText('Insumos para compras 0');
    await expect(conteo).toContainText('Requisiciones 0');
    const fuera = filas.filter({ hasText: `Registro pluvial ${clave}` });
    await expect(fuera).toContainText('Fuera de catálogo');
    await expect(fuera).toContainText(String(cantidadUnica));
    await expect(fuera).toContainText(`OC-${clave}`);
    await expect(fuera).toContainText('El cliente');
    await expect(filas.filter({ hasText: 'Más cantidad' })).toContainText('30');
    // El diccionario de campos se despliega.
    await seccion.getByRole('button', { name: 'Diccionario de campos' }).click();
    await expect(seccion.getByTestId('diccionario-de-campos')).toContainText('id_linea');
    await expect(seccion.getByTestId('diccionario-de-campos')).toContainText('quien_paga');
    await expect(seccion.getByTestId('diccionario-de-campos')).toContainText('folio_requisicion');

    // --- 3. Generar y descargar: CSV con BOM, coma y encabezados fijos ------------------------------
    await seccion.getByLabel('Nota de la entrega (opcional)').fill('Corte de prueba');
    const [descarga] = await Promise.all([
      control.waitForEvent('download'),
      seccion.getByRole('button', { name: 'Generar y descargar' }).click(),
    ]);
    expect(descarga.suggestedFilename()).toMatch(/^entrega-erp-ERP-.*-0*\d+-v1\.0-lineas\.csv$/);
    const bytes = readFileSync((await descarga.path())!);
    expect([...bytes.subarray(0, 3)]).toEqual([0xef, 0xbb, 0xbf]);
    const lineasCsv = bytes.toString('utf-8').replace(/^\uFEFF/, '').trimEnd().split('\r\n');
    expect(lineasCsv).toHaveLength(3);
    expect(lineasCsv[0]!.startsWith('folio_solicitud,numero_linea,id_linea,id_solicitud,obra,')).toBe(true);
    expect(lineasCsv.join('\n')).toContain(`Registro pluvial ${clave}`);
    expect(lineasCsv.join('\n')).toContain('autorizado_por_control');

    await expect(seccion.getByTestId('aviso-entrega')).toContainText('registrada: 2 línea(s)');
    // Lo entregado ya no se ofrece como nuevo y la bitácora lo anota.
    await expect(seccion.getByText('No hay líneas autorizadas por entregar con estos filtros.')).toBeVisible();
    const bitacora = seccion.getByTestId('entrega-de-bitacora');
    await expect(bitacora).toHaveCount(1);
    await expect(bitacora).toContainText('Corte de prueba');
    await expect(bitacora).toContainText('Carlos Control');
    const huella = (await bitacora.locator('td.mono').textContent())!.trim();
    expect(huella).toMatch(/^[0-9a-f]{12}$/);

    // --- 4. Re-exportar pide confirmar; el mismo contenido tiene la misma huella ---------------------
    await seccion.getByLabel('Solo lo que aún no se ha entregado').uncheck();
    await expect(filas).toHaveCount(2);
    await expect(conteo).toContainText('Ya entregadas 2');
    await expect(filas.first()).toContainText('Entregada #');
    const generar = seccion.getByRole('button', { name: 'Generar y descargar' });
    await expect(generar).toBeDisabled();
    await expect(seccion.getByTestId('confirmar-reexportacion')).toContainText('Las 2 líneas ya se entregaron antes.');
    await seccion.getByTestId('confirmar-reexportacion').getByRole('checkbox').check();
    await expect(generar).toBeEnabled();
    await seccion.getByLabel('Formato').selectOption('json');
    const [descargaJson] = await Promise.all([control.waitForEvent('download'), generar.click()]);
    expect(descargaJson.suggestedFilename()).toMatch(/\.json$/);
    const paquete = JSON.parse(readFileSync((await descargaJson.path())!, 'utf-8'));
    expect(paquete.esquema_version).toBe('1.0');
    expect(paquete.entrega.filas).toBe(2);
    expect(paquete.entrega.filas_reexportadas).toBe(2);
    expect(paquete.entrega.hash_contenido.startsWith(huella)).toBe(true);
    expect(paquete.hojas.lineas.filas).toHaveLength(2);
    expect(Object.keys(paquete.hojas)).toEqual(['lineas', 'insumos_compras', 'requisiciones']);
    expect(paquete.entrega.filas_por_hoja).toEqual({ lineas: 2, insumos_compras: 0, requisiciones: 0 });
    expect(paquete.diccionario.lineas.length).toBe(paquete.hojas.lineas.campos.length);

    await expect(bitacora).toHaveCount(2);
    // De la bitácora se baja otra vez el mismo contenido, en otro formato.
    const numero = (await bitacora.first().locator('td').first().textContent())!.trim();
    const [descargaExcel] = await Promise.all([
      control.waitForEvent('download'),
      bitacora.first().getByRole('button', { name: `Bajar la entrega ${numero} en Excel` }).click(),
    ]);
    expect(descargaExcel.suggestedFilename()).toMatch(/\.xlsx$/);

    // --- 5. Costos entrega desde su pantalla y ve la misma bitácora ---------------------------------
    const costos = await (await browser.newContext()).newPage();
    await entrarComo(costos, 'costos');
    await costos.getByRole('link', { name: 'Entrega al ERP' }).click();
    await expect(costos).toHaveURL(/\/entrega-al-erp$/);
    const seccionCostos = costos.getByTestId('entrega-al-erp');
    await seccionCostos.getByLabel('Obra').selectOption(obra.id);
    await expect(seccionCostos.getByTestId('entrega-de-bitacora')).toHaveCount(2);

    // --- 6. El Super intendente exporta al ERP, pero no autoriza ampliaciones -------------------------
    const superIntendente = await (await browser.newContext({ acceptDownloads: true })).newPage();
    await entrarComo(superIntendente, 'superIntendente');
    // Entrada propia en su menú (no solo la pestaña de «Solicitud de cambio»): lleva a la pantalla de entrega.
    await superIntendente.goto('/torre');
    await superIntendente.getByRole('link', { name: 'Entrega al ERP' }).click();
    await expect(superIntendente).toHaveURL(/\/entrega-al-erp$/);
    await expect(superIntendente.getByRole('heading', { name: 'Entrega al ERP', level: 1 })).toBeVisible();
    const seccionSi = superIntendente.getByTestId('entrega-al-erp');
    await seccionSi.getByLabel('Obra').selectOption(obra.id);
    await expect(seccionSi.getByTestId('entrega-de-bitacora')).toHaveCount(2);
    await seccionSi.getByLabel('Solo lo que aún no se ha entregado').uncheck();
    await expect(seccionSi.getByTestId('fila-de-entrega')).toHaveCount(2);
    await seccionSi.getByTestId('confirmar-reexportacion').getByRole('checkbox').check();
    await seccionSi.getByLabel('Formato').selectOption('xlsx');
    const [descargaSi] = await Promise.all([
      superIntendente.waitForEvent('download'),
      seccionSi.getByRole('button', { name: 'Generar y descargar' }).click(),
    ]);
    expect(descargaSi.suggestedFilename()).toMatch(/^entrega-erp-ERP-.*-v1\.0\.xlsx$/);
    await expect(seccionSi.getByTestId('entrega-de-bitacora')).toHaveCount(3);
    await expect(seccionSi.getByTestId('entrega-de-bitacora').first()).toContainText('Silvia Superintendente');

    // Lo único que gana es exportar: una ampliación sigue siendo de Control de obra.
    const catalogo = await llamarApi<{ niveles: { id: string }[] }>(
      request, 'control', 'GET', '/solicitudes-cambio/catalogo',
    );
    const ampliacion = await solicitarApi(request, 'residente', 'POST', `/obras/${obra.id}/solicitudes-cambio`, {
      motivo: `Ampliación ${clave}`,
      causa_propuesta: 'mejora_de_proyecto',
      lineas: [
        {
          tipo: 'ampliacion',
          ampliacion_tipo: 'etapa',
          ampliacion_nivel_id: catalogo.niveles[0]!.id,
          descripcion: `Cochera ${clave}`,
          cantidad: '12',
          justificacion: 'Cochera',
        },
      ],
    });
    expect(ampliacion.status()).toBe(201);
    const ampliacionId = (await ampliacion.json()).id as string;
    const autorizaSi = await solicitarApi(request, 'superIntendente', 'POST', `/solicitudes-cambio/${ampliacionId}/resolver`, {
      autorizada: true,
      causa: 'mejora_de_proyecto',
      impacto: 'Etapa nueva',
      orden_cambio: `OC-AMP-${clave}`,
    });
    expect(autorizaSi.ok()).toBe(false);
    expect(await autorizaSi.text()).toContain('Control de obra');
    const sigueSinCrear = await llamarApi<{ etapa_creada_id: string | null }[]>(
      request, 'control', 'GET', `/solicitudes-cambio/${ampliacionId}/lineas`,
    );
    expect(sigueSinCrear.every((l) => l.etapa_creada_id === null)).toBe(true);

    // --- 7. El residente no ve la sección y la API le dice que no -----------------------------------
    const residente = await (await browser.newContext()).newPage();
    await entrarComo(residente, 'residente');
    await residente.goto('/solicitudes-cambio');
    await expect(residente.getByRole('heading', { name: 'Solicitud de cambio' })).toBeVisible();
    await expect(residente.getByRole('tab', { name: 'Entrega al ERP' })).toHaveCount(0);
    const negada = await solicitarApi(request, 'residente', 'GET', `/obras/${obra.id}/entrega-erp/vista-previa`);
    expect(negada.status()).toBe(403);
    const negadaBitacora = await solicitarApi(request, 'residente', 'GET', `/obras/${obra.id}/entregas-erp`);
    expect(negadaBitacora.status()).toBe(403);
  });
});
