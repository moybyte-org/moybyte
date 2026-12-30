-- A second app a console can start in, with nothing in it for that but the manifest's word: what it
-- would need to do by itself the shell does not do (tests/test_start_page.py).
ui.app("Wall Clock", { icon = "clock" })
local s = ui.state{ now = "", secs = 0 }

ui.action("alarm", "Kitchen timer", function() ui.push("timer") end)
ui.action("more", "One minute more", function() s.secs = s.secs + 60 end)

ui.page("clock", function()
    ui.label("{now}", { size = "fit" })
    ui.button("alarm")
end, { title = "Wall Clock" })

ui.page("timer", function()
    ui.label("{secs}", { size = "fit" })
    ui.button("more")
end, { title = "Kitchen timer" })

local function tick()
    local t = (moybyte.clock(1) or 0) // 60
    s.now = ("%02d:%02d"):format(t // 60 % 24, t % 60)
    if s.secs > 0 then s.secs = s.secs - 1 end
    ui.after(1000, "tick")
end
ui.hook("tick", tick)
ui.hook("opened", tick)
