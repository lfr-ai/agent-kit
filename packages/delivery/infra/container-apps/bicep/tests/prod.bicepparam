using '../main.bicep'

param location = 'westeurope'
param appName = 'sample-prod'
param environmentName = 'sample-prod-env'
param stage = 'prod'
// Synthetic digest and IDs: compile-only fixture, not a runnable image or real resources.
param containerImage = 'example.azurecr.io/sample@sha256:aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa'
// main.bicep guards these values; bicep snapshot evaluates the production policy offline.
param availability = {
  minReplicas: 2
  maxReplicas: 10
  zoneRedundant: true
  deletionProtection: true
  infrastructureSubnetId: '/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/network/providers/Microsoft.Network/virtualNetworks/example/subnets/apps'
}
param privateEndpoint = {
  subnetId: '/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/network/providers/Microsoft.Network/virtualNetworks/example/subnets/endpoints'
  privateDnsZoneId: '/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/network/providers/Microsoft.Network/privateDnsZones/privatelink.westeurope.azurecontainerapps.io'
}
