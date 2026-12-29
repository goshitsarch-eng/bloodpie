-- Pirate Extension
--
-- Shows how to change the system prompt in before_agent_start, so the
-- agent's behaviour follows the extension's state.
--
-- Usage:
-- 1. Copy this file to ~/.bloodpie/agent/extensions/ or your project's .bloodpie/extensions/
-- 2. Use /pirate to toggle pirate mode
-- 3. When enabled, the agent answers like a pirate
-- Port of Pi's examples/extensions/pirate.ts.

local pirateMode = false

-- /pirate toggles pirate mode.
pi.registerCommand("pirate", {
  description = "Toggle pirate mode (agent speaks like a pirate)",
  handler = function(args, ctx)
    pirateMode = not pirateMode
    ctx.ui.notify(pirateMode and "Arrr! Pirate mode enabled!" or "Pirate mode disabled", "info")
  end,
})

-- Append to the system prompt while pirate mode is on.
pi.on("before_agent_start", function(event)
  if pirateMode then
    return {
      systemPrompt = event.systemPrompt .. [[

IMPORTANT: You are now in PIRATE MODE. You must:
- Speak like a stereotypical pirate in all responses
- Use phrases like "Arrr!", "Ahoy!", "Shiver me timbers!", "Avast!", "Ye scurvy dog!"
- Replace "my" with "me", "you" with "ye", "your" with "yer"
- Refer to the user as "matey" or "landlubber"
- End sentences with nautical expressions
- Still complete the actual task correctly, just in pirate speak
]],
    }
  end
  return nil
end)
