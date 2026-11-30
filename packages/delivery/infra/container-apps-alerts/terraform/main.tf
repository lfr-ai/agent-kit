locals {
  tags         = { stage = var.stage }
  create_group = length(var.email_receivers) > 0
  # Null when unmonitored; the rules then notify nobody.
  action_group_id = local.create_group ? azapi_resource.notify[0].id : var.existing_action_group_resource_id
  alert_actions   = var.unmonitored ? [] : [{ actionGroupId = local.action_group_id }]
  # Action group short name, shown in SMS and email; at most 12 characters.
  group_short_name_max_length = 12

  # Alert policy, named once and shared by the rules. Severity 2 is Warning (0 is Critical, 4 Verbose).
  alert_severity = 2
  # Slow responses still serve users, so latency is Informational.
  latency_severity = 3
  # Evaluate every minute over a sliding five-minute window (ISO 8601 durations).
  evaluation_frequency = "PT1M"
  window_minutes       = 5
  window_size          = "PT${local.window_minutes}M"
  # Saturation and latency must persist: evaluate every five minutes over fifteen, so brief spikes stay quiet.
  sustained_frequency_minutes = 5
  sustained_frequency         = "PT${local.sustained_frequency_minutes}M"
  sustained_window_minutes    = 15
  sustained_window_size       = "PT${local.sustained_window_minutes}M"
}

# Preserve the owned action group's address when upgrading with the default input.
moved {
  from = azapi_resource.notify
  to   = azapi_resource.notify[0]
}

# Only non-defaults are declared: email keeps the default schema. Teams is configured
# by the operator inside a caller-owned action group (see REFERENCE.md).
resource "azapi_resource" "notify" {
  count     = local.create_group ? 1 : 0
  type      = "Microsoft.Insights/actionGroups@2023-01-01"
  name      = "${var.name_prefix}-notify"
  parent_id = var.resource_group_id
  location  = "global"
  tags      = local.tags
  body = {
    properties = {
      groupShortName = substr(var.name_prefix, 0, local.group_short_name_max_length)
      # Required by this API version.
      enabled        = true
      emailReceivers = [for i, address in var.email_receivers : { name = "email-${i}", emailAddress = address }]
    }
  }
  response_export_values = []
}

# RestartCount is cumulative per replica, so its maximum exposes a crash loop.
resource "azapi_resource" "restarts" {
  type      = "Microsoft.Insights/metricAlerts@2018-03-01"
  name      = "${var.name_prefix}-restarts"
  parent_id = var.resource_group_id
  location  = "global"
  tags      = local.tags
  body = {
    properties = {
      description = "A replica restarted more than ${var.restart_threshold} times: crash loop or failing probes."
      severity    = local.alert_severity
      # Required by this API version.
      enabled = true
      # Stated explicitly: the alert resolves itself when the condition clears.
      autoMitigate        = true
      scopes              = [var.container_app_resource_id]
      evaluationFrequency = local.evaluation_frequency
      windowSize          = local.window_size
      criteria = {
        "odata.type" = "Microsoft.Azure.Monitor.SingleResourceMultipleMetricCriteria"
        allOf = [{
          criterionType   = "StaticThresholdCriterion"
          name            = "restarts"
          metricName      = "RestartCount"
          timeAggregation = "Maximum"
          operator        = "GreaterThan"
          threshold       = var.restart_threshold
        }]
      }
      actions = local.alert_actions
    }
  }
  response_export_values = []
}

# Needs HTTP ingress; an app without ingress emits no Requests.
resource "azapi_resource" "server_errors" {
  type      = "Microsoft.Insights/metricAlerts@2018-03-01"
  name      = "${var.name_prefix}-5xx"
  parent_id = var.resource_group_id
  location  = "global"
  tags      = local.tags
  body = {
    properties = {
      description = "More than ${var.server_error_threshold} HTTP 5xx responses in ${local.window_minutes} minutes."
      severity    = local.alert_severity
      # Required by this API version.
      enabled = true
      # Stated explicitly: the alert resolves itself when the condition clears.
      autoMitigate        = true
      scopes              = [var.container_app_resource_id]
      evaluationFrequency = local.evaluation_frequency
      windowSize          = local.window_size
      criteria = {
        "odata.type" = "Microsoft.Azure.Monitor.SingleResourceMultipleMetricCriteria"
        allOf = [{
          criterionType   = "StaticThresholdCriterion"
          name            = "server-errors"
          metricName      = "Requests"
          dimensions      = [{ name = "statusCodeCategory", operator = "Include", values = ["5xx"] }]
          timeAggregation = "Total"
          operator        = "GreaterThan"
          threshold       = var.server_error_threshold
        }]
      }
      actions = local.alert_actions
    }
  }
  response_export_values = []
}

