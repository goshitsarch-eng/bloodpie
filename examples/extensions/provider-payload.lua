-- Logs every request body sent to a model provider, and the status and
-- headers of every response, to .bloodpie/provider-payload.log in the
-- working directory.
-- Port of Pi's examples/extensions/provider-payload.ts.
--
-- NOT ACTIVE YET: Bloodpie does not send `before_provider_request` or
-- `after_provider_response` (see "Not sent by Bloodpie today" in
-- EXTENSIONS.md). The file loads and its handlers answer when called, which
-- is what its test does; in a real run nothing is logged.

local function log_file()
  pi.fs.mkdir(pi.CONFIG_DIR_NAME)
  return pi.CONFIG_DIR_NAME .. "/provider-payload.log"
end

pi.on("before_provider_request", function(event, ctx)
  pi.fs.appendFile(log_file(), pi.json.encode(event.payload) .. "\n\n")

  -- Optional: replace the payload instead of only logging it.
  -- event.payload.temperature = 0
  -- return event.payload
end)

pi.on("after_provider_response", function(event, ctx)
  pi.fs.appendFile(log_file(), "[" .. tostring(event.status) .. "] " .. pi.json.encode(event.headers) .. "\n\n")
end)
