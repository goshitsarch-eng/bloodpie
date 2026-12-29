-- Hello Tool - minimal custom tool example.
-- Port of Pi's examples/extensions/hello.ts.

pi.registerTool({
  name = "hello",
  label = "Hello",
  description = "A simple greeting tool",
  parameters = {
    type = "object",
    properties = { name = { type = "string", description = "Name to greet" } },
    required = { "name" },
  },
  execute = function(toolCallId, params, signal, onUpdate, ctx)
    return {
      content = { { type = "text", text = "Hello, " .. params.name .. "!" } },
      details = { greeted = params.name },
    }
  end,
})
