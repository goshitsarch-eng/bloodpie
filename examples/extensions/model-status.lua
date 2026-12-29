-- Model status extension - shows model changes in the status bar.
--
-- Shows the `model_select` event, which fires when the model changes
-- through /model, model cycling, or a restored session.
--
-- Usage: bloodpie -e ./examples/extensions/model-status.lua
-- Port of Pi's examples/extensions/model-status.ts.

pi.on("model_select", function(event, ctx)
  local model, previousModel, source = event.model, event.previousModel, event.source

  -- Format model identifiers.
  local next_name = model.provider .. "/" .. model.id
  local prev = previousModel and (previousModel.provider .. "/" .. previousModel.id) or "none"

  -- Show a notification on change.
  if source ~= "restore" then
    ctx.ui.notify("Model: " .. next_name, "info")
  end

  -- Update the status bar with the current model.
  ctx.ui.setStatus("model", "🤖 " .. model.id)

  -- Log change details (printed lines go to the error stream).
  print("[model_select] " .. prev .. " → " .. next_name .. " (" .. tostring(source) .. ")")
end)
