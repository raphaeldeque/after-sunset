-- Details on demand. A div with class "fold" becomes a closed disclosure box:
--
--   ::: {.fold summary="What this data cannot see"}
--   ...
--   :::
--
-- renders as <details class="fold"><summary>What this data cannot see</summary> ... </details>.
-- Add the class "open" to start it open. Native HTML: no script, and it works in the frozen build.

local function escape(s)
  return (s:gsub("&", "&amp;"):gsub("<", "&lt;"):gsub(">", "&gt;"):gsub('"', "&quot;"))
end

function Div(el)
  if not el.classes:includes("fold") then
    return nil
  end
  if not FORMAT:match("html") then
    return el.content
  end
  local summary = escape(el.attributes["summary"] or "More")
  local open = el.classes:includes("open") and " open" or ""
  local blocks = pandoc.List({
    pandoc.RawBlock("html", '<details class="fold"' .. open .. "><summary>" .. summary .. "</summary>"),
  })
  blocks:extend(el.content)
  blocks:insert(pandoc.RawBlock("html", "</details>"))
  return blocks
end
