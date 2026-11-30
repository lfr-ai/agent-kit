using '../main.bicep'

param location = 'westeurope'
param name = 'sampleprodtfstate'
param stage = 'prod'
// Synthetic object ID: compile-only fixture, not a real identity.
param principalId = '00000000-0000-0000-0000-000000000000'
// main.bicep guards this value; bicep snapshot evaluates the production policy offline.
param sku = 'Standard_GZRS'
