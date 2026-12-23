/** Los tipos del servidor que usan los niveles por altura de piso a techo, con nombres cortos. */

import type {
  HojaDeLaObra as Hoja,
  NivelDePisoATecho as Nivel,
  NivelesDePisoATechoDeLaObra,
  PartidaElegible as Partida,
  PlantaDeLaObra as Planta,
  PlantaDelCatalogo,
} from '@/api/generado/modelo';

export type NivelDePisoATecho = Nivel;
export type HojaDeLaObra = Hoja;
export type PlantaDeLaObra = Planta;
export type PartidaElegible = Partida;
export type NivelDelCatalogoLike = PlantaDelCatalogo;
export type NivelesDeLaObra = NivelesDePisoATechoDeLaObra;
