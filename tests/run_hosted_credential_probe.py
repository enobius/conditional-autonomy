"""Require the real hosted staging test to pass; a unittest skip is not green."""
import sys
import unittest


PROBE = ('tests.test_shadow_pilot_permit.OneShotActivationTests.'
         'test_real_one_shot_credential_staging_without_provider')


def main():
    suite = unittest.defaultTestLoader.loadTestsFromName(PROBE)
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    if result.testsRun != 1 or result.skipped or result.expectedFailures or not result.wasSuccessful():
        print('Hosted credential staging test must run and pass exactly once.', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
