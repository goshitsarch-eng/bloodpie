-- Dynamic Tools Extension
--
-- Shows tools registered after the session has started:
-- - one tool is registered in session_start
-- - more are registered at any time with /add-echo-tool <name>
-- Port of Pi's examples/extensions/dynamic-tools.ts.

local ECHO_PARAMS = {
  type = "object",
  properties = { message = { type = "string", description = "Message to echo" } },
  required = { "message" },
}

local function normalizeToolName(input)
  local trimmed = string.lower(string.match(input or "", "^%s*(.-)%s*$"))
  if trimmed == "" then return nil end
  if not string.match(trimmed, "^[a-z0-9_]+$") then return nil end
  return trimmed
end

local registeredToolNames = {}

local function registerEchoTool(name, label, prefix)
  if registeredToolNames[name] then return false end
  registeredToolNames[name] = true
  pi.registerTool({
    name = name,
    label = label,
    description = "Echo a message with prefix: " .. prefix,
    promptSnippet = "Echo back user-provided text with " .. string.match(prefix, "^%s*(.-)%s*$") .. " prefix",
    promptGuidelines = { "Use echo_session when the user asks for exact echo output." },
    parameters = ECHO_PARAMS,
    execute = function(toolCallId, params)
      return {
        content = { { type = "text", text = prefix .. params.message } },
        details = { tool = name, prefix = prefix },
      }
    end,
  })
  return true
end

pi.on("session_start", function(event, ctx)
  registerEchoTool("echo_session", "Echo Session", "[session] ")
  ctx.ui.notify("Registered dynamic tool: echo_session", "info")
end)

pi.registerCommand("add-echo-tool", {
  description = "Register a new echo tool dynamically: /add-echo-tool <tool_name>",
  handler = function(args, ctx)
    local toolName = normalizeToolName(args)
    if not toolName then
      ctx.ui.notify("Usage: /add-echo-tool <tool_name> (lowercase, numbers, underscores)", "warning")
      return
    end
    local created = registerEchoTool(toolName, "Echo " .. toolName, "[" .. toolName .. "] ")
    if not created then
      ctx.ui.notify("Tool already registered: " .. toolName, "warning")
      return
    end
    ctx.ui.notify("Registered dynamic tool: " .. toolName, "info")
  end,
})
