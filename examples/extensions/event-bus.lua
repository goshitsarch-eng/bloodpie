-- Inter-extension event bus example.
--
-- Shows pi.events for communication between extensions: one extension
-- emits events that other extensions listen to.
--
-- Usage: /emit [message] - emit an event on the bus
-- Port of Pi's examples/extensions/event-bus.ts.

-- Keep ctx for use in the bus listener.
local currentCtx = nil

pi.on("session_start", function(event, ctx)
  currentCtx = ctx
end)

-- Listen for events from other extensions (and from this one).
pi.events.on("my:notification", function(data)
  if currentCtx then
    currentCtx.ui.notify("Event from " .. tostring(data.from) .. ": " .. tostring(data.message), "info")
  end
end)

-- Command to emit events (the listener above receives them).
pi.registerCommand("emit", {
  description = "Emit my:notification event (usage: /emit message)",
  handler = function(args, ctx)
    local message = string.match(args, "^%s*(.-)%s*$")
    if message == "" then message = "hello" end
    pi.events.emit("my:notification", { message = message, from = "/emit command" })
  end,
})

-- Example: emit on session start.
pi.on("session_start", function()
  pi.events.emit("my:notification", { message = "Session started", from = "event-bus-example" })
end)
