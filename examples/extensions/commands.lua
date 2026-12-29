-- Commands Extension
--
-- Shows pi.getCommands() with a /commands command that lists the slash
-- commands available in the session.
--
-- Usage:
-- 1. Copy this file to ~/.bloodpie/agent/extensions/ or your project's .bloodpie/extensions/
-- 2. Use /commands to see the commands
-- 3. Use /commands extension (or prompt, or skill) to see one source only
-- Port of Pi's examples/extensions/commands.ts.

pi.registerCommand("commands", {
  description = "List available slash commands",
  getArgumentCompletions = function(prefix)
    local found = {}
    for _, source in ipairs({ "extension", "prompt", "skill" }) do
      if string.sub(source, 1, #prefix) == prefix then
        found[#found + 1] = { value = source, label = source }
      end
    end
    if #found == 0 then return nil end
    return found
  end,
  handler = function(args, ctx)
    local commands = pi.getCommands()
    local sourceFilter = string.match(args or "", "^%s*(.-)%s*$")
    local filtered = {}
    for _, command in ipairs(commands) do
      if sourceFilter == "" or command.source == sourceFilter then filtered[#filtered + 1] = command end
    end

    if #filtered == 0 then
      ctx.ui.notify(sourceFilter ~= "" and ("No " .. sourceFilter .. " commands found") or "No commands found", "info")
      return
    end

    local function formatCommand(command)
      local description = ""
      if command.description and command.description ~= "" then description = " - " .. command.description end
      return "/" .. command.name .. description
    end

    local items = {}
    local sources = {
      { key = "extension", label = "Extensions" },
      { key = "prompt", label = "Prompts" },
      { key = "skill", label = "Skills" },
    }
    for _, source in ipairs(sources) do
      local listed = false
      for _, command in ipairs(filtered) do
        if command.source == source.key then
          if not listed then
            items[#items + 1] = "--- " .. source.label .. " ---"
            listed = true
          end
          items[#items + 1] = formatCommand(command)
        end
      end
    end

    local selected = ctx.ui.select("Available Commands", items)
    if selected and string.sub(selected, 1, 3) ~= "---" then
      -- The name is what stands between the leading / and " - ".
      local cut = string.find(selected, " - ", 1, true)
      local commandName = string.sub(selected, 2, cut and cut - 1 or -1)
      for _, command in ipairs(commands) do
        if command.name == commandName and command.sourceInfo and command.sourceInfo.path then
          if ctx.ui.confirm(command.name, "View source path?\n" .. command.sourceInfo.path) then
            ctx.ui.notify(command.sourceInfo.path, "info")
          end
          break
        end
      end
    end
  end,
})
