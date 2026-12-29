-- Protected Paths Extension
--
-- Blocks write and edit operations to protected paths. Useful for
-- preventing accidental changes to sensitive files.
-- Port of Pi's examples/extensions/protected-paths.ts.

local protectedPaths = { ".env", ".git/", "node_modules/" }

pi.on("tool_call", function(event, ctx)
  if event.toolName ~= "write" and event.toolName ~= "edit" then return nil end
  local path = event.input.path or ""
  for _, protected in ipairs(protectedPaths) do
    if string.find(path, protected, 1, true) then
      if ctx.hasUI then
        ctx.ui.notify("Blocked write to protected path: " .. path, "warning")
      end
      return { block = true, reason = 'Path "' .. path .. '" is protected' }
    end
  end
  return nil
end)
