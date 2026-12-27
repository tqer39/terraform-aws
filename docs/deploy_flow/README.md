# デプロイフロー

[README](../../README.md) / [Terraform の運用](../terraform-operations.md)

## 変更の流れ

GitHub Flow で作業ブランチから PR を作成し、検証・レビュー後に `main` へマージします。
現行ワークフローでは、マージ時に apply は実行しません。

| イベント | Terraform の処理 |
| :--- | :--- |
| PR | 変更に関係するルートを AWS 認証なしで fmt・init・validate |
| `main` への push | 変更に関係するルートを OIDC 認証で plan |
| 定期実行 | デプロイ対象一覧のルートを plan して差分を確認 |
| `main` での手動実行 | plan。portfolio と sandbox は `CHECK_DIFF=_false` かつ差分がある場合に apply |

AWS 認証を使うジョブには、リポジトリ変数 `TERRAFORM_EXECUTION_ENABLED=true` が必要です。
未設定や `false` の場合はスキップします。対象のルートがあるのに plan をスキップした push・定期実行・手動実行は、
検査していないことが分かるように `workflow-result-*` を失敗にします。変更対象がない場合は成功です。
Markdown だけの変更では、PR・push の Terraform 対象は選択されません。
手動・定期実行は [デプロイ対象一覧](../../.github/workflows/deploy_pipeline/)に記載されたルートを選択します。
一覧で `#` から始まる行はコメントです。対象から外したルートは、理由と戻し方をコメントに残します。

management は、GitHub Actions では読み取り専用ロール `management-terraform-aws-plan` で plan だけを実行します。
apply はオーナーが SSO で認証し、レビュー済みの `main` から手元で実行します。

## GitHub Actions での実行

1. 対象環境のワークフローを開きます。
   [Management](../../.github/workflows/_terraform-aws-management.yml)、
   [Portfolio](../../.github/workflows/_terraform-aws-portfolio.yml)、
   [Sandbox](../../.github/workflows/_terraform-aws-sandbox.yml) が対象です。
2. `main` を選び、`CHECK_DIFF=_true`（既定値）で手動実行して plan を確認します。
3. plan をレビューした後、反映する場合は `main` と `CHECK_DIFF=_false` を指定して手動実行します。
   この実行でも plan を取り直し、差分があるルートだけ apply します。
4. 実行ログとデプロイ結果を確認します。

GitHub Actions は OIDC を使用します。management を除き、ローカルからのデプロイは原則禁止です。
権限と認証の詳細は [GitHub Actions のサプライチェーン対策](../github-actions-security.md)を参照してください。
実際のリポジトリ変数、AWS 側の信頼ポリシー、ロールの権限は実行前に確認します。

## ブランチ運用の図

この図はブランチ運用の参考です。apply の実行条件は上記の手順とワークフローを参照してください。

![GitHub Flow](GitHub_flow.drawio.svg)
