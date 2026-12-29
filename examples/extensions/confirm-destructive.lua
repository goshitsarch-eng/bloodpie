-- Confirm Destructive Actions Extension
--
-- Asks for confirmation before destructive session actions (clear, switch,
-- fork). Shows how to cancel session events with the before_* events.
-- Port of Pi's examples/extensions/confirm-destructive.ts.

pi.on("session_before_switch", function(event, ctx)
  if not ctx.hasUI then return nil end

  if event.reason == "new" then
    local confirmed = ctx.ui.confirm("Clear session?", "This will delete all messages in the current session.")
    if not confirmed then
      ctx.ui.notify("Clear cancelled", "info")
      return { cancel = true }
    end
    return nil
  end

  -- reason == "resume": is there anything in the current session?
  local hasUnsavedWork = false
  for _, entry in ipairs(ctx.sessionManager.getEntries()) do
    if entry.type == "message" and entry.message.role == "user" then hasUnsavedWork = true end
  end

  if hasUnsavedWork then
    local confirmed = ctx.ui.confirm("Switch session?", "You have messages in the current session. Switch anyway?")
    if not confirmed then
      ctx.ui.notify("Switch cancelled", "info")
      return { cancel = true }
    end
  end
  return nil
end)

pi.on("session_before_fork", function(event, ctx)
  if not ctx.hasUI then return nil end

  local choice = ctx.ui.select("Fork from entry " .. string.sub(tostring(event.entryId or ""), 1, 8) .. "?", {
    "Yes, create fork",
    "No, stay in current session",
  })

  if choice ~= "Yes, create fork" then
    ctx.ui.notify("Fork cancelled", "info")
    return { cancel = true }
  end
  return nil
end)
