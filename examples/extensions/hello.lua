-- Hello Tool - minimal custom tool example.
-- Port of Pi's examples/extensions/hello.ts.

pi.registerTool({
  name = "hello",
  label = "Hello",
  description = "A simple greeting tool",
  -- `schema` builds JSON Schema, as Pi's examples do with TypeBox. `open`
  -- leaves other properties allowed, which is what Type.Object does.
  parameters = schema.obj({ name = schema.str({ description = "Name to greet" }) }, { open = true }),
  execute = function(toolCallId, params, signal, onUpdate, ctx)
    return {
      content = { { type = "text", text = "Hello, " .. params.name .. "!" } },
      details = { greeted = params.name },
    }
  end,
})
