using '../main.bicep'

param location = 'westeurope'
param name = 'sample-prod-search'
param stage = 'prod'
// Synthetic IDs: compile-only fixture, not real resources.
param principalId = '00000000-0000-0000-0000-000000000000'
param indexingPrincipalId = '11111111-1111-1111-1111-111111111111'
// main.bicep guards these values; bicep snapshot evaluates the production policy offline.
param replicaCount = 3
param privateEndpoint = {
  subnetId: '/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/network/providers/Microsoft.Network/virtualNetworks/example/subnets/search'
  privateDnsZoneId: '/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/network/providers/Microsoft.Network/privateDnsZones/privatelink.search.windows.net'
}
param logAnalyticsWorkspaceId = '/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/monitoring/providers/Microsoft.OperationalInsights/workspaces/example'
