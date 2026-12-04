-- Conformance fixture `spacing` (level 2), the Lua half: a group's gap=,
-- literal on an uncaptioned group and bound to a state on a captioned one,
-- and a card under the page's rows. Its Python half is ../app.py.
ui.app("Spacing", { icon = "calc" })
local s = ui.state { gap = 2 }

ui.action("wider", "Wider", function() s.gap = s.gap + 6 end)

ui.page("spacing", function()
  ui.group("", { gap = 8 }, function()
    ui.label("Heading", { face = "title" })
    ui.label("The words under it.", { tone = "dim" })
  end)
  ui.group("Bound", { gap = "{gap}" }, function()
    ui.link("wider")
    ui.info("Gap", { value = "{gap}" })
  end)
  ui.label("A card under a row:")
  ui.group("", { look = "card" }, function()
    ui.info("Card", { value = "on it" })
  end)
end, { title = "Spacing" })
