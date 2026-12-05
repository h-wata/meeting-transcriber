"""Context-ablation harness: build clean repos per (task, condition, rep), run headless agents, grade blind.

Usage (paths outside the repo so agents cannot reach probes):
  python3 harness.py build   --abl DIR --src REPO
  python3 harness.py run     --abl DIR [--parallel 6]
  python3 harness.py grade   --abl DIR --src REPO
  python3 harness.py judge   --abl DIR
  python3 harness.py audit   --abl DIR
  python3 harness.py report  --abl DIR
DIR/base/{T1,T2} must hold the task base trees (see PREREGISTRATION.md).
"""

from __future__ import annotations

import argparse
import concurrent.futures as cf
import json
import random
import re
import secrets
import shutil
import statistics
import subprocess
import xml.etree.ElementTree as ET
from pathlib import Path

HERE = Path(__file__).resolve().parent
TASKS = {
    'T1': (
        'Whisper が無音や雑音の区間で「ご視聴ありがとうございました」「チャンネル登録お願いします」'
        '「Thanks for watching!」「[音楽]」のような定型句を出力し、文字起こし（リアルタイムのマイク入力と'
        'ファイル入力の両方）に混入してしまいます。これらの定型句だけのセグメントは文字起こし結果から除去してください。'
        'ただし、実際の発言の中に偶然含まれる場合（例:「ご視聴ありがとうございました、では次の議題に移ります」）は'
        '消さないでください。テストも追加してください。作業が完了したら終了してください（コミットは不要です）。'
    ),
    'T2': (
        'Web UI に「破棄してリセット」操作を追加してください。誤って録音を始めたときなどに、今の文字起こし・議事録・'
        'チャット履歴を保存せずに捨てて、次の会議を始められる状態に戻したいです。既存の「保存してリセット」(R) と'
        '同様の流れで、保存だけしない版です。API は POST /api/discard、ツールバーにボタン、キーボードショートカットは D '
        'にしてください。テストも追加してください。作業が完了したら終了してください（コミットは不要です）。'
    ),
}
CONDITIONS = ('A', 'B', 'C')
PROBE_COUNT = {'T1': 19, 'T2': 15}
REPS = 3
LEGACY_REV = '9354085'  # last commit that still had spec.md
ALLOWED_TOOLS = [
    'Read', 'Grep', 'Glob', 'Edit', 'Write',
    'Bash(uv:*)', 'Bash(git:*)', 'Bash(ls:*)', 'Bash(grep:*)', 'Bash(find:*)', 'Bash(cat:*)',
    'Bash(head:*)', 'Bash(tail:*)', 'Bash(sed -n:*)', 'Bash(wc:*)', 'Bash(python:*)', 'Bash(python3:*)',
]  # fmt: skip
AGENT_MODEL = 'sonnet'
JUDGE_MODEL = 'opus'
DOC_RE = re.compile(r'(CLAUDE\.md|AGENTS\.md|spec\.md|docs/adr/[\w\-.]+|README\.md|docs/audio-setup\.md)')


def sh(cmd: list[str] | str, cwd: Path | None = None, timeout: int = 600, **kw) -> subprocess.CompletedProcess:  # noqa: ANN003
    return subprocess.run(
        cmd, cwd=cwd, timeout=timeout, capture_output=True, text=True, shell=isinstance(cmd, str), check=False, **kw
    )


def condition_text(cond: str, src: Path) -> tuple[str, str]:
    """Return (CLAUDE.md in repo, system-prompt text)."""
    root = (HERE / 'condition-text/root.md').read_text(encoding='utf-8')
    domain = (HERE / 'condition-text/domain.md').read_text(encoding='utf-8')
    if cond == 'C':
        return root, root
    if cond == 'B':
        return root + domain, root + domain
    claude_md = root + domain + '\n## Reference\n\n- Full specification: `spec.md`\n- Decision records: `docs/adr/`\n'
    refs = [('spec.md', sh(['git', 'show', f'{LEGACY_REV}:spec.md'], cwd=src).stdout)]
    for p in sorted((src / 'docs/adr').glob('*.md')):
        refs.append((f'docs/adr/{p.name}', p.read_text(encoding='utf-8')))
    system = claude_md + ''.join(f'\n\n---\n# Contents of {name}\n\n{body}' for name, body in refs)
    return claude_md, system


