"""Loads a task folder: ai/<uc>/tasks/<task_name>/{task.yaml, prompt.md, output_schema.json, evals/cases.json}."""
import json
import re
from dataclasses import dataclass
from pathlib import Path

import yaml
from jsonschema import Draft202012Validator

AI_ROOT = Path(__file__).resolve().parents[1]   # the ai/ folder, where task folders live
RUNS_DIR = AI_ROOT / '_runs'                      # local run output: results, rejects, batch state (git-ignored)

PLACEHOLDER = re.compile(r'\{\{\s*(\w+)\s*\}\}')
REQUIRED_KEYS = ['name', 'description', 'grain', 'key_columns', 'prompt_version', 'model', 'effort',
                 'max_tokens', 'input_sql', 'user_template', 'output']


@dataclass(frozen=True)
class Task:
    """Everything needed to run one task, read from its folder."""
    name: str
    folder: Path
    key_columns: list[str]
    prompt_version: str
    model: str
    effort: str
    max_tokens: int
    input_sql: str
    user_template: str
    system_prompt: str
    output_schema: dict
    s3_prefix: str

    @property
    def cases_path(self) -> Path:
        """Path of the eval cases file (evals/cases.json: a list of cases)."""
        return self.folder / 'evals' / 'cases.json'

    def render(self, row: dict) -> str:
        """Builds the user message: replaces each {{column}} in user_template with the row's value."""
        def value(match: re.Match) -> str:
            col = match.group(1)
            if col not in row:
                raise KeyError(f'{self.name}: user_template uses {{{{{col}}}}} but the input row has no column {col!r}')
            v = row[col]
            return '(none)' if v is None or v != v else str(v)   # v != v catches NaN
        return PLACEHOLDER.sub(value, self.user_template)

    def schema_error(self, output: dict) -> str | None:
        """Checks a reply against output_schema.json. Returns the first error, or None when the reply is valid."""
        error = next(Draft202012Validator(self.output_schema).iter_errors(output), None)
        return None if error is None else f'schema: {error.message} at {list(error.absolute_path)}'


def load_task(ref: str) -> Task:
    """Reads and checks a task folder. ref = '<uc>/<task_name>', e.g. 'uc6_sephora_skincare_reviews/uc6_task_template'."""
    uc, _, name = ref.replace('\\', '/').partition('/')
    folder = AI_ROOT / uc / 'tasks' / name
    if not name or not (folder / 'task.yaml').is_file():
        raise FileNotFoundError(f'No task at {folder}. Available: {list_tasks()}')
    spec = yaml.safe_load((folder / 'task.yaml').read_text(encoding='utf-8'))
    missing = [k for k in REQUIRED_KEYS if k not in spec]
    if missing:
        raise ValueError(f'{folder / "task.yaml"} is missing keys: {missing}')
    if spec['name'] != folder.name:
        raise ValueError(f'task.yaml name {spec["name"]!r} must equal its folder name {folder.name!r}')
    return Task(
        name=spec['name'],
        folder=folder,
        key_columns=list(spec['key_columns']),
        prompt_version=str(spec['prompt_version']),
        model=spec['model'],
        effort=spec['effort'],
        max_tokens=int(spec['max_tokens']),
        input_sql=spec['input_sql'].strip().rstrip(';'),
        user_template=spec['user_template'],
        system_prompt=(folder / 'prompt.md').read_text(encoding='utf-8').strip(),
        output_schema=json.loads((folder / 'output_schema.json').read_text(encoding='utf-8')),
        s3_prefix=spec['output']['s3_prefix'].strip('/'),
    )


def list_tasks() -> list[str]:
    """Returns every task as '<uc>/<task_name>'."""
    return sorted(f'{p.parent.parent.name}/{p.name}' for p in AI_ROOT.glob('*/tasks/*') if (p / 'task.yaml').is_file())
