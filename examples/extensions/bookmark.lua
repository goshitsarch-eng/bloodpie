-- Entry bookmarking example.
--
-- Shows setLabel to mark entries with labels for easy navigation in /tree.
--
-- Usage: /bookmark [label] - bookmark the last assistant message
--        /unbookmark       - remove the bookmark from the last labelled entry
-- Port of Pi's examples/extensions/bookmark.ts.

pi.registerCommand("bookmark", {
  description = "Bookmark last message (usage: /bookmark [label])",
  handler = function(args, ctx)
    local label = string.match(args, "^%s*(.-)%s*$")
    if label == "" then label = "bookmark-" .. pi.now() end

    -- Find the last assistant message entry.
    local entries = ctx.sessionManager.getEntries()
    for i = #entries, 1, -1 do
      local entry = entries[i]
      if entry.type == "message" and entry.message.role == "assistant" then
        pi.setLabel(entry.id, label)
        ctx.ui.notify("Bookmarked as: " .. label, "info")
        return
      end
    end
    ctx.ui.notify("No assistant message to bookmark", "warning")
  end,
})

pi.registerCommand("unbookmark", {
  description = "Remove bookmark from last labeled entry",
  handler = function(args, ctx)
    local entries = ctx.sessionManager.getEntries()
    for i = #entries, 1, -1 do
      local entry = entries[i]
      local label = ctx.sessionManager.getLabel(entry.id)
      if label and label ~= "" then
        pi.setLabel(entry.id, nil)
        ctx.ui.notify("Removed bookmark: " .. label, "info")
        return
      end
    end
    ctx.ui.notify("No bookmarked entry found", "warning")
  end,
})
