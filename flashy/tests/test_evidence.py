"""Envelope evidence on MissionSession (step 9: flashy-as-wrapper).

An evidence-bound mission (plan(require_evidence=True)) finishes only
when every non-descoped milestone carries an envelope run_id; a
missing envelope refuses finish() with the milestone named. Missions
that never opt in keep the self-certification gate only.
"""

import os
import tempfile
import unittest
import uuid

os.environ["FRONTFACE_LEDGER_DIR"] = tempfile.mkdtemp(prefix="flashy_evidence_")

from flashy import MissionSession  # noqa: E402
from flashy.session import DESCOPED  # noqa: E402
from flashy.state_machine import DONE, TransitionError  # noqa: E402

RUN_A = str(uuid.uuid4())
RUN_B = str(uuid.uuid4())


def _bound_session():
    s = MissionSession("Audit the vendor memo and the bad draft.",
                       slug="wrapped-demo")
    s.plan(["Vendor memo audit", "Bad draft scan"], require_evidence=True)
    s.start_executing()
    return s


class EvidenceTest(unittest.TestCase):
    def test_two_evidenced_milestones_finish(self):
        s = _bound_session()
        s.record_evidence("Vendor memo audit", RUN_A)
        s.complete_milestone("Vendor memo audit")
        s.record_evidence("Bad draft scan", RUN_B)
        s.complete_milestone("Bad draft scan")
        s.begin_verification()
        s.gate.check_all()
        s.finish()
        self.assertEqual(s.machine.state, DONE)
        self.assertEqual(s.missing_evidence(), [])

    def test_missing_envelope_refuses_finish_naming_milestone(self):
        s = _bound_session()
        s.record_evidence("Vendor memo audit", RUN_A)
        s.complete_milestone("Vendor memo audit")
        s.complete_milestone("Bad draft scan")  # no evidence recorded
        s.begin_verification()
        s.gate.check_all()
        with self.assertRaises(TransitionError) as ctx:
            s.finish()
        self.assertIn("Bad draft scan", str(ctx.exception))
        self.assertIn("no envelope run_id", str(ctx.exception))
        self.assertNotEqual(s.machine.state, DONE)

    def test_evidence_report_names_missing(self):
        s = _bound_session()
        s.record_evidence("Vendor memo audit", RUN_A)
        report = s.evidence_report()
        self.assertIn(f"Vendor memo audit: envelope run_id {RUN_A}", report)
        self.assertIn("Bad draft scan: (no envelope run_id)", report)

    def test_descoped_milestone_needs_no_evidence(self):
        s = _bound_session()
        s.record_evidence("Vendor memo audit", RUN_A)
        s.complete_milestone("Vendor memo audit")
        s.descope("Bad draft scan")
        self.assertEqual(s.milestones[1].status, DESCOPED)
        s.begin_verification()
        s.gate.check_all()
        s.finish()  # descoped milestone is exempt
        self.assertEqual(s.machine.state, DONE)

    def test_complete_milestone_with_evidence(self):
        s = _bound_session()
        s.complete_milestone("Vendor memo audit", evidence_run_id=RUN_A)
        self.assertEqual(
            s.milestones[0].evidence_run_id, RUN_A
        )
        self.assertEqual(s.missing_evidence(), ["Bad draft scan"])

    def test_bad_run_id_refused(self):
        s = _bound_session()
        with self.assertRaises(ValueError):
            s.record_evidence("Vendor memo audit", "not-a-uuid")
        with self.assertRaises(ValueError):
            s.complete_milestone("Vendor memo audit", evidence_run_id="")

    def test_unknown_milestone_refused(self):
        s = _bound_session()
        with self.assertRaises(TransitionError):
            s.record_evidence("No such milestone", RUN_A)

    def test_evidence_not_required_by_default(self):
        # The shipped behavior is untouched for missions that never opt
        # in: the self-certification gate is the only gate.
        s = MissionSession("Deliver a functional debate simulator.",
                           slug="debate-sim")
        s.plan(["Architecture", "UI"])
        s.start_executing()
        for m in ["Architecture", "UI"]:
            s.complete_milestone(m)
        s.begin_verification()
        s.gate.check_all()
        s.finish()
        self.assertEqual(s.machine.state, DONE)


if __name__ == "__main__":
    unittest.main()
