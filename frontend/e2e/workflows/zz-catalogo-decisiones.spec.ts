import type { APIRequestContext, Page } from '@playwright/test';

import { entrarComo, expect, llamarApi, test, type Rol } from '../infraestructura';

/**
 * Decisiones del catálogo guía (P4).
 *  1. La clave definitiva del artefacto la fija solo Control de obra: Costos la ve bloqueada y propone la suya; Control la confirma.
 *  2. La unidad y la familia son catálogos propios: Costos da de alta una desde la pantalla del artefacto y queda elegida; un residente solo elige.
 *  3. La partida de una solicitud rechazada queda «por reasignar»; el residente le pone el concepto correcto y lo medido se conserva.
 *  4. Poner un concepto del catálogo en la obra es de Control y Costos; los demás ven la explicación y piden con «Crear concepto»
 *     (también supervisor y superintendente).
 */

interface Escena {
  readonly obraId: string;
  readonly planoId: string;
  readonly sufijo: string;
}

async function prepararObra(request: APIRequestContext): Promise<Escena> {
  const sufijo = `${Date.now().toString(36).toUpperCase()}${Math.floor(Math.random() * 1000)}`;
  const clusters = await llamarApi<{ id: string; clave: string }[]>(request, 'control', 'GET', '/clusters');
  const prototipos = await llamarApi<{ id: string; clave: string }[]>(request, 'control', 'GET', '/prototipos');
  const usuarios = await llamarApi<{ id: string; nombre: string }[]>(request, 'control', 'GET', '/usuarios');
  const obra = await llamarApi<{ id: string }>(request, 'control', 'POST', '/obras', {
    residente_id: usuarios.find((u) => u.nombre === 'Rosa Residente')!.id,
    cluster_id: clusters.find((c) => c.clave === 'CLU-E2E')!.id,
    prototipo_id: prototipos.find((p) => p.clave === 'CAS-E2E')!.id,
    clave: `CDC-${sufijo}`,
  });
  const plano = await llamarApi<{ id: string }>(request, 'control', 'POST', `/obras/${obra.id}/planos`, {
    nombre: `Decisiones ${sufijo}`,
    archivo_url: `planos/decisiones-${sufijo}.dwg`,
  });
  return { obraId: obra.id, planoId: plano.id, sufijo };
}

async function abrir(page: Page, rol: Rol, e: Escena): Promise<void> {
  await page.setViewportSize({ width: 1280, height: 900 });
  await entrarComo(page, rol);
  await page.goto(`/cuantificador?obra=${e.obraId}&plano=${e.planoId}`);
}

async function abrirArtefacto(page: Page, rol: Rol, e: Escena, nombre: string) {
  await abrir(page, rol, e);
  await page.getByRole('tablist', { name: 'Panel lateral' }).getByRole('tab', { name: /^Artefacto/ }).click();
  await page.getByRole('navigation', { name: 'Plantillas de muro' }).getByRole('button', { name: new RegExp(nombre) }).click();
  return page.getByRole('region', { name: 'Artefacto', exact: true });
}

async function crearPlantilla(request: APIRequestContext, nombre: string): Promise<string> {
  const p = await llamarApi<{ id: string }>(request, 'control', 'POST', '/muro-plantillas', { nombre, tipo: 'tabique', material: 'tabique_rojo', ubicacion: 'interior' });
  return p.id;
}

interface Partida {
  id: string;
  concepto_clave: string;
  por_reasignar?: boolean;
  solicitud_de_concepto_estado: string | null;
}
const partidasDe = (request: APIRequestContext, obraId: string) => llamarApi<Partida[]>(request, 'control', 'GET', `/obras/${obraId}/actividades`);

