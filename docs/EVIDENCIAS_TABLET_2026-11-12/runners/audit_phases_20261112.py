"""Telemetria pytest somente observacional, sem fixtures ou mudanças de regras."""

import json
import os
from pathlib import Path


def pytest_runtest_logreport(report):
    path = Path(os.environ['FOLHA_AUDIT_PHASES_PATH'])
    with path.open('a', encoding='utf-8') as handle:
        handle.write(json.dumps({'nodeid': report.nodeid, 'phase': report.when,
                                 'duration': report.duration, 'outcome': report.outcome}) + '\n')
