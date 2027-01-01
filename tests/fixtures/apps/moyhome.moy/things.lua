-- The home's things under a finger: a room's lights, its key, its page and its lamps; the keys of what
-- plays; and the pages of locks, doors and alarms (doors.lua).

ui.action("room_light", "Light", function(i)
    touched()
    lights.press(have.rooms[tonumber(i)])
end, { takes = "arg" })
for i = 1, ROOMS do                     -- (a row's action takes no argument of its own)
    ui.action("room_open" .. i, "Room", function()
        the_room = i
        local room = have.rooms[i]
        s.the_room = room.name
        for _, id in ipairs(room.lamps) do show_lamp(id) end
        ui.push("room")
    end)
end
ui.action("room_shut", "Close", function() ui.close("room") end)
ui.action("lamp", "Light", function(k)
    touched()
    local id = have.rooms[the_room].lamps[tonumber(k)]
    local on, dark = lights.sorted({ id })
    if #on > 0 then lights.off(on) elseif #dark > 0 then lights.on(dark) end
end, { takes = "arg" })
ui.action("white_is", "White", function(w)
    touched()
    lights.white(have.rooms[the_room], WHITES[w])
end, { takes = "arg" })

-- A slider shows at once and is sent once the finger rests.
local sliding, slider
local function slid(which, set)
    touched()
    if sliding and slider ~= which then sliding(true) end       -- another finger's, or a quick one's
    sliding, slider = set, which
    set(false)
    ui.cancel("send_level")
    ui.after(150, "send_level")
end
ui.hook("send_level", function()
    if sliding then sliding(true) end
    sliding = nil
end)
for i = 1, ROOMS do
    ui.hook("lev_moved" .. i, function()
        local v = s["lev" .. i]
        slid("lev" .. i, function(sent) lights.room_level(have.rooms[i], v, sent) end)
    end)
end
for k = 1, LAMPS do
    ui.hook("blev_moved" .. k, function()
        local v = s["blev" .. k]
        slid("blev" .. k, function(sent) lights.level({ have.rooms[the_room].lamps[k] }, v, sent) end)
    end)
end
-- What became of something asked, over every place for a moment.
ui.hook("word_gone", function() s.word = "" end)
function tell(line)
    s.word = line
    ui.cancel("word_gone")
    if line ~= "" then ui.after(8000, "word_gone") end
end

-- A room: how bright it is, its lamps one by one, and their white.
sheet("room", function(w, h)
    local room = have.rooms[the_room]
    if not room then return ui.label("") end
    local whites = false
    for _, id in ipairs(room.lamps) do whites = whites or lights.at[id] and lights.at[id].lo end
    local side = w > h
    local tall = 120 * STEP
    local high = side and math.min(tall * 3 // 2, h - 3 * GAP) or tall
    local small = side and w < 400                -- its lamps need more of it than its own light
    local both = w - 3 * GAP
    local wide = not side and both + GAP or small and both * 3 // 5 or both // 2        -- the lamps' column
    local function key() light_key("l" .. the_room, "room_light", the_room, "{l" .. the_room .. "_is=on?All off:On}") end
    local function level()
        ui.group("", { align = "center" }, function()
            ui.slider("lev" .. the_room, { label = "", look = "seek", lo = 0, hi = 100, on = "lev_moved" .. the_room })
        end)
    end
    local function head()
        if small then                       -- one under the other; its name is the page's
            return ui.group("", { look = "card", size = "large", pad = air(PAD) }, function()
                ui.split({ dir = "col", sizes = { "1*", "1*", KEY }, gap = air(4), pad = 0, align = "center" }, function()
                    ui.group("", { align = "center" }, function()
                        ui.label("{the_level}", { face = "display", scale = (figures("100%", w - 2 * PAD, 40, 6)), align = "center" })
                    end)
                    level()
                    key()
                end)
            end)
        end
        ui.group("", { look = "card", size = "large", pad = air(PAD), align = "center" }, function()
            ui.split({ dir = "row", sizes = { "1*", 110 * STEP }, gap = air(GAP), pad = air(4) }, function()
                ui.split({ dir = "col", sizes = { "1*", KEY }, gap = air(4), pad = 0 }, function()
                    ui.group("", { align = "center" }, function()
                        ui.label("{the_room}", { face = "title" })
                        ui.label("{the_level}", { face = "display", scale = (figures("100%", 180 * STEP, high - 2 * PAD - KEY - 36 * STEP, 6)) })
                    end)
                    level()
                end)
                key()
            end)
        end)
    end
    local n = math.min(#room.lamps, LAMPS)
    local function row(k)
        light_row("b" .. k, "lamp", k, "blev" .. k, "blev_moved" .. k, function()
            ui.label(lamp_name(names[room.lamps[k]], room.name), { face = "ui", icon = wide >= 250 * STEP and "bulb" or nil })
        end, wide)
    end
    local function lamps(room_h)
        local each = math.min(room_h // n, KEY + 14 * STEP)
        if each < KEY then              -- more than have a finger's room each
            return ui.scroll("lamps", function()
                ui.group("", { look = "card", size = "large" }, function() for k = 1, n do row(k) end end)
            end)
        end
        local rows = {}
        for k = 1, n do rows[k] = "1*" end
        ui.split({ dir = "col", sizes = { each * n, "1*" }, gap = 0, pad = 0 }, function()
            ui.group("", { look = "card", size = "large", pad = 0 }, function()
                ui.split({ dir = "col", sizes = rows, gap = 0, pad = 0 }, function() for k = 1, n do row(k) end end)
            end)
            ui.label("")
        end)
    end
    local function white()
        ui.group("", { size = "large", pad = 0 }, function()
            ui.grid({ cols = 3, rows = 1, gap = air(GAP) }, function()
                for _, x in ipairs({ { "warm", "Warm" }, { "mid", "Neutral" }, { "cool", "Cool" } }) do
                    ui.button("white_is", { arg = x[1], label = x[1] == "mid" and wide < 230 * STEP and "Mid" or x[2], marked = "white=" .. x[1] })
                end
            end)
        end)
    end
    local sizes = { "1*" }
    if whites then sizes[#sizes + 1] = KEY end
    sizes[#sizes + 1] = BAR
    if not side then table.insert(sizes, 1, tall) end
    local low = BAR + (whites and KEY + GAP or 0) + (side and 0 or tall + GAP) + 3 * GAP
    local function rest()
        lamps(h - low)
        if whites then white() end
        keys(1, function() ui.button("room_shut") end)
    end
    if side then
        return ui.split({ dir = "row", sizes = small and { "2*", "3*" } or { "1*", "1*" }, gap = air(GAP), pad = air(GAP) }, function()
            ui.split({ dir = "col", sizes = { high, "1*" }, gap = air(GAP), pad = 0 }, function()
                head()
                ui.label("")
            end)
            ui.split({ dir = "col", sizes = sizes, gap = air(GAP), pad = 0 }, rest)
        end)
    end
    ui.split({ dir = "col", sizes = sizes, gap = air(GAP), pad = air(GAP) }, function()
        head()
        rest()
    end)
end, { title = "{the_room}" })

-- -- music ----------------------------------------------------------------------

local press = 0
function act(verb, v, id)
    touched()
    id, press = id or s.room_k, press + 1
    if id == "" then return end
    stays = time() + 600000             -- (Pause here, and Play is for here too, whatever plays elsewhere)
    local mine = press
    if verb == "volume" then loud.put(id, items[id], mine) end
    src:act(id, verb, v, function(ok)
        if ok then return end
        if loud.undo(id, mine) and id == s.room_k then show_room() end
        tell("The speaker didn't answer")
    end)
end
-- The beat's: what a hand set and the home didn't say again is as the home has it.
function asked_beat()
    lights.tick()
    loud.tick(function(id, _, silent)
        if id ~= s.room_k then return end
        local v = s.volume
        show_room()
        if silent and v ~= s.volume then tell("The speaker didn't answer") end
    end)
end
ui.action("play", "Play", function() act("play") end, { icon = "play" })
ui.action("next", "Next", function() act("next") end, { icon = "next" })
ui.action("prev", "Back a song", function() act("prev") end, { icon = "prev" })
local turned                            -- the volume a finger left, and whose: { id, v }
ui.hook("set_volume", function()
    touched()
    turned = { s.room_k, s.volume }
    if items[s.room_k] then loud.put(s.room_k, items[s.room_k], 0) end
    ui.cancel("send_volume")
    ui.after(150, "send_volume")
end)
ui.hook("send_volume", function() act("volume", turned[2], turned[1]) end)
ui.action("room_is", "Choose", function(row)
    s.room_k, chosen = row.id, true
    show_room()
    show_cover()
    touched()
end, { takes = "row" })
ui.action("pick", "Play it", function(row) act("pick", row.name) end, { takes = "row" })

-- -- locks, doors and alarms -------------------------------------------------------

local function ask_over()
    s.code = ""
    ui.close("guard_ask")
    if asks_for then ui.close("guard") end
    asks_for = nil
end
DOORS_SAY = {
    told = function(id)
        s.guards:put({ id = id, name = names[id] or items[id].name, word = doors.word(id), icon = doors.icon(id) })
        if asks_for == id then show_acts() end
    end,
    closed = function(line)
        ask_over()
        if line then tell(line) end
    end,
    said = function(line) tell(line) end,
    send = function(id, verb, code, done)
        src:guard(id, verb, code, done)
    end,
}
doors = Guards(DOORS_SAY)
function show_acts()
    local rows = {}
    for i, a in ipairs(doors.acts(asks_for)) do rows[i] = { id = a[1], word = a[2] } end
    s.guard, s.guard_is = names[asks_for] or items[asks_for].name, doors.word(asks_for)
    s.guard_acts:set(rows)
end
-- Yes stands where no second tap of the finger that opened the page can meet it: away from the
-- spot, and it counts only after a moment.
local yes_first = false
local function ask_about(id, verb)
    if s.link ~= "ok" then return tell("Your home can't be reached now") end
    if not doors.raise(id, verb) then return tell(doors.word(id)) end
    local x, y = touch()
    local x0, y0, w, h = content_rect()
    yes_first = x ~= nil and x > x0 + w // 2 and y > y0 + h - (BAR + 3 * GAP) * FS
    local q = doors.now()
    s.ask_first, s.ask_is, s.code, s.yes_on = q.ask, q.is, "", false
    ui.push("guard_ask")
end
ui.action("guard_open", "Open", function(row)
    touched()
    asks_for = nil
    local acts = doors.acts(row.id)
    if #acts == 0 then return tell((names[row.id] or row.name) .. ": " .. doors.word(row.id)) end
    if #acts == 1 then return ask_about(row.id, acts[1][1]) end
    asks_for = row.id
    show_acts()
    ui.push("guard")
end, { takes = "row" })
ui.action("guard_act", "Ask", function(row) if asks_for then ask_about(asks_for, row.id) end end, { takes = "row" })
ui.action("guard_shut", "Close", function() asks_for = nil ui.close("guard") end)
ui.action("guard_no", "No", function() doors.drop() end)
ui.action("guard_yes", "Yes", function() doors.yes(s.code) end, { when = "yes_on", off = "grey" })
-- The beat's: how long the question has stood, and whether Yes counts yet.
local coded = ""
function guard_beat(ms)
    doors.tick(ms)
    local q = doors.now()
    if not q then return end
    if away or not on("guard_ask") then return doors.drop() end      -- (the console's Back, a warning)
    if s.code ~= coded then coded = s.code doors.typed() end
    local on = doors.ready() and (not q.code or s.code ~= "")
    if s.yes_on ~= on then s.yes_on = on end
end

-- An alarm turned off has more than one thing to ask of it.
sheet("guard", function()
    ui.split({ dir = "col", sizes = { "1*", BAR }, gap = air(GAP), pad = air(GAP) }, function()
        ui.scroll("acts", function()
            ui.group("", { size = LARGE and "large" or nil, gap = air(GAP) }, function() said("Now: {guard_is}") end)
            ui.group("", { size = "large", gap = air(GAP) }, function()
                ui.rows("guard_acts", {}, function() ui.link("guard_act", { label = "{.word}" }) end)
            end)
        end)
        keys(1, function() ui.button("guard_shut") end)
    end)
end, { title = "{guard}" })
sheet("guard_ask", function()
    local q = doors.now() or {}
    ui.split({ dir = "col", sizes = { "1*", BAR }, gap = air(GAP), pad = air(GAP) }, function()
        ui.scroll("question", function()
            ui.group("", { size = LARGE and "large" or nil, gap = air(GAP) }, function()
                headed("{ask_first}")
                said("{ask_is}", { tone = "dim" })
                if q.code then said("Home Assistant wants its code for this. It is not kept here.") end
            end)
            if q.code then
                ui.group("", { size = "large", gap = air(GAP) }, function()
                    ui.field("code", { max = 32, secret = true, hint = "Code", keys = q.code == "digits" and "number" or nil })
                end)
            end
        end)
        keys(2, function()
            if yes_first then ui.button("guard_yes", { kind = "primary" }) end
            ui.button("guard_no")
            if not yes_first then ui.button("guard_yes", { kind = "primary" }) end
        end)
    end)
end, { title = "Moy Home" })

-- What is set, behind the bar's gear.
local function setup_again()
    s.trouble, s.behind = "", ""
    offered()
    ui.close("more")
    ui.close("admin")
    ui.push("setup")
end
ui.action("again_open", "Setup", function()
    setup_again()
    if news then looked(news) end
end, { icon = "settings" })
sheet("admin", function()
    asked(to_read(function()
        headed("This screen uses an admin account")
        said("Whoever has this console could change everything in your Home Assistant.")
        said("A normal account is safer. In Home Assistant, open Settings, then People, and add a person for this "
             .. "screen who can log in, with Administrator turned off. Then sign in here as that person.")
    end),
    to_press(function()
        ui.button("admin_setup", { kind = "primary" })
        ui.button("admin_keep")
    end))
end, { title = "Your account", stay = true })
ui.action("admin_setup", "Open Setup", setup_again)
ui.action("admin_keep", "Leave it as it is", function() ui.close("admin") end)
ui.action("more", "Settings", function()
    ui.push("more")
    ask_news()
end, { icon = "settings" })
ui.action("more_close", "Close", function() ui.close("more") end)
sheet("more", function(w, h)
    local lives = picture and own_surface()
    local rows = ((lives and 4 or 3) + (moybyte.house and 1 or 0) + (#have.bells > 0 and 1 or 0)) * math.max(BAR, ROW) + 3 * PAD
    rows = math.min(rows, h - BAR - 4 * GAP)      -- they scroll in less
    ui.split({ dir = "col", sizes = { rows, BAR, "1*" }, gap = air(GAP), pad = air(GAP) }, function()
        ui.group("", { look = "card", size = "large", pad = air(PAD), align = "center" }, function()
            ui.link("arrange", { label = "Arrange Home", icon = "layout" })
            ui.link("night", { label = "Night clock", icon = "sleep" })
            ui.link("again_open", { label = "Setup", icon = "settings", value = "{news}" })
            if #have.bells > 0 then ui.toggle("hushed", { label = "Quiet doorbell at night", icon = "bell", on = "hushed_is" }) end
            if lives then ui.toggle("moving", { label = "Moving picture", icon = "art", on = "moving_is" }) end
            if moybyte.house then ui.link("house_open", { label = "This console in Home Assistant", icon = "wifi" }) end
        end)
        keys(1, function() ui.button("more_close") end)
        ui.label("")
    end)
end, { title = "Moy Home" })
