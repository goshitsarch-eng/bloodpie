-- Shutdown Command Extension
--
-- Adds a /quit command and two tools that end the program cleanly with
-- ctx.shutdown().
-- Port of Pi's examples/extensions/shutdown-command.ts.

pi.registerCommand("quit", {
  description = "Exit bloodpie cleanly",
  handler = function(args, ctx)
    ctx.shutdown()
  end,
})

-- A tool that finishes a task and then asks to exit.
pi.registerTool({
  name = "finish_and_exit",
  label = "Finish and Exit",
  description = "Complete a task and exit bloodpie",
  parameters = { type = "object", properties = {} },
  execute = function(toolCallId, params, signal, onUpdate, ctx)
    -- Shutdown is put off until the agent is idle again.
    ctx.shutdown()
    return {
      content = { { type = "text", text = "Shutdown requested. Exiting after this response." } },
      details = {},
    }
  end,
})

-- A tool that reports progress while it works and then asks to exit.
pi.registerTool({
  name = "deploy_and_exit",
  label = "Deploy and Exit",
  description = "Deploy the application and exit bloodpie",
  parameters = {
    type = "object",
    properties = { environment = { type = "string", description = "Target environment (e.g., production, staging)" } },
    required = { "environment" },
  },
  execute = function(toolCallId, params, signal, onUpdate, ctx)
    if onUpdate then
      onUpdate({ content = { { type = "text", text = "Deploying to " .. params.environment .. "..." } }, details = {} })
      onUpdate({ content = { { type = "text", text = "Deployment complete, exiting..." } }, details = {} })
    end
    ctx.shutdown()
    return {
      content = { { type = "text", text = "Done! Shutdown requested." } },
      details = { environment = params.environment },
    }
  end,
})
