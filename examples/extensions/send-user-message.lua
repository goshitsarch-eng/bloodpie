-- Send User Message Example
--
-- Shows pi.sendUserMessage() for sending user messages from extensions.
-- Unlike pi.sendMessage(), which sends custom messages, sendUserMessage()
-- sends real user messages that appear in the conversation as if typed.
--
-- Usage:
--   /ask What is 2+2?     - sends a user message (always triggers a turn)
--   /steer Focus on X     - sends while the agent works, with steer delivery
--   /followup And then?   - sends while the agent works, with followUp delivery
--   /askwith Something    - sends a message built from content blocks
-- Port of Pi's examples/extensions/send-user-message.ts.

local function trim(text) return (string.match(text or "", "^%s*(.-)%s*$")) end

-- Simple command that sends a user message.
pi.registerCommand("ask", {
  description = "Send a user message to the agent",
  handler = function(args, ctx)
    if trim(args) == "" then
      ctx.ui.notify("Usage: /ask <message>", "warning")
      return
    end
    -- sendUserMessage always triggers a turn when the agent is idle. While
    -- it works, the call fails unless deliverAs is given.
    if not ctx.isIdle() then
      ctx.ui.notify("Agent is busy. Use /steer or /followup instead.", "warning")
      return
    end
    pi.sendUserMessage(args)
  end,
})

-- Command that steers the agent in the middle of its work.
pi.registerCommand("steer", {
  description = "Send a steering message (interrupts current processing)",
  handler = function(args, ctx)
    if trim(args) == "" then
      ctx.ui.notify("Usage: /steer <message>", "warning")
      return
    end
    if ctx.isIdle() then
      pi.sendUserMessage(args)
    else
      pi.sendUserMessage(args, { deliverAs = "steer" })
    end
  end,
})

-- Command that queues a follow-up message.
pi.registerCommand("followup", {
  description = "Queue a follow-up message (waits for current processing)",
  handler = function(args, ctx)
    if trim(args) == "" then
      ctx.ui.notify("Usage: /followup <message>", "warning")
      return
    end
    if ctx.isIdle() then
      pi.sendUserMessage(args)
    else
      pi.sendUserMessage(args, { deliverAs = "followUp" })
      ctx.ui.notify("Follow-up queued", "info")
    end
  end,
})

-- Example with a content array (text blocks; images would go here too).
pi.registerCommand("askwith", {
  description = "Send a user message with structured content",
  handler = function(args, ctx)
    if trim(args) == "" then
      ctx.ui.notify("Usage: /askwith <message>", "warning")
      return
    end
    if not ctx.isIdle() then
      ctx.ui.notify("Agent is busy", "warning")
      return
    end
    pi.sendUserMessage({
      { type = "text", text = "User request: " .. args },
      { type = "text", text = "Please respond concisely." },
    })
  end,
})
