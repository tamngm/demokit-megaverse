# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

Retail analytics demo: team uploads raw files to S3 → Athena raw tables (`src/loader`) → dbt (`dbt_demokit_pro`) → Power BI (`fabricspace/`). LLM enrichment tasks (`ai/`) read the dbt mart and write their results back to S3 as new raw data. Every artifact carries its use-case prefix (`uc1_zara_sales`, `uc3_retail_fashion`). Windows + PowerShell; use `.venv\Scripts\python.exe`.

## Rules that matter most
- **Plan first.** Sessions start in plan mode (`.claude/settings.json`). Present files, commands and risks; change nothing until the user says "approved"/"go"/"execute". A request ending in "SUGGEST" never executes.
- **Secrets never leave `.env` / `~/.aws/credentials`.** Enforced by `.claude/hooks/guard.py`. To see which settings exist, read `src/config.py`, not `.env`.

## Rules (check → instead)
- Raw CSV date columns → declare `string` in the DDL; parse in dbt with `try(date_parse(split_part(trim(col),' ',1),'%m/%d/%Y'))`.
- Joining on text keys → `lower()` both sides; never normalize case on one side only.
- Filtering "missing" text in Parquet made by `convert_csv_to_parquet.py` → empty cells are `''`, not NULL: use `NULLIF(trim(col), '') IS NOT NULL`, never `col IS NOT NULL` alone.
- New raw table → DDL in `src/loader/load_config/<uc>_*.sql` AND an entry in `models/sources.yml`, in the same change.
- Deleting or renaming a model → remove or rename its block in the folder's shared `.yml` in the same change.
- uc3 files go in `models/*/uc3_retail_fashion/`, uc1 files in `models/*/uc1_zara_sales/`; never nest one use case inside another.
- Flags from dates (`is_late`, …) → return NULL when an input date is NULL, not 0.
- Working on an AI task (`ai/`) → read `docs/ai-tasks.md` first.
- New AI task → copy `ai/<uc>/tasks/<uc>_task_template/` (never edit the template) to its own folder `ai/<uc>/tasks/<uc>_<short>_<name>/` (`task.yaml`, `prompt.md`, `output_schema.json`, `evals/cases.json`); shared code only in `ai/core/`, never dataset logic there.
- Changing a task's `prompt.md`, `user_template` or `output_schema.json` → bump `prompt_version` in `task.yaml` and re-run `--mode eval`.
- AI task `input_sql` → SELECT on `offybi_mart` only, and it follows the same SQL rules as dbt (`lower()` both sides, `NULLIF(trim(col), '')`).
- AI task output → objects in `output_schema.json` have `required` + `additionalProperties: false`. Result tables are the one exception to "`offybi_mart` = dbt only": `offybi_mart.<uc>_<short>_ai_<name>` (batch) and `…_sample`, every sample / batch run writes their DDL to `ai/<uc>/tasks/ddl/<task>.sql` (never hand-edit; never in `src/loader/load_config/`, which is for raw loading) and re-creates its own table; no `sources.yml` entry. A successful batch deletes the task's `_sample` files and drops the `_sample` table. The template runs like any task (keep a `LIMIT` in its `input_sql`).
- Running AI tasks → `--dry-run` with `--mode eval` is free and local. `--mode eval` calls the Claude API (small cost): ask first. `--mode sample` (≤ 100 rows, replaces the task's `_sample` S3 folder) and `--mode batch --yes` (real money, writes to S3) are run by the user, locally or with the `ai-batch-uc6` GitHub workflow.
- Checking dbt changes → `dbt parse` (local). `dbt run` / `dbt seed` / the loader touch Athena and S3: the user runs them, or they need explicit approval.
- Git: branches `feat/<uc>-<desc>`, `fix/<desc>`, `docs/<desc>`; never commit to `main` (blocked by hook). Team git steps: `git-how-to.md`.

## Commands
- Create raw tables: `.venv\Scripts\python.exe src\loader\create_athena_tbl.py <file.sql>` (the file's `DROP` lines recreate tables); AI result tables are created by the runner (by hand if needed: `… create_athena_tbl.py ai\<uc>\tasks\ddl\<task>.sql`)
- dbt (run inside `dbt_demokit_pro/`): `dbt parse` · `dbt seed -s <seed>` · `dbt run -s <model>+` · `dbt test -s <model>`
- AI tasks (repo root): `.venv\Scripts\python.exe -m ai.core.runner --list` · `… <uc>/<task> --mode eval|sample|batch [--dry-run] [--limit N] [--full] [--yes]` · `… <uc>/<task> --resume <run_id>` (details: `docs/ai-tasks.md`)

## Reference
@.claude/docs/data-platform.md

## Corrections log
When Claude gets something wrong, add a rule above (what to check → what to do instead) and one line here.
- 2026-10: status join failed (case changed on one side only) → "lower() both sides" rule.
- 2026-11: uc5 `quote_line_key` not unique (`quote_number IS NOT NULL` kept empty strings) → "NULLIF(trim(col), '')" rule.
