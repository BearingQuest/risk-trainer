output "state_bucket" {
  description = "Terraform state bucket; pass it to terraform init -backend-config and set it as the TF_STATE_BUCKET repo variable."
  value       = aws_s3_bucket.state.bucket
}

output "plan_role_arn" {
  description = "Role for the deploy workflow's plan job (push to main). Repo variable AWS_PLAN_ROLE_ARN."
  value       = aws_iam_role.gha["plan"].arn
}

output "deploy_role_arn" {
  description = "Role for the apply job in the prod environment. Environment variable AWS_DEPLOY_ROLE_ARN."
  value       = aws_iam_role.gha["deploy"].arn
}

output "app_boundary_arn" {
  description = "Permissions boundary the app module must attach to the Lambda role."
  value       = aws_iam_policy.app_boundary.arn
}

output "acm_certificate_arn" {
  description = "ARN of the us-east-1 certificate for app_domain_name. Repo variable ACM_CERTIFICATE_ARN, once its status is ISSUED."
  value       = aws_acm_certificate.this.arn
}

output "acm_validation_record" {
  description = "DNS record that validates the certificate: add it in Cloudflare as a CNAME (DNS only) and keep it for renewals."
  value = one([
    for o in aws_acm_certificate.this.domain_validation_options : {
      name  = o.resource_record_name
      type  = o.resource_record_type
      value = o.resource_record_value
    }
  ])
}
