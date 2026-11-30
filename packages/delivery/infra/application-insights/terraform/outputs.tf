output "application_insights_resource_id" {
  description = "Application Insights ARM ID."
  value       = azapi_resource.component.id
}

output "connection_string" {
  description = "Ingestion target for the app. With allow_local_auth it alone can ingest into this dev resource; other stages also need an Entra ID token."
  value       = azapi_resource.component.output.properties.ConnectionString
  # Redacted from plan and CLI output; a root module that re-exports it must mark it sensitive too.
  sensitive = true
}
