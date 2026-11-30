using '../main.bicep'

param location = 'westeurope'
param name = 'sample-prod'
param stage = 'prod'
// Synthetic IDs: compile-only fixture, not real resources.
// main.bicep guards these values; bicep snapshot evaluates the inputs offline.
param logAnalyticsWorkspaceId = '/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/monitoring/providers/Microsoft.OperationalInsights/workspaces/example'
param principalId = '00000000-0000-0000-0000-000000000000'
// Explicit for review: production accepts Entra ID authenticated ingestion only.
param allowLocalAuth = false
