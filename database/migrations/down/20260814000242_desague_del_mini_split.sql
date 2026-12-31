-- Baja de 0242 · el desagüe del mini split. Los recorridos de PVC HD regresan a 4" y la sanitaria vuelve a ir de 2" a 6".
alter table instalacion_hidrosanitaria_zona drop constraint if exists ck_instalacion_hidrosanitaria_diametro;
update instalacion_hidrosanitaria_zona set diametro = '4' where elemento_clave = 'REC-SAN' and diametro in ('1/2', '3/4');
alter table instalacion_hidrosanitaria_zona add constraint ck_instalacion_hidrosanitaria_diametro check (
  diametro is null
  or (elemento_clave = 'REC-HID' and diametro in ('1/2', '3/4', '1'))
  or (elemento_clave = 'REC-SAN' and diametro in ('2', '3', '4', '6'))
);
comment on table instalacion_hidrosanitaria_zona is
  'Salida de un aparato (punto) o recorrido de tubería (línea) de la instalación hidráulica o sanitaria medido en el plano; los conceptos salen del catálogo y el exceso del recorrido se paga con EJ-870…876 propuestos (0153).';
