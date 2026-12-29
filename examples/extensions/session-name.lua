-- Session naming example.
--
-- Shows setSessionName/getSessionName to give sessions friendly names
-- that appear in the session selector instead of the first message.
--
-- Usage: /session-name [name] - set or show the session name
-- Port of Pi's examples/extensions/session-name.ts.

pi.registerCommand("session-name", {
  description = "Set or show session name (usage: /session-name [new name])",
  handler = function(args, ctx)
    local name = string.match(args, "^%s*(.-)%s*$")
    if name ~= "" then
      pi.setSessionName(name)
      ctx.ui.notify("Session named: " .. name, "info")
    else
      local current = pi.getSessionName()
      if current and current ~= "" then
        ctx.ui.notify("Session: " .. current, "info")
      else
        ctx.ui.notify("No session name set", "info")
      end
    end
  end,
})
