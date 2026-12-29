-- Input Transform Example - the `input` event for intercepting user input.
--
-- Start with this extension:
--   bloodpie -e ./examples/extensions/input-transform.lua
--
-- Then type:
--   ?quick What is Lua?   -> "Respond briefly in 1-2 sentences: What is Lua?"
--   ping                  -> "pong" (instant, no model call)
--   time                  -> current time (instant, no model call)
-- Port of Pi's examples/extensions/input-transform.ts.

pi.on("input", function(event, ctx)
  -- Source-based logic: skip messages another extension injected.
  if event.source == "extension" then
    return { action = "continue" }
  end

  -- Transform: ?quick prefix for brief responses.
  if string.sub(event.text, 1, 7) == "?quick " then
    local query = string.match(string.sub(event.text, 8), "^%s*(.-)%s*$")
    if query == "" then
      ctx.ui.notify("Usage: ?quick <question>", "warning")
      return { action = "handled" }
    end
    return { action = "transform", text = "Respond briefly in 1-2 sentences: " .. query }
  end

  -- Handle: instant responses without the model (the extension shows its own feedback).
  if string.lower(event.text) == "ping" then
    ctx.ui.notify("pong", "info")
    return { action = "handled" }
  end
  if string.lower(event.text) == "time" then
    ctx.ui.notify(pi.isoTime(pi.now()), "info")
    return { action = "handled" }
  end

  return { action = "continue" }
end)
