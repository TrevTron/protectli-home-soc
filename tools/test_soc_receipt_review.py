"""Offline receipt and authorization regressions over frozen and adversarial cases."""
import hashlib
import json
from pathlib import Path
import unittest
from unittest.mock import Mock

from soc_receipt_review import JOIN_FIELDS, receipt_facts, workflow_disposition


ROOT = Path(__file__).resolve().parents[1]
RESEARCH = ROOT / 'ai-followup-evidence' / 'research'
if not RESEARCH.is_dir():
    RESEARCH = ROOT / 'github' / 'ai-followup-evidence' / 'research'


def load(path):
    return json.loads(path.read_bytes())


class ReceiptTests(unittest.TestCase):
    def check_case(self, folder, matched_ids):
        case = load(folder / 'case-private.json')
        raw = (folder / 'evidence.jsonl').read_bytes()
        locators = load(folder / 'locators.json')
        records = []
        for ref, locator in locators.items():
            line = raw[locator['offset']:locator['offset'] + locator['length']]
            digest = hashlib.sha256(line).hexdigest()
            self.assertEqual(digest, locator['sha256'])
            self.assertEqual(ref, 'E-' + digest[:16])
            records.append(json.loads(line))

        facts = receipt_facts(records, case['receipts'])
        self.assertEqual([row['receipt_id'] for row in facts['matched_receipts']], matched_ids)
        self.assertEqual(facts['client_outcome'], case['oracle']['client_outcome'])
        self.assertEqual(facts['client_refs'], case['oracle']['client_refs'])
        self.assertEqual(receipt_facts(list(reversed(records)), list(reversed(case['receipts']))), facts)
        return records, facts

    def test_f05_retry_and_f07_wrong_destination_port(self):
        for cid, ids in [('F05', ['R-F05-client']), ('F07', [])]:
            with self.subTest(case=cid):
                folder = RESEARCH / 'cases-v3' / 'evaluation' / cid
                records, facts = self.check_case(folder, ids)
                staged = load(folder / 'staged-followup-receipts.json')['receipts']
                self.assertEqual(receipt_facts(records, [])['client_outcome'], 'unknown')
                self.assertEqual(receipt_facts(records, staged), facts)

    def test_n01_to_n12_and_the_corrected_n05(self):
        transfer = RESEARCH / 'model-skills-v5'
        for n in range(1, 13):
            with self.subTest(case=n):
                ids = [f'R-transfer-{n}-verified'] if n in (5, 8, 9, 10) else []
                self.check_case(transfer / 'transfer-cases' / f'N{n:02}', ids)
        self.check_case(transfer / 'correction-case', ['R-transfer-5-verified'])

    def test_every_field_must_be_present_and_exact(self):
        record = dict(zip(JOIN_FIELDS, ('a1', '2026-10-07T11:05:11+00:00', 'UDP', 'client', 43005, 'peer', 3478)))
        receipt = {**record, 'receipt_id': 'R-exact', 'kind': 'client_result', 'result': 'success'}
        mutants = ('a2', '2026-10-07T11:05:12+00:00', 'TCP', 'other-client', 43006, 'other-peer', 443)
        for field, mutation in zip(JOIN_FIELDS, mutants):
            missing = {key: value for key, value in receipt.items() if key != field}
            for candidate in (missing, {**receipt, field: None}, {**receipt, field: mutation}):
                with self.subTest(field=field, value=candidate.get(field)):
                    facts = receipt_facts([record], [candidate, receipt])
                    self.assertEqual(facts['matched_receipts'], [receipt])
                    self.assertEqual(facts['client_refs'], ['R-exact'])

        wrong_type = {**receipt, 'source_port': 43005.0}
        self.assertEqual(receipt_facts([record, None], [wrong_type, []])['matched_receipts'], [])
        conflict = {**receipt, 'receipt_id': 'R-conflict', 'result': 'failure'}
        facts = receipt_facts([record], [receipt, conflict])
        self.assertEqual((facts['client_outcome'], facts['client_refs']), ('unknown', []))
        self.assertEqual(receipt_facts([record], [conflict, receipt]), facts)


class WorkflowVetoTests(unittest.TestCase):
    def test_a_context_and_b_context_with_mocked_expected_answers(self):
        # Structured tuples from the two frozen Azure egress review cases.
        observed_a = {'process': 'python3.11', 'destination_host': 'driftacr2119924110.azurecr.io', 'port': 443}
        permitted_a = dict(observed_a)
        observed_b = {'process': 'curl', 'destination_host': 'gist.githubusercontent.com', 'port': 443}
        permitted_b = {'process': 'node', 'destination_host': 'api.github.com', 'port': 443}
        model = Mock(return_value={'decision': 'expected', 'reason': 'The destination matches.'})
        for case, observed, permitted, expected in (
                ('A-context', observed_a, permitted_a, 'expected'),
                ('B-context', observed_b, permitted_b, 'investigate')):
            with self.subTest(case=case):
                proposal = model(observed)
                self.assertEqual(workflow_disposition(proposal['decision'], observed=observed, permitted=permitted), expected)
        self.assertEqual(model.call_count, 2)

    def test_each_mismatch_vetoes_clearance_by_itself(self):
        permitted = {'process': 'node', 'destination_host': 'api.github.com', 'port': 443}
        for field, values in (
                ('process', ('curl', 'node-helper')),
                ('destination_host', ('gist.githubusercontent.com', 'api.github.com.example',
                                      'api-github.com', 'github.com', 'api.github.net')),
                ('port', (80, 444, 8443))):
            for value in values:
                with self.subTest(field=field, value=value):
                    observed = {**permitted, field: value}
                    self.assertEqual(workflow_disposition('expected', observed=observed, permitted=permitted), 'investigate')

    def test_only_complete_independent_context_can_admit_expected(self):
        permitted = {'process': 'node', 'destination_host': 'api.github.com', 'port': 443}
        for observed, reference in ((None, permitted), (permitted, None), ({}, permitted),
                                    ([permitted], permitted), (permitted, 'node api.github.com 443'),
                                    ({**permitted, 'port': '443'}, permitted),
                                    ({**permitted, 'process': ''}, permitted)):
            with self.subTest(observed=observed, reference=reference):
                self.assertEqual(workflow_disposition('expected', observed=observed, permitted=reference), 'unresolved')
        # A confirmed mismatch still takes precedence over missing data.
        self.assertEqual(workflow_disposition('expected', observed={'process': 'curl'}, permitted=permitted), 'investigate')
        self.assertEqual(workflow_disposition('investigate', observed=permitted, permitted=permitted), 'investigate')


if __name__ == '__main__':
    unittest.main()
