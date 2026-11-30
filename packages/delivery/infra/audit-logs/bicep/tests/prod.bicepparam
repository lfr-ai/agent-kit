using '../main.bicep'

param stage = 'prod'
// Synthetic IDs: compile-only fixture, not real resources.
// main.bicep guards these values; bicep snapshot evaluates the inputs offline.
param logAnalyticsWorkspaceId = '/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/monitoring/providers/Microsoft.OperationalInsights/workspaces/example'
param actionGroupId = '/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/monitoring/providers/Microsoft.Insights/actionGroups/sample-prod-notify'