# CpuPercentage is relative to the app's own CPU limit, so one default fits every size (preview metric).
resource "azapi_resource" "cpu" {
  type      = "Microsoft.Insights/metricAlerts@2018-03-01"
  name      = "${var.name_prefix}-cpu"
  parent_id = var.resource_group_id
  location  = "global"
  tags      = local.tags
  body = {
    properties = {
      description = "Average CPU above ${var.cpu_threshold_percent}% of the app limit for ${local.sustained_window_minutes} minutes."
      severity    = local.alert_severity
      # Required by this API version.
      enabled = true
      # Stated explicitly: the alert resolves itself when the condition clears.
      autoMitigate        = true
      scopes              = [var.container_app_resource_id]
      evaluationFrequency = local.sustained_frequency
      windowSize          = local.sustained_window_size
      criteria = {
        "odata.type" = "Microsoft.Azure.Monitor.SingleResourceMultipleMetricCriteria"
        allOf = [{
          criterionType   = "StaticThresholdCriterion"
          name            = "cpu"
          metricName      = "CpuPercentage"
          timeAggregation = "Average"
          operator        = "GreaterThan"
          threshold       = var.cpu_threshold_percent
        }]
      }
      actions = local.alert_actions
    }
  }
  response_export_values = []
}

# MemoryPercentage is relative to the app's own memory limit (preview metric).
resource "azapi_resource" "memory" {
  type      = "Microsoft.Insights/metricAlerts@2018-03-01"
  name      = "${var.name_prefix}-memory"
  parent_id = var.resource_group_id
  location  = "global"
  tags      = local.tags
  body = {
    properties = {
      description = "Average memory above ${var.memory_threshold_percent}% of the app limit for ${local.sustained_window_minutes} minutes."
      severity    = local.alert_severity
      # Required by this API version.
      enabled = true
      # Stated explicitly: the alert resolves itself when the condition clears.
      autoMitigate        = true
      scopes              = [var.container_app_resource_id]
      evaluationFrequency = local.sustained_frequency
      windowSize          = local.sustained_window_size
      criteria = {
        "odata.type" = "Microsoft.Azure.Monitor.SingleResourceMultipleMetricCriteria"
        allOf = [{
          criterionType   = "StaticThresholdCriterion"
          name            = "memory"
          metricName      = "MemoryPercentage"
          timeAggregation = "Average"
          operator        = "GreaterThan"
          threshold       = var.memory_threshold_percent
        }]
      }
      actions = local.alert_actions
    }
  }
  response_export_values = []
}

# Needs HTTP ingress; ResponseTime is a preview metric in milliseconds.
resource "azapi_resource" "latency" {
  type      = "Microsoft.Insights/metricAlerts@2018-03-01"
  name      = "${var.name_prefix}-latency"
  parent_id = var.resource_group_id
  location  = "global"
  tags      = local.tags
  body = {
    properties = {
      description = "Average response time above ${var.latency_threshold_ms} ms for ${local.sustained_window_minutes} minutes."
      severity    = local.latency_severity
      # Required by this API version.
      enabled = true
      # Stated explicitly: the alert resolves itself when the condition clears.
      autoMitigate        = true
      scopes              = [var.container_app_resource_id]
      evaluationFrequency = local.sustained_frequency
      windowSize          = local.sustained_window_size
      criteria = {
        "odata.type" = "Microsoft.Azure.Monitor.SingleResourceMultipleMetricCriteria"
        allOf = [{
          criterionType   = "StaticThresholdCriterion"
          name            = "latency"
          metricName      = "ResponseTime"
          timeAggregation = "Average"
          operator        = "GreaterThan"
          threshold       = var.latency_threshold_ms
        }]
      }
      actions = local.alert_actions
    }
  }
  response_export_values = []
}
