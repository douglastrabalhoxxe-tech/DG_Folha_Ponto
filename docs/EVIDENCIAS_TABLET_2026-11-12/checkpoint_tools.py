"""Preserva somente evidências textuais/código da rodada; nunca DB/fotos/chaves.

Após reboot: --restore-runners restaura dois arquivos de código conhecidos em
/tmp/opencode, conferindo SHA-256 e recusando sobrescrever conteúdo divergente.
Sem argumentos: consolida os relatórios da rodada encerrada (uma única vez).
"""

import ast
from collections import Counter, defaultdict
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parent
PROJECT = ROOT.parents[1]
TMP = Path('/tmp/opencode')
RUNNERS = ('run_audit_tablet_targeted_20261112.py', 'audit_phases_20261112.py')


def digest(data):
    return hashlib.sha256(data).hexdigest()


if sys.argv[1:] == ['--restore-runners']:
    manifest = json.loads((ROOT / 'manifest.json').read_text())
    TMP.mkdir(exist_ok=True)
    for name in RUNNERS:
        source = ROOT / 'runners' / name
        data = source.read_bytes()
        assert digest(data) == manifest['files']['runners/' + name]['sha256']
        target = TMP / name
        if target.exists():
            assert target.read_bytes() == data, f'Conteúdo divergente: {target}'
        else:
            with target.open('xb') as stream:
                stream.write(data)
    print('Runners restaurados/conferidos; nenhum teste iniciado.')
    sys.exit(0)

assert not sys.argv[1:]
assert not (ROOT / 'manifest.json').exists()
manifest = {'owner': 'coordinator', 'files': {}, 'source_hashes': {}, 'no_databases_photos_or_keyrings': True}


def preserve(source, relative):
    assert source.name in {'pytest.log', 'pytest.xml', 'coverage.json', 'phases.jsonl', 'run.json', 'pytest.exit'} or source.suffix == '.py'
    data = source.read_bytes()
    target = ROOT / relative
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open('xb') as stream:
        stream.write(data)
    assert digest(target.read_bytes()) == digest(data)
    manifest['files'][relative] = {'sha256': digest(data), 'bytes': len(data), 'source': str(source)}


final = TMP / 'audit-tablet-final-20261112-004'
for name in ('pytest.log', 'pytest.xml', 'coverage.json', 'phases.jsonl', 'run.json', 'pytest.exit'):
    preserve(final / name, 'final/' + name)
for label in ('tablet-protection-20261112-001', 'tablet-privacy-20261112-001',
              'tablet-counts-repro-20261112-001', 'tablet-erasure-repro-20261112-001'):
    for name in ('pytest.log', 'pytest.xml', 'pytest.exit'):
        preserve(TMP / ('audit-' + label) / name, label + '/' + name)
for name in RUNNERS:
    preserve(TMP / name, 'runners/' + name)

cases = list(ET.parse(final / 'pytest.xml').getroot().iter('testcase'))
suites = list(ET.parse(final / 'pytest.xml').getroot().iter('testsuite'))
assert len(cases) == 214 and all(int(s.attrib[k]) == 0 for s in suites for k in ('errors', 'failures', 'skipped'))
assert (final / 'pytest.exit').read_text().strip() == '0'
paths = [PROJECT / 'servicos/tablet_piloto_service.py', PROJECT / 'tests/conftest.py', PROJECT / 'tests/_sqlite_safety.py',
         *[PROJECT / ('tests/' + name + '.py') for name in ('test_tablet_sensitive_protection_contracts',
         'test_tablet_privacy_read_contracts', 'test_tablet_sync_count_boundaries', 'test_tablet_erasure_noop',
         'test_tablet_crypto_fault_contracts', 'test_tablet_crypto_boundary_extras')]]
for path in paths:
    manifest['source_hashes'][str(path.relative_to(PROJECT))] = digest(path.read_bytes())
before = ast.parse((PROJECT / '.opencode/safety/tablet-sensitive-20261112/tablet_piloto_service.py.before').read_text())
after = ast.parse((PROJECT / 'servicos/tablet_piloto_service.py').read_text())
extract = lambda tree: {node.name: ast.dump(node) for node in tree.body if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))}
old, new = extract(before), extract(after)
changed = sorted(name for name in old.keys() | new.keys() if old.get(name) != new.get(name))
assert changed == ['_total_comando', 'excluir_biometria']
ruff = subprocess.run([str(PROJECT / '.venv/bin/ruff'), 'check', 'app.py', 'nucleo', 'modelos', 'servicos', 'rotas', 'tests',
                       '--output-format=json'], cwd=PROJECT, capture_output=True, text=True)
current = json.loads(ruff.stdout)
baseline = json.loads((TMP / 'ruff-post-v12-2026-11-11.json').read_text())
key = lambda item: (item['filename'], item['code'], item['message'])
new_lint = list((Counter(map(key, current)) - Counter(map(key, baseline))).elements())
assert not new_lint
phase = defaultdict(list)
for report in map(json.loads, (final / 'phases.jsonl').read_text().splitlines()):
    phase[report['phase']].append(report['duration'])
summary = {'junit': [s.attrib for s in suites], 'changed_functions': changed,
           'ruff': {'current': len(current), 'new': new_lint, 'exit': ruff.returncode},
           'phases': {k: {'count': len(v), 'sum_s': sum(v), 'max_s': max(v)} for k, v in phase.items()},
           'canonical_global': 'v14; not updated from targeted coverage', 'new_global_pending': True,
           'apk_isolation_pending': True}
for name, content in (('summary.json', summary), ('ruff-global.json', current), ('manifest.json', manifest)):
    with (ROOT / name).open('x') as stream:
        json.dump(content, stream, indent=2)
print(json.dumps(summary, indent=2))
