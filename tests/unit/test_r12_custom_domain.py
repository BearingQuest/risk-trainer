"""R12 — the custom domain's static guardrails. The attribute values (alias, SNI, TLS version and
certificate ARN) are asserted in infra/modules/app/tests/app.tftest.hcl.
"""

import re

from tests.helpers import REPO_ROOT

INFRA = REPO_ROOT / "infra"
CLOUDFRONT = INFRA / "modules" / "app" / "cloudfront.tf"


def test_r12_distribution_never_uses_dedicated_ip_ssl_or_the_default_certificate() -> None:
    text = CLOUDFRONT.read_text(encoding="utf-8")
    assert not re.search(r'ssl_support_method\s*=\s*"vip"', text), "dedicated-IP SSL is paid"
    assert "cloudfront_default_certificate" not in text


def test_r12_no_checkov_skip_for_the_tls_checks() -> None:
    for path in INFRA.rglob("*.tf"):
        text = path.read_text(encoding="utf-8")
        assert not re.search(r"checkov:skip=CKV(2)?_AWS_(174|42)\b", text), path


def test_r12_prod_passes_the_domain_and_certificate_to_the_module() -> None:
    text = (INFRA / "envs" / "prod" / "main.tf").read_text(encoding="utf-8")
    assert re.search(r"domain_name\s*=\s*var\.domain_name", text)
    assert re.search(r"acm_certificate_arn\s*=\s*var\.acm_certificate_arn", text)


def test_r12_readme_names_the_custom_domain() -> None:
    readme = (REPO_ROOT / "README.md").read_text(encoding="utf-8")
    assert "risktrainer.bearingquest.com" in readme


def test_r12_prd_states_the_minimum_tls_version() -> None:
    prd = (REPO_ROOT / "docs" / "PRD.md").read_text(encoding="utf-8")
    assert "TLSv1.2_2021" in prd
