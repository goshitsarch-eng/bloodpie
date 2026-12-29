-- Status Line Extension
--
-- Shows ctx.ui.setStatus() for persistent status text in the footer:
-- turn progress in the theme's colours.
-- Port of Pi's examples/extensions/status-line.ts.

local turnCount = 0

pi.on("session_start", function(event, ctx)
  local theme = ctx.ui.theme
  ctx.ui.setStatus("status-demo", theme.fg("dim", "Ready"))
end)

pi.on("turn_start", function(event, ctx)
  turnCount = turnCount + 1
  local theme = ctx.ui.theme
  local spinner = theme.fg("accent", "●")
  local text = theme.fg("dim", " Turn " .. turnCount .. "...")
  ctx.ui.setStatus("status-demo", spinner .. text)
end)

pi.on("turn_end", function(event, ctx)
  local theme = ctx.ui.theme
  local check = theme.fg("success", "✓")
  local text = theme.fg("dim", " Turn " .. turnCount .. " complete")
  ctx.ui.setStatus("status-demo", check .. text)
end)
