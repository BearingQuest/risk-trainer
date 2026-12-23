# --- Custom-domain certificate (R12) ---
#
# The owner applies this module, so the deploy role never needs acm:RequestCertificate.
# CloudFront accepts ACM certificates only from us-east-1, hence the aliased provider.
#
# There is deliberately no aws_acm_certificate_validation resource: it would make apply wait
# for a DNS record that the owner adds by hand in Cloudflare. The owner checks the status
# (README.md) instead. The validation CNAME must stay in DNS for renewals.
resource "aws_acm_certificate" "this" {
  provider = aws.us_east_1

  domain_name       = var.app_domain_name
  validation_method = "DNS"
  key_algorithm     = "RSA_2048" # the largest key CloudFront accepts

  lifecycle {
    create_before_destroy = true
  }
}
