# Plan the real container body against a synthetic identity; never contact Azure.
mock_provider "azapi" {
  mock_data "azapi_resource" {
    defaults = {
      output = { properties = { clientId = "11111111-1111-1111-1111-111111111111" } }
    }
  }
}

variables {
  resource_group_id             = "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/example"
  location                      = "westeurope"
  app_name                      = "sample-dev"
  environment_name              = "sample-dev-env"
  stage                         = "dev"
  container_image               = "example.azurecr.io/sample@sha256:aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"
  existing_identity_resource_id = "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/example/providers/Microsoft.ManagedIdentity/userAssignedIdentities/apps"
  availability = {
    min_replicas        = 0
    max_replicas        = 3
    zone_redundant      = false
    deletion_protection = false
  }
}

# Keep the working telemetry case first: Terraform skips later runs after a failure.
run "identity_with_telemetry" {
  command = plan
  variables {
    application_insights_connection_string = "InstrumentationKey=00000000-0000-0000-0000-000000000000;IngestionEndpoint=https://westeurope-5.in.applicationinsights.azure.com/"
  }
  assert {
    condition     = one([for entry in azapi_resource.app.body.properties.template.containers[0].env : entry.value if entry.name == "AZURE_CLIENT_ID"]) == "11111111-1111-1111-1111-111111111111"
    error_message = "Telemetry must retain the configured managed identity client ID."
  }
}

run "identity_without_telemetry" {
  command = plan
  assert {
    condition = jsonencode({
      for entry in azapi_resource.app.body.properties.template.containers[0].env : entry.name => entry.value
      }) == jsonencode({
      AZURE_CLIENT_ID = "11111111-1111-1111-1111-111111111111"
    })
    error_message = "Without telemetry, emit AZURE_CLIENT_ID from the configured managed identity and no telemetry variables."
  }
}