test.describe('Cuantificador · decisiones del catálogo guía', () => {
  test.setTimeout(150_000);

  test('la clave definitiva es de Control de obra: Costos propone, Control confirma', async ({ page, browser, request }) => {
    const e = await prepararObra(request);
    const nombre = `Artefacto clave ${e.sufijo}`;
    const id = await crearPlantilla(request, nombre);
    const propuesta = `PROP-${e.sufijo}`.slice(0, 40);
    const area = await abrirArtefacto(page, 'costos', e, nombre);
    await expect(area.getByLabel('Clave del artefacto')).toBeDisabled();
    await expect(area.getByTestId('clave-de-control')).toBeVisible();
    await expect(area.getByRole('button', { name: 'Confirmar como definitiva' })).toHaveCount(0);
    await area.getByLabel('Clave propuesta del artefacto').fill(propuesta);
    await area.getByRole('button', { name: 'Guardar cambios' }).click();
    await expect.poll(async () => (await llamarApi<{ clave: string | null; clave_propuesta: string | null }>(request, 'control', 'GET', `/muro-plantillas/${id}`)).clave_propuesta).toBe(propuesta);
    expect((await llamarApi<{ clave: string | null }>(request, 'control', 'GET', `/muro-plantillas/${id}`)).clave).toBeNull();
    // Por la API, Costos tampoco puede fijarla: 403 claro.
    const rechazo = await llamarApi(request, 'costos', 'PUT', `/muro-plantillas/${id}`, { nombre, clave: `X-${e.sufijo}`, tipo: 'tabique', material: 'tabique_rojo', ubicacion: 'interior' }).then(
      () => 'aceptada',
      (err: Error) => err.message,
    );
    expect(rechazo).toContain('403');

    // Control confirma la propuesta como definitiva.
    const contexto = await browser.newContext({ baseURL: test.info().project.use.baseURL });
    const areaControl = await abrirArtefacto(await contexto.newPage(), 'control', e, nombre);
    await expect(areaControl.getByLabel('Clave del artefacto')).toBeEnabled();
    await areaControl.getByRole('button', { name: 'Confirmar como definitiva' }).click();
    await expect(areaControl.getByLabel('Clave del artefacto')).toHaveValue(propuesta);
    await areaControl.getByRole('button', { name: 'Guardar cambios' }).click();
    await expect.poll(async () => (await llamarApi<{ clave: string | null }>(request, 'control', 'GET', `/muro-plantillas/${id}`)).clave).toBe(propuesta);
    await contexto.close();
  });

  test('Costos da de alta una unidad y una familia desde el artefacto; un residente solo elige', async ({ page, browser, request }) => {
    const e = await prepararObra(request);
    const nombre = `Artefacto catálogo ${e.sufijo}`;
    const id = await crearPlantilla(request, nombre);
    const unidad = `u${e.sufijo}`.slice(0, 12);
    const familia = `Fam ${e.sufijo}`.slice(0, 40);
    const area = await abrirArtefacto(page, 'costos', e, nombre);
    const selUnidad = area.getByLabel('Unidad del artefacto', { exact: true });
    await selUnidad.selectOption({ label: '+ Dar de alta una nueva…' });
    await area.getByLabel('Unidad del artefacto: nueva').fill(unidad);
    await area.getByRole('button', { name: 'Dar de alta' }).click();
    await expect(selUnidad).toHaveValue(unidad);
    const selFamilia = area.getByLabel('Familia del artefacto', { exact: true });
    await selFamilia.selectOption({ label: '+ Dar de alta una nueva…' });
    await area.getByLabel('Familia del artefacto: nueva').fill(familia);
    await area.getByRole('button', { name: 'Dar de alta' }).click();
    await expect(selFamilia).toHaveValue(familia);
    await area.getByRole('button', { name: 'Guardar cambios' }).click();
    await expect.poll(async () => (await llamarApi<{ unidad: string; familia: string }>(request, 'control', 'GET', `/muro-plantillas/${id}`)).unidad).toBe(unidad);
    expect((await llamarApi<{ familia: string }>(request, 'control', 'GET', `/muro-plantillas/${id}`)).familia).toBe(familia);
    const unidades = await llamarApi<{ clave: string }[]>(request, 'control', 'GET', '/artefacto-catalogos/unidades');
    expect(unidades.some((u) => u.clave === unidad)).toBe(true);

    // Un residente ve las unidades dadas de alta, pero no puede dar de alta otra: ni en la pantalla ni por la API.
    const contexto = await browser.newContext({ baseURL: test.info().project.use.baseURL });
    const paginaRes = await contexto.newPage();
    const areaRes = await abrirArtefacto(paginaRes, 'residente', e, nombre);
    await expect(areaRes.getByLabel('Unidad del artefacto', { exact: true }).locator('option', { hasText: 'Dar de alta' })).toHaveCount(0);
    await contexto.close();
    const alta = await llamarApi(request, 'residente', 'POST', '/artefacto-catalogos/unidades', { clave: `r${e.sufijo}`.slice(0, 12), nombre: 'No' }).then(
      () => 'creada',
      (err: Error) => err.message,
    );
    expect(alta).toContain('403');
  });

  test('la partida de una solicitud rechazada queda por reasignar y el residente le pone el concepto correcto', async ({ page, request }) => {
    const e = await prepararObra(request);
    const opciones = await llamarApi<{ unidades: { id: string; clave: string; nombre: string }[] }>(request, 'control', 'GET', '/cuantificador/opciones-de-solicitud');
    const enObra = await partidasDe(request, e.obraId);
    const catalogo = await llamarApi<{ concepto_id: string; clave: string; unidad: string | null; actividad_id: string | null }[]>(
      request,
      'control',
      'GET',
      `/cuantificador/catalogo-de-conceptos?obra_id=${e.obraId}&limite=100`,
    );
    const correcto = catalogo.find((c) => !c.actividad_id && !enObra.some((a) => a.concepto_clave === c.clave) && opciones.unidades.some((u) => u.clave === c.unidad || u.nombre === c.unidad));
    expect(correcto, 'el catálogo tiene un concepto fuera de la obra con una unidad de las de solicitud').toBeDefined();
    const unidad = opciones.unidades.find((u) => u.clave === correcto!.unidad || u.nombre === correcto!.unidad)!;
    const clave = `RCH-${e.sufijo}`;
    const solicitud = await llamarApi<{ solicitud_id: string; actividad_id: string }>(request, 'residente', 'POST', '/cuantificador/solicitudes-de-concepto', {
      clave,
      descripcion: `Duplicado ${e.sufijo}`,
      unidad_id: unidad.id,
      obra_id: e.obraId,
    });
    await llamarApi(request, 'control', 'POST', `/propuestas-de-estructura/${solicitud.solicitud_id}/rechazar`, { motivo: 'Ya existe en el catálogo' });
    const rechazada = (await partidasDe(request, e.obraId)).find((a) => a.id === solicitud.actividad_id)!;
    expect(rechazada.por_reasignar).toBe(true);

    await abrir(page, 'residente', e);
    await page.getByRole('tablist', { name: 'Panel lateral' }).getByRole('tab', { name: /^Presupuesto/ }).click();
    const expandir = page.getByRole('button', { name: 'Expandir todo el árbol' });
    if (await expandir.isVisible()) await expandir.click();
    await expect(page.getByTestId('por-reasignar').first()).toBeVisible();
    await page.getByRole('button', { name: new RegExp(`^Reasignar el concepto de ${clave}`, 'i') }).click();
    const hoja = page.getByRole('dialog', { name: 'Reasignar concepto' });
    await hoja.getByLabel('Buscar el concepto correcto').fill(correcto!.clave);
    await hoja.getByRole('button', { name: new RegExp(correcto!.clave) }).first().click();
    await expect(hoja).toBeHidden();
    await expect.poll(async () => (await partidasDe(request, e.obraId)).find((a) => a.id === solicitud.actividad_id)?.concepto_clave).toBe(correcto!.clave);
    expect((await partidasDe(request, e.obraId)).find((a) => a.id === solicitud.actividad_id)?.por_reasignar).toBe(false);
  });

  test('poner un concepto en la obra es de Control y Costos; supervisor y superintendente solicitan como los residentes', async ({ page, request }) => {
    const e = await prepararObra(request);
    const enObra = await partidasDe(request, e.obraId);
    const catalogo = await llamarApi<{ concepto_id: string; clave: string; actividad_id: string | null }[]>(
      request,
      'control',
      'GET',
      `/cuantificador/catalogo-de-conceptos?obra_id=${e.obraId}&limite=100`,
    );
    const ajeno = catalogo.find((c) => !c.actividad_id && !enObra.some((a) => a.concepto_clave === c.clave))!;
    expect(ajeno).toBeDefined();
    for (const rol of ['residente', 'supervisor', 'superIntendente'] as const) {
      const respuesta = await llamarApi(request, rol, 'POST', `/obras/${e.obraId}/cuantificador/conceptos/${ajeno.concepto_id}/actividad`).then(
        () => 'puesta',
        (err: Error) => err.message,
      );
      expect(respuesta, rol).toContain('403');
    }
    // En pantalla: el supervisor ve la explicación y puede pedir un concepto nuevo.
    await abrir(page, 'supervisor', e);
    const barra = page.getByRole('region', { name: 'Paletas de herramientas' });
    await barra.getByRole('button', { name: 'Línea', exact: true }).click();
    const c = (await page.getByRole('img', { name: 'Plano con sus trazos' }).boundingBox())!;
    await page.mouse.click(c.x + c.width * 0.74, c.y + c.height * 0.8);
    await page.mouse.click(c.x + c.width * 0.92, c.y + c.height * 0.8);
    const alta = page.getByRole('dialog', { name: 'Guardar línea' });
    await expect(alta.getByRole('button', { name: 'Crear concepto' })).toBeVisible();
    await alta.getByRole('button', { name: 'Elegir uno existente del catálogo' }).click();
    const guia = page.getByRole('dialog', { name: 'Elegir concepto' });
    await expect(guia.getByTestId('aviso-sin-poner')).toBeVisible();

    // Costos sí lo pone en la obra.
    await llamarApi(request, 'costos', 'POST', `/obras/${e.obraId}/cuantificador/conceptos/${ajeno.concepto_id}/actividad`);
    expect((await partidasDe(request, e.obraId)).some((a) => a.concepto_clave === ajeno.clave)).toBe(true);
    for (const rol of ['supervisor', 'superIntendente'] as const) {
      const opciones = await llamarApi<{ unidades: { id: string }[] }>(request, rol, 'GET', '/cuantificador/opciones-de-solicitud');
      await llamarApi(request, rol, 'POST', '/cuantificador/solicitudes-de-concepto', { clave: `${rol === "supervisor" ? "SUP" : "SIN"}-${e.sufijo}`, descripcion: `Pedido ${rol}`, unidad_id: opciones.unidades[0]!.id });
    }
  });
});
