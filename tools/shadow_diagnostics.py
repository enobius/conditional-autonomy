"""Fixed diagnostic labels; do not log exception text or child output."""
from contextlib import contextmanager
from enum import Enum
import subprocess


class Stage(str, Enum):
    ACTIVATION = 'activation-or-input'
    RUNNER_SETUP = 'runner-setup'
    CREDENTIAL = 'credential-setup'
    RELAY_SETUP = 'tls-relay-setup'
    RELAY_PREFACE = 'tls-relay-rejected-client-hello'
    RELAY_CONNECTION = 'tls-relay-connection-failed'
    TLS_UNCONFIRMED = 'tls-relay-saw-no-stream'
    REVIEWER_EXIT = 'reviewer-exit-unclassified'
    TIMEOUT = 'reviewer-timeout'
    OUTPUT_LIMIT = 'reviewer-output-limit'
    CLEANUP = 'reviewer-cleanup-unconfirmed'
    CLI_SETUP = 'cli-setup'
    CLI_FAILURE = 'cli-failure-unclassified'
    AUTH_REPORTED = 'claude-reported-authentication-rejected'
    PERMISSION_REPORTED = 'claude-reported-permission-rejected'
    TLS_REPORTED = 'claude-reported-tls-certificate-error'
    RESULT = 'reviewer-result'


class Failure(ValueError):
    def __init__(self, stage):
        if not isinstance(stage, Stage):
            raise TypeError('expected a fixed shadow diagnostic')
        self.stage = stage
        super().__init__(stage.value)


@contextmanager
def phase(stage):
    try:
        yield
    except Failure:
        raise
    except (OSError, ValueError, LookupError, TypeError, RecursionError, subprocess.SubprocessError):
        raise Failure(stage) from None


ENTRY_STAGES = frozenset({Stage.RUNNER_SETUP, Stage.CREDENTIAL, Stage.TIMEOUT, Stage.OUTPUT_LIMIT,
                          Stage.CLI_SETUP, Stage.CLI_FAILURE, Stage.AUTH_REPORTED, Stage.PERMISSION_REPORTED,
                          Stage.TLS_REPORTED, Stage.RESULT})
PREFIX = 'CLAUDE_SHADOW_DIAGNOSTIC='


def entry_failure(stderr):
    """Accept one exact line from the trusted entry; never echo child stderr."""
    return next((stage for stage in ENTRY_STAGES if stderr == (PREFIX + stage.value + '\n').encode('ascii')),
                Stage.REVIEWER_EXIT)
