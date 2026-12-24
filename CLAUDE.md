# ObraCtrl

Control de avance de obra para vivienda en serie. Monorepo sin herramienta de
workspaces: cada carpeta se instala y se prueba por separado.

- `backend/`: FastAPI, Python 3.11. `domain/` (reglas puras) ← `application/`
  (casos de uso y puertos) ← `adapters/` (API, repos SQL, exportación).
- `frontend/`: React + Vite. El cliente de la API se genera, no se escribe.
- `database/`: migraciones SQL planas, RLS y pruebas SQL.
- `mobile/`: Expo + PowerSync.
- `openapi/openapi.json`: el contrato entre backend y clientes.

La fuente de verdad de las reglas es `MD/ObraCtrl-especificacion-tecnica.md`; los
`§` del código apuntan ahí. Es largo: busca la sección, no lo leas entero.
`MD/AGENTS.md` tiene los principios de arquitectura y coordinación. Las guías por
área que enlaza (`MD/02` a `MD/06`) y las §12.6 y §12.11 de la especificación aún
usan rutas de una estructura anterior (`services/api`, `apps/web`).

## Convenciones

- Código, comentarios, mensajes de error, pruebas y commits van en español.
- Commits: `tipo(área): qué cambia`, por ejemplo `fix(programacion): …`.
- Sin lógica de negocio en controladores ni en componentes de React: va en
  `domain/`. `lint-imports` verifica la dirección de las dependencias.
- Un dato que falta se dice («Sin precio», «Sin semana activa»); no se inventa ni
  se muestra como cero.

## Comandos

Backend, desde `backend/`:

```bash
pip install -e ".[dev]" -c constraints.txt
pytest tests/domain -q                    # no necesita base
ruff check . && lint-imports
python scripts/verificar_contrato.py      # contrato al día
python scripts/verificar_compatibilidad.py
```

`mypy src` tiene deuda conocida y no bloquea el CI: no agregues errores nuevos.

Las pruebas de integración necesitan Postgres 16 con PostGIS (la migración 0057
crea la extensión) y **sin estas variables no se recogen**, así que un `pytest` en
verde sin ellas no probó los repos:

```bash
export DATABASE_URL=postgresql://postgres:postgres@localhost:5432/obractrl
export DATABASE_URL_ADMIN=postgresql+asyncpg://postgres:postgres@localhost:5432/obractrl
export DATABASE_URL_TEST=postgresql+asyncpg://obractrl_api:ci@localhost:5432/obractrl
bash ../database/scripts/migrar.sh
psql "$DATABASE_URL" -c "alter role obractrl_api with password 'ci'"
pytest -q
```

Pruebas SQL de aislamiento, desde la raíz y sobre una base recién migrada (los
restos de pytest hacen fallar alguna): `bash database/scripts/probar.sh`.

Frontend, desde `frontend/`:

```bash
npm ci
npm run typecheck && npm run lint && npm test
npm run e2e              # humo, sin backend
npm run e2e:workflows    # necesita base sembrada, API y auth falsa
```

Para los workflows, sigue el job `e2e-workflows` de `.github/workflows/ci.yml`:
ahí están las variables y el orden de arranque. La API, la auth falsa
(`frontend/e2e/soporte/auth-falsa.mjs`) y la semilla deben apuntar a la **misma**
base, y `vite build` debe correr con las `VITE_*` de esa prueba. Casi todos los
specs cambian el estado de su obra: se corren con `--retries=0`.

## Si cambias la API

1. `python scripts/verificar_contrato.py --escribir` desde `backend/`.
2. `npm run api:generar` desde `frontend/`.
3. Incluye en el commit `openapi/openapi.json` y `frontend/src/api/generado/`,
   que no se editan a mano.

Los cambios deben ser aditivos: la app móvil publicada no se actualiza a voluntad.

## Si cambias la base

- Migración nueva: `database/migrations/<siguiente número>_<nombre>.sql` y su baja
  con el mismo nombre en `migrations/down/`. No edites una que ya esté en `main`.
- Toda tabla lleva `org_id` y políticas RLS. El rol `obractrl_api` no es dueño, así
  que RLS le aplica; las pruebas de repos corren con él.
- Si cambia el alcance de un rol, cambia también `mobile/sync-rules.yaml`.
- Las migraciones se aplican antes de publicar el backend que las usa.

## Reglas que se rompen fácil

- Las fechas de una actividad asignada a contratista no se mueven solas: cambian
  con una reprogramación.
- `precio_destajo` es una porción de `precio_unitario`; nunca lo supera.
- `fecha_termino` es exclusiva: inicio más duración, contada en días laborables.
- En los cierres, `autorizar` (Supervisor) y `validar` (Control de obra) son pasos
  distintos. En cuantificación, catálogo y presupuestos autoriza Control de obra.
