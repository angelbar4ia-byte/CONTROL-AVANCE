import { describe, expect, it } from 'vitest';

import {
  cotizacionDeEjemplo,
  direccionDelPrecioM2,
  errorDelPrecio,
  faltaPrecioPactado,
  leerMetros,
  leerPrecio,
  precioParaEnviar,
  puedeFijarPrecioM2,
  puedeFijarPrecioM2DeLaOrganizacion,
  quienFijoElPrecio,
} from './precioM2';

describe('precio por m² de la obra', () => {
  it('solo Control de obra y Costos lo fijan', () => {
    expect(puedeFijarPrecioM2('control_obra')).toBe(true);
    expect(puedeFijarPrecioM2('costos')).toBe(true);
    expect(puedeFijarPrecioM2('residente')).toBe(false);
    expect(puedeFijarPrecioM2('supervisor')).toBe(false);
    expect(puedeFijarPrecioM2('super_intendente')).toBe(false);
  });

  it('lee importes con signo de pesos y comas', () => {
    expect(leerPrecio('15000')).toBe(15000);
    expect(leerPrecio('$15,000.50')).toBe(15000.5);
    expect(leerPrecio(' 17 000 ')).toBe(17000);
  });

  it('rechaza cero, negativos, texto y más de dos decimales', () => {
    for (const malo of ['', '0', '0.00', '-5', 'abc', '12.345', '1e3', '12.']) {
      expect(leerPrecio(malo)).toBeNull();
    }
  });

  it('explica el error solo si ya se escribió algo', () => {
    expect(errorDelPrecio('')).toBeNull();
    expect(errorDelPrecio('15,000')).toBeNull();
    expect(errorDelPrecio('0')).toMatch(/mayor que cero/);
  });

  it('manda dos decimales exactos', () => {
    expect(precioParaEnviar(15000)).toBe('15000.00');
    expect(precioParaEnviar(15000.5)).toBe('15000.50');
  });

  it('cotiza de ejemplo m² por precio a centavos', () => {
    expect(cotizacionDeEjemplo(40, 15000)).toBe(600000);
    expect(cotizacionDeEjemplo(12.5, 17000)).toBe(212500);
    expect(cotizacionDeEjemplo(0.33, 100.01)).toBe(33.0);
  });

  it('lee los m² del ejemplo', () => {
    expect(leerMetros('40')).toBe(40);
    expect(leerMetros('0')).toBeNull();
    expect(leerMetros('x')).toBeNull();
  });

  it('enlaza a la pantalla solo cuando no hay precio pactado', () => {
    expect(faltaPrecioPactado('pactado')).toBe(false);
    expect(faltaPrecioPactado('organizacion')).toBe(true);
    expect(faltaPrecioPactado('lista')).toBe(true);
    expect(faltaPrecioPactado(undefined)).toBe(false);
  });

  it('arma la dirección con la obra', () => {
    expect(direccionDelPrecioM2('abc')).toBe('/precio-m2?obra=abc');
  });
});

describe('quién fijó el precio', () => {
  it('con nombre: lo dice; tú mismo: «tú»; sin nombre: respaldo; sin nadie: «alguien»', () => {
    expect(quienFijoElPrecio('u2', 'Carlos Control', 'u1')).toBe('Lo fijó Carlos Control');
    expect(quienFijoElPrecio('u1', 'Ana', 'u1')).toBe('Lo fijaste tú');
    expect(quienFijoElPrecio('u2', null, 'u1')).toBe('Lo fijó otra persona de Control o Costos');
    expect(quienFijoElPrecio('u2', '  ', 'u1')).toBe('Lo fijó otra persona de Control o Costos');
    expect(quienFijoElPrecio(null, null, 'u1')).toBe('Lo fijó alguien');
  });

  it('el valor de la organización lo fijan los mismos dos roles', () => {
    expect(puedeFijarPrecioM2DeLaOrganizacion('control_obra')).toBe(true);
    expect(puedeFijarPrecioM2DeLaOrganizacion('costos')).toBe(true);
    for (const rol of ['residente', 'supervisor', 'super_intendente'] as const) {
      expect(puedeFijarPrecioM2DeLaOrganizacion(rol)).toBe(false);
    }
  });
});
