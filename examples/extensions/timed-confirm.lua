-- Timed dialogs: a dialog that answers for itself when nobody does.
--
-- Commands:
-- - /timed        - a confirmation that cancels itself after 5 seconds
-- - /timed-select - a selection that cancels itself after 10 seconds
-- - /timed-signal - a confirmation given up through a signal table
-- Port of Pi's examples/extensions/timed-confirm.ts. Pi's third command
-- aborts the dialog from a timer while it is open; a Lua handler cannot be
-- interrupted, so here the signal is one that is already aborted.

pi.registerCommand("timed", {
  description = "Show a timed confirmation dialog (auto-cancels in 5s with countdown)",
  handler = function(args, ctx)
    local confirmed = ctx.ui.confirm("Timed Confirmation", "This dialog will auto-cancel in 5 seconds. Confirm?", { timeout = 5000 })
    if confirmed then
      ctx.ui.notify("Confirmed by user!", "info")
    else
      ctx.ui.notify("Cancelled or timed out", "info")
    end
  end,
})

pi.registerCommand("timed-select", {
  description = "Show a timed select dialog (auto-cancels in 10s with countdown)",
  handler = function(args, ctx)
    local choice = ctx.ui.select("Pick an option", { "Option A", "Option B", "Option C" }, { timeout = 10000 })
    if choice then
      ctx.ui.notify("Selected: " .. choice, "info")
    else
      ctx.ui.notify("Selection cancelled or timed out", "info")
    end
  end,
})

pi.registerCommand("timed-signal", {
  description = "Show a confirm that a signal has already given up",
  handler = function(args, ctx)
    local signal = { aborted = string.find(args or "", "abort", 1, true) ~= nil }
    local confirmed = ctx.ui.confirm("Timed Confirmation", "Confirm?", { signal = signal })
    if confirmed then
      ctx.ui.notify("Confirmed by user!", "info")
    elseif signal.aborted then
      ctx.ui.notify("Dialog timed out (auto-cancelled)", "warning")
    else
      ctx.ui.notify("Cancelled by user", "info")
    end
  end,
})
