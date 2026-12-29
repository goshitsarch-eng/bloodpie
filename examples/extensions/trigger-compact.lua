-- Compacts the session when its context passes 100,000 tokens, and adds
-- /trigger-compact to compact at once.
-- Port of Pi's examples/extensions/trigger-compact.ts.

local COMPACT_THRESHOLD_TOKENS = 100000

local previousTokens = nil

local function triggerCompaction(ctx, customInstructions)
  if ctx.hasUI then ctx.ui.notify("Compaction started", "info") end
  ctx.compact({
    customInstructions = customInstructions,
    onComplete = function()
      if ctx.hasUI then ctx.ui.notify("Compaction completed", "info") end
    end,
    onError = function(problem)
      if ctx.hasUI then
        local message = type(problem) == "table" and (problem.message or problem.error) or problem
        ctx.ui.notify("Compaction failed: " .. tostring(message), "error")
      end
    end,
  })
end

pi.on("turn_end", function(event, ctx)
  local usage = ctx.getContextUsage()
  local currentTokens = usage and usage.tokens
  if currentTokens == nil then return end

  local crossedThreshold = previousTokens ~= nil and previousTokens <= COMPACT_THRESHOLD_TOKENS
  previousTokens = currentTokens

  if not crossedThreshold or currentTokens <= COMPACT_THRESHOLD_TOKENS then return end
  triggerCompaction(ctx)
end)

pi.registerCommand("trigger-compact", {
  description = "Trigger compaction immediately",
  handler = function(args, ctx)
    local instructions = string.match(args, "^%s*(.-)%s*$")
    if instructions == "" then instructions = nil end
    triggerCompaction(ctx, instructions)
  end,
})
