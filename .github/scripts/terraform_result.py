"""Terraform の実行結果を集約し、検査していない実行を成功と区別する。"""

import json
import os
import sys


def evaluate(event_name, needs, validation_job, plan_job):
    """(成功か, 説明) を返す。GitHub のジョブは、スキップだけでは失敗にならない。"""
    broken = [name for name, job in needs.items() if job['result'] in ('failure', 'cancelled')]
    if broken:
        return False, f'失敗または取り消されたジョブがあります: {", ".join(broken)}'
    roots = json.loads(needs['set-matrix']['outputs']['matrix'])
    if roots == ['_empty']:
        return True, '変更対象のルートがないため、Terraform の検査は不要です。'
    if event_name == 'pull_request':
        if needs[validation_job]['result'] != 'success':
            return False, f'対象のルートがあるのに検証していません: {", ".join(roots)}'
        return True, f'AWS に接続しない検証が成功しました（plan は未実行）: {", ".join(roots)}'
    if needs[plan_job]['result'] != 'success':
        return False, (
            f'検査していません。対象のルートがあるのに plan がスキップされました: {", ".join(roots)}。'
            '変数 TERRAFORM_EXECUTION_ENABLED が true か、main での実行かを確認してください。'
        )
    return True, f'plan を実行しました（差分の有無は各ジョブの Summary を確認）: {", ".join(roots)}'


def main():
    needs = json.loads(os.environ['NEEDS'])
    ok, message = evaluate(os.environ['GITHUB_EVENT_NAME'], needs,
                           'terraform-pr-validation', os.environ['PLAN_JOB'])
    print(f'::{"notice" if ok else "error"} title=Terraform の検査結果::{message}')
    with open(os.environ['GITHUB_STEP_SUMMARY'], 'a') as output:
        output.write(f'### Terraform の検査結果\n\n{message}\n')
    return 0 if ok else 1


if __name__ == '__main__':
    sys.exit(main())
