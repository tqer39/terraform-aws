# GitHub Actions の差分検査だけに使う読み取り専用ロール。
# apply の権限は GitHub Actions に渡さないため、management の apply はオーナーが SSO で行う。
locals {
  plan_oidc_provider_arn = "arn:aws:iam::${local.aws_account_id}:oidc-provider/token.actions.githubusercontent.com"
  plan_role_name         = "${local.aws_env_name}-${local.repository}-plan"
  plan_state_bucket_arn  = "arn:aws:s3:::${local.tfstate_bucket_name.apne1}"
  plan_state_arns = [
    "${local.plan_state_bucket_arn}/management/management-base.tfstate",
    "${local.plan_state_bucket_arn}/terraform-aws/terraform/environments/management/management-base_apne1.tfstate",
  ]
}

resource "aws_iam_role" "plan" {
  name = local.plan_role_name
  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Action    = "sts:AssumeRoleWithWebIdentity"
      Principal = { Federated = local.plan_oidc_provider_arn }
      Condition = {
        StringEquals = {
          "token.actions.githubusercontent.com:aud" = "sts.amazonaws.com"
          "token.actions.githubusercontent.com:sub" = "repo:${local.organization}/${local.repository}:ref:refs/heads/main"
        }
      }
    }]
  })

  depends_on = [module.oidc_github_actions_id_provider]
}

resource "aws_iam_role_policy" "plan" {
  name = "terraform-plan-read"
  role = aws_iam_role.plan.name
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Sid      = "ReadState"
        Effect   = "Allow"
        Action   = ["s3:GetObject"]
        Resource = local.plan_state_arns
      },
      {
        # plan も state をロックするため、書き込みはロック用のオブジェクトだけに許可する。
        Sid      = "LockState"
        Effect   = "Allow"
        Action   = ["s3:GetObject", "s3:PutObject", "s3:DeleteObject"]
        Resource = [for arn in local.plan_state_arns : "${arn}.tflock"]
      },
      {
        Sid    = "ReadStateBucketSettings"
        Effect = "Allow"
        Action = [
          "s3:GetAccelerateConfiguration",
          "s3:GetBucketAcl",
          "s3:GetBucketCORS",
          "s3:GetBucketLogging",
          "s3:GetBucketObjectLockConfiguration",
          "s3:GetBucketPolicy",
          "s3:GetBucketPublicAccessBlock",
          "s3:GetBucketRequestPayment",
          "s3:GetBucketTagging",
          "s3:GetBucketVersioning",
          "s3:GetBucketWebsite",
          "s3:GetEncryptionConfiguration",
          "s3:GetLifecycleConfiguration",
          "s3:GetReplicationConfiguration",
          "s3:ListBucket",
          "s3:ListTagsForResource",
        ]
        Resource = [local.plan_state_bucket_arn]
      },
      {
        Sid      = "ReadOidcProvider"
        Effect   = "Allow"
        Action   = ["iam:GetOpenIDConnectProvider"]
        Resource = [local.plan_oidc_provider_arn]
      },
      {
        Sid    = "ReadPlanRole"
        Effect = "Allow"
        Action = [
          "iam:GetRole",
          "iam:GetRolePolicy",
          "iam:ListAttachedRolePolicies",
          "iam:ListRolePolicies",
        ]
        Resource = ["arn:aws:iam::${local.aws_account_id}:role/${local.plan_role_name}"]
      },
    ]
  })
}
