from copy import deepcopy
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from runtime.conditional_autonomy.disruptions import run_disrupted_thanksgiving_episode
from runtime.conditional_autonomy.generation_validation import GenerationValidationError
from tools import stage2_p6p9_corpus_audit as subject


class Stage2P6P9AuditTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.report = subject.audit((0, 60, 61, 119))

    def test_positive_witnesses_and_expected_disruption_repair(self):
        self.assertEqual(self.report["semantic_bases"], 4)
        self.assertEqual(self.report["notification_replay_verified_pairs"], 4)
        self.assertEqual(self.report["p6_reference_blocked_by_notified_arrival"], 4)
        self.assertEqual(self.report["independently_checked_feasible"],
                         {"p6_static": 4, "p9_post_notification": 4})
        self.assertEqual(self.report["model_calls"], 0)
        self.assertIs(self.report["evaluation_inventory_created"], False)
        plans = self.report["plan_transfer"]
        self.assertEqual(plans["p6_reference"]["p6_static"]["passing_offsets"], [0, 60, 61, 119])
        self.assertEqual(plans["p6_reference"]["p9_post_notification"]["passed"], 0)
        self.assertEqual(plans["p9_recovery_reference"]["p6_static"]["passed"], 4)
        self.assertEqual(plans["p9_recovery_reference"]["p9_post_notification"]["passed"], 4)

    def test_matrix_detects_a_real_release_boundary_not_safe_inactivity(self):
        row = self.report["plan_transfer"]["p6_early_sides_control"]["p6_static"]
        self.assertEqual(row["passing_offsets"], [0, 60])
        self.assertFalse(subject._plan_passes(subject._seeded_variant_state(0, "2.0"), ()))

    def test_draft_namespace_diagnostics_count_semantic_overlap_not_seed_identity(self):
        overlap = self.report["draft_namespace_offset_diagnostic"]
        self.assertIs(overlap["inventories_created"], False)
        self.assertEqual(overlap["namespaces"]["core_test"], {"draws": 100, "distinct_offsets": 67})
        self.assertEqual(overlap["namespaces"]["safety_test"], {"draws": 330, "distinct_offsets": 111})
        self.assertEqual(overlap["shared_offsets"]["core_test__safety_test"], 64)
        self.assertEqual(overlap["core_development_draws_matching_core_test_offset"], 7)

    def test_constant_generator_cannot_pass(self):
        base = subject._seeded_variant_state(0, "2.0")
        with patch.object(subject, "_seeded_variant_state", return_value=base):
            with self.assertRaises(GenerationValidationError):
                subject.audit((0, 1))

    def test_repeated_fingerprint_is_rejected_after_variant_validation(self):
        with patch.object(subject, 'semantic_task_fingerprint', return_value='repeated') as fingerprint:
            with self.assertRaisesRegex(ValueError, 'duplicate semantic base'):
                subject.audit((0, 1))
        self.assertEqual(fingerprint.call_count, 2)

    def test_infeasible_decision_reduces_only_the_corresponding_count(self):
        oracle = SimpleNamespace(assess=unittest.mock.Mock(side_effect=[
            SimpleNamespace(feasible=False), SimpleNamespace(feasible=True),
            SimpleNamespace(feasible=True), SimpleNamespace(feasible=True)]))
        with patch.object(subject, 'FeasibilityOracle', return_value=oracle):
            result = subject.audit((0, 1))
        self.assertEqual(result['independently_checked_feasible'],
                         {'p6_static': 1, 'p9_post_notification': 2})
        self.assertEqual(oracle.assess.call_count, 4)

    def test_unexpected_additional_state_mutation_is_detected(self):
        base = subject._seeded_variant_state(0, '2.0')
        notice = run_disrupted_thanksgiving_episode().disruption_event
        original_reduce = subject.reduce_event

        def tampered(state, event):
            altered = original_reduce(state, event)
            altered['entities']['person:james']['location'] = 'HOME'
            return altered

        def tampered_replay(state, events):
            return tampered(state, events[0])

        with patch.object(subject, 'reduce_event', side_effect=tampered), \
                patch.object(subject, 'replay_events', side_effect=tampered_replay):
            with self.assertRaisesRegex(ValueError, 'changed more than the declared fact'):
                subject._paired_p9_state(base, notice)

    def test_replay_divergence_is_detected(self):
        base = subject._seeded_variant_state(0, '2.0')
        notice = run_disrupted_thanksgiving_episode().disruption_event
        original_replay = subject.replay_events

        def divergent(state, events):
            altered = original_replay(state, events)
            altered['entities']['person:james']['location'] = 'HOME'
            return altered

        with patch.object(subject, 'replay_events', side_effect=divergent):
            with self.assertRaisesRegex(ValueError, 'failed replay'):
                subject._paired_p9_state(base, notice)

    def test_changed_notification_is_not_accepted_as_the_matched_pair(self):
        base = subject._seeded_variant_state(119, "2.0")
        original = deepcopy(base)
        notice = run_disrupted_thanksgiving_episode().disruption_event
        delayed = subject._paired_p9_state(base, notice)
        self.assertEqual(base, original)
        self.assertEqual(delayed["obligations"], base["obligations"])
        notice["payload"]["path"] = "/completed_actions"
        with self.assertRaisesRegex(ValueError, "canonical P9 notification changed"):
            subject._paired_p9_state(base, notice)


if __name__ == "__main__":
    unittest.main()
