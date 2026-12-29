-- Dirty Repo Guard Extension
--
-- Stops session changes while there are uncommitted git changes, so work
-- is committed before the context changes.
-- Port of Pi's examples/extensions/dirty-repo-guard.ts.

local function checkDirtyRepo(ctx, action)
  -- Check for uncommitted changes.
  local result = pi.exec("git", { "status", "--porcelain" })
  if result.code ~= 0 then
    -- Not a git repository: allow the action.
    return nil
  end

  local changed = string.match(result.stdout, "^%s*(.-)%s*$")
  if changed == "" then return nil end

  if not ctx.hasUI then
    -- In non-interactive mode, block by default.
    return { cancel = true }
  end

  -- Count changed files.
  local changedFiles = 0
  for line in string.gmatch(changed, "[^\n]+") do changedFiles = changedFiles + 1 end

  local choice = ctx.ui.select("You have " .. changedFiles .. " uncommitted file(s). " .. action .. " anyway?", {
    "Yes, proceed anyway",
    "No, let me commit first",
  })

  if choice ~= "Yes, proceed anyway" then
    ctx.ui.notify("Commit your changes first", "warning")
    return { cancel = true }
  end
  return nil
end

pi.on("session_before_switch", function(event, ctx)
  local action = event.reason == "new" and "new session" or "switch session"
  return checkDirtyRepo(ctx, action)
end)

pi.on("session_before_fork", function(event, ctx)
  return checkDirtyRepo(ctx, "fork")
end)
