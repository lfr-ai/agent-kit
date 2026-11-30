// Exported guards are also evaluated offline by build-params in the tests.
@export()
func requireWorkspaceId(value string) string =>
  startsWith(value, '/subscriptions/') && contains(toLower(value), '/microsoft.operationalinsights/workspaces/')
    ? value
    : fail('logAnalyticsWorkspaceId must be a Log Analytics workspace ARM ID.')

func onlyChars(value string, alphabet string) bool =>
  empty(filter(range(0, length(value)), i => !contains(alphabet, substring(value, i, 1))))

@export()
func requirePrincipalId(value string) string =>
  map(split(value, '-'), part => length(part)) == [8, 4, 4, 4, 12] && onlyChars(value, '0123456789abcdefABCDEF-')
    ? value
    : fail('principalId must be the object (principal) ID GUID of the existing app identity.')

@export()
func requireLocalAuth(stage string, allow bool) bool =>
  allow && stage != 'dev'
    ? fail('allowLocalAuth is only for dev; test, staging and prod accept Entra ID authenticated ingestion only.')
    : allow

@description('Azure region; normally the workspace region.')
@minLength(1)
param location string

@description('Application Insights resource name. Use a distinct name per stage.')
@minLength(1)
param name string

@allowed(['dev', 'test', 'staging', 'prod'])
param stage string

@description('ARM ID of the existing Log Analytics workspace that stores the telemetry.')
param logAnalyticsWorkspaceId string

@description('Object (principal) ID of the existing app identity that publishes telemetry.')
param principalId string

@description('Also accept telemetry sent with the connection string alone, without an Entra ID token. Defaults to false in every stage; only dev may opt in with true.')
param allowLocalAuth bool = false

var workspaceId = requireWorkspaceId(logAnalyticsWorkspaceId)
var objectId = requirePrincipalId(principalId)
var localAuth = requireLocalAuth(stage, allowLocalAuth)
// Monitoring Metrics Publisher: the built-in role for Entra ID authenticated ingestion.
var publisherRoleId = '3913510d-42f4-4e42-8a64-420c390055eb'

// Only non-defaults are declared: public ingestion and query, sampling, IP
// masking and retention (owned by the workspace) stay at platform defaults.
resource component 'Microsoft.Insights/components@2020-02-02' = {
  name: name
  location: location
  tags: { stage: stage }
  // Required by this API version.
  kind: 'web'
  properties: {
    // Required by this API version.
    Application_Type: 'web'
    WorkspaceResourceId: workspaceId
    // Declared in every stage so a redeployment reverts drift. Entra ID only by
    // default; only dev may opt in to connection-string ingestion for local runs.
    DisableLocalAuth: !localAuth
  }
}

resource publisher 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  name: guid(component.id, objectId, publisherRoleId)
  scope: component
  properties: {
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', publisherRoleId)
    principalId: objectId
    // Lets ARM assign a newly created managed identity before Entra ID replication completes.
    principalType: 'ServicePrincipal'
  }
}

output applicationInsightsResourceId string = component.id
// An identifier, not a credential, unless a dev deployment opts in with
// allowLocalAuth: then it alone can ingest. Otherwise an Entra ID token is required.
output connectionString string = component.properties.ConnectionString
