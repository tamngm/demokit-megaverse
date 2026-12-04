# AI tasks: enrich mart data with Claude

## 1. What happens in the `ai/` folder

Some answers are hidden in free text, where SQL cannot reach them. An **AI task** sends each row of a dbt mart table to Claude with a prompt, and gets back a structured answer.

Example: the template task `uc6_task_template` reads each skincare product's `highlights`:

```
['Good for: Dullness/Uneven Texture', 'AHA/Glycolic Acid', 'Good for: Acne/Blemishes', 'Best for Oily, Combo, Normal Skin']
```

and returns:

```json
{"benefit_claims": ["DULLNESS", "TEXTURE", "ACNE"], "claim_source": "highlights",
 "best_for_skin_types": ["oily", "combination", "normal"], "best_for_other": []}
```

The flow, for one task:

```
mart rows ──► Claude ──► checked JSON answers ──► every run: ai/_runs/ (local history)
                                              ├─► sample run (≤ 100 rows): S3 .../ai/<task>_sample/ ──► offybi_mart.<table>_sample
                                              └─► batch run (all rows):    S3 .../ai/<task>/        ──► offybi_mart.<table> ──► Power BI
```

```
ai/
  core/                          the engine (Python): don't edit
                                 runner.py (command line, modes) · results.py (results files) · ddl.py (Athena tables)
  <uc>/tasks/<uc>_task_template/ a complete working example: copy it, don't edit it
  <uc>/tasks/<task>/             one folder per task: your work here
  <uc>/tasks/ddl/<task>.sql      the task's Athena tables, written by each sample / batch run (don't edit)
  _runs/                         local output of your runs (not in git)
```

## 2. Before you start

```powershell
git checkout main
git pull
.venv\Scripts\Activate.ps1                 # activate the venv, as always
uv pip show anthropic                      # must show the version in requirements.txt (anthropic==2.15.0)
uv pip install anthropic==2.15.0           # only if it is missing or another version
```

Your `.env` needs `ANTHROPIC_API_KEY` (ask the team lead). Never commit it or paste it anywhere.

Run every command from the repo root.

## 3. Start a new AI task

**Branch**: `git checkout -b feat/uc6-<desc>-ai`. For the rest of the git steps, see [git-how-to.md](../git-how-to.md).

**Folder**: copy the template into a new task folder. Never edit the template itself.

```powershell
Copy-Item -Recurse ai\uc6_sephora_skincare_reviews\tasks\uc6_task_template ai\uc6_sephora_skincare_reviews\tasks\uc6_sph_<name>
```

The template is a complete, working task (product benefit claims). Run its eval once to see how everything fits together (section 4, with `uc6_task_template` as the task). Then, in your copy:

1. In `task.yaml`, delete the `TEMPLATE` comment at the top and set `name:` to the new folder name. Then change `description`, `grain`, `key_columns`, `input_sql`, `user_template` and `output` (replace `uc6_task_template` / `template` with your task name).
2. Rewrite `prompt.md`, `output_schema.json` and `evals/cases.json` for your question.

The template runs like any task, S3 and Athena included (tables `offybi_mart.uc6_sph_ai_template` and `…_sample`): use it to test the AI infrastructure end to end. Its `input_sql` has a `LIMIT` to keep a test batch cheap; remove it in your copy.

Inside are 4 files, and they are all you edit:

| File | What it does |
|---|---|
| `task.yaml` | Which rows go to Claude, how each row is written, which model, where results go. |
| `prompt.md` | The instructions Claude follows, the same for every row. |
| `output_schema.json` | The exact shape of the answer. Claude is forced to follow it. |
| `evals/cases.json` | Test cases: an input and the answer you expect. |

### task.yaml

The template's `task.yaml`, shortened (yours will have your own name, SQL and output):

