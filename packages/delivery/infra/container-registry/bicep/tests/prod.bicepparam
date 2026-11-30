using '../main.bicep'

param location = 'westeurope'
param name = 'sampleprodacr'
param stage = 'prod'
// Synthetic IDs: compile-only fixture, not real resources.
param pullPrincipalId = '00000000-0000-0000-0000-000000000000'
param pushPrincipalId = '11111111-1111-1111-1111-111111111111'
// main.bicep guards these values; bicep snapshot evaluates the production policy offline.
// Premium because privateEndpoint is supplied below; no public access or IP rules.
param sku = 'Premium'
param privateEndpoint = {
  subnetId: '/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/network/providers/Microsoft.Network/virtualNetworks/example/subnets/registry'
  privateDnsZoneId: '/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/network/providers/Microsoft.Network/privateDnsZones/privatelink.azurecr.io'
}
param logAnalyticsWorkspaceId = '/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/monitoring/providers/Microsoft.OperationalInsights/workspaces/example'
