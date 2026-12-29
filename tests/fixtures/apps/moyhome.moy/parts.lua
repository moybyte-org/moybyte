-- The home's parts, each one entry of PARTS:
--
--   name, icon        its words in the arranging
--   card              whether it stands on a card, open on the page itself, cards on cards of its own
--   least             { w, h } the room it looks right in, in pixels at 1x inside its card's
--                     margin, or least(have)
--   tall              the height it takes on House, where it is no list
--   list              its rows are a list: House shows it whole, in the part that scrolls
--   fits(have)        whether this home has something for it
--   needs(have)       the source's things it shows, while it is on the glass
--   deep(w, h, have)  of an open part: how high its words are, in pixels at 1x, and
--   reach(w, h, have) how far right they go now: a look's scene keeps what it shows out of them.
--                     It reads what they say, so it is for a beat, never for a build
--   build(w, h, have) its nodes, `w` and `h` the pixels at 1x it stands in, inside that margin
--
-- A new part is a new entry here, nothing else: a part never asks the source,
-- it reads the states main.lua fills.

PARTS = {}
FIGURES = 6                             -- the temperatures main.lua keeps as figures

-- The display scale of a line in w x h pixels at 1x, `wide` pixels wide a
-- scale and at most `most`: a scale is 11 pixels of capitals and half as
-- much round them.
function display_scale(w, h, wide, most)
    local n = math.min(h * FS // 16.5, (w * FS - 48) // wide, most * FS // 2)
    return math.max(FS, math.tointeger(n) or FS)
end

local function letters(text) return #text:gsub("[\x80-\xBF]", "") end

PARTS.clock = {
    name = "Clock", icon = "timer", open = true, least = { 150, 74 },
    deep = function(w, h, have) return display_scale(w, h - 28, 40, have.scene and 9 or 10) * 16.5 // FS + 28 end,
    reach = function(w, h, have)
        local n = display_scale(w, h - 28, 40, have.scene and 9 or 10)
        return math.max(n * 44 // FS, letters(w < 260 and have.said.date_short or have.said.date) * (KEY == 40 and 8.4 or 9))
    end,
    fits = function() return true end,
    needs = function() return {} end,
    build = function(w, h, have)
        local function lines()
            ui.label("{time}", { face = "display", scale = display_scale(w, h - 28, 40, have.scene and 9 or 10) })    -- as in deep
            ui.label(w < 260 and "{date_short}" or "{date}", { face = "ui", tag = true, look = "light" })
        end
        local high = PARTS.clock.deep(w, h, have)
        if not have.up or high + 8 > h then return lines() end
        ui.split({ dir = "col", sizes = { math.tointeger(high // 1) + 8, "1*" }, gap = 0, pad = 0 }, function()     -- high on the wall
            ui.group("", { align = "center" }, lines)
            ui.label("")
        end)
    end,
}

-- Whether the weather's words stand beside its figure: on a scene wherever there is room for them,
-- so that they stay up in the sky.
local function beside_it(w, h, have) return w >= 300 and (have.scene or h < 140) end
PARTS.weather = {
    name = "Weather", icon = "sun_cloud", open = true, high = true, least = { 150, 74 },
    row = function() ui.info("{sky_look}", { value = "{sky_now}", icon = "{sky_icon}" }) end,
    deep = function(w, h, have)
        if beside_it(w, h, have) then return KEY == 40 and 50 or 62 end
        local under = h >= 100 and 56 or 30
        return display_scale(w, h - under, 40, 9) * 16.5 // FS + under
    end,
    reach = function(w, h, have)
        local beside, two = beside_it(w, h, have), h >= 100
        local words = math.max(letters(have.said.sky_look) * 8, (beside or two) and letters(have.said.sky_today) * 7.9 or 0)
        if beside then return display_scale(w // 2, h, 40, 6) * 20 // FS + 24 + words end
        return math.max(display_scale(w, h - (two and 56 or 30), 40, 9) * 48 // FS, words)
    end,
    fits = function(have) return have.sky ~= nil end,
    needs = function(have) return { have.sky } end,
    build = function(w, h, have)
        if beside_it(w, h, have) then            -- its words beside it
            local n = display_scale(w // 2, h, 40, have.scene and 6 or 8)
            local function beside()
            ui.split({ dir = "row", sizes = { n * (have.scene and 20 or 44) // FS + 20, "1*" }, gap = 4, pad = 0, align = "center" }, function()
                ui.group("", { align = "center" }, function()    -- a look with a scene shows the sky itself
                    ui.label("{sky_now}", { face = "display", icon = not have.scene and "{sky_icon}" or nil, scale = n })
                end)
                ui.group("", { align = "center" }, function()
                    ui.label("{sky_look}", { face = "title", tag = true })
                    ui.label("{sky_today}", { face = "ui", tag = true, look = "light" })
                end)
            end)
            end
            if not have.scene then return beside() end
            ui.split({ dir = "col", sizes = { KEY == 40 and 56 or 72, "1*" }, gap = 0, pad = 0 }, function()     -- up in the sky
                beside()
                ui.label("")
            end)
            return
        end
        local two = h >= 100
        ui.label("{sky_now}", { face = "display", icon = "{sky_icon}",
                                scale = display_scale(w, h - (two and 56 or 30), 40, 9) })
        ui.label("{sky_look}", { face = "title", tag = true })
        if two then ui.label("{sky_today}", { face = "ui", tag = true, look = "light" }) end
    end,
}

-- How the names of rooms stand under their figures in columns w x h, the same for all of them so
-- that they read as one row: { face, lines, the height a line takes }. Whole on a line, a step
-- smaller, on two lines, both; what a name is wider than after that, it is cut.
local FACES = { { "caption", 7.5, 18 } }      -- a letter in the widest theme and a line, at 1x
local function named(rooms, n, w, h)
    local whole, word = 0, 0
    for i = 1, n do
        whole = math.max(whole, letters(rooms[i].name))
        for part in rooms[i].name:gmatch("%S+") do word = math.max(word, letters(part)) end
    end
    for lines = 1, 2 do
        for _, f in ipairs(FACES) do
            if (lines == 1 and whole or word) * f[2] <= w - 16 and h >= 22 + lines * f[3] then
                return { f[1], lines, f[3] }
            end
        end
    end
    return { "caption", 1, 18 }
end

-- A light's key, the look of `st`_is and the word of `st`: a room's or one lamp's.
function light_key(st, act, arg, label)
    ui.grid({ cols = 1, rows = 1, gap = 1 }, function()
        ui.switch(st .. "_is", {
            on = function() ui.button(act, { arg = tostring(arg), label = label or "{" .. st .. "}", icon = "bulb", kind = "tonal" }) end,
            off = function() ui.button(act, { arg = tostring(arg), label = label or "{" .. st .. "}", icon = "bulb" }) end,
        })
    end)
end

-- A row of a list of lights in `w` pixels at 1x: what it is, how bright, its key. A narrow one has
-- no room for how bright, and its key says it.
function light_row(st, act, arg, level, moved, what, w)
    if w < 250 * STEP then
        return ui.split({ dir = "row", sizes = { "1*", 70 * STEP }, gap = 6, pad = 4, align = "center" }, function()
            ui.group("", { align = "center" }, what)
            light_key(st, act, arg)
        end)
    end
    ui.split({ dir = "row", sizes = { math.max(86 * STEP, w * 2 // 5), "1*", 70 * STEP }, gap = 6, pad = 4, align = "center" }, function()
        ui.group("", { align = "center" }, what)
        ui.group("", { align = "center" }, function()
            ui.slider(level, { label = "", look = "seek", lo = 0, hi = 100, on = moved })
        end)
        light_key(st, act, arg)
    end)
end

-- One temperature: its room, and the figure under it.
local NOTE = 18                         -- its last line, where there is height for it
local function room(i, w, h, most, how, note_is)
    local line = STEP == 2 and 30 or NOTE
    local note = h >= how[2] * how[3] + line + 24 * STEP
    ui.label("{t" .. i .. "_room}", { face = "caption", tag = true, wrap = "word", lines = how[2] })
    ui.label("{t" .. i .. "}", { face = "display", tone = "{t" .. i .. "=--?dim:ink}",
                                  scale = display_scale(w + 4, h - how[2] * how[3] - (note and line or 0) - 14, 24, most) })
    if note then ui.label("{t" .. i .. "_note}", note_is) end
end

-- A room with lights: its name the way to its page, the figure where it has one, and the lights' key.
local function lit_room(i, w, h, r)
    local under = h - KEY - ROW         -- what the figure has under the name; too little, and it stands beside it
    local function name(sub) ui.link("room_open" .. i, { label = r.name, sub = sub }) end
    -- how humid it is, in the words a line so wide holds in every theme; why there is no figure always
    local function damp(wide) return "{t" .. i .. (wide >= 110 and "_sub}" or wide >= 75 and "_brief}" or "_why}") end
    local function figure(high)
        ui.label("{t" .. i .. "}", { face = "display", tone = "{t" .. i .. "=--?dim:ink}",
                                      scale = display_scale(w, high, 24, 5) })
    end
    ui.split({ dir = "col", sizes = { "1*", KEY }, gap = 4, pad = 0 }, function()
        if r.temp and under < 44 * STEP then
            ui.split({ dir = "row", sizes = { "1*", 29 * STEP }, gap = 0, pad = 0, align = "center" }, function()
                ui.group("", { align = "center", pad = 0 }, function() name(damp(w - 29 * STEP)) end)
                figure(16.5 * STEP)
            end)
        else
            ui.group("", { align = "center", pad = 0 }, function()
                name(r.temp and damp(w) or "{l" .. i .. "_sub}")
                if r.temp then figure(under - 10) end
            end)
        end
        light_key("l" .. i, "room_light", i)
    end)
end

local function stars(n)
    local out = {}
    for i = 1, n do out[i] = "1*" end
    return out
end

-- The rooms that stand as cards in w x h: with keys for their lights only as many as have the
-- room for one, without that room those with a temperature; House's list has them all.
local function lit_height() return KEY + ROW + 20 * STEP + 2 * PAD end
function rooms_shown(w, h, have)
    local n = math.min(#have.rooms, FIGURES)
    if #have.lamps == 0 or h < lit_height() then
        local warm = 0
        for i = 1, n do warm = warm + (have.rooms[i].temp and 1 or 0) end
        return warm > 0 and warm or n
    end
    local cols, rows = (w + GAP) // (92 * STEP + GAP), (h + GAP) // (lit_height() + GAP)
    return math.max(1, math.min(n, cols * math.max(1, rows)))
end

-- A room each on a card of its own, a slot while its sensor is away; as a list where they
-- have no room for that.
local COLUMN = 84
function rooms_grid(w, h, n)            -- `n` rooms in w x h: columns, rows, a card's size and its margin
    local cols = math.max(1, math.min(n, (w + GAP) // (COLUMN + GAP)))
    local rows = (n + cols - 1) // cols
    local cw, ch = (w - (cols - 1) * GAP) // cols, (h - (rows - 1) * GAP) // rows
    return cols, rows, cw, ch, cw < 100 and 0 or ch < 110 and PAD // 2 or PAD
end
PARTS.temps = {
    name = "Rooms", icon = "home", cards = true,
    row = function() ui.rows("temps", function() ui.info("{.name}", { value = "{.now}" }) end) end,
    -- a panel standing upright has room for the lights' keys in every arrangement, one made before them too
    least = function(have) return { 140, #have.lamps > 0 and UPRIGHT and STEP > 1 and lit_height() or 74 } end,
    fits = function(have) return #have.rooms > 0 end,
    needs = function(have)
        local out = {}
        for i, r in ipairs(have.rooms) do
            if i <= FIGURES then
                out[#out + 1] = r.temp
                out[#out + 1] = r.damp
                for _, id in ipairs(r.lamps) do out[#out + 1] = id end
            end
        end
        return out
    end,
    build = function(w, h, have)
        local n = rooms_shown(w, h, have)
        local cols, rows, cw, ch, pad = rooms_grid(w, h, n)
        cw, ch = cw - 2 * pad, ch - 2 * pad
        if ch < 58 then
            ui.group("", { look = "card", size = "large", pad = PAD // 2 }, function()
                PARTS.temps.row()
            end)
            return
        end
        local how = named(have.rooms, n, cw - 4, ch)
        local function cell(i)
            local function body(look, note)
                ui.group("", { look = look, size = "large", pad = pad, align = "center" }, function()
                    room(i, cw, ch, 6, how, note)
                end)
            end
            local r = have.rooms[i]
            if #r.lamps > 0 and ch >= KEY + ROW + 20 * STEP then
                return ui.group("", { look = "card", size = "large", pad = pad }, function() lit_room(i, cw, ch, r) end)
            end
            ui.switch("t" .. i .. "_at", {
                here = function()       -- how humid it is, by its drop
                    body("card", { tone = "dim", face = "caption", icon = "{t" .. i .. "_note?drop:}" })
                end,
                away = function()
                    body("slot", have.look.chip and { tone = "value", face = "caption", tag = true, look = "chip" }
                                 or { tone = "dim", face = "caption", tag = true })
                end,
            })
        end
        local function line(r)
            ui.split({ dir = "row", sizes = stars(cols), gap = GAP, pad = 0 }, function()
                for c = 1, cols do
                    local i = (r - 1) * cols + c
                    if i <= n then cell(i) else ui.group("", function() end) end
                end
            end)
        end
        if rows == 1 then return line(1) end
        ui.split({ dir = "col", sizes = stars(rows), gap = GAP, pad = 0 }, function()
            for r = 1, rows do line(r) end
        end)
    end,
}

local BY = "{singer?{singer} \u{b7} {room}:{room}}"
-- What plays: the song, who sings it and where.
local function lines(n)                 -- the room two or three lines take
    if STEP == 2 then return 30 * n end
    return n == 3 and 72 or 44
end
local function song(h)
    ui.label("{song}", { face = "title" })
    if h >= lines(3) then
        ui.label("{singer}", { face = "caption", tone = "dim", shown = "singer" })
        ui.label("{room}", { face = "caption", tone = "value" })
    elseif h >= lines(2) then           -- the room where nobody sings
        ui.label(BY, { face = "caption", tone = "dim" })
    end
end

-- Its three keys, and on a line that is wide enough how loud.
local function transport(w)
    local function trio()
        ui.grid({ cols = 3, rows = 1, gap = 6 }, function()
            ui.button("prev", { alone = true })
            ui.button("play", { icon = "{playing?pause:play}", kind = "primary", alone = true })
            ui.button("next", { alone = true })
        end)
    end
    ui.split({ dir = "row", sizes = { 4, math.min(3 * KEY + 12, w - 16), "1*" }, gap = 6, pad = 0, align = "center" }, function()
        ui.label("")                    -- the keys under the words
        trio()
        if w < 3 * KEY + 90 then return ui.label("") end
        ui.group("", { align = "center" }, function()
            ui.slider("volume", { label = "", look = "seek", lo = 0, hi = 100, on = "set_volume" })
        end)
    end)
end

-- The cover's side beside the words: as high as they stand, but a title keeps its room.
function cover_side(w, h) return w - h >= 130 and math.min(h - 6, math.max(w - 164, 56)) or 0 end
local function cover(side)
    ui.picture("cover", { side = side, icon = "music", on = "to_music" })
end

-- Its cover beside its words over its keys; upright, over them; without the room, the words and
-- a key.
PARTS.music = {
    name = "Music", icon = "music", card = true, least = { 190, 72 }, tall = 172,
    fits = function(have) return #have.players > 0 end,
    needs = function(have) return have.players end,
    build = function(w, h, have)
        local words = h - KEY - 8
        if h >= 200 and w - h < 130 then
            local side = math.min(h - KEY - 80, w)
            ui.split({ dir = "col", sizes = { side + 4, "1*", KEY }, gap = 8, pad = 0, align = "center" }, function()
                cover(side)
                ui.group("", { align = "center" }, function() song(lines(3)) end)
                transport(w)
            end)
        elseif words >= 22 then
            local side = cover_side(w, h)
            local function right()
                ui.split({ dir = "col", sizes = { "1*", KEY }, gap = words < 20 * STEP and 0 or 8, pad = 0, align = "center" }, function()
                    if have.look.loud and words >= lines(2) and words < lines(3) and w - side >= 200 then      -- the look that writes how loud
                        ui.split({ dir = "col", sizes = { "1*", "1*" }, gap = 0, pad = 0 }, function()
                            ui.split({ dir = "row", sizes = { 10, "1*", 60, 10 }, gap = 0, pad = 0 }, function()
                                ui.label("")
                                ui.label("{song}", { face = "title" })
                                ui.label("Vol {volume}", { face = "caption", tag = true, tone = "dim", align = "end" })
                                ui.label("")
                            end)
                            ui.split({ dir = "row", sizes = { 10, "1*" }, gap = 0, pad = 0 }, function()
                                ui.label("")
                                ui.label(BY, { face = "caption", tone = "dim" })
                            end)
                        end)
                    else
                        ui.group("", { align = "center" }, function() song(words) end)
                    end
                    transport(w - side - (side > 0 and 14 * STEP or 0))
                end)
            end
            if side == 0 then return right() end
            ui.split({ dir = "row", sizes = { side, "1*" }, gap = 14 * STEP, pad = 0, align = "center" }, function()
                cover(side)
                right()
            end)
        else
            ui.split({ dir = "row", sizes = { "1*", 48 }, gap = 8, pad = 0, align = "center" }, function()
                ui.group("", { align = "center" }, function() song(h) end)
                ui.button("play", { icon = "{playing?pause:play}", kind = "primary", alone = true })
            end)
        end
    end,
}

PARTS.ask = {
    name = "Ask", icon = "bubble", least = { 128, 32 },
    fits = function(have) return have.talks end,
    needs = function() return {} end,
    row = function() ui.button("ask") end,
    build = function()
        ui.grid({ cols = 1, rows = 1, gap = 8 }, function()
            ui.button("ask", { kind = "tonal" })
        end)
    end,
}

-- A key that opens an app or a game: "app:" and its id (APPS, main.lua's).
setmetatable(PARTS, { __index = function(_, id)
    local app = type(id) == "string" and APPS[id:match("^app:(.+)$")]
    if not app then return nil end
    local about = { arg = id:sub(5), label = app.name, icon = app.icon }
    return {
        name = app.name, icon = app.icon, least = { 70, 32 },
        row = function() ui.button("open_app", about) end,
        fits = function() return true end,
        needs = function() return {} end,
        build = function()
            ui.grid({ cols = 1, rows = 1, gap = 8 }, function() ui.button("open_app", about) end)
        end,
    }
end })

PARTS.days = {
    name = "The next days", icon = "sun_cloud", card = true, list = true, least = { 160, 76 },
    fits = function(have) return have.sky ~= nil end,
    needs = function(have) return { have.sky } end,
    build = function(w, h)
        ui.rows("days", function()
            ui.info("{.day}", { value = w >= 230 and "{.line}" or "{.temps}", icon = "{.icon}" })
        end)
    end,
}

PARTS.lights = {
    name = "Lights", icon = "bulb", card = true, list = true, least = { 200, 76 },
    fits = function(have) return #have.lamps > 0 end,
    needs = function(have) return have.lamps end,
    build = function(w, h, have)
        for i, r in ipairs(have.rooms) do
            if #r.lamps > 0 and i <= ROOMS then
                light_row("l" .. i, "room_light", i, "lev" .. i, "lev_moved" .. i, function()
                    ui.link("room_open" .. i, { label = r.name, sub = "{l" .. i .. "_sub}" })
                end, w)
            end
        end
    end,
}

PARTS.speakers = {
    name = "Speakers", icon = "volume", card = true, list = true, least = { 160, 76 },
    fits = function(have) return #have.players > 1 end,
    needs = function(have) return have.players end,
    build = function(w, h)
        ui.rows("players", { current = "room_k" }, function()
            ui.link("room_is", { label = "{.name}", sub = "{.line}", icon = "volume", value = "{.volume}" })
        end)
    end,
}

PARTS.warns = {
    name = "Warnings", icon = "warn", card = true, list = true, least = { 160, 76 },
    fits = function(have) return #have.warns > 0 end,
    needs = function(have) return have.warns end,
    build = function(w, h)
        ui.rows("warners", {}, function() ui.info("{.name}", { value = "{.word}" }) end)
    end,
}

PARTS.doors = {
    name = "Doors and alarm", icon = "lock", card = true, list = true, least = { 160, 76 },
    fits = function(have) return #have.guards > 0 end,
    needs = function(have) return have.guards end,
    build = function(w, h)
        ui.rows("guards", {}, function()
            ui.link("guard_open", { label = "{.name}", value = "{.word}", icon = "{.icon}" })
        end)
    end,
}

PARTS.picks = {
    name = "Favourites", icon = "star", card = true, list = true, least = { 160, 76 },
    fits = function(have) return #have.players > 0 end,
    needs = function(have) return have.players end,
    build = function(w, h)
        ui.rows("picks", { empty = "No favourites yet" }, function()
            ui.link("pick", { label = "{.name}", icon = "play" })
        end)
    end,
}
