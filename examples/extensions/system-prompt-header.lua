-- Shows the length of the system prompt as a status item.
--
-- Shows ctx.getSystemPrompt() for reading the system prompt in force.
-- Port of Pi's examples/extensions/system-prompt-header.ts.

pi.on("agent_start", function(event, ctx)
  local prompt = ctx.getSystemPrompt()
  ctx.ui.setStatus("system-prompt", "System: " .. #prompt .. " chars")
end)

pi.on("session_shutdown", function(event, ctx)
  ctx.ui.setStatus("system-prompt", nil)
end)
