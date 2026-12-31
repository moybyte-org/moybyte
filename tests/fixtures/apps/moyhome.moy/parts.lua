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
-- it reads the states state.lua fills.

PARTS = {}
FIGURES = 6                             -- the temperatures state.lua keeps as figures

-- The largest display scale, `most` at 1x, at which one line of figures as wide as `text` stands in
-- w x h, `icon` before it; then how wide and how tall that is.
function figures(text, w, h, most, icon)
    local tw, th = ui.text_size(text, { face = "display", scale = 8 * FS })
    if icon then tw = tw + 8 * 21 end               -- as tall as its line, and a quarter of that after it
    local n = math.max(FS, math.floor(math.min(8 * FS * w / tw, 8 * FS * h / th, most * FS / 2)))
    return n, math.ceil(tw * n / (8 * FS)), math.ceil(th * n / (8 * FS))
end

local function letters(text) return #text:gsub("[\x80-\xBF]", "") end

-- The date's line under the time, with the air between them: a desk's lines are a step higher.
local function date_high() return KEY == 40 and 28 or 40 end

local function clock_figures(w, h, have) return figures("20:48", w - 8, h - date_high(), have.scene and 9 or 10) end

PARTS.clock = {
    name = "Clock", icon = "timer", open = true, least = { 150, 74 },
    deep = function(w, h, have) return select(3, clock_figures(w, h, have)) + date_high() end,
    reach = function(w, h, have)
        local _, wide = clock_figures(w, h, have)
        return math.max(wide, letters(w < 260 and have.said.date_short or have.said.date) * (KEY == 40 and 8.4 or 9))
    end,
    fits = function() return true end,
    needs = function() return {} end,
    build = function(w, h, have)
        local function lines()
            ui.label("{time}", { face = "display", tone = "{words}", scale = (clock_figures(w, h, have)) })
            ui.label(w < 260 and "{date_short}" or "{date}", { face = "ui", tone = "{words}", caps = true })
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
-- How large its figure is then: what the words leave it, at most half.
local function beside_words(w, h, have)
    local words = ui.text_size("HIGH 20\u{b0}  LOW 20\u{b0}", { face = "title" })
    return figures("22\u{b0}", math.min(w // 2, w - words - 44), h, have.scene and 6 or 8, not have.scene)
end
-- How large its figure is with the words under it: on Moy's wall it leaves him half the width.
local function over_words(w, h, under, have)
    return figures("22\u{b0}", have.up and w // 2 or w, h - under, 9, true)
end
PARTS.weather = {
    name = "Weather", icon = "sun_cloud", open = true, high = true, least = { 150, 74 },
    row = function() ui.info("{sky_look}", { value = "{sky_now}", icon = "{sky_icon}" }) end,
    deep = function(w, h, have)
        if beside_it(w, h, have) then return KEY == 40 and 50 or 62 end
        local under = h >= 100 and 56 or 30
        return select(3, over_words(w, h, under, have)) + under
    end,
    reach = function(w, h, have)
        local beside, two = beside_it(w, h, have), h >= 100
        local words = math.max(letters(have.said.sky_look) * 8, (beside or two) and letters(have.said.sky_today) * 7.9 or 0)
        if beside then return select(2, beside_words(w, h, have)) + 24 + words end
        return math.max(select(2, over_words(w, h, two and 56 or 30, have)), words)
    end,
    fits = function(have) return have.sky ~= nil end,
    needs = function(have) return { have.sky } end,
    build = function(w, h, have)
        if beside_it(w, h, have) then            -- its words beside it
            local n, wide = beside_words(w, h, have)
            local function beside()
            ui.split({ dir = "row", sizes = { wide + 20, "1*" }, gap = air(4), pad = 0, align = "center" }, function()
                ui.group("", { align = "center" }, function()    -- a look with a scene shows the sky itself
                    ui.label("{sky_now}", { face = "display", tone = "{words}", icon = not have.scene and "{sky_icon}" or nil, scale = n })
                end)
                ui.group("", { align = "center" }, function()
                    ui.label("{sky_look}", { face = "title", tone = "{words}", caps = true })
                    ui.label("{sky_today}", { face = "ui", tone = "{words}", caps = true })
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
        ui.label("{sky_now}", { face = "display", tone = "{words}", icon = "{sky_icon}",
                                scale = (over_words(w, h, two and 56 or 30, have)) })
        ui.label("{sky_look}", { face = "title", tone = "{words}", caps = true })
        if two then ui.label("{sky_today}", { face = "ui", tone = "{words}", caps = true }) end
    end,
}

-- How wide `text` is as a room's name, a caption on a card: the size a card writes a step up. A look
-- that writes its words loud writes them in capitals. (A page breaks a name itself.)
local function name_wide(text, look) return (ui.text_size(look.loud and text:upper() or text, { face = "ui" })) end

-- A name in two lines of `w`, for where one hasn't the room for it: at a space, before the word a
-- compound ends on ("Kinderbade-", "zimmer"), at the end of a syllable, a vowel's first, else where
-- the line ends, but never inside a sound of two or three letters. A space stands for the end.
local ENDS = { "zimmer", "raum", "k\u{fc}che", "kammer", "keller", "boden", "garten", "terrasse", "stube", "halle",
               "diele", "flur", "bad", "room" }
local SOUNDS = { sc = true, ch = true, ck = true, ph = true, th = true, qu = true }
local function in_two(name, w, look)
    local function fits(text) return name_wide(text, look) <= w end
    if fits(name) then return name end
    if name:find(" ", 1, true) then
        local whole = true
        for word in name:gmatch("%S+") do whole = whole and fits(word) end
        if whole then return name end
    end
    for _, e in ipairs(ENDS) do
        local head = name:sub(1, -#e - 1) .. "-"
        if #name > #e + 2 and name:sub(-#e):lower() == e and fits(head) then return head .. " " .. e end
    end
    local at, best = 0, 0
    for from in name:gmatch("()[^\x80-\xBF]") do
        local before, rest = name:sub(1, from - 1):lower(), name:sub(from):lower()
        local pair = before:sub(-1) .. rest:sub(1, 1)
        if from > 3 and fits(name:sub(1, from - 1) .. "-") and not SOUNDS[pair] then
            local good, sch = 0, rest:find("^sch")
            if sch or rest:find("^[bcdfghjklmnpqrstvwxz][aeiouy\xC3]") then
                good = (sch or before:find("[aeiouy]$") or before:find("\xC3[\xA4\xB6\xBC]$")) and 2 or 1
                if fits(name:sub(from)) then good = good + 2 end
            end
            if good >= best then at, best = from, good end
        end
    end
    if at > 0 and not fits(name:sub(at)) then           -- more than two lines hold: what is left out is said
        repeat name = name:sub(1, #name:match("^(.*)[^\x80-\xBF]")) until #name <= at or fits(name:sub(at) .. "\u{2026}")
        name = name .. "\u{2026}"
    end
    return at > 0 and name:sub(1, at - 1):gsub(" ", "\u{a0}") .. "- " .. name:sub(at) or name
end

-- How the names of rooms stand over their figures in columns w x h, the same for all of them so
-- that they read as one row: how many lines, and in `two` each as it stands on two.
local LINE = 18
local function named(rooms, n, w, h, look)
    local lines, two = 1, {}
    for i = 1, n do
        if name_wide(rooms[i].name, look) > w - 16 and h >= 22 + 2 * LINE then lines = 2 end
        two[i] = in_two(rooms[i].name, w - 16, look)
    end
    return { lines = lines, two = two }
end

-- A light's key, the look of `st`_is and the word of `st`: a room's or one lamp's.
function light_key(st, act, arg, label)
    ui.grid({ cols = 1, rows = 1, gap = air(1) }, function()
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
        return ui.split({ dir = "row", sizes = { "1*", 70 * STEP }, gap = air(6), pad = air(4), align = "center" }, function()
            ui.group("", { align = "center" }, what)
            light_key(st, act, arg)
        end)
    end
    ui.split({ dir = "row", sizes = { math.max(86 * STEP, w * 2 // 5), "1*", 70 * STEP }, gap = air(6), pad = air(4), align = "center" }, function()
        ui.group("", { align = "center" }, what)
        ui.group("", { align = "center" }, function()
            ui.slider(level, { label = "", look = "seek", lo = 0, hi = 100, on = moved })
        end)
        light_key(st, act, arg)
    end)
end

-- One temperature: its room, and the figure under it.
local NOTE = 18                         -- its last line, where there is height for it
local function name_of(i, r, how)
    ui.label(how.lines == 2 and how.two[i] or r.name, { face = "caption", caps = true, wrap = "word", lines = how.lines })
end
local function room(i, w, h, most, how, note_is, r)
    local line = STEP == 2 and 30 or NOTE
    local names = how.lines * LINE
    local note = h >= names + line + 24 * STEP
    name_of(i, r, how)
    ui.label("{t" .. i .. "}", { face = "display", tone = "{t" .. i .. "=--?dim:ink}",
                                  scale = (figures("22\u{b0}", w, h - names - (note and line or 0) - 14, most)) })
    if note then ui.label("{t" .. i .. "_note}", note_is) end
end

-- A room with lights: its name whole, on two lines where one hasn't the room; the figure, where it
-- has one, with how humid it is beside it; then the lights' key and the way to its page.
local DOOR = 28
local function lit_room(i, w, h, r, how)
    local names = (STEP == 2 and 32 or LINE) * how.lines + (h > 110 * STEP and 8 * STEP or 0)
    local high = h - KEY - names - 4                    -- the figure's
    ui.split({ dir = "col", sizes = r.temp and { names, "1*", KEY } or { "1*", KEY }, gap = air(2), pad = 0, align = "center" }, function()
        ui.group("", { align = "center", pad = 0 }, function() name_of(i, r, how) end)
        if r.temp then
            ui.split({ dir = "row", sizes = { 8 * STEP, "1*", 52 * STEP, 4 * STEP }, gap = 0, pad = 0, align = "center" }, function()
                ui.group("", function() end)
                ui.label("{t" .. i .. "}", { face = "display", tone = "{t" .. i .. "=--?dim:ink}",
                                              scale = (figures("22\u{b0}", w - 64 * STEP, high, 5 - FS)) })
                ui.label("{t" .. i .. "_note}", { face = "caption", tone = "dim", caps = true, align = "end", wrap = "cut" })
                ui.group("", function() end)
            end)
        end
        ui.split({ dir = "row", sizes = { "1*", DOOR * STEP }, gap = air(4), pad = 0 }, function()
            light_key("l" .. i, "room_light", i)
            ui.button("room_open" .. i, { label = "", icon = "forward" })
        end)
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
    local cols, rows = (w + GAP) // (108 * STEP + GAP), (h + GAP) // (lit_height() + GAP)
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
            ui.group("", { look = "card", size = "large", pad = air(PAD // 2) }, function()
                PARTS.temps.row()
            end)
            return
        end
        local how = named(have.rooms, n, cw - 4, ch, have.look)
        local function cell(i)
            local function body(look, note)
                ui.group("", { look = look, size = "large", pad = air(pad), align = "center" }, function()
                    room(i, cw, ch, 6, how, note, have.rooms[i])
                end)
            end
            local r = have.rooms[i]
            if #r.lamps > 0 and ch >= KEY + ROW + 20 * STEP then
                return ui.group("", { look = "card", size = "large", pad = air(pad) }, function() lit_room(i, cw, ch, r, how) end)
            end
            ui.switch("t" .. i .. "_at", {
                here = function()       -- how humid it is, by its drop
                    body("card", { tone = "dim", face = "caption", icon = "{t" .. i .. "_note?drop:}" })
                end,
                away = function()
                    body("open", have.look.chip and { tone = "value", face = "caption", caps = true, look = "chip" }
                                 or { tone = "dim", face = "caption", caps = true })
                end,
            })
        end
        local function line(r)
            ui.split({ dir = "row", sizes = stars(cols), gap = air(GAP), pad = 0 }, function()
                for c = 1, cols do
                    local i = (r - 1) * cols + c
                    if i <= n then cell(i) else ui.group("", function() end) end
                end
            end)
        end
        if rows == 1 then return line(1) end
        ui.split({ dir = "col", sizes = stars(rows), gap = air(GAP), pad = 0 }, function()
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
        ui.grid({ cols = 3, rows = 1, gap = air(6) }, function()
            ui.button("prev", { alone = true })
            ui.button("play", { icon = "{playing?pause:play}", kind = "primary", alone = true })
            ui.button("next", { alone = true })
        end)
    end
    ui.split({ dir = "row", sizes = { 4, math.min(3 * KEY + 12, w - 16), "1*" }, gap = air(6), pad = 0, align = "center" }, function()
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
            ui.split({ dir = "col", sizes = { side + 4, "1*", KEY }, gap = air(8), pad = 0, align = "center" }, function()
                cover(side)
                ui.group("", { align = "center" }, function() song(lines(3)) end)
                transport(w)
            end)
        elseif words >= 22 then
            local side = cover_side(w, h)
            local function right()
                ui.split({ dir = "col", sizes = { "1*", KEY }, gap = air(words < 20 * STEP and 0 or 8), pad = 0, align = "center" }, function()
                    if have.look.loud and words >= lines(2) and words < lines(3) and w - side >= 200 then      -- the look that writes how loud
                        ui.split({ dir = "col", sizes = { "1*", "1*" }, gap = 0, pad = 0 }, function()
                            ui.split({ dir = "row", sizes = { 10, "1*", 60, 10 }, gap = 0, pad = 0 }, function()
                                ui.label("")
                                ui.label("{song}", { face = "title" })
                                ui.label("Vol {volume}", { face = "caption", caps = true, tone = "dim", align = "end" })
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
            ui.split({ dir = "row", sizes = { side, "1*" }, gap = air(14 * STEP), pad = 0, align = "center" }, function()
                cover(side)
                right()
            end)
        else
            ui.split({ dir = "row", sizes = { "1*", 48 }, gap = air(8), pad = 0, align = "center" }, function()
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
        ui.grid({ cols = 1, rows = 1, gap = air(8) }, function()
            ui.button("ask", { kind = "tonal" })
        end)
    end,
}

-- A key that opens an app or a game: "app:" and its id (APPS, state.lua's).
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
            ui.grid({ cols = 1, rows = 1, gap = air(8) }, function() ui.button("open_app", about) end)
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
