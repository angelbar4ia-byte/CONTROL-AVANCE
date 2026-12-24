-- ============================================================
-- ObraCtrl · 0229 · Sobrecosto mínimo
--
-- El mínimo es un configurable de la organización (`sobrecosto_minimo_pct`, en porcentaje sobre el costo directo) que fija Control de
-- obra. En una hoja, solo Control de obra puede bajar de ahí; al hacerlo autoriza ese piso para esa hoja, y es lo que se anota aquí.
-- La regla la aplica la API; la base cuida lo que no se puede deshacer: que nadie más se autorice a sí mismo.
-- ============================================================

alter table hoja_presupuesto
  add column minimo_autorizado_pct numeric(8,2) check (minimo_autorizado_pct >= 0),
  add column minimo_autorizado_por uuid references usuario(id) on delete set null,
  add column minimo_autorizado_en  timestamptz,
  add constraint ck_hoja_minimo_autorizado check ((minimo_autorizado_pct is null) = (minimo_autorizado_en is null));
comment on column hoja_presupuesto.minimo_autorizado_pct is
  'Hasta qué sobrecosto autorizó Control de obra bajar en esta hoja, en porcentaje sobre el costo directo (0229). Nulo: rige el de la organización.';

create function app.hoja_minimo_autorizado()
returns trigger language plpgsql as $$
begin
  if new.minimo_autorizado_pct is not null and app.current_rol() is distinct from 'control_obra' then
    raise exception 'Bajar del sobrecosto mínimo lo autoriza Control de obra.' using errcode = 'insufficient_privilege';
  end if;
  return new;
end;
$$;
create trigger tr_hoja_minimo_al_cambiar before update of minimo_autorizado_pct on hoja_presupuesto
  for each row when (new.minimo_autorizado_pct is distinct from old.minimo_autorizado_pct) execute function app.hoja_minimo_autorizado();
create trigger tr_hoja_minimo_al_crear before insert on hoja_presupuesto
  for each row when (new.minimo_autorizado_pct is not null) execute function app.hoja_minimo_autorizado();
