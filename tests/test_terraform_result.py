"""集約ジョブが、検査していない実行を成功と区別することを確認する。"""

import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

REPO = Path(__file__).resolve().parents[1]
SCRIPT = REPO / '.github/scripts/terraform_result.py'


class TerraformResultTest(unittest.TestCase):
    def run_result(self, event, roots, validation, plan, matrix_result='success'):
        needs = {
            'set-matrix': {'result': matrix_result,
                           'outputs': {'matrix': json.dumps(roots)} if roots else {}},
            'terraform-pr-validation': {'result': validation, 'outputs': {}},
            'terraform-aws-sandbox': {'result': plan, 'outputs': {}},
        }
        with tempfile.TemporaryDirectory() as temporary:
            summary = Path(temporary) / 'summary.md'
            result = subprocess.run(
                ['python3', str(SCRIPT)], capture_output=True, text=True,
                env=dict(os.environ, NEEDS=json.dumps(needs), PLAN_JOB='terraform-aws-sandbox',
                         GITHUB_EVENT_NAME=event, GITHUB_STEP_SUMMARY=str(summary)))
            self.assertIn(result.returncode, (0, 1), result.stderr)
            self.assertIn('Terraform の検査結果', summary.read_text())
        return result.returncode, result.stdout

    def test_no_target_is_success(self):
        for event in ('pull_request', 'push'):
            with self.subTest(event=event):
                code, output = self.run_result(event, ['_empty'], 'skipped', 'skipped')
                self.assertEqual(code, 0)
                self.assertIn('変更対象のルートがない', output)

    def test_pull_request_does_not_require_plan(self):
        code, output = self.run_result('pull_request', ['base'], 'success', 'skipped')
        self.assertEqual(code, 0)
        self.assertIn('plan は未実行', output)

    def test_pull_request_without_validation_fails(self):
        self.assertEqual(self.run_result('pull_request', ['base'], 'skipped', 'skipped')[0], 1)

    def test_skipped_plan_is_not_reported_as_success(self):
        for event in ('schedule', 'push', 'workflow_dispatch'):
            with self.subTest(event=event):
                code, output = self.run_result(event, ['base'], 'skipped', 'skipped')
                self.assertEqual(code, 1)
                self.assertIn('::error', output)
                self.assertIn('検査していません', output)
                self.assertIn('TERRAFORM_EXECUTION_ENABLED', output)

    def test_executed_plan_is_success(self):
        code, output = self.run_result('schedule', ['base'], 'skipped', 'success')
        self.assertEqual(code, 0)
        self.assertIn('plan を実行しました', output)

    def test_failed_or_cancelled_job_fails(self):
        for result in ('failure', 'cancelled'):
            with self.subTest(result=result):
                self.assertEqual(self.run_result('schedule', ['base'], 'skipped', result)[0], 1)
                self.assertEqual(self.run_result('push', None, 'skipped', 'skipped', result)[0], 1)

    def test_all_workflows_use_the_script_with_their_plan_job(self):
        for account in ('management', 'portfolio', 'sandbox'):
            text = (REPO / f'.github/workflows/_terraform-aws-{account}.yml').read_text()
            result = text.split(f'  workflow-result-terraform-aws-{account}:\n', 1)[1]
            self.assertIn('if: always()', result)
            self.assertIn('NEEDS: ${{ toJSON(needs) }}', result)
            self.assertIn(f'PLAN_JOB: terraform-aws-{account}\n', result)
            self.assertIn('run: python3 .github/scripts/terraform_result.py', result)


if __name__ == '__main__':
    unittest.main()
