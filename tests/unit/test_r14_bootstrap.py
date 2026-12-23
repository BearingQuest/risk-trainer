"""R14 — bootstrap guardrails that `terraform test` can't see (lifecycle and condition operators).

The trust-policy values themselves are asserted in infra/bootstrap/tests/bootstrap.tftest.hcl.
"""

import re

import yaml

from tests.helpers import REPO_ROOT, hcl_blocks

BOOTSTRAP = REPO_ROOT / "infra" / "bootstrap"


def bootstrap_text() -> str:
    return "\n".join(p.read_text(encoding="utf-8") for p in sorted(BOOTSTRAP.glob("*.tf")))


def test_r14_state_bucket_prevent_destroy() -> None:
    (bucket,) = hcl_blocks(bootstrap_text(), r'resource\s+"aws_s3_bucket"\s+"state"\s*\{')
    (lifecycle,) = hcl_blocks(bucket, r"lifecycle\s*\{")
    assert re.search(r"prevent_destroy\s*=\s*true", lifecycle)


def test_r14_oidc_audience_is_explicit() -> None:
    text = bootstrap_text()
    assert re.search(r'oidc_audience\s*=\s*"sts\.amazonaws\.com"', text)
    assert re.search(r"client_id_list\s*=\s*\[local\.oidc_audience\]", text)


def test_r14_trust_policies_use_exact_subjects() -> None:
    (role,) = hcl_blocks(bootstrap_text(), r'resource\s+"aws_iam_role"\s+"gha"\s*\{')
    assert "StringLike" not in role
    assert re.search(r'"\$\{local\.oidc_host\}:aud"\s*=\s*local\.oidc_audience', role)
    assert re.search(r'"\$\{local\.oidc_host\}:sub"\s*=\s*each\.value', role)
    text = bootstrap_text()
    # GitHub's immutable subject: owner@owner_id/name@repo_id.
    assert (
        'gh_repo    = "${local.gh_owner}@${var.github_owner_id}/'
        '${local.gh_name}@${var.github_repository_id}"' in text
    )
    assert 'plan_sub   = "repo:${local.gh_repo}:ref:refs/heads/main"' in text
    assert 'deploy_sub = "repo:${local.gh_repo}:environment:prod"' in text
    assert re.search(r'variable\s+"github_owner_id"\s*\{[^}]*default\s*=\s*"352613740"', text)
    assert re.search(r'variable\s+"github_repository_id"\s*\{[^}]*default\s*=\s*"1398551921"', text)
    assert not re.search(r'_sub\s*=\s*"[^"]*\*', text), "no wildcard in an OIDC subject"


def test_r14_no_long_lived_keys() -> None:
    text = bootstrap_text()
    for forbidden in ("aws_iam_access_key", "aws_iam_user"):
        assert forbidden not in text


def test_r14_state_bucket_cost_rules() -> None:
    text = bootstrap_text()
    assert 'sse_algorithm = "AES256"' in text, "SSE-S3, not a customer-managed KMS key"
    assert "aws_kms_key" not in text


def test_r14_iac_job_runs_terraform_test() -> None:
    workflow = yaml.safe_load((REPO_ROOT / ".github/workflows/ci.yml").read_text(encoding="utf-8"))
    iac_steps = " ".join(step.get("run", "") for step in workflow["jobs"]["iac"]["steps"])
    assert 'terraform -chdir="$dir" test' in iac_steps


# R12 — the custom-domain certificate. `terraform test` runs on a mocked provider, so it can't see
# the alias region, lifecycle blocks, absent arguments or absent resources; they're checked here.


def aws_providers() -> tuple[str, str]:
    """The default aws provider block and the one with alias us_east_1, in that order."""
    blocks = hcl_blocks(bootstrap_text(), r'provider\s+"aws"\s*\{')
    plain = [b for b in blocks if "alias" not in b]
    aliased = [b for b in blocks if re.search(r'alias\s*=\s*"us_east_1"', b)]
    assert len(blocks) == 2 and len(plain) == 1 and len(aliased) == 1
    return plain[0], aliased[0]


def acm_certificate() -> str:
    (cert,) = hcl_blocks(bootstrap_text(), r'resource\s+"aws_acm_certificate"\s+"this"\s*\{')
    return cert


def test_r12_acm_provider_alias_is_us_east_1_in_the_same_account() -> None:
    default, aliased = aws_providers()
    assert re.search(r'region\s*=\s*"us-east-1"', aliased)
    assert re.search(r"region\s*=\s*var\.region", default)
    for block in (default, aliased):
        assert re.search(r"allowed_account_ids\s*=\s*\[var\.account_id\]", block)
    (default_tags,) = hcl_blocks(default, r"default_tags\s*\{")
    (aliased_tags,) = hcl_blocks(aliased, r"default_tags\s*\{")
    assert re.sub(r"\s+", " ", default_tags) == re.sub(r"\s+", " ", aliased_tags)


def test_r12_acm_certificate_is_requested_in_us_east_1() -> None:
    assert re.search(r"provider\s*=\s*aws\.us_east_1", acm_certificate())


def test_r12_acm_certificate_settings() -> None:
    cert = acm_certificate()
    assert re.search(r"domain_name\s*=\s*var\.app_domain_name", cert)
    assert re.search(r'validation_method\s*=\s*"DNS"', cert)
    assert re.search(r'key_algorithm\s*=\s*"RSA_2048"', cert)
    assert "subject_alternative_names" not in cert
    (lifecycle,) = hcl_blocks(cert, r"lifecycle\s*\{")
    assert re.search(r"create_before_destroy\s*=\s*true", lifecycle)


def test_r12_app_domain_default_and_validation() -> None:
    (variable,) = hcl_blocks(bootstrap_text(), r'variable\s+"app_domain_name"\s*\{')
    assert re.search(r'default\s*=\s*"risktrainer\.bearingquest\.com"', variable)
    assert "*" not in variable.split("validation")[0], "no wildcard default"
    assert r"bearingquest\\.com$" in variable, "the validation pins the parent domain"


def test_r12_one_certificate_and_no_validation_resource() -> None:
    text = bootstrap_text()
    assert len(re.findall(r'resource\s+"aws_acm_certificate"', text)) == 1
    # Apply must not wait for the DNS record the owner adds by hand.
    assert not re.search(r'resource\s+"aws_acm_certificate_validation"', text)


def test_r12_acm_outputs() -> None:
    text = bootstrap_text()
    (arn,) = hcl_blocks(text, r'output\s+"acm_certificate_arn"\s*\{')
    assert re.search(r"value\s*=\s*aws_acm_certificate\.this\.arn", arn)
    (record,) = hcl_blocks(text, r'output\s+"acm_validation_record"\s*\{')
    assert "aws_acm_certificate.this.domain_validation_options" in record
    for field in ("resource_record_name", "resource_record_type", "resource_record_value"):
        assert field in record
    for block in (arn, record):
        assert "sensitive" not in block, "neither output is a secret"
