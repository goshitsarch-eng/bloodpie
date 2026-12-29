-- Permission Gate Extension
--
-- Asks for confirmation before running potentially dangerous bash commands.
-- Patterns checked: rm -rf, sudo, chmod/chown 777.
-- Port of Pi's examples/extensions/permission-gate.ts.

-- True when `word` stands in the command as a word of its own (no letter,
-- digit or underscore on either side) and, if `later` is given, that text
-- follows it somewhere.
local function has_word(command, word, later)
  local padded = " " .. command .. " "
  local from = 1
  while true do
    local first, last = string.find(padded, "[^%w_]" .. word .. "[^%w_]", from)
    if not first then return false end
    if later == nil or string.find(padded, later, last, true) then return true end
    from = first + 1
  end
end

local function is_dangerous(command)
  local lower = string.lower(command)
  local padded = " " .. lower
  if string.find(padded, "[^%w_]rm%s+%-rf?") or string.find(padded, "[^%w_]rm%s+%-%-recursive") then
    return true
  end
  if has_word(lower, "sudo") then return true end
  return has_word(lower, "chmod", "777") or has_word(lower, "chown", "777")
end

pi.on("tool_call", function(event, ctx)
  if event.toolName ~= "bash" then return nil end
  local command = event.input.command or ""
  if is_dangerous(command) then
    if not ctx.hasUI then
      -- In non-interactive mode, block by default.
      return { block = true, reason = "Dangerous command blocked (no UI for confirmation)" }
    end
    local choice = ctx.ui.select("Dangerous command:\n\n  " .. command .. "\n\nAllow?", { "Yes", "No" })
    if choice ~= "Yes" then
      return { block = true, reason = "Blocked by user" }
    end
  end
  return nil
end)
