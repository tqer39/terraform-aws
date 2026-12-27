mock_provider "aws" {}
mock_provider "http" {
  mock_data "http" {
    defaults = { response_body = "{\"jwks_uri\":\"https://example.com/jwks\"}" }
  }
}
mock_provider "tls" {
  mock_data "tls_certificate" {
    defaults = { certificates = [{ sha1_fingerprint = "0000000000000000000000000000000000000000" }] }
  }
}

run "plan_role_is_read_only" {
  command = plan

  assert {
    condition = jsondecode(aws_iam_role.plan.assume_role_policy).Statement[0].Condition == {
      StringEquals = {
        "token.actions.githubusercontent.com:aud" = "sts.amazonaws.com"
        "token.actions.githubusercontent.com:sub" = "repo:tqer39/terraform-aws:ref:refs/heads/main"
      }
    }
    error_message = "plan ロールは terraform-aws の main だけを信頼する必要があります。"
  }
  assert {
    condition = alltrue(flatten([
      for statement in jsondecode(aws_iam_role_policy.plan.policy).Statement : [
        for action in statement.Action :
        can(regex("^(s3|iam):(Get|List)[A-Za-z]+$", action)) || statement.Sid == "LockState"
      ]
    ]))
    error_message = "ロック以外の書き込みとワイルドカードを許可してはいけません。"
  }
  assert {
    condition = alltrue(flatten([
      for statement in jsondecode(aws_iam_role_policy.plan.policy).Statement : [
        for resource in statement.Resource :
        !strcontains(resource, "*") && (statement.Sid != "LockState" || endswith(resource, ".tfstate.tflock"))
      ]
    ]))
    error_message = "書き込み先はロック用のオブジェクトだけに限定してください。"
  }
}
