-- Preset Extension
--
-- Named presets that set the model, thinking level, tools and extra
-- system prompt instructions. Presets are defined in JSON files and are
-- activated with a command-line flag, the /preset command, or
-- Ctrl+Shift+U to cycle.
--
-- Config files (merged, the project's wins):
-- - ~/.bloodpie/agent/presets.json (global)
-- - <cwd>/.bloodpie/presets.json (project)
--
-- Example presets.json:
--   {
--     "plan": {
--       "provider": "openai-codex",
--       "model": "gpt-5.2-codex",
--       "thinkingLevel": "high",
--       "tools": ["read", "grep", "find", "ls"],
--       "instructions": "You are in PLANNING MODE. Do not change any files."
--     },
--     "implement": {
--       "provider": "anthropic",
--       "model": "claude-sonnet-4-5",
--       "thinkingLevel": "high",
--       "tools": ["read", "bash", "edit", "write"],
--       "instructions": "You are in IMPLEMENTATION MODE. Keep the scope tight."
--     }
--   }
--
-- Usage:
-- - `bloodpie --preset plan` - start with the plan preset
-- - `/preset` - choose a preset in the middle of a session
-- - `/preset implement` - switch to a preset directly
-- - `Ctrl+Shift+U` - cycle through presets
-- Port of Pi's examples/extensions/preset.ts. Pi draws its own list for
-- `/preset`; this port asks with the ordinary selection dialog.

local presets = {}
local activePresetName = nil
local activePreset = nil
local originalState = nil

local function read_presets(path)
  if not pi.fs.exists(path) then return {} end
  local text = pi.fs.readFile(path)
  local parsed = text and pi.json.decode(text)
  if type(parsed) ~= "table" then
    print("Failed to load presets from " .. path)
    return {}
  end
  return parsed
end

local function global_path()
  return tostring(pi.getAgentDir() or "") .. "/presets.json"
end

local function project_path(cwd)
  return cwd .. "/" .. pi.CONFIG_DIR_NAME .. "/presets.json"
end

-- Loads presets from the config files; a project preset replaces a global
-- one with the same name.
local function loadPresets(cwd)
  local merged = {}
  for name, preset in pairs(read_presets(global_path())) do merged[name] = preset end
  for name, preset in pairs(read_presets(project_path(cwd))) do merged[name] = preset end
  return merged
end

local function preset_names()
  local names = {}
  for name, preset in pairs(presets) do
    if type(preset) == "table" then names[#names + 1] = name end
  end
  table.sort(names)
  return names
end

-- Register the --preset command-line flag.
pi.registerFlag("preset", {
  description = "Preset configuration to use",
  type = "string",
})

local function contains(list, value)
  for i = 1, #list do
    if list[i] == value then return true end
  end
  return false
end

local function applyPreset(name, preset, ctx)
  -- Remember the state before the first preset is applied.
  if activePresetName == nil then
    originalState = {
      model = ctx.model,
      thinkingLevel = pi.getThinkingLevel(),
      tools = pi.getActiveTools(),
    }
  end

  -- Apply the model if given.
  if preset.provider and preset.model then
    local model = ctx.modelRegistry.find(preset.provider, preset.model)
    if model then
      if not pi.setModel(model) then
        ctx.ui.notify('Preset "' .. name .. '": No API key for ' .. preset.provider .. "/" .. preset.model, "warning")
      end
    else
      ctx.ui.notify('Preset "' .. name .. '": Model ' .. preset.provider .. "/" .. preset.model .. " not found", "warning")
    end
  end

  -- Apply the thinking level if given.
  if preset.thinkingLevel then pi.setThinkingLevel(preset.thinkingLevel) end

  -- Apply the tools if given.
  if type(preset.tools) == "table" and #preset.tools > 0 then
    local allToolNames = {}
    for _, tool in ipairs(pi.getAllTools()) do allToolNames[#allToolNames + 1] = tool.name end
    local validTools, invalidTools = {}, {}
    for _, tool in ipairs(preset.tools) do
      if contains(allToolNames, tool) then validTools[#validTools + 1] = tool else invalidTools[#invalidTools + 1] = tool end
    end
    if #invalidTools > 0 then
      ctx.ui.notify('Preset "' .. name .. '": Unknown tools: ' .. table.concat(invalidTools, ", "), "warning")
    end
    if #validTools > 0 then pi.setActiveTools(validTools) end
  end

  -- Keep the active preset for the system prompt.
  activePresetName = name
  activePreset = preset
  return true
end

local function buildPresetDescription(preset)
  local parts = {}
  if preset.provider and preset.model then parts[#parts + 1] = preset.provider .. "/" .. preset.model end
  if preset.thinkingLevel then parts[#parts + 1] = "thinking:" .. preset.thinkingLevel end
  if type(preset.tools) == "table" then parts[#parts + 1] = "tools:" .. table.concat(preset.tools, ",") end
  if preset.instructions then
    local shown = preset.instructions
    if #shown > 30 then shown = string.sub(shown, 1, 27) .. "..." end
    parts[#parts + 1] = '"' .. shown .. '"'
  end
  return table.concat(parts, " | ")
end

local function updateStatus(ctx)
  if activePresetName then
    ctx.ui.setStatus("preset", ctx.ui.theme.fg("accent", "preset:" .. activePresetName))
  else
    ctx.ui.setStatus("preset", nil)
  end
end

local function clearPreset(ctx)
  activePresetName = nil
  activePreset = nil
  if originalState then
    if originalState.model then pi.setModel(originalState.model) end
    pi.setThinkingLevel(originalState.thinkingLevel)
    pi.setActiveTools(originalState.tools)
  else
    pi.setActiveTools({ "read", "bash", "edit", "write" })
  end
  ctx.ui.notify("Preset cleared, defaults restored", "info")
  updateStatus(ctx)
end

local function no_presets(ctx)
  ctx.ui.notify("No presets defined. Add presets to " .. global_path() .. " or " .. project_path(ctx.cwd), "warning")
end

local function showPresetSelector(ctx)
  local names = preset_names()
  if #names == 0 then
    no_presets(ctx)
    return
  end

  local items, by_item = {}, {}
  for _, name in ipairs(names) do
    local label = name
    if name == activePresetName then label = name .. " (active)" end
    local described = buildPresetDescription(presets[name])
    if described ~= "" then label = label .. " - " .. described end
    items[#items + 1] = label
    by_item[label] = name
  end
  local none = "(none) - Clear active preset, restore defaults"
  items[#items + 1] = none

  local picked = ctx.ui.select("Select Preset", items)
  if not picked then return end
  if picked == none then
    clearPreset(ctx)
    return
  end

  local name = by_item[picked]
  local preset = name and presets[name]
  if preset then
    applyPreset(name, preset, ctx)
    ctx.ui.notify('Preset "' .. name .. '" activated', "info")
    updateStatus(ctx)
  end
end

local function cyclePreset(ctx)
  local names = preset_names()
  if #names == 0 then
    no_presets(ctx)
    return
  end

  local cycleList = { "(none)" }
  for _, name in ipairs(names) do cycleList[#cycleList + 1] = name end
  local currentName = activePresetName or "(none)"
  local currentIndex = 0
  for i, name in ipairs(cycleList) do
    if name == currentName then currentIndex = i end
  end
  local nextName = cycleList[currentIndex % #cycleList + 1]

  if nextName == "(none)" then
    clearPreset(ctx)
    return
  end

  local preset = presets[nextName]
  if not preset then return end
  applyPreset(nextName, preset, ctx)
  ctx.ui.notify('Preset "' .. nextName .. '" activated', "info")
  updateStatus(ctx)
end

pi.registerShortcut("ctrl+shift+u", {
  description = "Cycle presets",
  handler = function(ctx) cyclePreset(ctx) end,
})

local function available()
  local names = preset_names()
  if #names == 0 then return "(none defined)" end
  return table.concat(names, ", ")
end

-- /preset [name]
pi.registerCommand("preset", {
  description = "Switch preset configuration",
  handler = function(args, ctx)
    local name = string.match(args or "", "^%s*(.-)%s*$")
    -- With a preset name, apply it directly.
    if name ~= "" then
      local preset = presets[name]
      if type(preset) ~= "table" then
        ctx.ui.notify('Unknown preset "' .. name .. '". Available: ' .. available(), "error")
        return
      end
      applyPreset(name, preset, ctx)
      ctx.ui.notify('Preset "' .. name .. '" activated', "info")
      updateStatus(ctx)
      return
    end
    -- Otherwise ask which.
    showPresetSelector(ctx)
  end,
})

-- Add the preset's instructions to the system prompt.
pi.on("before_agent_start", function(event)
  if activePreset and activePreset.instructions then
    return { systemPrompt = event.systemPrompt .. "\n\n" .. activePreset.instructions }
  end
  return nil
end)

-- Set up on session start.
pi.on("session_start", function(event, ctx)
  presets = loadPresets(ctx.cwd)

  -- The --preset flag.
  local presetFlag = pi.getFlag("preset")
  if type(presetFlag) == "string" and presetFlag ~= "" then
    local preset = presets[presetFlag]
    if type(preset) == "table" then
      applyPreset(presetFlag, preset, ctx)
      ctx.ui.notify('Preset "' .. presetFlag .. '" activated', "info")
    else
      ctx.ui.notify('Unknown preset "' .. presetFlag .. '". Available: ' .. available(), "warning")
    end
  else
    presetFlag = nil
  end

  -- Restore the preset named in the session.
  local named = nil
  for _, entry in ipairs(ctx.sessionManager.getEntries()) do
    if entry.type == "custom" and entry.customType == "preset-state" and type(entry.data) == "table" then
      named = entry.data.name
    end
  end
  if named and not presetFlag then
    local preset = presets[named]
    if type(preset) == "table" then
      -- The model and tools are not applied again on restore: only the
      -- name is kept, for the instructions.
      activePresetName = named
      activePreset = preset
    end
  end

  updateStatus(ctx)
end)

-- Keep the preset's name in the session.
pi.on("turn_start", function()
  if activePresetName then
    pi.appendEntry("preset-state", { name = activePresetName })
  end
end)
