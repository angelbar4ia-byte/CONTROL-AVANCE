/**
 * El catálogo de tipos de espacio (0177, fase 3.2): los 13 tipos base de la organización más los que Control de obra agregue, cada uno con el acabado típico del cuarto
 * (acabado de muro por cara, altura del azulejo, piso, plafón y altura libre). Un tipo se edita para TODA la organización o se ajusta SOLO en esta obra (lo que el ajuste
 * deja vacío se hereda del catálogo). Desde la 0188 cada acabado (piso, plafón, muro interior y azulejo) puede apuntar a un CONCEPTO del catálogo en m²: con él elegido genera
 * una partida con cantidad por el espacio; sin él, solo describe el cuarto. Abajo se lista lo que genera cada espacio y lo que no cuenta con su aviso. Los demás roles leen.
 */

import { useMemo, useState } from 'react';

import type { ErrorApi } from '@/api/cliente';
import { queryClient } from '@/app/queryClient';
import { useListarConceptosApiV1ConceptosGet, useListarUnidadesApiV1UnidadesGet } from '@/api/generado/catalogos/catalogos';
import {
  useAcabadosDeLosEspaciosApiV1ObrasObraIdAcabadosDeEspacioGet,
  useAjustarTipoDeEspacioDeLaObraApiV1ObrasObraIdTiposDeEspacioClavePut,
  useBorrarTipoDeEspacioApiV1TiposDeEspacioTipoIdDelete,
  useCambiarTipoDeEspacioApiV1TiposDeEspacioTipoIdPut,
  useCrearTipoDeEspacioApiV1TiposDeEspacioPost,
  useTiposDeEspacioApiV1TiposDeEspacioGet,
  useTiposDeEspacioDeLaObraApiV1ObrasObraIdTiposDeEspacioGet,
} from '@/api/generado/espacios/espacios';
import type { TipoDeEspacioDelCatalogo } from '@/api/generado/modelo';

import {
  ACABADOS_CON_CONCEPTO,
  BORRADOR_DE_TIPO_VACIO,
  type BorradorDeTipo,
  borradorDeTipo,
  esUnidadDeSuperficie,
  peticionDeAcabado,
  peticionDeTipo,
  resumenDeAcabado,
} from './tiposDeEspacio';

interface Props {
  readonly obraId: string;
  readonly puedeEditar: boolean;
  readonly onCambio: (aviso: string) => void;
  readonly onError: (mensaje: string) => void;
}

type Alcance = 'organizacion' | 'obra';

function refrescar() {
  void queryClient.invalidateQueries({ predicate: (q) => JSON.stringify(q.queryKey).includes('tipos-de-espacio') });
  void queryClient.invalidateQueries({ predicate: (q) => JSON.stringify(q.queryKey).includes('/espacios') });
  void queryClient.invalidateQueries({ predicate: (q) => JSON.stringify(q.queryKey).includes('acabados-de-espacio') });
}

const mensaje = (err: unknown, defecto: string): string => (err instanceof Error ? err.message : defecto);

const CAMPOS_DE_TEXTO: ReadonlyArray<readonly [keyof BorradorDeTipo, string]> = [
  ['muro_cara_interior', 'Muro, cara interior'],
  ['muro_cara_exterior', 'Muro, cara exterior'],
  ['piso', 'Piso'],
  ['plafon', 'Plafón'],
];