```yaml
name: uc6_task_template              # = folder name
key_columns: [product_id]            # identifies a row, used to join results back to the mart
prompt_version: v1                   # bump when prompt.md, user_template or output_schema.json changes
model: claude-opus-5-5
effort: low                          # low / medium / high: how much Claude thinks
max_tokens: 16000                    # answer limit, thinking included

input_sql: |                         # SELECT on offybi_mart only; one row = one call to Claude
  SELECT product_id, product_name, highlights, substr(ingredients, 1, 2000) AS ingredients
  FROM offybi_mart.uc6_dim_sph_product_info
  WHERE lower(primary_category) = 'skincare'

user_template: |                     # the message for one row: each {{column}} gets that row's value
  <product>
  Product Name: {{product_name}}
  Highlights: {{highlights}}
  </product>

output:
  s3_prefix: data/offybi/sephora_skincare_reviews/ai/uc6_task_template   # where batch results go; yours: .../ai/uc6_sph_<name>
  athena_table: offybi_mart.uc6_sph_ai_template                         # yours: offybi_mart.uc6_sph_ai_<name>
```

Sample runs use the same folder and table name plus `_sample`. The runner checks both names: the folder must be `.../ai/<task name>`, the table `offybi_mart.<…>_ai_<…>`.

`prompt.md` holds the instructions and is the same for every row. `user_template` holds the data and is different for every row. An empty value is shown to Claude as `(none)`. In `input_sql`, follow the dbt SQL rules: `lower()` on both sides of a text join, and `NULLIF(trim(col), '')` for missing text.

### prompt.md

Define every output field and every allowed value. Give a mapping table when the input uses fixed wording (`Good for: Acne/Blemishes` → `ACNE`). Say what to do when the input doesn't tell (an empty list, `none`), so Claude doesn't guess.

### output_schema.json

A JSON schema with `type`, `enum`, `properties`, `items`, `required` and `description`. Every object lists all its fields in `required` and has `"additionalProperties": false`. Use `enum` for anything you will filter or count on in Power BI.

### evals/cases.json

A list of cases. Each case is one input row and the answer a person decided is correct:

```json
{
  "id": "no_highlights_inferred",
  "note": "Highlights empty: claims inferred from name + ingredients.",
  "input": {"product_id": "t_null", "product_name": "Hydrating Hyaluronic Acid Serum",
            "highlights": null, "ingredients": "Water, Sodium Hyaluronate, Glycerin"},
  "expected": {"claim_source": "inferred", "best_for_skin_types": []},
  "expected_contains": {"benefit_claims": ["DRYNESS"]}
}
```

- `input`: the same columns as `input_sql`.
- `expected`: fields that must be **exactly** equal. Use it when the input fixes the answer, as with codes taken from tags.
- `expected_contains`: list fields that must **include** these values. Use it when Claude has to judge, as with codes inferred from ingredients.

Only check fields that have one right answer. Leave out free text and scores.

## 4. Run it

Run these in order. Each step is cheap compared with the next. Replace `uc6_sph_<name>` with your task folder (or `uc6_task_template` to try the template).

```powershell
# 1. free: checks the files and prints the first message Claude would get
python -m ai.core.runner uc6_sephora_skincare_reviews/uc6_sph_<name> --mode eval --dry-run

# 2. cents: runs the eval cases through Claude (see section 5)
python -m ai.core.runner uc6_sephora_skincare_reviews/uc6_sph_<name> --mode eval

# 3. cents: 5 real rows (max 100) -> ai\_runs\<task>\<run_id>\results.parquet and table offybi_mart.uc6_sph_ai_<name>_sample
python -m ai.core.runner uc6_sephora_skincare_reviews/uc6_sph_<name> --mode sample --limit 5

# 4. free: how many rows a batch would send, and the estimated tokens
python -m ai.core.runner uc6_sephora_skincare_reviews/uc6_sph_<name> --mode batch --dry-run
```

`python -m ai.core.runner --list` shows all tasks.

