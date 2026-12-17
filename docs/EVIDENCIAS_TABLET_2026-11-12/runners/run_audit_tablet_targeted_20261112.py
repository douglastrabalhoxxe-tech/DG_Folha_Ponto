"""Recortes tablet: isolamento e telemetria exclusiva por fase, sequenciais."""

import json
import os
from pathlib import Path
import shlex
import subprocess
import sys
import time

PROJECT = Path('/home/douglas/Projetos/DG_Folha_Ponto')


def main():
    label, *tests = sys.argv[1:]
    assert tests and all(test.startswith('tests/') for test in tests)
    assert label.replace('-', '').isalnum()
    run = Path('/tmp/opencode') / ('audit-' + label)
    base = Path('/tmp/opencode') / ('pytest-' + label)
    assert not run.exists() and not run.is_symlink()
    assert not base.exists() and not base.is_symlink()
    listing = subprocess.run(['ps', '-C', 'python,python3,pytest', '-o', 'pid=,args='], capture_output=True, text=True)
    for line in listing.stdout.splitlines():
        if any(word == 'pytest' or word.endswith('/pytest') for word in shlex.split(line)[1:]):
            raise RuntimeError('Pytest ativo; recorte não iniciado.')
    run.mkdir()
    temporary = run / 'tmp'
    temporary.mkdir()
    datafile = temporary / 'coverage.data'
    assert datafile.parent.is_relative_to(temporary)
    command = [str(PROJECT / '.venv/bin/python'), '-m', 'pytest', '-vv', '--durations=30',
               '-p', 'audit_phases_20261112', '--basetemp=' + str(base), '-o', 'cache_dir=' + str(run / 'pytest-cache'),
               '--cov=servicos.tablet_piloto_service', '--cov=nucleo.tablet_data_crypto', '--cov-branch',
               '--cov-report=json:' + str(run / 'coverage.json'), '--junitxml=' + str(run / 'pytest.xml'), *tests]
    env = os.environ.copy()
    env.update({'TMPDIR': str(temporary), 'COVERAGE_FILE': str(datafile),
                'XDG_CACHE_HOME': str(run / 'cache'), 'PYTHONPYCACHEPREFIX': str(run / 'pycache'),
                'FOLHA_PONTO_DISABLE_REDIS': '1', 'FOLHA_PONTO_ALLOW_PLAINTEXT_BACKUP': '1',
                'FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD': os.environ.get('FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD') or os.urandom(16).hex(),
                'FOLHA_PONTO_AUDIT_KEY': 'synthetic-pytest-audit-key-32-characters',
                'PYTEST_ADDOPTS': '', 'PYTHONUNBUFFERED': '1',
                'PYTHONPATH': '/tmp/opencode' + os.pathsep + str(PROJECT),
                'FOLHA_AUDIT_PHASES_PATH': str(run / 'phases.jsonl')})
    metadata = {'command': command, 'cwd': str(PROJECT), 'started_epoch': time.time(),
                'basetemp_previously_absent': True, 'coverage_inside_tmpdir': True}
    with (run / 'pytest.log').open('x') as log:
        process = subprocess.Popen(command, cwd=PROJECT, env=env, stdout=log, stderr=subprocess.STDOUT,
                                   stdin=subprocess.DEVNULL)
        metadata['pytest_pid'] = process.pid
        (run / 'run.json').write_text(json.dumps(metadata, indent=2) + '\n')
        code = process.wait()
    (run / 'pytest.exit').write_text(str(code) + '\n')
    metadata.update({'finished_epoch': time.time(), 'exit': code})
    (run / 'run.json').write_text(json.dumps(metadata, indent=2) + '\n')
    print(json.dumps(metadata, indent=2))
    return code


if __name__ == '__main__':
    sys.exit(main())
