-- Structured Output Tool
--
-- Shows `terminate = true`, so the agent can end on a tool call without
-- paying for one more model turn.
-- Port of Pi's examples/extensions/structured-output.ts.

pi.registerTool({
  name = "structured_output",
  label = "Structured Output",
  description = "Return a final structured answer. Use this as your last action when the user asks for structured output or a machine-readable summary.",
  promptSnippet = "Emit a final structured answer as a terminating tool result",
  promptGuidelines = {
    "Use structured_output as your final action when the user asks for structured output, JSON-like output, or a machine-readable summary.",
    "After calling structured_output, do not emit another assistant response in the same turn.",
  },
  parameters = {
    type = "object",
    properties = {
      headline = { type = "string", description = "Short title for the result" },
      summary = { type = "string", description = "One-paragraph summary" },
      actionItems = { type = "array", items = { type = "string" }, description = "Concrete next steps or key bullets" },
    },
    required = { "headline", "summary", "actionItems" },
  },
  execute = function(toolCallId, params)
    return {
      content = { { type = "text", text = "Saved structured output: " .. params.headline } },
      details = {
        headline = params.headline,
        summary = params.summary,
        actionItems = pi.json.array(params.actionItems),
      },
      terminate = true,
    }
  end,
})

-- How the result is drawn: the headline, the summary, then the numbered items.
pi.registerToolRenderer("structured_output", {
  renderResult = function(result, options, theme)
    local details = result.details
    if type(details) ~= "table" then
      local first = type(result.content) == "table" and result.content[1]
      return { first and first.text or "" }
    end
    local lines = {
      theme.fg("toolTitle", theme.bold(details.headline)),
      theme.fg("text", details.summary),
      "",
    }
    for index, item in ipairs(details.actionItems or {}) do
      lines[#lines + 1] = theme.fg("muted", index .. ". " .. item)
    end
    return lines
  end,
})