**Tables.** There is no separate step to create them. Every sample or batch run writes `ai\<uc>\tasks\ddl\<task>.sql` from `output_schema.json` (both tables, to read and check; don't edit it), then re-creates its own table in Athena before writing its results. `--dry-run` writes the file only.

**Sample table.** Each sample run replaces `offybi_mart.uc6_sph_ai_<name>_sample` (its S3 folder `.../ai/<task>_sample/`). It never touches the batch table. The history of every run stays in `ai\_runs\`.

**The batch** (`--mode batch --yes`) costs real money and writes to S3. Only the use-case owner runs it, after the PR is merged. It is incremental: it sends only the rows that are new, whose input changed (`input_hash`), or whose `prompt_version` / `model` changed, then merges the answers into `offybi_mart.uc6_sph_ai_<name>` (one row per key, newest answer wins). Rejected rows are sent again by the next batch. `--full` re-sends every row and keeps only that run's answers (use it to drop products that left the mart). If the terminal closes during a batch, `--resume <run_id>` finishes it.

After a successful batch, the sample is cleaned from the mart: the files in `.../ai/<task>_sample/` are deleted and `offybi_mart.uc6_sph_ai_<name>_sample` is dropped. The next sample run re-creates it.

**GitHub workflow (uc6 only).** Actions → `ai-batch-uc6` → Run workflow, with the task folder name (or `uc6_task_template` to test) and `sample` (rows: 1–100) or `batch`. A batch waits for approval (environment `ai-batch-uc6`). `ai\_runs\<task>\` of each run is kept as an artifact. GitHub stops a job after 6 h: if a batch was still running, run the workflow again with `resume_from_run` = the stopped run's id; it finishes the same batch without paying again. Needs repository secrets `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`, `ANTHROPIC_API_KEY` and variables `AWS_REGION`, `ATHENA_OUTPUT_LOCATION`, `ATHENA_WORKGROUP`, `S3_BUCKET_NAME`.

## 5. Evals: test and improve the prompt

An eval is a unit test for the prompt. Run it after **every** change to the prompt, schema, template, model or effort.

**Read the terminal:**

```
[good_for_and_best_for_tags] ok
[no_highlights_inferred] ok
[tags_but_no_good_for] FAIL claim_source = 'none', expected 'inferred'

uc6_task_template v1: 2/3 cases passed -> ...\evals\cases_output.json
```

- `ok`: the case passed.
- `FAIL`: Claude answered, but differently from what you expected.
- `ERROR`: there is no usable answer (see section 6).

**Read the details** in `evals/cases_output.json`, next to `cases.json`. For each case it shows `input`, `expected` and Claude's `output` side by side, so you can see what went wrong. It is overwritten on every run.

**Fix one thing at a time, then rerun:**

- **Claude misunderstood:** make `prompt.md` clearer and bump `prompt_version` (`v1` → `v2`).
- **The expected answer was wrong:** fix the case in `cases.json`. Don't bump the version.

**Bump `prompt_version`** whenever `prompt.md`, `user_template` or `output_schema.json` changes. Every result row and every eval run records it, so you can tell which prompt produced an answer.

**Compare versions** in the history (one line per run):

```powershell
Import-Csv ai\_runs\uc6_sph_<name>\eval_history.csv | Format-Table
```

```
run_id           prompt_version passed total failed_cases
20261202_101500  v1             2      3     tags_but_no_good_for
20261202_104000  v2             3      3
```

**When is the prompt good enough?** Stop tuning when all of these hold:

1. **Enough real cases:** you have 20 to 50 cases, mostly real rows, and they include the tricky ones (empty input, unusual wording, traps).
2. **Stable:** all cases pass on two runs in a row. Claude can vary a little between runs.
3. **No regressions:** a new version passes everything the previous version passed. Check this in the history.
4. **Real rows look right:** a `--mode sample` run on real rows gives answers you agree with. If one is wrong, add that row as a new case and go back to the loop.

A 100% pass rate means the prompt agrees with your labels. If two people disagree on a label, the definition in `prompt.md` still needs work.

**Open a PR** with the task folder, and paste the pass rate (`passed` in `cases_output.json`) in the description.

## 6. Troubleshooting

Rows without a valid answer go to `ai\_runs\<task>\<run_id>\rejects.jsonl`, with the reason.

| Message | Fix |
|---|---|
| `max_tokens reached` | Raise `max_tokens`, lower `effort`, or send less text. |
| `schema: …` | `prompt.md` and `output_schema.json` describe different fields or values. Align them. |
| `user_template uses {{x}} but the input row has no column 'x'` | Add `x` to `input_sql` (or to the eval case `input`). |
| `input_sql must return the key columns` | Add the `key_columns` to the SELECT. |
| Athena `COLUMN_NOT_FOUND` | A column in `input_sql` doesn't exist. Check the mart model's `.yml`. |
| `API error 4xx` | Check `ANTHROPIC_API_KEY` in `.env` and the `model` id. |
| `No module named 'ai'` / `'src'` | Run from the repo root, with `python -m ai.core.runner`. |
| `no valid JSON in reply`, or anything else | Ask the `ai/core` maintainer. |
