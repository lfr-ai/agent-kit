using '../main.bicep'

param location = 'westeurope'
param name = 'sample-prod-vnet'
param stage = 'prod'
// main.bicep guards these values; bicep snapshot evaluates the shared input policy offline.
param addressPrefix = '10.30.0.0/24'
param privateDnsZones = ['keyVault', 'containerRegistry', 'containerApps']
// Explicit cost decision; the prod default is also natGateway.
param egress = { mode: 'natGateway' }
