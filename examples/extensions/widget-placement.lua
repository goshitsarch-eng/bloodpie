-- Two widgets: one above the editor (the default) and one below it.
-- Port of Pi's examples/extensions/widget-placement.ts.

pi.on("session_start", function(event, ctx)
  if not ctx.hasUI then return end
  ctx.ui.setWidget("widget-above", { "Above editor widget" })
  ctx.ui.setWidget("widget-below", { "Below editor widget" }, { placement = "belowEditor" })
end)
