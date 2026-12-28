contract = "note"
methods = {
  shout = function(doc_json, args_json)
    return string.upper(args_json)
  end,
}
