using '../main.bicep'

param location = 'westeurope'
param name = 'sample-apim-prod'
param stage = 'prod'
param publisherEmail = 'platform@example.com'
// Synthetic IDs: compile-only fixture, not real resources.
// main.bicep guards these values; bicep snapshot evaluates the production policy offline.
param backendUrl = 'https://sample-app.example.com'
param entraAudience = 'api://sample-backend'
param entraTenantId = '00000000-0000-0000-0000-000000000000'
param logAnalyticsWorkspaceId = '/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/monitoring/providers/Microsoft.OperationalInsights/workspaces/example'
