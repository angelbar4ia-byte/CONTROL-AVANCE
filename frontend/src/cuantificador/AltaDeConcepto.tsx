/**
 * Un concepto nuevo se PROPONE (flujo único, fase 1.4): medir pide a veces algo que el catálogo todavía no tiene. El Cuantificador lo propone con su
 * descripción y su unidad; queda pendiente en la bandeja de Control de obra, que lo revisa y, al autorizarlo, lo da de alta en el catálogo con su
 * clave definitiva. Sin botón de guardar: se propone en cuanto se elige la unidad con la descripción puesta (o con Intro).
 *
 * La unidad no es un adorno: decide el tipo de medición del concepto (m² área, m lineal, pza conteo).
 */

import { Plus, X } from 'lucide-react';
import { useState, type KeyboardEvent } from 'react';

import type { ErrorApi } from '@/api/cliente';
import { useListarUnidadesApiV1UnidadesGet } from '@/api/generado/catalogos/catalogos';
import { useProponerConceptoNuevoApiV1PropuestasDeEstructuraConceptosNuevosPost } from '@/api/generado/biblioteca-de-elementos/biblioteca-de-elementos';

interface Props {
  /** El capítulo del catálogo que se sugiere (el que más usan las partidas de la obra). */
  readonly capitulo?: string;
  /** Ya propuesto: queda pendiente en la bandeja de Control de obra. */
  readonly onPropuesto: (descripcion: string) => void;
  readonly onError: (mensaje: string) => void;
}

export function AltaDeConcepto({ capitulo, onPropuesto, onError }: Props) {
  const [abierto, setAbierto] = useState(false);
  const [clave, setClave] = useState('');
  const [descripcion, setDescripcion] = useState('');
  const [unidadId, setUnidadId] = useState('');
  const unidades = useListarUnidadesApiV1UnidadesGet(undefined, { query: { enabled: abierto, staleTime: 60_000 } });
  const crear = useProponerConceptoNuevoApiV1PropuestasDeEstructuraConceptosNuevosPost<ErrorApi>();

  const reiniciar = () => {
    setClave('');
    setDescripcion('');
    setUnidadId('');
  };

  async function crearYa(unidad: string) {
    if (descripcion.trim() === '' || unidad === '' || crear.isPending) return;
    try {
      await crear.mutateAsync({
        data: { descripcion: descripcion.trim(), unidad, clave_provisional: clave.trim() === '' ? undefined : clave.trim(), prefijo: capitulo },
      });
      const propuesto = descripcion.trim();
      reiniciar();
      setAbierto(false);
      onPropuesto(propuesto);
    } catch (err) {
      onError(err instanceof Error ? err.message : 'No se pudo proponer el concepto.');
      setUnidadId('');
    }
  }

  const alIntro = (e: KeyboardEvent) => {
    if (e.key === 'Enter') {
      e.preventDefault();
      void crearYa(unidadId);
    }
  };

  if (!abierto) {
    return (
      <button
        type="button"
        className="btn btn--ghost btn--sm"
        aria-label="Proponer concepto nuevo"
        onClick={() => setAbierto(true)}
      >
        <Plus size={13} aria-hidden /> Proponer concepto
      </button>
    );
  }

  return (
    <form
      className="alta-concepto"
      aria-label="Proponer concepto nuevo"
      onSubmit={(e) => e.preventDefault()}
    >
      <div className="alta-concepto__titulo">
        <span>Proponer concepto nuevo</span>
        <button
          type="button"
          className="btn btn--ghost btn--sm"
          aria-label="Cerrar propuesta de concepto"
          onClick={() => {
            reiniciar();
            setAbierto(false);
          }}
        >
          <X size={13} aria-hidden />
        </button>
      </div>
      <label>
        Clave provisional (opcional)
        <input value={clave} maxLength={20} onChange={(e) => setClave(e.target.value)} onKeyDown={alIntro} />
      </label>
      <label>
        Descripción
        <input value={descripcion} onChange={(e) => setDescripcion(e.target.value)} onKeyDown={alIntro} />
      </label>
      <label>
        Unidad
        <select
          value={unidadId}
          disabled={crear.isPending}
          onChange={(e) => {
            setUnidadId(e.target.value);
            void crearYa(e.target.value);
          }}
        >
          <option value="">Elige para proponer…</option>
          {(unidades.data ?? []).map((u) => (
            <option key={u.id} value={u.clave}>
              {u.clave} · {u.nombre}
            </option>
          ))}
        </select>
      </label>
      <p className="text-mute text-sm" style={{ margin: 0 }}>
        Se propone al elegir la unidad. Control de obra lo revisa y le da su clave definitiva; entonces entra al catálogo.
      </p>
    </form>
  );
}