export function CatalogoDeTiposDeEspacio({ obraId, puedeEditar, onCambio, onError: avisarError }: Props) {
  const [error, setError] = useState<string | null>(null);
  const onError = (m: string) => {
    setError(m);
    avisarError(m);
  };
  const deLaObra = useTiposDeEspacioDeLaObraApiV1ObrasObraIdTiposDeEspacioGet(obraId, { query: { enabled: obraId !== '' } });
  const deLaOrganizacion = useTiposDeEspacioApiV1TiposDeEspacioGet();
  const crear = useCrearTipoDeEspacioApiV1TiposDeEspacioPost<ErrorApi>();
  const cambiar = useCambiarTipoDeEspacioApiV1TiposDeEspacioTipoIdPut<ErrorApi>();
  const borrar = useBorrarTipoDeEspacioApiV1TiposDeEspacioTipoIdDelete<ErrorApi>();
  const ajustar = useAjustarTipoDeEspacioDeLaObraApiV1ObrasObraIdTiposDeEspacioClavePut<ErrorApi>();
  const conceptos = useListarConceptosApiV1ConceptosGet(undefined, { query: { staleTime: 60_000 } });
  const unidades = useListarUnidadesApiV1UnidadesGet(undefined, { query: { staleTime: 60_000 } });
  const acabados = useAcabadosDeLosEspaciosApiV1ObrasObraIdAcabadosDeEspacioGet(obraId, { query: { enabled: obraId !== '' } });
  // Solo se ofrecen los conceptos que se miden en m²: un acabado se cobra por superficie.
  const conceptosDeSuperficie = useMemo(() => {
    const deSuperficie = new Set((unidades.data ?? []).filter((u) => esUnidadDeSuperficie(u.clave)).map((u) => u.id));
    return (conceptos.data ?? []).filter((c) => c.unidad_id !== undefined && c.unidad_id !== null && deSuperficie.has(c.unidad_id));
  }, [conceptos.data, unidades.data]);
  const [editando, setEditando] = useState<string | 'nuevo' | null>(null);
  const [alcance, setAlcance] = useState<Alcance>('organizacion');
  const [borrador, setBorrador] = useState<BorradorDeTipo>(BORRADOR_DE_TIPO_VACIO);
  const tipos: readonly TipoDeEspacioDelCatalogo[] = deLaObra.data ?? [];

  function abrir(t: TipoDeEspacioDelCatalogo | null) {
    setAlcance('organizacion');
    if (t === null) {
      setBorrador(BORRADOR_DE_TIPO_VACIO);
      setEditando('nuevo');
      return;
    }
    // Se edita primero el valor de la organización; al elegir «solo esta obra» el formulario parte de lo que ya rige en la obra.
    const org = deLaOrganizacion.data?.find((o) => o.clave === t.clave) ?? t;
    setBorrador(borradorDeTipo(org));
    setEditando(t.clave);
  }

  function alElegirAlcance(a: Alcance, t: TipoDeEspacioDelCatalogo) {
    setAlcance(a);
    const org = deLaOrganizacion.data?.find((o) => o.clave === t.clave) ?? t;
    setBorrador(borradorDeTipo(a === 'obra' ? t : org));
  }

  async function guardar(t: TipoDeEspacioDelCatalogo | null) {
    setError(null);
    try {
      if (t === null) {
        const r = peticionDeTipo(borrador);
        if (!r.ok) return onError(r.error);
        await crear.mutateAsync({ data: r.peticion });
        onCambio(`Tipo «${r.peticion.nombre}» agregado al catálogo.`);
      } else if (alcance === 'obra') {
        const r = peticionDeAcabado(borrador);
        if (!r.ok) return onError(r.error);
        await ajustar.mutateAsync({ obraId, clave: t.clave, data: r.peticion });
        onCambio(`«${t.nombre}» ajustado solo en esta obra.`);
      } else {
        const r = peticionDeTipo(borrador);
        if (!r.ok) return onError(r.error);
        const org = deLaOrganizacion.data?.find((o) => o.clave === t.clave);
        await cambiar.mutateAsync({ tipoId: org?.id ?? t.id, data: r.peticion });
        onCambio(`«${r.peticion.nombre}» cambiado para toda la organización.`);
      }
      setEditando(null);
      refrescar();
    } catch (err) {
      onError(mensaje(err, 'No se pudo guardar el tipo de espacio.'));
    }
  }

  async function quitarAjuste(t: TipoDeEspacioDelCatalogo) {
    try {
      await ajustar.mutateAsync({
        obraId,
        clave: t.clave,
        data: {
          muro_cara_interior: null,
          muro_cara_exterior: null,
          azulejo_altura_m: null,
          piso: null,
          plafon: null,
          altura_libre_m: null,
          piso_concepto_id: null,
          plafon_concepto_id: null,
          muro_concepto_id: null,
          azulejo_concepto_id: null,
        },
      });
      refrescar();
      onCambio(`«${t.nombre}» vuelve al catálogo en esta obra.`);
    } catch (err) {
      onError(mensaje(err, 'No se pudo quitar el ajuste.'));
    }
  }

  async function quitar(t: TipoDeEspacioDelCatalogo) {
    try {
      await borrar.mutateAsync({ tipoId: t.id });
      refrescar();
      onCambio(`Tipo «${t.nombre}» borrado del catálogo.`);
    } catch (err) {
      onError(mensaje(err, 'No se pudo borrar el tipo.'));
    }
  }

  const formulario = (t: TipoDeEspacioDelCatalogo | null) => (
    <div className="zonas-losa__form" role="group" aria-label={t === null ? 'Nuevo tipo de espacio' : `Tipo de espacio ${t.nombre}`}>
      {t !== null && puedeEditar && (
        <div className="row" style={{ gap: 12 }} role="radiogroup" aria-label="Alcance del cambio">
          <label className="text-sm">
            <input type="radio" name={`alcance-${t.clave}`} checked={alcance === 'organizacion'} onChange={() => alElegirAlcance('organizacion', t)} /> Toda la organización
          </label>
          <label className="text-sm">
            <input type="radio" name={`alcance-${t.clave}`} checked={alcance === 'obra'} onChange={() => alElegirAlcance('obra', t)} /> Solo esta obra
          </label>
        </div>
      )}
      {(t === null || alcance === 'organizacion') && (
        <label className="mct__campo">
          Nombre del tipo
          <input className="input" aria-label="Nombre del tipo" value={borrador.nombre} onChange={(e) => setBorrador({ ...borrador, nombre: e.target.value })} />
        </label>
      )}
      {CAMPOS_DE_TEXTO.map(([campo, etiqueta]) => (
        <label key={campo} className="mct__campo">
          {etiqueta}
          <input className="input" aria-label={etiqueta} value={borrador[campo]} onChange={(e) => setBorrador({ ...borrador, [campo]: e.target.value })} />
        </label>
      ))}
      <label className="mct__campo">
        Altura del azulejo (m)
        <input
          className="input"
          inputMode="decimal"
          aria-label="Altura del azulejo (m)"
          value={borrador.azulejo_altura_m}
          onChange={(e) => setBorrador({ ...borrador, azulejo_altura_m: e.target.value })}
        />
      </label>
      <label className="mct__campo">
        Altura libre (m)
        <input
          className="input"
          inputMode="decimal"
          aria-label="Altura libre (m)"
          value={borrador.altura_libre_m}
          onChange={(e) => setBorrador({ ...borrador, altura_libre_m: e.target.value })}
        />
      </label>
      <fieldset className="mct__campo" aria-label="Conceptos de los acabados" data-testid="conceptos-de-acabado">
        <legend className="text-xs">Concepto con que se cobra cada acabado (genera una partida con cantidad por el espacio)</legend>
        {ACABADOS_CON_CONCEPTO.map(({ campo, rotulo, ayuda }) => (
          <label key={campo} className="mct__campo">
            {`Concepto de ${rotulo.toLowerCase()}`}
            <select className="input" aria-label={`Concepto de ${rotulo.toLowerCase()}`} value={borrador[campo]} onChange={(e) => setBorrador({ ...borrador, [campo]: e.target.value })}>
              <option value="">Sin concepto (solo describe)</option>
              {conceptosDeSuperficie.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.clave} · {c.descripcion}
                </option>
              ))}
              {borrador[campo] !== '' && !conceptosDeSuperficie.some((c) => c.id === borrador[campo]) && <option value={borrador[campo]}>Concepto elegido</option>}
            </select>
            <span className="text-mute text-xs">{ayuda}</span>
          </label>
        ))}
        <p className="text-mute text-xs">
          Solo conceptos en m². ¿No está el concepto? Propónlo desde el Árbol («Agregar concepto»): Control de obra lo autoriza por la bandeja y le asigna su clave.
        </p>
      </fieldset>
      {t !== null && alcance === 'obra' && <p className="text-mute text-xs">Lo que dejes vacío se hereda del catálogo de la organización.</p>}
      <div className="row" style={{ gap: 6 }}>
        <button type="button" className="btn btn--sm btn--primary" onClick={() => void guardar(t)}>
          Guardar tipo
        </button>
        <button type="button" className="btn btn--sm" onClick={() => setEditando(null)}>
          Cancelar
        </button>
      </div>
    </div>
  );

  return (
    <section className="zonas-losa" aria-label="Tipos de espacio" data-testid="tipos-de-espacio">
      <div className="estacion__subencabezado">
        <span className="estacion__subtitulo">Tipos de espacio</span>
        {puedeEditar && editando === null && (
          <button type="button" className="btn btn--sm" onClick={() => abrir(null)}>
            Nuevo tipo
          </button>
        )}
      </div>
      <p className="text-mute text-xs">
        Cada tipo trae el acabado típico del cuarto. Se cambia para toda la organización o solo en esta obra. Un acabado con concepto elegido genera una partida con cantidad por el espacio; sin concepto solo describe el cuarto.
        {!puedeEditar && ' Solo Control de obra lo edita.'}
      </p>
      {error !== null && (
        <div className="text-sm" role="alert" data-testid="error-de-tipos">
          {error}
        </div>
      )}
      {editando === 'nuevo' && formulario(null)}
      {tipos.map((t) => (
        <div key={t.clave} data-testid="tipo-de-espacio" data-tipo={t.clave}>
          <div className="row" style={{ gap: 6, flexWrap: 'wrap', alignItems: 'center' }}>
            <strong>{t.nombre}</strong>
            {t.base ? <span className="badge badge--outline">Base</span> : <span className="badge badge--outline">Propio</span>}
            {t.ajustado === true && <span className="badge badge--ok">Ajustado en esta obra</span>}
            <span className="text-mute text-xs">{resumenDeAcabado(t)}</span>
            {puedeEditar && editando !== t.clave && (
              <>
                <button type="button" className="btn btn--sm" aria-label={`Editar el tipo ${t.nombre}`} onClick={() => abrir(t)}>
                  Editar
                </button>
                {t.ajustado === true && (
                  <button type="button" className="btn btn--sm" aria-label={`Quitar el ajuste de ${t.nombre} en esta obra`} onClick={() => void quitarAjuste(t)}>
                    Quitar ajuste
                  </button>
                )}
                {!t.base && (t.en_uso ?? 0) === 0 && (
                  <button type="button" className="btn btn--sm" aria-label={`Borrar el tipo ${t.nombre}`} onClick={() => void quitar(t)}>
                    Borrar
                  </button>
                )}
              </>
            )}
          </div>
          {editando === t.clave && formulario(t)}
        </div>
      ))}
      {(acabados.data ?? []).length > 0 && (
        <div data-testid="acabados-de-los-espacios" role="group" aria-label="Lo que generan los acabados de los espacios">
          <div className="estacion__subencabezado">
            <span className="estacion__subtitulo">Lo que generan los acabados</span>
          </div>
          {(acabados.data ?? []).map((l) => (
            <div key={`${l.espacio_id}|${l.acabado}|${l.origen_id}`} className="row" style={{ gap: 6, flexWrap: 'wrap' }} data-testid="acabado-de-espacio" data-cuenta={l.cuenta ? 'si' : 'no'}>
              <strong>{l.espacio_nombre}</strong>
              <span className="text-xs">{l.rotulo}</span>
              {l.concepto_clave !== null && l.concepto_clave !== undefined && <span className="mono text-xs">{l.concepto_clave}</span>}
              {l.cuenta ? (
                <span className="text-xs">
                  {Number(l.cantidad).toFixed(2)} {l.unidad}
                  {l.partida_nombre ? ` · ${l.partida_nombre}` : ''}
                </span>
              ) : (
                <span className="badge badge--warn" role="status">
                  No cuenta
                </span>
              )}
              {l.aviso !== null && l.aviso !== undefined && <span className="text-mute text-xs">{l.aviso}</span>}
            </div>
          ))}
        </div>
      )}
    </section>
  );
}