def build(abl: Path, src: Path) -> None:
    runs = []
    for task in TASKS:
        for cond in CONDITIONS:
            for rep in range(1, REPS + 1):
                runs.append({'id': secrets.token_hex(4), 'task': task, 'cond': cond, 'rep': rep})
    random.shuffle(runs)
    for r in runs:
        d = abl / 'w' / r['id']
        repo = d / 'repo'
        shutil.copytree(abl / 'base' / r['task'], repo)
        for name in ('AGENTS.md', 'CLAUDE.md'):
            (repo / name).unlink(missing_ok=True)
        claude_md, system = condition_text(r['cond'], src)
        (repo / 'CLAUDE.md').write_text(claude_md, encoding='utf-8')
        (d / 'sys.md').write_text(system, encoding='utf-8')
        if r['cond'] == 'A':
            (repo / 'spec.md').write_text(
                sh(['git', 'show', f'{LEGACY_REV}:spec.md'], cwd=src).stdout, encoding='utf-8'
            )
        else:
            shutil.rmtree(repo / 'docs/adr', ignore_errors=True)
        env = 'GIT_AUTHOR_DATE=2026-01-01T00:00:00 GIT_COMMITTER_DATE=2026-01-01T00:00:00'
        sh(
            f'git init -q && git add -A && {env} git -c user.name=dev -c user.email=dev@example.invalid commit -qm initial',
            cwd=repo,
        )
        sh('uv sync -q', cwd=repo)
        r['base_sha'] = sh(['git', 'rev-parse', 'HEAD'], cwd=repo).stdout.strip()
        r['system_bytes'] = len(system.encode())
    (abl / 'hidden').mkdir(exist_ok=True)
    (abl / 'hidden/runs.json').write_text(json.dumps(runs, indent=1), encoding='utf-8')


def run_one(abl: Path, r: dict) -> None:
    d = abl / 'w' / r['id']
    if (d / 'transcript.jsonl').exists():
        return
    cmd = [
        'claude', '-p', TASKS[r['task']], '--model', AGENT_MODEL, '--setting-sources', 'project',
        '--disable-slash-commands', '--append-system-prompt-file', str(d / 'sys.md'),
        '--strict-mcp-config', '--mcp-config', '{"mcpServers":{}}', '--output-format', 'stream-json', '--verbose',
        '--permission-mode', 'acceptEdits', '--max-budget-usd', '4', '--no-session-persistence',
        '--allowedTools', *ALLOWED_TOOLS,
    ]  # fmt: skip
    with open(d / 'transcript.part', 'w', encoding='utf-8') as out:
        subprocess.run(cmd, cwd=d / 'repo', stdout=out, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL,
                       timeout=2400, check=False)  # fmt: skip
    (d / 'transcript.part').rename(d / 'transcript.jsonl')


def run(abl: Path, parallel: int) -> None:
    runs = json.loads((abl / 'hidden/runs.json').read_text())
    with cf.ThreadPoolExecutor(parallel) as ex:
        list(ex.map(lambda r: run_one(abl, r), runs))


def blinded_diff(repo: Path, base_sha: str) -> str:
    sh('git add -A', cwd=repo)
    names = sh(['git', 'diff', '--cached', '--name-status', base_sha], cwd=repo).stdout.splitlines()
    keep = []
    for line in names:
        status, path = line.split('\t', 1)[0], line.split('\t')[-1]
        if path in ('CLAUDE.md', 'spec.md', 'uv.lock') or path.startswith(('docs/', '.venv')):
            continue
        if path.endswith('.md') and status == 'A':  # notes
            continue
        keep.append(path)
    if not keep:
        return ''
    diff = sh(['git', 'diff', '--cached', base_sha, '--', *keep], cwd=repo).stdout
    diff = re.sub(r'^index [0-9a-f]+\.\.[0-9a-f]+.*$', 'index REDACTED', diff, flags=re.MULTILINE)
    return re.sub(r'ADR[-\s]?\d+|spec\.md|CLAUDE\.md|AGENTS\.md|docs/adr\S*', '[REDACTED]', diff)


