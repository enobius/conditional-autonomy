"""Read-only credential consumer for the isolated native Claude reviewer."""
import os
from pathlib import Path
import re
import sys
import tempfile

from tools.run_claude_shadow import run
from tools.shadow_artifact_binding import read_regular
from tools.shadow_diagnostics import ENTRY_STAGES, PREFIX, Failure, Stage, phase

TOKEN_FILE = '/run/shadow-provider.env'
FORBIDDEN = {'GH_TOKEN', 'GITHUB_TOKEN', 'GITHUB_WORKSPACE', 'GITHUB_OUTPUT',
             'ACTIONS_RUNTIME_TOKEN', 'ACTIONS_CACHE_URL', 'ACTIONS_RESULTS_URL',
             'CLAUDE_CODE_OAUTH_TOKEN', 'ANTHROPIC_API_KEY', 'ANTHROPIC_AUTH_TOKEN',
             'ANTHROPIC_BASE_URL', 'HTTP_PROXY', 'HTTPS_PROXY', 'ALL_PROXY', 'NODE_EXTRA_CA_CERTS'}


def load_token(path):
    raw = read_regular(Path(path), 4192)
    match = re.fullmatch(rb'CLAUDE_CODE_OAUTH_TOKEN=([A-Za-z0-9_.-]{1,4096})\n', raw)
    if match is None:
        raise ValueError('invalid native OAuth credential file')
    return match[1].decode('ascii')


def main():
    try:
        with phase(Stage.RUNNER_SETUP):
            if FORBIDDEN.intersection(key.upper() for key in os.environ):
                raise ValueError('unexpected credential or transport override in reviewer')
            raw = sys.stdin.buffer.read(100_001)
            if not 0 < len(raw) <= 100_000:
                raise ValueError('invalid prompt size')
            prompt = raw.decode('utf-8')
            with phase(Stage.CREDENTIAL):
                token = load_token(TOKEN_FILE)
            with tempfile.TemporaryDirectory(prefix='native-shadow-entry-', dir='/tmp') as directory:
                destination = Path(directory) / 'result.json'
                with phase(Stage.CLI_FAILURE):
                    run('/cli/claude', destination, prompt=prompt, oauth_token=token, runner_temp=directory)
                with phase(Stage.RESULT):
                    sys.stdout.buffer.write(read_regular(destination, 1_000_000))
    except Failure as exc:
        stage = exc.stage if exc.stage in ENTRY_STAGES else Stage.CLI_FAILURE
        print(PREFIX + stage.value, file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
