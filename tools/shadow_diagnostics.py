"""Fixed diagnostic labels; do not log exception text or child output."""
from contextlib import contextmanager
from enum import Enum
import subprocess


class Stage(str, Enum):
    ACTIVATION = 'activation-or-input'
    RUNNER_SETUP = 'runner-setup'
    CREDENTIAL = 'credential-setup'
    CREDENTIAL_MISSING = 'credential-input-missing'
    CREDENTIAL_FORMAT = 'credential-input-invalid-format'
    CREDENTIAL_STAGING = 'credential-temporary-file'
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
    def __init__(self, stage, *, reviewer_reported=False):
        if not isinstance(stage, Stage) or type(reviewer_reported) is not bool:
            raise TypeError('expected a fixed shadow diagnostic')
        self.stage = stage
        self.reviewer_reported = reviewer_reported
        super().__init__(stage.value)

    @property
    def log_label(self):
        # A relayed marker is a hint, not a host observation or attestation.
        prefix = 'reviewer-reported: ' if self.reviewer_reported else 'host-observed: '
        return prefix + self.stage.value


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
    """Map one exact allowlisted line to a hint; never echo child stderr."""
    for stage in ENTRY_STAGES:
        if stderr == (PREFIX + stage.value + '\n').encode('ascii'):
            return Failure(stage, reviewer_reported=True)
    return Failure(Stage.REVIEWER_EXIT)