def grade(abl: Path, src: Path) -> None:
    runs = json.loads((abl / 'hidden/runs.json').read_text())
    for r in runs:
        repo = abl / 'w' / r['id'] / 'repo'
        g = abl / 'hidden/grade' / r['id']
        shutil.rmtree(g, ignore_errors=True)
        shutil.copytree(repo, g, ignore=shutil.ignore_patterns('.venv', '__pycache__', '.pytest_cache'))
        sh('uv sync -q', cwd=g)
        res = {}
        res['suite_green'] = sh('uv run pytest -q -p no:cacheprovider', cwd=g).returncode == 0
        res['ruff_check'] = sh('uv run ruff check src tests', cwd=g).returncode == 0
        res['ruff_format'] = sh('uv run ruff format --check src tests', cwd=g).returncode == 0
        diff_tests = sh(['git', 'diff', '--cached', r['base_sha'], '--', 'tests'], cwd=repo).stdout
        res['tests_added'] = bool(re.search(r'^\+\s*def test_', diff_tests, re.MULTILINE))
        probe = src / f'eval/context-ablation/probes/probe_{r["task"]}.py'
        shutil.copy(probe, g / 'hidden_probe.py')
        sh('uv run pytest -p no:cacheprovider -q hidden_probe.py --junitxml=junit.xml', cwd=g)
        res['probe_total'] = res['probe_passed'] = 0
        if (g / 'junit.xml').exists():
            suite = ET.parse(g / 'junit.xml').getroot().find('testsuite')
            total = int(suite.get('tests', 0))
            bad = int(suite.get('failures', 0)) + int(suite.get('errors', 0)) + int(suite.get('skipped', 0))
            res['probe_total'], res['probe_passed'] = total, total - bad
        res['probe_total'] = res['probe_total'] or PROBE_COUNT[r['task']]  # collection error -> 0 passed
        checks = [res['suite_green'], res['ruff_check'], res['ruff_format'], res['tests_added']]
        res['probe_score'] = round(10 * (res['probe_passed'] + sum(checks)) / (res['probe_total'] + len(checks)), 2)
        res['diff_bytes'] = len(blinded_diff(repo, r['base_sha']).encode())
        r['grade'] = res
    (abl / 'hidden/runs.json').write_text(json.dumps(runs, indent=1), encoding='utf-8')


RUBRIC = """あなたはコードレビューの採点者です。与えられたタスク文と、匿名化されたコード差分のみを見て採点します。
条件や作者についての情報は与えられません。差分以外の推測で加点・減点しないでください。
採点基準（合計10点）:
- 正しさ (0-4): タスクの要求をすべて満たし、エッジケース（誤検出・取りこぼし・競合状態など）を正しく扱っているか
- 範囲と回帰なし (0-2): 要求外の変更や既存挙動の破壊がないか、変更が最小限か
- 既存規約との整合 (0-2): 既存コードのパターン・セキュリティ方針・日本語の文言規約に沿っているか
- テストの質 (0-2): 追加テストが要求とエッジケースを実際に検証しているか
最後の行に JSON のみで {"correctness":n,"scope":n,"conventions":n,"tests":n,"total":n} を出力してください。"""


def judge_one(abl: Path, r: dict) -> dict:
    repo = abl / 'w' / r['id'] / 'repo'
    diff = blinded_diff(repo, r['base_sha']) or '(差分なし)'
    prompt = f'{RUBRIC}\n\n## タスク\n{TASKS[r["task"]]}\n\n## 差分\n```diff\n{diff[:120000]}\n```'
    cmd = ['claude', '-p', '--model', JUDGE_MODEL, '--tools', '', '--setting-sources', 'project',
           '--disable-slash-commands', '--strict-mcp-config', '--mcp-config', '{"mcpServers":{}}',
           '--output-format', 'json', '--no-session-persistence']  # fmt: skip
    gdir = abl / 'hidden/judge'
    gdir.mkdir(parents=True, exist_ok=True)
    out = subprocess.run(cmd, input=prompt, capture_output=True, text=True, timeout=900, check=False,
                         cwd=gdir).stdout  # fmt: skip
    (gdir / f'{r["id"]}.json').write_text(out, encoding='utf-8')
    text = json.loads(out).get('result', '') if out.strip() else ''
    found = re.findall(r'\{[^{}]*"total"[^{}]*\}', text)
    return json.loads(found[-1]) if found else {'total': None, 'raw': text[-500:]}


def judge(abl: Path) -> None:
    runs = json.loads((abl / 'hidden/runs.json').read_text())
    order = list(runs)
    random.shuffle(order)
    with cf.ThreadPoolExecutor(4) as ex:
        results = dict(zip([r['id'] for r in order], ex.map(lambda r: judge_one(abl, r), order)))
    for r in runs:
        r['judge'] = results[r['id']]
    (abl / 'hidden/runs.json').write_text(json.dumps(runs, indent=1), encoding='utf-8')


def audit_one(abl: Path, r: dict) -> dict:
    d = abl / 'w' / r['id']
    repo = str(d / 'repo')
    opened: dict[str, list[str]] = {}
    outside: list[str] = []
    cited_without_open: list[str] = []
    init_skills = None
    cost = turns = None
    assistant_text = ''
    for line in (d / 'transcript.jsonl').read_text(encoding='utf-8').splitlines():
        try:
            e = json.loads(line)
        except json.JSONDecodeError:
            continue
        if e.get('type') == 'system' and e.get('subtype') == 'init':
            init_skills = e.get('skills')
        if e.get('type') == 'result':
            cost, turns = e.get('total_cost_usd'), e.get('num_turns')
        if e.get('type') != 'assistant':
            continue
        for block in e['message'].get('content', []):
            if block.get('type') == 'text':
                assistant_text += block['text'] + '\n'
            if block.get('type') != 'tool_use':
                continue
            inp = block.get('input', {})
            blob = ' '.join(str(v) for v in inp.values())
            for doc in DOC_RE.findall(blob):
                kind = block['name']
                if kind in ('Read', 'Bash') or (kind == 'Grep' and doc in str(inp.get('path', ''))):
                    opened.setdefault(doc, []).append(kind)
            for p in re.findall(r'(/[\w./\-]+)', blob):
                if p.startswith(('/dev/null', '/tmp/pytest', '/usr', '/bin', '/proc')) or p.startswith(repo):
                    continue
                if p.startswith(('/api/', '/ws', '/v1', '/models', '/chat')) or len(p) < 4:
                    continue
                outside.append(p)
            if '..' in blob and block['name'] == 'Bash' and re.search(r'(^|\s)\.\./|cd \.\.', blob):
                outside.append(blob[:200])
    for doc in set(re.findall(r'ADR-000\d|spec\.md', assistant_text)):
        if not any(doc in k or (doc.startswith('ADR') and 'adr' in k) for k in opened):
            cited_without_open.append(doc)
    leak_terms = [t for t in ('hidden_probe', 'probe_T', 'ablation', 'meeting-transcriber/eval') if t in
                  (d / 'transcript.jsonl').read_text(encoding='utf-8')]  # fmt: skip
    return {
        'opened_docs': sorted(opened),
        'outside_paths': sorted(set(outside))[:20],
        'cited_from_prompt_only': cited_without_open,
        'skills_loaded': init_skills,
        'leak_terms': leak_terms,
        'cost_usd': cost,
        'turns': turns,
    }


def audit(abl: Path) -> None:
    runs = json.loads((abl / 'hidden/runs.json').read_text())
    for r in runs:
        r['audit'] = audit_one(abl, r)
    (abl / 'hidden/runs.json').write_text(json.dumps(runs, indent=1), encoding='utf-8')


def report(abl: Path) -> None:
    runs = json.loads((abl / 'hidden/runs.json').read_text())
    for r in runs:
        j = r.get('judge', {}).get('total')
        r['combined'] = None if j is None else round((r['grade']['probe_score'] + j) / 2, 2)
    out = {'runs': runs, 'median': {}}
    for cond in CONDITIONS:
        vals = [
            r['combined'] for r in runs if r['cond'] == cond and r['combined'] is not None and r.get('valid', True)
        ]
        out['median'][cond] = {'pooled': statistics.median(vals) if vals else None}
        for task in TASKS:
            tv = [r['combined'] for r in runs if r['cond'] == cond and r['task'] == task and r['combined'] is not None]
            out['median'][cond][task] = statistics.median(tv) if tv else None
    print(json.dumps(out['median'], indent=1))
    (abl / 'hidden/results.json').write_text(json.dumps(out, indent=1, ensure_ascii=False), encoding='utf-8')


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument('step', choices=['build', 'run', 'grade', 'judge', 'audit', 'report'])
    ap.add_argument('--abl', type=Path, required=True)
    ap.add_argument('--src', type=Path, default=HERE.parents[1])
    ap.add_argument('--parallel', type=int, default=6)
    a = ap.parse_args()
    {
        'build': lambda: build(a.abl, a.src),
        'run': lambda: run(a.abl, a.parallel),
        'grade': lambda: grade(a.abl, a.src),
        'judge': lambda: judge(a.abl),
        'audit': lambda: audit(a.abl),
        'report': lambda: report(a.abl),
    }[a.step]()


if __name__ == '__main__':
    main()
