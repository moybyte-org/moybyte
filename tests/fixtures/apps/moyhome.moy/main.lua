-- Moy Home: three places in a row, Apps <- Home -> House, the one in the
-- middle the person's own to arrange. parts.lua has the parts, tree.lua where
-- they stand, source.lua what they show.

PINS = {                            -- the apps the first page has a key for
    { id = "artwork", name = "Paint", icon = "brush" },
    { id = "myart", name = "My Art", icon = "art" },
}
APPS = {}                           -- what a key of the page opens, by its id: { name =, icon = }
-- The page the first setup makes, upright and on its side, each part that
-- finds nothing in this home left out, until the person arranges it.
local FIRST = {
    up = { "col", { 22, 17, 23, 22, 10 }, "clock", "weather", "temps", "music", { "row", { 8, 6, 6 }, "ask", "app:artwork", "app:myart" } },
    side = { "col", { 44, 40, 16 }, { "row", { 1, 1 }, "clock", "weather" }, { "row", { 4, 3 }, "temps", "music" },
             { "row", { 8, 6, 6 }, "ask", "app:artwork", "app:myart" } },
}
local TREES = {}
local HOUSE = { "lights", "speakers", "music", "picks", "days", "warns" }
local have = { rooms = {}, lamps = {}, players = {}, warns = {} }
local names, off = {}, {}           -- a thing's name by its id; the things not to show
local src
IDLE = 60000                        -- without a touch, back to Home
AWAY = 600                          -- the seconds without one after which Home comes back over another app

ui.app("Moy Home", { icon = "moyhome" })
ui.labels("LINKS", { setup = "", start = "Looking for your home", ok = "",
                     lost = "No connection to your home. Trying again.",
                     wifi = "This console has no Wi-Fi. Trying again.",
                     refused = "Your home no longer takes this screen's token. Open Setup and sign in.",
                     out = "This screen isn't signed in to Home Assistant. Sign in again in Setup." })
ui.labels("LIGHT", { day = "Day", night = "Night", hour = "By hour" })
local STATE = {
    time = "", date = "", date_short = "", none = "",
    sky_now = "", sky_look = "", sky_today = "", sky_icon = "",
    temps = ui.model { key = "id", id = "", name = "", now = "" },
    players = ui.model { key = "id", id = "", name = "", line = "", volume = "" },
    days = ui.model { key = "id", id = "", day = "", temps = "", line = "", icon = "" },
    picks = ui.model { key = "id", id = "", name = "" },
    room_k = "", room = "", song = "", singer = "", playing = false, volume = 0, cover = ui.IMAGE,
    scene = ui.IMAGE,               -- a look's sky and hills (scene.lua), behind the clock
    moving = true, painted = false, -- whether it moves, and whether the look has one
    looks = ui.model { key = "id", id = "", name = "", says = "", pic = ui.IMAGE }, worn = "",
    light = ui.enum("day", "night", "hour", { init = "hour" }),
    behind = "",                    -- a token that still works at the home, told once
    link = ui.enum("setup", "start", "ok", "lost", "wifi", "refused", "out", { init = "setup" }),
    roam = false,                   -- on one of the three places, nothing over it
    -- asking
    question = "", asked = "", answer = "", waiting = "", said = ui.enum("ask", "wait", "told", { init = "ask" }),
    dish = "", needs = "", step = "", step_size = 4, needs_size = 3, low = false, step_no = 0, steps = 0, step_min = 0,
    first_step = true, last_step = true,
    -- a timer
    over = ui.enum("no", "yes", { init = "no" }), timing = false, no_zone = false, timer = "", timer_for = "",
    warners = ui.model { key = "id", id = "", name = "", word = "" }, warned = "", warning = "",
    comes = true,                   -- whether it comes back by itself
    -- the setup
    address = "http://", token = "", trouble = "", fresh = false,
    offer = ui.enum("sign", "signed", "typed", "typing", { init = "sign" }),   -- what Setup has a key for
    found = ui.model { key = "id", id = "", name = "", what = "", on = true },
    lamp_at = "", places = ui.model { key = "id", id = "", name = "", on = false },
    talkers = ui.model { key = "id", id = "", name = "", on = false }, talker = "-",
    news = "",                      -- how much the home has that Setup was never asked about
    -- arranging
    at = ui.opt(""), undone = false, adding = "", few = false,
    -- the console's apps and games
    shelf = ui.model { key = "id", id = "", name = "", part = "", icon = "", pic = ui.IMAGE }, shelf_at = ui.row_of("shelf"),
    spare = ui.model { key = "id", id = "", name = "", icon = "", is = "" },
}
WARN_LINES = 4                          -- the sensors its page names
for i = 1, WARN_LINES do STATE["warn" .. i] = "" end
for i = 1, ROOMS do                     -- a room's lights: its key's word, how bright, what is on
    STATE["l" .. i], STATE["l" .. i .. "_is"] = "", ui.enum("off", "on", { init = "off" })
    STATE["lev" .. i], STATE["l" .. i .. "_sub"] = 0, ""
end
for i = 1, LAMPS do                     -- the lamps on a room's page
    STATE["b" .. i], STATE["b" .. i .. "_is"] = "", ui.enum("off", "on", { init = "off" })
    STATE["blev" .. i] = 0
end
STATE.the_room, STATE.the_level, STATE.white = "", "", ui.enum("none", "warm", "mid", "cool", { init = "none" })
STATE.word = ""                         -- said over a place for a moment
for i = 1, FIGURES do
    STATE["t" .. i], STATE["t" .. i .. "_room"], STATE["t" .. i .. "_note"], STATE["t" .. i .. "_sub"] = "", "", "", ""
    STATE["t" .. i .. "_at"] = ui.enum("here", "away", { init = "here" })
end
CUTS = 14                               -- the dividers' sizes, a cell or a row of them each
for i = 1, CUTS do STATE["cut" .. i] = ui.opt(0) end
local s = ui.state(STATE)
ui.derive("needed", { cond = "needs && (!low || !timing)" })    -- a timer takes its room where that is low

-- -- words ----------------------------------------------------------------------

local LOOKS = {
    ["clear-night"] = "Clear night", cloudy = "Cloudy", fog = "Fog", hail = "Hail", lightning = "Thunder",
    ["lightning-rainy"] = "Thunder and rain", partlycloudy = "Partly cloudy", pouring = "Heavy rain",
    rainy = "Rain", snowy = "Snow", ["snowy-rainy"] = "Sleet", sunny = "Sunny", windy = "Windy",
    ["windy-variant"] = "Windy", exceptional = "Take care outside",
}
local SKIES = {
    ["clear-night"] = "sleep", cloudy = "cloud", fog = "fog", hail = "snow", lightning = "storm",
    ["lightning-rainy"] = "storm", partlycloudy = "sun_cloud", pouring = "rain", rainy = "rain", snowy = "snow",
    ["snowy-rainy"] = "snow", sunny = "sun", windy = "wind", ["windy-variant"] = "wind", exceptional = "warn",
}
local DAYS = { "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday" }
local MONTHS = { "January", "February", "March", "April", "May", "June", "July", "August", "September",
                 "October", "November", "December" }

local function degrees(v) return v and ("%d\u{b0}"):format(math.floor(v + 0.5)) or "--" end

-- Days since 1970 of a date, and the date of a day (Howard Hinnant's rule).
local function days_of(y, m, d)
    y = m <= 2 and y - 1 or y
    local era = y // 400
    local yoe = y - era * 400
    local doy = (153 * (m + (m > 2 and -3 or 9)) + 2) // 5 + d - 1
    return era * 146097 + yoe * 365 + yoe // 4 - yoe // 100 + doy - 719468
end

local function date_of(z)
    z = z + 719468
    local era = z // 146097
    local doe = z - era * 146097
    local yoe = (doe - doe // 1460 + doe // 36524 - doe // 146096) // 365
    local doy = doe - (365 * yoe + yoe // 4 - yoe // 100)
    local mp = (5 * doy + 2) // 153
    return mp + (mp < 10 and 3 or -9), doy - (153 * mp + 2) // 5 + 1
end

local function weekday(z) return DAYS[(z + 3) % 7 + 1] end

-- -- what came ------------------------------------------------------------------

local items = {}
local chosen = false                -- whether the person picked the room, not the music

local function show_room()
    local it = items[s.room_k]
    if not it then return end
    s.room = it.name
    s.playing = it.on or false
    s.song = it.title or (it.there and "Nothing playing" or "Not there now")
    s.singer = it.artist or ""
    s.volume = it.volume or 0
    local rows = {}
    for i, p in ipairs(it.picks) do rows[i] = { id = tostring(i), name = p } end
    s.picks:set(rows)
end

-- The look the console wears for this page (NAME.json, a theme the console draws by), of
-- which the page itself reads its margins and its scene. Without the console's leave to wear one
-- the page has the console's own theme, and none to choose.
local OWN = { { "printed", "Printed page", "Lines and big figures" }, { "window", "Window", "The weather outside" } }
local LOOK, scene = { home = {} }, nil
local files = {}                    -- the looks read so far
local function look_of(name)
    if not files[name] then
        local text = read(name .. ".json")
        local look = text and JSON.read(text)
        if not look then return nil end
        look.home, look.scenery = look.home or {}, Scene(look)
        files[name] = look
    end
    return files[name]
end
local DAWN, DUSK = 7, 20                        -- the day, where the look goes by the hour
local function is_dark()
    if s.light ~= "hour" then return s.light == "night" end
    local now = moybyte.clock(1)
    local hour = now and now // 3600 % 24 or 12
    return hour < DAWN or hour >= DUSK
end
local sky_look, scene_is = nil, ""
local scene_step = nil              -- moves one thing in the scene that shows
local worn_dark = false             -- its night colours
local head_w, head_h = 0, 0         -- what the scene stands on, in pixels
local clear = {}                    -- which sides of it the words leave free
function show_scene()
    if not scene or head_h == 0 then return end
    local hour = sky_hour(worn_dark)
    local is = table.concat({ head_w, head_h, hour, sky_look or "", tostring(worn_dark), tostring(clear.left), tostring(clear.right) }, " ")
    if is == scene_is then return end
    scene_is = is
    local data
    data, scene_step = scene:at(head_w, head_h, hour, sky_look, worn_dark, clear)
    ui.pictures.put("scene", { data = data })
    s.scene = ui.image.own("scene")
end

-- The hour in the sky: the clock's, but where the other light is chosen, its own middle.
function sky_hour(dark)
    local now = moybyte.clock(1) or 43200
    local hour = (now // 600 % 144) / 6             -- the sky moves every ten minutes
    if dark and hour >= 8 and hour < 17.5 then return 23 end
    if not dark and (hour >= 20.5 or hour < 5.5) then return 12 end
    return hour
end

local art = ""
local function show_cover()
    local it = items[s.room_k]
    local want = it and it.picture and (it.id .. (it.title or "")) or ""
    if want == art then return end
    art = want
    if want == "" then
        s.cover = nil
        return
    end
    src:picture(it.id, function(got)
        if want ~= art then return end
        if got and (got:sub(2, 4) == "PNG" or got:sub(1, 3) == "\xff\xd8\xff") then     -- else its drawn place
            ui.pictures.put("cover", { data = got })
            s.cover = ui.image.own("cover")
        else
            s.cover = nil
        end
    end)
end

-- What stands under a room's figure: why it has none, or how humid it is.
function note_of(room)
    local it, damp = items[room.temp], items[room.damp]
    if it and it.there == false then return "Offline" end
    return damp and damp.value and ("%d%%"):format(math.floor(damp.value + 0.5)) or ""
end

-- -- the lights -----------------------------------------------------------------

local the_room = nil                    -- whose page is open, its place in have.rooms
local WHITES = { warm = 2700, mid = 4000, cool = 5500 }
local lights
lights = Lights({
    now = function() return src and src.now or 0 end,
    say = function(verb, ids, v) if src then src:act(ids, verb, v) end end,
    shown = function(id) show_lamp(id) end,
})

local function light_word(it, sum)      -- a key's: how bright, where it can be
    if not it.there then return "--" end
    if not it.on then return "Off" end
    return (it.dims or sum) and it.level .. "%" or "On"
end

-- Lamp `id` as it stands now: its room's key and its row on the room's page.
function show_lamp(id)
    for i, room in ipairs(have.rooms) do
        for k, lamp in ipairs(room.lamps) do
            if lamp == id and i <= ROOMS then
                local sum = lights.sum(room.lamps)
                local dims = false
                for _, l in ipairs(room.lamps) do dims = dims or lights.at[l] and lights.at[l].dims end
                local all, there = #room.lamps, sum.on + sum.dark > 0
                s["l" .. i] = light_word({ there = there, on = sum.on > 0, level = sum.level, dims = dims })
                s["l" .. i .. "_is"] = sum.on > 0 and "on" or "off"
                s["lev" .. i] = sum.level
                s["l" .. i .. "_sub"] = not there and "Not there now" or sum.on == 0 and "Off"
                    or all == 1 and "On" or sum.on == all and "All " .. all .. " on" or sum.on .. " of " .. all .. " on"
                if the_room == i then
                    s.the_level = s["l" .. i]
                    if k <= LAMPS then
                        local it = lights.at[id]
                        s["b" .. k], s["b" .. k .. "_is"], s["blev" .. k] = light_word(it), it.on and "on" or "off", it.level or 0
                    end
                    show_white(room)
                end
            end
        end
    end
end

-- The white the room's lamps have, where one of the three is near it.
function show_white(room)
    local on, k = lights.sorted(room.lamps), nil
    for _, id in ipairs(on) do k = k or lights.at[id].lo and lights.at[id].kelvin end
    s.white = not k and "none" or k < 3350 and "warm" or k < 4750 and "mid" or "cool"
end

local warns = Warns({ raise = function() ui.post("warn") end, calm = function() ui.post("warn_over") end })
local function heard(it)
    items[it.id] = it
    if it.kind == "warns" then
        warns.heard(it)
        s.warners:put({ id = it.id, name = it.name or names[it.id], word = warns.word(it) })
        s.warned = #warns.on > 0 and warns.line(warns.on[1]) .. (#warns.on > 1 and (" and %d more"):format(#warns.on - 1) or "") or ""
        return
    end
    if it.kind == "lamp" then return lights.heard(it) end
    for i, room in ipairs(have.rooms) do
        if i <= FIGURES and (room.temp == it.id or room.damp == it.id) then
            local note = note_of(room)
            s["t" .. i .. "_note"], s["t" .. i .. "_sub"] = note, note:find("%d") and "Humidity " .. note or note
        end
        if room.temp == it.id then
            local now = degrees(it.value)
            s.temps:put({ id = it.id, name = room.name, now = now })
            if i <= FIGURES then
                s["t" .. i], s["t" .. i .. "_at"] = now, it.there == false and "away" or "here"
            end
        end
    end
    if it.kind == "sky" then
        s.sky_now, s.sky_look = degrees(it.value), LOOKS[it.look] or "Not there now"
        s.sky_icon = SKIES[it.look] or ""
        sky_look = it.look
        show_scene()
        local rows = {}
        for i, d in ipairs(it.days or {}) do
            local y, m, dd = (d.at or ""):match("^(%d+)-(%d+)-(%d+)")
            local z = y and days_of(tonumber(y), tonumber(m), tonumber(dd))
            local temps = degrees(d.hi) .. " / " .. degrees(d.lo)
            local line = temps
            if d.rain and d.rain >= 30 then line = line .. " \u{b7} rain " .. d.rain .. "%" end
            if i == 1 then
                s.sky_today = "High " .. degrees(d.hi) .. "  Low " .. degrees(d.lo)
            elseif i <= 5 then
                rows[#rows + 1] = { id = tostring(i), day = z and weekday(z) or "", temps = temps, line = line,
                                    icon = SKIES[d.look] or "" }
            end
        end
        s.days:set(rows)
    elseif it.kind == "player" then
        local line = it.on and (it.title or "Playing") or (it.there and "Quiet" or "Not there now")
        if #it.group > 1 then line = line .. " \u{b7} with " .. (#it.group - 1) .. " more" end
        s.players:put({ id = it.id, name = names[it.id] or it.name, line = line,
                        volume = it.volume and it.volume .. "%" or "" })
        if s.room_k == "" or (it.on and not chosen and not items[s.room_k].on) then s.room_k = it.id end
        if s.room_k == it.id then
            show_room()
            show_cover()
        end
    end
end

-- A lost link: no old value stays on the glass as if it were now.
local function forget()
    lights.forget()
    for id, it in pairs(items) do
        if it.kind ~= "lamp" then heard({ id = id, kind = it.kind, name = it.name, picks = it.kind == "player" and {} or nil,
                group = it.kind == "player" and { id } or nil }) end
    end
    s.sky_today = ""
end

-- -- the places -----------------------------------------------------------------

LEAN = 8                      -- over and under the words of an open part
local BAR, STRIP = 40, 40             -- the bar at the head, 80 pixels for a finger at text size 2
GAP = 8
PAD, KEY, ROW = 8, 40, 36             -- a card's margin, a finger's key and row
NAV, EDGE, KEYS = 40, 8, 0                   -- the bar with its air, the page's own margin, and round keys on no card

-- A wall's screen has room round its parts, a small one none to give.
local function airy(w, h)
    LARGE = not ui.sys.desk and math.min(w, h) >= 700
    local much = math.min(w, h) // FS >= 340
    GAP, PAD = much and 12 or 8, much and 16 or 8
    local two = ui.sys.desk and FS == 1     -- a finger's size there is twice, the text is not
    BAR, KEY, ROW = two and 56 or 40, two and 72 or 40, two and 70 or 36
    local own = LOOK.home
    OPEN = much and 10 or 8           -- so that its words stand over the plates' edge
    EDGE, GAP, PAD = much and own.edge or GAP, much and own.gap or GAP, much and own.pad or PAD
    KEYS = much and own.keys or 0
    NAV = BAR + (much and 10 or 0)
    STEP, UPRIGHT = two and 2 or 1, h > w
    EDGE, GAP, PAD, OPEN, KEYS, LEAN = EDGE * STEP, GAP * STEP, PAD * STEP, OPEN * STEP, KEYS * STEP, 8 * STEP
end

-- All spacing here is in pixels at 1x. The toolkit's is on a desk two pixels a step, whatever the
-- text size.
STEP = 1
LARGE = false                       -- a ten-inch panel's glass, read from standing
for _, kind in ipairs({ "split", "grid", "group", "row", "panes" }) do
    local made = ui[kind]
    ui[kind] = function(...)
        for i = 1, select("#", ...) do
            local p = select(i, ...)
            if type(p) == "table" then
                p.gap, p.pad = p.gap and -(-p.gap // STEP), p.pad and -(-p.pad // STEP)
            end
        end
        return made(...)
    end
end

FS = 1                              -- what a pixel at 1x is on the glass: the text size
local ui_layout = _layout
local was, sized = nil, false       -- the surface as last told, and whether the pages shown are of another
function _layout(w, h, fs)
    local now = w .. "x" .. h .. "x" .. (fs or 1)
    if was and was ~= now then
        if not sized then ui.post("sized") end
        sized = true
    end
    was = now
    FS = fs or 1
    airy(w, h)
    ui_layout(w, h, fs)
end

-- The room a place's parts have, in pixels at 1x, `taken` kept for the rest.
local function room_of(taken)
    local _, _, w, h = content_rect()
    return w // FS - 2 * GAP, h // FS - taken - 3 * GAP
end

-- The least a part's cell is, in pixels at 1x.
local function least_of(id)
    local part = PARTS[id]
    local least = type(part.least) == "function" and part.least(have) or part.least
    local round = part.open and OPEN or part.card and PAD or part.cards and 0 or KEYS
    local key = not (part.open or part.card or part.cards)
    return least[1] + 2 * round, (key and KEY * 4 // 5 or least[2]) + 2 * (part.open and LEAN or round)
end

local function way()
    local _, _, w, h = content_rect()
    return h > w and "up" or "side"
end

-- Home's tree in w x h: what this home has something for, and as many parts, in reading order, as
-- have room; what is over, House shows.
local function first_tree()
    local tree, own = tree_copy(FIRST[way()]), LOOK.home.shares or {}       -- a look's own shares of its height
    for i = 3, #tree do tree[2][i - 2] = own[tree[i]] or tree[2][i - 2] end
    return tree
end
local function home_tree(w, h)
    local tree = tree_map(TREES[way()] or first_tree(), function(id) return PARTS[id].fits(have) and id or nil end)
    local over = {}
    while tree do
        local ids = tree_ids(tree)
        local lw, lh = tree_least(tree, least_of, GAP)
        if #ids == 1 or lw <= w and lh <= h then break end
        table.insert(over, 1, ids[#ids])
        tree = tree_remove(tree, ids[#ids])
    end
    return tree, over
end

local function home_room()
    local _, _, w, h = content_rect()
    return w // FS - 2 * EDGE, h // FS - NAV - EDGE
end

local function house_parts()
    local out, seen = {}, {}
    local _, over = home_tree(home_room())
    for _, list in ipairs({ HOUSE, over }) do
        for _, id in ipairs(list) do
            if PARTS[id].fits(have) and not seen[id] then seen[id], out[#out + 1] = true, id end
        end
    end
    return out
end

local function watch(place)
    if not src then return end
    local ids, seen = { table.unpack(have.warns) }, {}      -- these on every place
    for _, id in ipairs(ids) do seen[id] = true end
    for _, p in ipairs(place == "house" and house_parts() or tree_ids(home_tree(home_room()))) do
        for _, id in ipairs(PARTS[p].needs(have)) do
            if not seen[id] then
                seen[id] = true
                ids[#ids + 1] = id
            end
        end
    end
    src:watch(ids)
end

-- Part `id` in its cell, w x h pixels at 1x.
local function part_cell(id, w, h)
    local part = PARTS[id]
    if part.cards then
        part.build(w, h, have)
    elseif part.open then
        ui.group("", { look = "open", size = "large", pad = LEAN }, function()
            ui.split({ dir = "row", sizes = { math.max(0, OPEN - LEAN), "1*" }, gap = 0, pad = 0 }, function()
                ui.label("")
                ui.group("", { align = part.high and have.scene and "start" or "center" }, function()
                    part.build(w - 2 * OPEN, h - 2 * LEAN, have)
                end)
            end)
        end)
    else
        local p = part.card and PAD or KEYS
        ui.group("", { look = part.card and "card" or nil, size = "large", pad = p, align = "center" }, function()
            part.build(w - 2 * p, h - 2 * p, have)
        end)
    end
end

-- House: what plays and what else is no list keeps its place, in reach, and the
-- lists scroll as one page, each shown to its last row: under it, or on a wide
-- screen beside it. Where they would take the lists' room, those that a list's
-- row can say (`row`) are a last list there.
local function house(taken)
    local w, h = room_of(taken)
    local stay, lists = {}, {}
    for _, id in ipairs(house_parts()) do
        local to = PARTS[id].list and lists or stay
        to[#to + 1] = id
    end
    if #stay + #lists == 0 then
        return ui.empty("Nothing here yet", { icon = "home", lines = { "Your speakers and the next days stand here." } })
    end
    local wide = #lists > 0 and w >= 460 and w > h
    local cw = (wide and (w - GAP) // 2 or w) - GAP
    local high, more = 0, {}
    for _, id in ipairs(stay) do
        local _, least = least_of(id)
        high = high + least + GAP
    end
    if #lists > 0 and high > (wide and h or h * 3 // 5) then
        local kept = {}
        for _, id in ipairs(stay) do
            local to = PARTS[id].row and more or kept
            to[#to + 1] = id
        end
        stay = kept
    end
    local function page()
        ui.scroll("lists", function()
            for i, id in ipairs(lists) do
                if i > 1 then ui.row("air" .. i, { pad = 4 }, function() ui.label("", { face = "caption" }) end) end
                ui.group("", { size = "large", pad = 4 }, function() ui.label(PARTS[id].name, { face = "caption", tag = true, tone = "dim" }) end)
                ui.group("", { look = "card", size = "large" }, function() PARTS[id].build(cw, h, have) end)
            end
            if #more == 0 then return end
            ui.row("air0", { pad = 4 }, function() ui.label("", { face = "caption" }) end)
            ui.group("", { look = "card", size = "large" }, function() for _, id in ipairs(more) do PARTS[id].row() end end)
        end)
    end
    if #stay == 0 then return page() end
    local room = ((wide or #lists == 0) and h or h * 3 // 5) // #stay - GAP
    local sizes = {}
    for i, id in ipairs(stay) do
        local _, least = least_of(id)
        sizes[i] = (wide or #lists == 0) and "1*" or math.min(math.max(least, (PARTS[id].tall or 130) + 3 * (KEY - 40)), room)
    end
    if not wide and #lists > 0 then sizes[#sizes + 1] = "1*" end
    local function kept()
        for i, id in ipairs(stay) do part_cell(id, cw, sizes[i] == "1*" and room or sizes[i]) end
    end
    if not wide then
        return ui.split({ dir = "col", sizes = sizes, gap = GAP, pad = 1 }, function()
            kept()
            if #lists > 0 then page() end
        end)
    end
    ui.split({ dir = "row", sizes = { "1*", "1*" }, gap = GAP, pad = 1 }, function()
        ui.split({ dir = "col", sizes = sizes, gap = GAP, pad = 0 }, kept)
        page()
    end)
end

-- A row of large buttons, or `rows` of them.
local function keys(cols, body, rows)
    ui.group("", { size = "large" }, function()
        ui.grid({ cols = cols, rows = rows or 1, gap = rows and GAP or 4 }, body)
    end)
end

-- The bar at every place's head: the place at each side, which of the three this one is, and the
-- way to what is set.
local ROAD = { "apps", "home", "house" }
local function bar(here)
    local at = here == "apps" and 1 or here == "home" and 2 or 3
    local function key(id, props)
        props.kind = "bar"
        ui.group("", { size = "large", pad = 0 }, function()
            ui.grid({ cols = 1, rows = 1, gap = 1 }, function() if id then ui.button(id, props) end end)
        end)
    end
    ui.split({ dir = "row", sizes = { 88, "1*", 88, BAR }, gap = 0, pad = 4, align = "center" }, function()
        key(at > 1 and "to_" .. ROAD[at - 1], { icon = "back" })
        ui.group("", { size = "large", pad = 0 }, function()
            if LOOK.home.here == "name" then    -- a look says how: the place's name, or a dot each
                ui.split({ dir = "row", sizes = { "1*" }, gap = 0, pad = 0 }, function()
                    ui.label(({ "Apps", "Home", "House" })[at], { face = "caption", tag = true, align = "center", tone = "value" })
                end)
                return
            end
            ui.split({ dir = "row", sizes = { "1*", 16, 16, 16, "1*" }, gap = 0, pad = 0 }, function()
                ui.label("", { face = "caption", tag = true })
                for i = 1, 3 do ui.label("\u{2022}", { align = "center", tone = i ~= at and "dim" or nil }) end
                ui.label("", { face = "caption", tag = true })
            end)
        end)
        key(at < 3 and "to_" .. ROAD[at + 1], { icon = "forward", look = "trail" })
        key("more", { alone = true })
    end)
end

-- What stands over a place: a lost link, a running timer.
local function strip()
    ui.group("", { look = "card", size = "large", pad = 4, align = "center" }, function()
        ui.row("warned", { shown = "warned" }, function() ui.label("{warned}", { tone = "danger", icon = "warn" }) end)
        ui.row("lost", { shown = "link!=ok && !warned" }, function()
            ui.label("{link|map LINKS}", { tone = "danger", icon = "wifi_off" })
        end)
        ui.row("word", { shown = "word && link=ok && !warned" }, function() ui.label("{word}", { icon = "warn" }) end)
        ui.row("timer", { shown = "timing && link=ok && !word && !warned", gap = 8 }, function()
            ui.label("{timer}  {timer_for}", { icon = "timer", tone = "value" })
            ui.button("timer_stop")
        end)
    end)
end

-- A place: its body, told what the page keeps for the rest, and its bar, under the strip while there is one.
local function framed(here, body)
    local function place(sizes, taken)
        ui.split({ dir = "col", sizes = { NAV, "1*" }, gap = 0, pad = 0 }, function()    -- the bar where Home has it
            bar(here)
            ui.split({ dir = "col", sizes = sizes, gap = GAP, pad = GAP }, function()
                if #sizes > 1 then strip() end
                body(taken)
            end)
        end)
    end
    ui.switch("over", {
        no = function() place({ "1*" }, BAR) end,
        yes = function() place({ STRIP, "1*" }, BAR + STRIP + GAP) end,
    })
end

-- Whether all that stands in `node` stands on the page itself, on no card.
local function open_all(node)
    if type(node) == "string" then return PARTS[node].open end
    for i = 3, #node do
        if not open_all(node[i]) then return false end
    end
    return true
end

-- The pixels at 1x right of the words of `node`, all of it open, in w x h: the least over its parts.
local function room_right(node, w, h)
    if type(node) == "string" then return w - OPEN - PARTS[node].reach(w - 2 * OPEN, h - 2 * LEAN, have) end
    local sizes, room = tree_sizes(node, node[1] == "row" and w or h, least_of, 0), w
    for i, v in ipairs(sizes) do
        if node[1] == "col" then room = math.min(room, room_right(node[i + 2], w, v))
        elseif i == #sizes then room = room_right(node[i + 2], v, h) end
    end
    return room
end

-- `node` in w x h pixels at 1x: a split of its nodes, `sizes` theirs, or a part.
local function stand(node, w, h, gap, pad, sizes)
    if type(node) == "string" then return part_cell(node, w, h) end
    local row, spec = node[1] == "row", {}
    sizes = sizes or tree_sizes(node, row and w or h, least_of, gap)
    for i, v in ipairs(sizes) do spec[i] = i < #sizes and v or "1*" end
    ui.split({ dir = node[1], sizes = spec, gap = gap, pad = pad or 0 }, function()
        for i, v in ipairs(sizes) do stand(node[i + 2], row and v or w, row and h or v, gap) end
    end)
end

-- Home's rows in two: `head`, all that stands on the page itself, and `rest`, the cards under it;
-- how high the head is, the page whole where nothing is under it.
local function home_plan()
    local _, _, pw, ph = content_rect()
    local tree = home_tree(home_room())
    if not tree or tree[1] ~= "col" then tree = { "col", { 1 }, tree or "clock" } end
    local _, rh = home_room()
    local sizes, head, rest, up = tree_sizes(tree, rh, least_of, GAP), { "col", {} }, { "col", {} }, 0
    for i, v in ipairs(sizes) do
        local to = #rest == 2 and open_all(tree[i + 2]) and head or rest
        to[#to + 1], to[2][#to[2] + 1] = tree[i + 2], v
        if to == head then up = up + v + GAP end
    end
    return pw // FS, ph // FS, head, rest, #rest == 2 and ph // FS or NAV + up
end

-- Home: the bar and what stands on the page itself on the look's scene, the rest under it.
local function home_body(taken)
    local _, _, pw, ph = content_rect()
    local w, h, head, rest, tall = home_plan()
    local rw = home_room()
    if head_w ~= pw or head_h ~= tall * FS then
        head_w, head_h = pw, tall * FS      -- the beat draws it
    end
    if scene and #head > 2 then
        clear = { left = tall >= 230, right = room_right(head, w, tall - NAV) >= scene:keeps(tall) }
    end
    local function top()
        ui.group("", { look = "open", image = "scene", pad = 0 }, function()
            local parts = { NAV }
            if taken then parts[2] = STRIP end
            if #head > 2 then parts[#parts + 1] = "1*" end
            ui.split({ dir = "col", sizes = parts, gap = 0, pad = 0 }, function()
                bar("home")
                if taken then               -- in from the glass's edges, as what stands on the scene is
                    ui.split({ dir = "row", sizes = { OPEN, "1*", OPEN }, gap = 0, pad = 0 }, function()
                        ui.label("")
                        strip()
                        ui.label("")
                    end)
                end
                if #head > 2 then stand(#head > 3 and head or head[3], w, tall - NAV - (taken and STRIP or 0), 0) end
            end)
        end)
    end
    if #rest == 2 then
        return ui.split({ dir = "col", sizes = { "1*" }, gap = 0, pad = 0 }, top)
    end
    if #head == 2 and taken then tall = tall + STRIP end
    ui.split({ dir = "col", sizes = { tall, "1*" }, gap = 0, pad = 0 }, function()
        top()
        stand(#rest > 3 and rest or rest[3], rw, h - tall - 2 * EDGE, GAP, EDGE)
    end)
end
local function home_page()
    ui.switch("over", { no = function() home_body(false) end, yes = function() home_body(true) end })
end

-- -- going round ----------------------------------------------------------------

local here = "start"
local restyled = false              -- the pages under this one are in another look
local alone = false                 -- nothing is open over the page under them all
local over = 0                      -- 1 while a page is open over the place
local open_page = nil               -- which, where it is built by the room it has
local tree = nil                    -- Home's, while it is arranged

-- The place shown, whether a page is open over it, and what asking has come to.
function where_now() return ("%s %d %s"):format(here, over, s.said) end

local calm = 0                      -- the beats Home has shown with nobody touching it
local function touched()
    calm = 0
    ui.cancel("rest")
    if over == 0 and here ~= "home" and here ~= "start" then ui.after(IDLE, "rest") end
end

-- A page over the place shown, and back from it.
local function open(page)
    over, open_page, s.roam = 1, page, false
    ui.push(page)
end
local function shut() ui.pop() end

local function go(page)
    if here == page then return end
    if here ~= "start" then ui.pop() end
    here, s.roam = page, true
    ui.push(page)
    if page == "home" or page == "house" then watch(page) end
    if page == "apps" then show_shelf() end
    touched()
end

-- The pages shown, built again for the surface they stand on now: the window made larger, or the
-- glass turned. What was being arranged is kept, and Home shows it.
local function fit_again()
    sized = false
    if here == "start" then return end
    if over == 0 then
        local place = here
        ui.pop()
        here = "start"
        return go(place)
    end
    restyled = true                 -- the place under it, once this one is shut
    if tree then return shut() end
    if open_page then
        ui.pop()
        ui.push(open_page)
    end
end

-- The page is built for the size it has once that stands still, or on the beat while it doesn't.
ui.hook("sized", function() ui.after(60, "sized_still") end)
ui.hook("sized_still", function() if sized then fit_again() end end)

local function beside(d)
    for i, p in ipairs(ROAD) do
        if p == here and ROAD[i + d] then return go(ROAD[i + d]) end
    end
end

-- a place on top, and a page over one: pushed, or come back to, by the console's Back too
ui.hook("place_shown", function()
    alone, over, s.roam = false, 0, true
    if tree or restyled then ui.after(1, "arranged_out") end
    touched()
end)
ui.hook("page_shown", function()
    alone, over, s.roam = false, 1, false
    touched()
end)
-- The page under them all, which nobody sees: Back from Apps or House comes to it on the way
-- home, and from Home or the first setup on the way out.
ui.hook("start_shown", function()
    alone = true
    ui.after(1, "way_out")
end)
ui.hook("way_out", function()
    if not alone then return end
    if here == "start" or here == "home" then return quit() end
    here = "start"
    go("home")
end)
ui.page("start", function() ui.label("") end, { title = "Moy Home", shown = "start_shown" })
ui.hook("rest", function() go("home") end)
ui.action("right", "The place to the right", function() beside(1) end,
          { keys = { "role:swipe_left" }, hint = "", when = "roam", off = "hide" })
ui.action("left", "The place to the left", function() beside(-1) end,
          { keys = { "role:swipe_right" }, hint = "", when = "roam", off = "hide" })
ui.action("to_apps", "Apps", function() go("apps") end)
ui.action("to_home", "Home", function() go("home") end)
ui.action("to_house", "House", function() go("house") end)
ui.action("to_music", "Music", function() go("house") end)
ui.action("open_app", "Open", function(id) open_app(id) end, { takes = "arg" })

-- -- lights ---------------------------------------------------------------------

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
        open("room")
    end)
end
ui.action("room_shut", "Close", function() shut() end)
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
local sliding
local function slid(set)
    touched()
    sliding = set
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
        slid(function(sent) lights.room_level(have.rooms[i], v, sent) end)
    end)
end
for k = 1, LAMPS do
    ui.hook("blev_moved" .. k, function()
        local v = s["blev" .. k]
        slid(function(sent) lights.level({ have.rooms[the_room].lamps[k] }, v, sent) end)
    end)
end
ui.hook("word_gone", function() s.word = "" end)
local function unheard(ids)                 -- the home did not do it
    lights.undo(ids)
    s.word = "The light didn't answer"
    ui.cancel("word_gone")
    ui.after(4000, "word_gone")
end

-- A room: how bright it is, its lamps one by one, and their white.
ui.page("room", function()
    local room = have.rooms[the_room]
    if not room then return ui.label("") end
    local _, _, w, h = content_rect()
    local whites = false
    for _, id in ipairs(room.lamps) do whites = whites or lights.at[id] and lights.at[id].lo end
    local side = w > h
    local function head()
        ui.group("", { look = "card", size = "large", pad = PAD, align = "center" }, function()
            ui.split({ dir = "row", sizes = { "1*", 110 * STEP }, gap = GAP, pad = 4 }, function()
                ui.split({ dir = "col", sizes = { "1*", KEY }, gap = 4, pad = 0 }, function()
                    ui.group("", { align = "center" }, function()
                        ui.label("{the_room}", { face = "title" })
                        ui.label("{the_level}", { face = "display", scale = display_scale(180 * STEP, 60 * STEP, 40, 6) })
                    end)
                    ui.group("", { align = "center" }, function()
                        ui.slider("lev" .. the_room, { label = "", look = "seek", lo = 0, hi = 100, on = "lev_moved" .. the_room })
                    end)
                end)
                light_key("l" .. the_room, "room_light", the_room, "{l" .. the_room .. "_is=on?All off:On}")
            end)
        end)
    end
    local n = math.min(#room.lamps, LAMPS)
    local function row(k)
        light_row("b" .. k, "lamp", k, "blev" .. k, "blev_moved" .. k, function()
            ui.label(lamp_name(names[room.lamps[k]], room.name), { face = "ui", icon = "bulb" })
        end)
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
            ui.grid({ cols = 3, rows = 1, gap = GAP }, function()
                for _, x in ipairs({ { "warm", "Warm" }, { "mid", "Neutral" }, { "cool", "Cool" } }) do
                    ui.button("white_is", { arg = x[1], label = x[2], marked = "white=" .. x[1] })
                end
            end)
        end)
    end
    local sizes = { "1*" }
    if whites then sizes[#sizes + 1] = KEY end
    sizes[#sizes + 1] = BAR
    local tall = 120 * STEP
    if not side then table.insert(sizes, 1, tall) end
    local low = BAR + (whites and KEY + GAP or 0) + (side and 0 or tall + GAP) + 3 * GAP
    local function rest()
        lamps(h // FS - low)
        if whites then white() end
        keys(1, function() ui.button("room_shut") end)
    end
    if side then
        return ui.split({ dir = "row", sizes = { "1*", "1*" }, gap = GAP, pad = GAP }, function()
            ui.split({ dir = "col", sizes = { math.min(tall * 3 // 2, h // FS - 3 * GAP), "1*" }, gap = GAP, pad = 0 }, function()
                head()
                ui.label("")
            end)
            ui.split({ dir = "col", sizes = sizes, gap = GAP, pad = 0 }, rest)
        end)
    end
    ui.split({ dir = "col", sizes = sizes, gap = GAP, pad = GAP }, function()
        head()
        rest()
    end)
end, { title = "{the_room}", shown = "page_shown" })

-- -- music ----------------------------------------------------------------------

local function act(verb, v)
    touched()
    if src and s.room_k ~= "" then src:act(s.room_k, verb, v) end
end
ui.action("play", "Play", function() act("play") end, { icon = "play" })
ui.action("next", "Next", function() act("next") end, { icon = "next" })
ui.action("prev", "Back a song", function() act("prev") end, { icon = "prev" })
ui.hook("set_volume", function()
    touched()
    ui.cancel("send_volume")
    ui.after(150, "send_volume")
end)
ui.hook("send_volume", function() act("volume", s.volume) end)
ui.action("room_is", "Choose", function(row)
    s.room_k, chosen = row.id, true
    show_room()
    show_cover()
    touched()
end, { takes = "row" })
ui.action("pick", "Play it", function(row) act("pick", row.name) end, { takes = "row" })

-- -- asking ---------------------------------------------------------------------

-- An answer in steps ("1. ..." lines) is a recipe: a page of its own, a step
-- at a time, what it needs ("- ..." lines before the first) under them.
local recipe = {}
local function steps_of(text)
    local out, needs = {}, {}
    for line in (text .. "\n"):gmatch("(.-)\n") do
        local step, need = line:match("^%s*%d+[.)]%s*(.+)"), line:match("^%s*[-*]%s+(.+)")
        if step then
            out[#out + 1] = step
        elseif need and #out == 0 then
            needs[#needs + 1] = need
        end
    end
    return out, table.concat(needs, " \u{b7} ")
end

-- How tall `text` stands at display scale `n`, its words wrapped at w pixels: a letter is about 8
-- pixels a scale, a line 20.
local function tall_at(text, n, w)
    local most, rows, at = math.max(1, w // (8 * n)), 1, 0
    for word in text:gmatch("[^ ]+") do
        local long = select(2, word:gsub("[^\x80-\xbf]", ""))
        if at > 0 and at + 1 + long > most then rows, at = rows + 1, 0 end
        at = at + long + (at > 0 and 1 or 0)
    end
    return rows * 20 * n
end

-- The largest display scale at which `text` fits w x h pixels.
local function fitting(text, w, h)
    for n = 8, 3, -1 do
        if tall_at(text, n, w) <= h then return n end
    end
    return 2
end

-- A number stays on its unit's line.
local function kept(text) return (text:gsub("(%d) (%a)", "%1\u{a0}%2")) end

-- A recipe's gaps and its card's own margin, small on a low screen.
local function airs()
    local _, _, w, h = content_rect()
    if h < w then return math.min(GAP, 12 * STEP), math.min(GAP, 12 * STEP) end
    return GAP, math.min(2 * GAP, 24 * STEP)
end

-- One size for all its steps, at which each has room over what it needs, that smaller, and a timer.
local function recipe_sizes()
    local _, _, w, h = content_rect()
    local gap, pad = airs()
    s.low = h < w
    w = w - 2 * (gap + pad + 12 * STEP) * FS
    h = h - (KEY + 3 * gap + 2 * pad + 86 * STEP) * FS          -- its keys, two headings and the air between
    local clock = false
    for _, step in ipairs(recipe) do clock = clock or not s.low and step:find("%d minute") ~= nil end
    local function fits(n, needs)
        local room = h - (clock and 20 * n or 0) - (s.needs == "" and 0 or tall_at(s.needs, needs, w))
        for _, step in ipairs(recipe) do
            if tall_at(kept(step), n, w) > room then return false end
        end
        return true
    end
    s.step_size, s.needs_size = 3, 2
    for n = 6, 4, -1 do
        for needs = 3, 2, -1 do
            if fits(n, needs) then
                s.step_size, s.needs_size = n, needs
                return
            end
        end
    end
end

local function show_step(n)
    s.step_no, s.first_step, s.last_step = n, n == 1, n == #recipe
    s.step = kept(recipe[n])
    s.step_min = tonumber(recipe[n]:match("(%d+) minute")) or 0
end

local asking, waited = 0, 0         -- which question is out, and since when
local function answered(text)
    if not text then
        s.step_size = 2 * FS
        s.said, s.answer = "told", "No answer: the connection to your home was lost."
        return
    end
    local steps, needs = steps_of(text)
    if #steps < 2 then
        local _, _, w, h = content_rect()
        s.step_size = math.min(3 * FS, fitting(text, w - 6 * GAP * FS, h - 200 * FS))
        s.said, s.answer = "told", text
        return
    end
    recipe = steps
    s.dish, s.needs, s.steps, s.said = text:match("^(.-)\n") or "", kept(needs), #recipe, "ask"
    shut()
    recipe_sizes()
    show_step(1)
    open("recipe")
end

-- The words of a wait `gone` seconds long, one of its dots standing up in turn.
function thinking(gone)
    local dots = {}
    for i = 1, 3 do dots[i] = gone % 3 == i - 1 and "\u{b7}" or "." end
    return (gone < 8 and "Thinking" or "Still thinking") .. table.concat(dots)
end

local function put_question(q, lang)
    asking, waited = asking + 1, moybyte.clock()
    local mine = asking
    s.asked, s.question, s.waiting, s.said = q, "", thinking(0), "wait"
    ui.focus("ask_close")               -- the keyboard away, the answer takes its room
    src:say(q, function(text)
        if mine == asking and s.said == "wait" then answered(text) end
    end, lang)
end

ui.action("ask", "Ask helper", function()
    s.question, s.asked, s.answer, s.said = "", "", "", "ask"
    open("ask")
    -- the keyboard at once where the examples have room over it
    if select(4, content_rect()) // FS >= 340 * STEP then ui.focus("question") end
end, { icon = "spark" })
ui.action("ask_close", "Close", function()
    asking = asking + 1
    shut()
end)
ui.action("ask_go", "Ask", function()
    if s.question ~= "" then put_question(s.question) end
end, { icon = "enter", when = "said!=wait", off = "grey" })
ui.action("ask_try", "Ask this", function(i)
    local try, lang = src:examples()
    put_question(try[i], lang)
end, { takes = "arg" })
ui.action("step_next", "Next", function() show_step(s.step_no + 1) end, { icon = "next", when = "!last_step", off = "grey" })
ui.action("step_prev", "Back", function() show_step(s.step_no - 1) end, { icon = "prev", when = "!first_step", off = "grey" })
ui.action("recipe_done", "Close", function() shut() end)

-- Asking: the words at the head, and under them, in one place, what to try,
-- the waiting and the answer.
local function asked_page(sizes, body, low)
    table.insert(sizes, 1, KEY + 20)
    table.insert(sizes, low and 2 or #sizes + 1, BAR)       -- on a low screen the keyboard is over the foot
    local function both()
        keys(2, function()
            ui.button("ask_close")
            ui.button("ask_go", { kind = "primary" })
        end)
    end
    ui.split({ dir = "col", sizes = sizes, gap = GAP, pad = GAP }, function()
        ui.group("", { look = "card", size = "large", pad = 4, align = "center" }, function()
            ui.field("question", { label = "", max = 160, hint = "Ask your home something", edit = "open", on = "ask_go" })
        end)
        if low then both() end
        body()
        if not low then both() end
    end)
end

local function told(body)
    return function()
        asked_page({ "1*" }, function()
            ui.group("", { look = "card", size = "large", pad = 2 * GAP, gap = 8, align = "center" }, function()
                ui.label("{asked}", { align = "center", tone = "dim" })
                body()
            end)
        end)
    end
end

ui.page("ask", function()
    local _, _, w, h = content_rect()
    local across, tall = w // FS >= 640, h // FS >= 300 and 56 or 40
    local try = src and src:examples() or { "" }
    local n = #try
    ui.switch("said", {
        ask = function()
            asked_page({ across and tall or (tall + GAP) * n - GAP, "1*" }, function()
                keys(across and n or 1, function()
                    for i, q in ipairs(try) do ui.button("ask_try", { arg = i, label = q }) end
                end, across and 1 or n)
                ui.group("", function() ui.label("") end)
            end, h // FS < 340 * STEP)
        end,
        wait = told(function()
            ui.label("{waiting}", { face = "display", scale = 2 * FS, align = "center", tone = "value" })
        end),
        told = told(function()
            ui.label("{answer}", { face = "display", scale = "{step_size}", wrap = "word", lines = 8, align = "center" })
        end),
    })
end, { title = "Ask", shown = "page_shown" })
ui.page("recipe", function()
    local function heading(shown)       -- a title is small on a desk, whose words are seldom read from afar
        return { face = STEP == 2 and "display" or "title", scale = STEP == 2 and 2 or nil, tone = "value", tag = true, shown = shown }
    end
    local gap, pad = airs()
    ui.split({ dir = "col", sizes = { "1*", KEY }, gap = gap, pad = gap }, function()
        ui.group("", { look = "card", size = "large", pad = pad, gap = 8, align = "center" }, function()
            ui.label("Step {step_no} of {steps}", heading())
            ui.label("{step}", { face = "display", scale = "{step_size}", wrap = "word", lines = 8 })
            ui.label("{timer}", { face = "display", icon = "timer", scale = "{step_size}", tone = "value", shown = "timing" })
            ui.label("You need", heading("needed"))
            ui.label("{needs}", { face = "display", scale = "{needs_size}", wrap = "word", lines = 5, tone = "dim",
                                  shown = "needed" })
        end)
        keys(4, function()
            ui.button("recipe_done")
            ui.button("timer_start", { label = "{step_min} min", icon = "timer", kind = "tonal" })
            ui.button("step_prev")
            ui.button("step_next", { kind = "primary" })
        end)
    end)
end, { title = "{dish}", shown = "page_shown" })

-- -- a timer --------------------------------------------------------------------

local ends = 0
ui.action("timer_start", "Start a timer", function()
    ends = moybyte.clock() + s.step_min * 60
    s.timer_for, s.timing = s.dish, true
end, { when = "step_min && !timing", off = "hide" })
ui.action("timer_stop", "Stop", function() s.timing = false end)

-- -- arranging ------------------------------------------------------------------
--
-- Home as it is, its parts still: a press takes hold of a cell, a drag between two makes one larger
-- and the other smaller, down to what each needs. A cell is cut in two, beside or under, with a part
-- chosen for the new half; its part goes, or another comes in its place.

local back, cells, cuts = {}, {}, {}                -- the trees it was, each pane's part, each divider's sizes
local MOST = 12                                     -- the parts on one page
local how = "row"                                   -- what the part chosen in the list is for

-- The page's keys: a row of six where it is wide, else a row at its head and one at its foot.
local CUT = 12                                      -- between two cells: a divider a finger takes
local function arrange_room()
    local _, _, w, h = content_rect()
    w, h = w // FS, h // FS
    CUT = math.min(12 * STEP, GAP)
    return w - 2 * CUT, h - (h > w and 2 or 1) * (BAR + CUT) - 2 * CUT, h > w
end
local function fits_in(t)
    local lw, lh = tree_least(t, least_of, GAP)
    local w, h = home_room()
    if lw > w or lh > h then return false end
    lw, lh = tree_least(t, least_of, CUT)
    w, h = arrange_room()
    return lw <= w and lh <= h
end

-- The page again, for the tree as it is now.
local function arrange_again()
    prefs.set("tree_" .. way(), tree)
    TREES[way()] = tree
    s.undone = #back > 0
    for i = 1, CUTS do s["cut" .. i] = nil end      -- the page starts at the tree's sizes
    ui.pop()
    ui.push("arrange")
end
local function now_is(t)
    back[#back + 1] = tree
    if #back > 40 then table.remove(back, 1) end
    tree = t
    arrange_again()
end

-- A divider let go: the split it is in takes the sizes it left.
local function cut_moved()
    local moved = false
    local function read_cut(node)
        if type(node) == "string" then return node end
        local out = { node[1], {} }
        for i = 3, #node do out[i], out[2][i - 2] = read_cut(node[i]), node[2][i - 2] end
        local c = cuts[node]
        if not c then return node end       -- the page is still to be built
        for i, k in ipairs(c.at) do
            local v = s["cut" .. k]
            if v and v ~= c.sizes[i] * FS then moved, c.moved = true, true end
        end
        if c.moved then
            local left = c.room
            for i, k in ipairs(c.at) do
                out[2][i] = (s["cut" .. k] or c.sizes[i] * FS) / FS
                left = left - out[2][i]
            end
            out[2][#out[2]] = math.max(1, left)
        end
        return out
    end
    local t = read_cut(tree)
    if moved then now_is(t) end
end

ui.action("arrange", "Arrange", function()
    tree, back, s.undone = home_tree(home_room()), {}, false
    ui.pop()
    open("arrange")
end, { icon = "layout" })
ui.action("arranged", "Done", function() shut() end, { icon = "check" })
ui.hook("arranged_out", function()     -- Done, or the console's Back: Home as it is now
    if over == 1 or not (tree or restyled) then return end
    tree, restyled = nil, false
    if here ~= "start" then ui.pop() end
    here = "start"
    go("home")
end)
ui.action("arrange_undo", "Undo", function()
    tree = table.remove(back)
    arrange_again()
end, { icon = "undo", when = "undone", off = "grey" })

local function at_cell() return cells[s.at or ""] or tree_ids(tree)[1] end
local function with(id, new)
    if how == "swap" then return tree_swap(tree, id, new) end
    return tree_split(tree, id, how, new)
end
local function all_parts()
    local out = {}
    for id in pairs(PARTS) do out[#out + 1] = id end
    for id in pairs(APPS) do out[#out + 1] = "app:" .. id end
    table.sort(out, function(a, b) return PARTS[a].name < PARTS[b].name end)
    return out
end
local function choose_for(what)
    how = what
    local mine, stands, rows, few = at_cell(), {}, {}, false
    for _, id in ipairs(tree_ids(tree)) do stands[id] = true end
    for _, id in ipairs(all_parts()) do
        local part = PARTS[id]
        if part.fits(have) and id ~= mine and (what == "swap" or not stands[id]) then
            if fits_in(with(mine, id)) then
                rows[#rows + 1] = { id = id, name = part.name, icon = part.icon, is = stands[id] and "Changes places" or "" }
            else
                few = true
            end
        end
    end
    s.spare:set(rows)
    s.none = few and "No part fits in this cell" or "Every part is on Home already"
    s.few, s.adding = few and #rows > 0, ({ row = "Beside ", col = "Below ", swap = "Instead of " })[what] .. PARTS[mine].name
end
ui.action("cut_beside", "Beside", function() choose_for("row") end, { icon = "plus" })
ui.action("cut_under", "Below", function() choose_for("col") end, { icon = "plus" })
ui.action("cell_swap", "Swap", function() choose_for("swap") end, { icon = "retry" })
ui.action("cell_away", "Remove", function()
    if #tree_ids(tree) > 1 then now_is(tree_remove(tree, at_cell())) end
end, { icon = "trash" })
ui.action("add_close", "Close", function() s.adding = "" end)
ui.action("add", "Add", function(row)
    s.adding = ""
    if #tree_ids(tree) < MOST or how == "swap" then now_is(with(at_cell(), row.id)) end
end, { takes = "row" })

ui.page("arrange", function()
    local w, h, two = arrange_room()
    cells, cuts = {}, {}
    local npane, ncut = 0, 0
    local function pane(node, pw, ph, props)
        local lw, lh = tree_least(node, least_of, CUT)
        if type(node) == "string" then
            npane = npane + 1
            cells["c" .. npane] = node
            props.min, props.head, props.still = { lw, lh }, false, true
            return ui.pane("c" .. npane, props, function()
                ui.split({ dir = "row", sizes = { "1*" }, gap = 0, pad = 0 }, function() part_cell(node, pw, ph) end)
            end)
        end
        local row = node[1] == "row"
        local c = { sizes = tree_sizes(node, row and pw or ph, least_of, CUT), at = {}, room = (row and pw or ph) - CUT * (#node - 3) }
        cuts[node], props.gap = c, CUT
        for i = 1, #c.sizes - 1 do
            ncut = ncut + 1
            c.at[i] = ncut
        end
        ui.panes(node[1], "s" .. ncut, props, function()
            for i, v in ipairs(c.sizes) do
                pane(node[i + 2], row and v or pw, row and ph or v,
                     c.at[i] and { size = "cut" .. c.at[i], start = v } or { grow = true })
            end
        end)
    end
    local function row(n, body)
        ui.group("", { size = "large", pad = 0 }, function() ui.grid({ cols = n, rows = 1, gap = 6 }, body) end)
    end
    local function key(act, kind)
        ui.button(act, { kind = kind, icon = not two and w < 560 and "" or nil })     -- the words alone where it is narrow
    end
    local function four()
        for _, act in ipairs({ "cut_beside", "cut_under", "cell_swap", "cell_away" }) do key(act) end
    end
    local function done() key("arranged", "primary") end
    ui.split({ dir = "col", sizes = two and { BAR, "1*", BAR } or { "1*", BAR }, gap = CUT, pad = CUT }, function()
        if two then
            ui.split({ dir = "row", sizes = { 104, "1*", 104 }, gap = 6, pad = 0, align = "center" }, function()
                row(1, function() key("arrange_undo") end)
                ui.group("", { size = "large", pad = 0, align = "center" }, function() ui.label("Arrange", { align = "center", tag = true }) end)
                row(1, done)
            end)
        end
        pane(tree, w, h, { focused = "at" })
        if two then return row(4, four) end
        row(6, function()
            key("arrange_undo")
            four()
            done()
        end)
    end)
    ui.dialog("{adding}", { buttons = { "add_close" }, shown = "adding" }, function()
        ui.group("", { size = "large" }, function()
            ui.rows("spare", { empty = "{none}" }, function()
                ui.link("add", { label = "{.name}", icon = "{.icon}", value = "{.is}" })
            end)
        end)
        ui.label("The parts that need more room are left out.", { tone = "dim", wrap = "word", lines = 2, shown = "few" })
    end)
end, { title = "Arrange", shown = "page_shown" })

-- -- a look ---------------------------------------------------------------------
--
-- Both looks as small live pictures of this home, day, night or by the hour, and the page itself
-- in the one that is chosen.

-- Whether the page has a surface of its own (a window on the desk), which a picture that moves
-- draws its place in: on the glass itself, under the bar, the whole page would be drawn for it.
function own_surface() return select(2, content_rect()) == 0 end

-- The console in the look that is kept, by the light that is kept.
local function wear()
    local look = set_theme and look_of(s.worn)
    if not look then return end
    local dark = is_dark()
    if look == LOOK and dark == worn_dark then return end
    if look ~= LOOK then restyled = true end
    LOOK, scene, worn_dark, scene_is = look, look.scenery, dark, ""
    have.look, have.scene = look.home, scene ~= nil
    s.painted = have.scene and own_surface()
    if not scene then s.scene, scene_step = nil, nil end
    local _, _, w, h = content_rect()
    airy(w, h)
    set_theme(s.worn .. ".json", dark and "dark" or "light")
end

-- The Look page's rows in w x h pixels at 1x, and how high its pictures are.
local function looks_rows(w, h)
    local wide = w > h                  -- the light beside Done, where height is dear
    local rows = wide and { BAR, 40 * STEP, "1*", KEY + 18 } or { BAR, 56 * STEP + 8, "1*", KEY + 8, KEY + 8 }
    local tall = h - (#rows + 1) * GAP - (wide and 12 or 24)     -- what the rest leaves the pictures, at most a home's own shape
    for _, r in ipairs(rows) do tall = tall - (r == "1*" and 0 or r) end
    tall = math.min(tall, (w // 2 - GAP) * h // w)
    rows[2] = tall + rows[2]
    return rows, tall
end

-- Home in look `name` as it stands now, drawn small.
local function small_home(name, dark)
    local look, is, was, looked, art_is = look_of(name), LOOK, have, {}, nil
    local _, _, pw, ph = content_rect()
    for k, v in pairs(have) do looked[k] = v end
    looked.look, looked.scene = look.home, look.scenery ~= nil
    LOOK, have = look, looked
    airy(pw, ph)
    local w, h, head, rest, tall = home_plan()
    local _, small = looks_rows(pw // FS, ph // FS)
    local m = Mini(look, dark, w, h, pw // 2 - GAP * FS, small * FS)
    local function line(y) if m.rules then m:box(0, y - 0.4, w, 0.8, 0, "edge") end end
    local function stands(node, x, y, nw, nh, gap)
        if type(node) == "string" then return m:part(node, x, y, nw, nh, s, have) end
        local row = node[1] == "row"
        for i, v in ipairs(tree_sizes(node, row and nw or nh, least_of, gap)) do
            stands(node[i + 2], x, y, row and v or nw, row and nh or v, gap)
            if row then x = x + v + gap else
                y = y + v + gap
                if i < #node - 2 then line(y - gap / 2) end
            end
        end
    end
    if look.scenery and #head > 2 then
        local free = { left = tall >= 230, right = room_right(head, w, tall - NAV) >= look.scenery:keeps(tall) }
        m:lay(look.scenery:at(w * FS, tall * FS, sky_hour(dark), sky_look, dark, free, h * FS))
        m:box(0, tall, w, h - tall, 0, "panel")
    end
    m:say(EDGE + 8, NAV / 2 + 5, 13, 0, "ink", "Apps", "bold")
    m:say(w - EDGE - 8, NAV / 2 + 5, 13, 2, "ink", "House", "bold")
    if look.home.here == "name" then m:say(w / 2, NAV / 2 + 5, 12, 1, "value", "Home", "book") else
        for i = -1, 1 do m:disc(w / 2 + i * 12, NAV / 2, i == 0 and 2.6 or 2, i == 0 and "ink" or "ink_dim") end
    end
    line(NAV)
    if #head > 2 then stands(#head > 3 and head or head[3], 0, NAV, w, tall - NAV, 0) end
    if #rest > 2 then
        line(tall)
        stands(#rest > 3 and rest or rest[3], EDGE, tall + EDGE, w - 2 * EDGE, h - tall - 2 * EDGE, GAP)
    end
    LOOK, have = is, was
    airy(pw, ph)
    return m:bytes()
end

local looking, looks_are = false, ""
local function show_looks()
    local dark = is_dark()
    local is = { tostring(dark), s.time, s.sky_now, s.sky_look, s.sky_today, s.song, s.room, tostring(s.volume) }
    for i = 1, FIGURES do is[#is + 1] = s["t" .. i] .. s["t" .. i .. "_note"] end
    is = table.concat(is, "\n")
    if is == looks_are then return end
    looks_are = is
    for _, l in ipairs(OWN) do
        ui.pictures.put("look:" .. l[1], { data = small_home(l[1], dark) })
        s.looks:update(l[1], { pic = ui.image.own("look:" .. l[1]) })
    end
end
ui.action("dress", "Look", function()
    if over == 1 then ui.pop() end
    open("looks")
end, { icon = "brush" })
ui.hook("looks_shown", function()
    alone, over, s.roam, looking, looks_are = false, 1, false, true, ""
    s.painted = have.scene and own_surface()
    show_looks()
    touched()
end)
ui.action("look_is", "Wear it", function(row)
    s.worn = row.id
    prefs.set("look", row.id)
    wear()
    ui.pop()                            -- this page by the look's own margins
    ui.push("looks")
end, { takes = "row" })
local function lit()
    prefs.set("light", s.light)
    wear()
    show_looks()
end
ui.hook("light_is", lit)
ui.action("light_to", "Light", function(light)
    s.light = light
    lit()
end, { takes = "arg" })
ui.hook("comes_is", function() prefs.set("stays", not s.comes) end)
ui.hook("moving_is", function() prefs.set("still", not s.moving) end)
ui.action("dressed", "Done", function() shut() end, { icon = "check" })
ui.page("looks", function()
    local _, _, w, h = content_rect()
    w, h = w // FS, h // FS
    local wide, rows, tall = w > h, looks_rows(w, h)
    local function light()
        if not wide then
            return keys(3, function()
                for _, l in ipairs({ { "day", "Day", "sun" }, { "night", "Night", "moon" }, { "hour", "By hour", "timer" } }) do
                    ui.button("light_to", { arg = l[1], label = l[2], icon = l[3], marked = "light=" .. l[1] })
                end
            end)
        end
        ui.group("", { size = "large", pad = 0, align = "center" }, function()
            ui.seg("light", { label = "Light", labels = "LIGHT", on = "light_is" })
        end)
    end
    local function done() keys(1, function() ui.button("dressed", { kind = "primary" }) end) end
    ui.split({ dir = "col", sizes = rows, gap = GAP, pad = GAP }, function()
        ui.group("", { size = "large", pad = 4, align = "center" }, function() ui.label("How your home looks", { face = "title", tag = true }) end)
        ui.group("", { size = "large", pad = 0 }, function()
            ui.cards("looks", { current = "worn", cols = 2, h = tall }, function()
                ui.card("look_is", { label = "{.name}", sub = not wide and "{.says}" or nil, image = ".pic", icon = "brush" })
            end)
        end)
        local function moving()
            ui.group("", { size = "large", pad = 0, align = "center" }, function()
                ui.toggle("moving", { label = "Moving picture", on = "moving_is", shown = "painted" })
            end)
        end
        if not wide then
            moving()
            light()
            return done()
        end
        ui.label("")
        ui.split({ dir = "row", sizes = { "1*", "1*", 130 * STEP }, gap = GAP, pad = 0, align = "center" }, function()
            light()
            moving()
            done()
        end)
    end)
end, { title = "Look", shown = "looks_shown" })

-- -- the first setup ------------------------------------------------------------

local function begin(list)
    have = { rooms = {}, lamps = {}, players = {}, warns = {}, known = {}, look = LOOK.home, scene = scene ~= nil, talks = type(prefs.get("talker")) == "string" }
    local shown = {}
    for _, it in ipairs(list) do                    -- as they were kept, by whichever version
        if type(it.id) == "string" and type(it.name) == "string" then
            names[it.id] = it.name
            if not off[it.id] then shown[#shown + 1] = it end
        end
    end
    have.rooms = rooms_of(shown, have.known)
    for _, it in ipairs(shown) do
        if it.kind == "sky" then have.sky = have.sky or it.id
        elseif it.kind == "player" then have.players[#have.players + 1] = it.id
        elseif it.kind == "lamp" then have.lamps[#have.lamps + 1] = it.id
        elseif it.kind == "warns" then
            have.warns[#have.warns + 1] = it.id
            s.warners:put({ id = it.id, name = it.name, word = "" })
        end
    end
    -- every row in its place before the first answer
    for i, room in ipairs(have.rooms) do
        if i <= FIGURES then s["t" .. i .. "_room"], s["t" .. i], s["t" .. i .. "_note"] = room.name, "", "" end
        if room.temp then heard({ id = room.temp, kind = "temp" }) end
        for _, id in ipairs(room.lamps) do heard({ id = id, kind = "lamp" }) end
    end
    for side in pairs(FIRST) do
        local kept = prefs.get("tree_" .. side)
        TREES[side] = tree_ok(kept, function(id) return PARTS[id] ~= nil end) and kept or nil
    end
end

local function keep_things()
    local out = {}
    for _, row in ipairs(FOUND) do
        out[#out + 1] = { id = row.id, name = row.name, kind = row.kind, room = row.room,
                          off = off[row.id] or false, late = row.late }
    end
    prefs.set("things", out)
end

-- How this screen is let in: by a sign-in the console keeps (moybyte.sign_in), or by a token that
-- was typed in. A sign-in stands as moybyte.signed_in says, and the console renews it only while it
-- is asked how.
local OUT, WORKS, RENEWED, ENDED = 0, 1, 2, 3
local signed = false                    -- the source stands on a sign-in
local function let_in() return moybyte.signed_in("home") or OUT end      -- (nil where the person forbade it)
local function connect()
    local talker, all = prefs.get("talker"), { table.unpack(have.lamps) }
    for _, room in ipairs(have.rooms) do
        all[#all + 1] = room.temp
        all[#all + 1] = room.damp
    end
    for _, id in ipairs(have.players) do all[#all + 1] = id end
    for _, id in ipairs(have.warns) do all[#all + 1] = id end
    if src then src:close() end
    signed = let_in() ~= OUT
    src = HomeAssistant({ address = s.address, secret = "home", all = all, heard = heard, unheard = unheard,
                          talker = type(talker) == "string" and talker or nil })
end

function home_now() return { rooms = have.rooms, lights = lights, word = s.word, sky = have.sky, shown = s } end     -- for the tests
function setup_now()                                -- for the tests
    local j = src and src.job_now
    return ("%s, %s; %s, %s ms; %s"):format(s.link, s.trouble, j and j.path or "no request", j and src.now - src.job_t or 0, s.offer)
end

-- What was chosen the last time, by its id, `n` its place.
local function kept_things()
    local out = {}
    for i, t in ipairs(type(prefs.get("things")) == "table" and prefs.get("things") or {}) do
        if type(t.id) == "string" then t.n, out[t.id] = i, t end
    end
    return out
end

-- What came into the home since: the gear's page says so on Setup's row, which then begins at what
-- was found. Nothing of it shows before the person says so.
local news, asked_by = nil, nil         -- the list with something new in it; the source being asked
local function ask_news()
    if not src or src.link ~= "ok" or asked_by == src then return end
    asked_by = src
    src:look(function(list)
        asked_by = nil
        if not list then return end
        local kept, fresh = kept_things(), {}
        for _, it in ipairs(list) do        -- (a group of lamps is offered with them, not for itself)
            if not kept[it.id] and it.kind ~= "talker" and it.kind ~= "damp" and not it.many then fresh[#fresh + 1] = it end
        end
        news = #fresh > 0 and list or nil
        s.news = #fresh == 0 and "" or #fresh == 1 and "1 new thing" or #fresh .. " new things"     -- (a longer word is left out of a small glass)
    end)
end

local waits, was_let                    -- a sign-in the person was sent to; how it stood
local shut_out, tried, renews           -- since when the home refused one; tried again since; the console makes it new
local let_was                           -- how the sign-in stood when last looked at
local admin, asked_at = "ask", 0        -- whether a typed token is an administrator's: "ask", "asked", "tell"
local NOT_SIGNED = "This screen isn't signed in. Sign in again."
local had_typed = false                 -- a typed token was in use as the sign-in began
local ADMIN = "That's an admin account. This screen needs a normal one. In Home Assistant, open Settings, then "
    .. "People, and add a person for this screen who can log in, with Administrator turned off."
local function offered()
    local is = let_in()
    s.offer = (is == WORKS or is == RENEWED) and "signed" or moybyte.secret_has("home") == 1 and "typed" or "sign"
end
-- A typed token stays good at the home when this screen has no more use for it.
local OLD = "The token you typed before still works in Home Assistant. Delete it there: your profile, then Security."
-- `unasked` in the prefs is a typed token nobody was asked about yet: it stands from before the token
-- is kept until the home has said whose it is, over a line that comes late and a start in between.
local function turned_away()
    local gone = moybyte.secret_set("home", s.address, "")
    if gone then prefs.set("unasked", false) end
    if src then src:close() end
    src, s.link, s.trouble = nil, "setup", ADMIN
    s.behind = gone and OLD or "This console couldn't forget the token you typed. Delete it in Home Assistant: your "
        .. "profile, then Security."
    offered()
end
-- The console makes a sign-in new that the home's line refused. The home counts what it refused and
-- shuts an address out, so one that isn't new is tried a second time after five minutes.
local function let_in_again()
    local is = let_in()
    if let_was and is ~= let_was and s.offer ~= "typing" then
        local had = s.offer
        offered()
        if had == "signed" and s.offer == "sign" then s.trouble = NOT_SIGNED end
    end
    let_was = is
    if waits then
        if is == WORKS and was_let ~= WORKS then
            waits = nil
            prefs.set("unasked", false)
            offered()
            if had_typed then s.behind, had_typed = OLD, false end
            find_home()
        elseif is ~= WORKS then
            was_let = is
        end
    end
    if not signed or not src then return end
    if is ~= WORKS then renews, tried = true, false end
    if src.link == "ok" then
        shut_out, tried = nil, false
    elseif src.link == "refused" then
        shut_out = shut_out or moybyte.clock()
    end
    if is == WORKS and src.link ~= "ok"
        and (renews or shut_out and moybyte.clock() - shut_out >= (tried and 300 or 5)) then
        shut_out, tried = nil, not renews
        connect()
    end
    if is == WORKS then renews = false end
    return (is == OUT or is == ENDED) and "out" or src.link == "refused" and "lost" or nil
end
-- Whose a typed token is, asked once the home's line is up. One typed before anybody asked is told
-- once and stays; an administrator's that Setup couldn't ask about goes.
local function admin_said()
    if s.link ~= "ok" or not s.roam or s.offer ~= "typed" and admin ~= "tell" then return end      -- (Setup asks for itself)
    if prefs.get("unasked") then
        local now = moybyte.clock()
        if not (src and src.line and src.line.up) or now - asked_at < 60 and asked_at > 0 then return end
        asked_at = now
        src:who(function(user)
            if not user or not prefs.get("unasked") then return end
            if not is_admin(user) then return prefs.set("unasked", false) end
            turned_away()
            open_page = nil
            go("home")
            ui.push("setup")
        end)
    elseif admin == "ask" then
        admin = "asked"
        if prefs.get("admin_told") then return end
        src:who(function(user) if user and is_admin(user) then admin = "tell" end end)
    elseif admin == "tell" then
        admin = "asked"
        prefs.set("admin_told", true)
        open("admin")
    end
end

local WHAT = { temp = "Temperature", sky = "Weather", player = "Speaker", warns = "Warning" }
-- As the console asks at a sign-in: whoever isn't plainly said to be none is one.
function is_admin(user) return user.is_admin ~= false or user.is_owner == true end
local function looked(list, why, told)
    if list and not told and not signed and prefs.get("unasked") then       -- it works; whose is it?
        return src:who(function(user)
            if user and is_admin(user) then return turned_away() end
            if user then prefs.set("unasked", false) end
            looked(list, nil, true)
        end)
    end
    if not list then
        s.link = "setup"
        s.trouble = why == "refused" and (signed and "Home Assistant didn't take this sign-in. Sign in again."
                                          or "Your home did not take this token.")
            or why == "DENIED" and (signed and "You signed in at another address. Sign in again for this one."
                                    or "This token was typed for another address. Type it again.")
            or why == "ABSENT" and "This console has no Wi-Fi. Choose your network in the console's Settings, then come back and connect."
            or "No answer from " .. s.address
        return
    end
    local rows, talkers, before, top = {}, { { id = "-", name = "Nobody" } }, kept_things(), 0
    FOUND, s.talker = {}, "-"
    local again = next(before) ~= nil
    for i, it in ipairs(list) do                    -- what the person said the last time
        local t = before[it.id]
        if t then it.room, it.late = t.room or it.room, t.late else it.late = again or nil end
        if not t and it.many then off[it.id] = true end
        it.n = t and t.n or 100000 + i
    end
    table.sort(list, function(a, b) return a.n < b.n end)       -- what is new after all that has its place
    local known = {}
    rooms_of(list, known)
    for _, it in ipairs(list) do
        if it.kind == "talker" then
            talkers[#talkers + 1] = { id = it.id, name = it.name }
            if prefs.get("talker") == it.id then s.talker = it.id end
        else
            FOUND[#FOUND + 1] = it
            if it.kind == "lamp" then it.room = it.room or lamp_room(it.name, known) end
            if it.kind ~= "damp" then               -- a humidity comes with its room
                local fresh = again and not before[it.id] and not it.many
                if fresh then top = top + 1 end     -- to be seen first
                table.insert(rows, fresh and top or #rows + 1, { id = it.id, name = it.name, on = not off[it.id],
                    what = (fresh and "New: " or "") .. (it.kind == "lamp" and "Light, " .. it.room or WHAT[it.kind]) })
            end
        end
    end
    s.found:set(rows)
    for _, t in ipairs(talkers) do t.on = t.id == s.talker end
    s.talkers:set(talkers)
    s.trouble = ""
    prefs.set("address", s.address)
    offered()
    ui.push("found")
end

local function tidy()
    s.address, s.trouble = s.address:gsub("%s", ""):gsub("/+$", ""), ""
    s.fresh = false
    if prefs.get("things") == nil then prefs.set("address", s.address) end   -- there again if this place is left to choose a network
end
function find_home()
    connect()
    s.link = "start"
    src:look(looked)
end
local function look_again()
    waits = nil
    tidy()
    if s.offer ~= "typing" then
        offered()
        if s.offer == "sign" then
            s.trouble = NOT_SIGNED
            return
        end
    else
        if s.token == "" then
            s.trouble = "Type the token first."
            return
        end
        local was = prefs.get("unasked")
        prefs.set("unasked", true)
        local kept, why = moybyte.secret_set("home", s.address, "Authorization: Bearer " .. s.token)
        s.token = ""
        if not kept then
            prefs.set("unasked", was)
            s.trouble = why == "BAD" and "That address or token can't be used."
                or why == "DENIED" and "This screen has a sign-in. End it first in the console's Settings, under App permissions."
                or "This console can't keep the token."
            return
        end
        prefs.set("admin_told", false)
        admin, asked_at, s.behind = "ask", 0, ""
    end
    find_home()
end
ui.action("connect", "Connect", look_again, { icon = "check", when = "address", off = "grey" })
ui.action("look_again", "Look for my things again", look_again, { icon = "check", when = "address", off = "grey" })
-- The console's own page takes the glass, and `let_in_again` sees what became of it.
local function sign_in()
    tidy()
    was_let = let_in()
    local typed = s.offer == "typed" and not (src and src.link == "refused")
        or s.offer == "typing" and was_let == OUT and moybyte.secret_has("home") == 1
    local up, why = moybyte.sign_in("home", s.address)
    waits = up == 1
    if waits then
        had_typed = typed
    elseif why == "DENIED" then
        s.trouble = "Moy Home may not ask you to sign in. Allow it in the console's Settings, under App permissions."
    elseif why == "BAD" then
        s.trouble = "Type the address you use for Home Assistant in a browser, such as http://192.168.1.5:8123."
    else
        s.trouble = "The console can't sign you in right now. Try again in a moment."
    end
end
ui.action("sign_in", "Sign in to Home Assistant", sign_in, { icon = "home", when = "address", off = "grey" })
ui.action("sign_again", "Sign in again", sign_in, { when = "address", off = "grey" })
ui.action("sign_instead", "Sign in with your phone instead", sign_in, { when = "address", off = "grey" })
local function type_one()
    s.offer, s.trouble, s.behind = "typing", "", ""
    ui.focus("token")
end
ui.action("type_token", "I have an access token", type_one)
ui.action("type_another", "Type another token", type_one)
ui.action("no_token", "Sign in with your phone instead", function()
    s.token, s.trouble = "", ""
    offered()
end)
local function found(id)
    for _, it in ipairs(FOUND) do if it.id == id then return it end end
end
local placing                       -- the lamp whose room is asked
-- A lamp is asked its room, and no room is not to show it.
local function ask_place(lamp)
    local names, rows = {}, {}
    local function add(name)
        if name and not names[name:lower()] then
            names[name:lower()] = true
            rows[#rows + 1] = { id = name, name = name, on = not off[lamp.id] and lamp.room == name }
        end
    end
    add(lamp.room)
    for _, it in ipairs(FOUND) do
        add(it.room or it.kind == "temp" and room_name(it.name) or it.kind == "player" and it.name or nil)
    end
    table.sort(rows, function(a, b) return a.name < b.name end)
    rows[#rows + 1] = { id = "-", name = "Not shown here", on = off[lamp.id] or false }
    s.places:set(rows)
    s.lamp_at = lamp.name
    placing = lamp
    ui.push("place")
end
ui.action("place_is", "Choose", function(row)
    off[placing.id] = row.id == "-" or nil
    if row.id ~= "-" then placing.room = row.id end
    s.found:update(placing.id, { on = row.id ~= "-", what = "Light, " .. placing.room })
    ui.pop()
end, { takes = "row" })
ui.action("found_moved", "Show or hide", function(row)
    if found(row.id).kind == "lamp" then return ask_place(found(row.id)) end
    off[row.id] = row.on or nil
    s.found:update(row.id, { on = not row.on })
end, { takes = "row" })
ui.action("talker_is", "Choose", function(row)
    s.talkers:update(s.talker, { on = false })
    s.talkers:update(row.id, { on = true })
    s.talker = row.id
end, { takes = "row" })
ui.action("found_done", "Make my home", function()
    s.behind = ""
    prefs.set("talker", s.talker ~= "-" and s.talker or false)
    keep_things()
    news, s.news = nil, ""
    begin(FOUND)
    connect()
    s.link = "start"
    ui.pop()                        -- what was found, and the setup
    ui.pop()
    if here ~= "start" then ui.pop() end    -- the place it was opened from
    here = "start"
    go("home")
    if set_theme and s.worn == "" then
        s.worn = "window"               -- one to begin with, and the other beside it
        prefs.set("look", s.worn)
        wear()
        open("looks")
    end
end, { icon = "home" })

-- The setup's things stand a finger high. On a big glass its words are read from standing, as the
-- console's own sign-in pages are: a bold title, and the rest plain.
local function asked(...)           -- a step of the setup: what to read and what to press, in turn
    local parts = { ... }
    ui.group("", { pad = GAP, gap = LARGE and GAP or GAP // 2 }, function() for _, part in ipairs(parts) do part() end end)
end
local function to_read(build, shown)
    return function() ui.group("", { size = LARGE and "large" or nil, gap = GAP, shown = shown }, build) end
end
local function to_press(build, shown)
    return function() ui.group("", { size = "large", gap = GAP, shown = shown }, build) end
end
local function headed(text)
    ui.label(text, LARGE and { face = "display", scale = 4, wrap = "word", lines = 3 }
                   or { face = "title", wrap = "word", lines = 3 })
end
local function said(text, p)
    p = p or {}
    p.wrap, p.lines = "word", 8
    if LARGE then p.face, p.scale = "caption", 3 end
    ui.label(text, p)
end

ui.page("setup", function()
    asked(to_read(function()
        headed("Connect to Home Assistant")
        said("Moy Home shows and controls your smart home. It needs Home Assistant, a free program that runs on a "
             .. "small computer in your house.", { shown = "fresh && offer!=typing" })
        said("Don't have it? home-assistant.io says how to start.", { tone = "dim", shown = "fresh && offer!=typing" })
        said("Address of your Home Assistant")
    end),
    to_press(function()
        ui.field("address", { max = 96, hint = "http://192.168.1.5:8123" })
    end),
    to_read(function()
        said("The address you type in a browser to open Home Assistant.", { tone = "dim" })
    end, "offer=sign"),
    to_read(function()
        said("Token")
    end, "offer=typing"),
    to_press(function()
        ui.field("token", { max = 400, secret = true, hint = "Long-lived access token" })
    end, "offer=typing"),
    to_read(function()
        said("With this token the app can reach everything in Home Assistant, locks and garage doors too.",
             { icon = "warn", shown = "offer=typing && !trouble" })
        said("{trouble}", { tone = "danger", shown = "trouble" })
        said("{behind}", { tone = "dim", shown = "behind" })
    end, "offer=typing || trouble || behind"),
    to_press(function()
        ui.button("sign_in", { kind = "primary", shown = "offer=sign" })
        ui.button("look_again", { kind = "primary", shown = "offer=signed" })
        ui.button("connect", { kind = "primary", shown = "offer=typed || offer=typing" })
        ui.button("sign_again", { shown = "offer=signed" })
        ui.button("sign_instead", { shown = "offer=typed" })
        ui.button("type_another", { shown = "offer=typed" })
        ui.button("no_token", { shown = "offer=typing" })
    end),
    to_read(function()
        said("Looking for your things\u{2026}", { shown = "link=start" })
        said("First make an account for this screen: in Home Assistant, open Settings, then People, leave "
             .. "Administrator off, and let that person log in.", { tone = "dim", shown = "offer=typing" })
        said("Then sign in as that person in a browser, open the profile, then Security, and make a token. It stays "
             .. "on this console and is never shown again.", { tone = "dim", shown = "offer=typing" })
        ui.row("other", { shown = "offer=sign" }, function() ui.button("type_token") end)
    end))
end, { title = "Moy Home", shown = "page_shown" })

ui.page("place", function()
    ui.group("Which room is it in?", { size = "large", pad = GAP, gap = GAP }, function()
        ui.rows("places", {}, function()
            ui.link("place_is", { label = "{.name}", icon = "{.on?check:minus}" })
        end)
    end)
end, { title = "{lamp_at}", shown = "page_shown" })

ui.page("found", function()
    ui.group("", { size = "large", pad = GAP, gap = GAP }, function()
        said("{behind}", { icon = "warn", shown = "behind" })
        said("This is what I found. Tap away what shouldn't show here.")
        said("A light's room is my guess: tap it to change it.", { tone = "dim" })
        ui.rows("found", { empty = "No temperature, weather, light, speaker or warning in this home yet" }, function()
            ui.link("found_moved", { label = "{.name}", value = "{.on?{.what}:Not shown}",
                                      icon = "{.on?check:minus}" })
        end)
        said("Moy Home only changes the lights and speakers ticked here.", { tone = "dim" })
        said("Its warnings of water, smoke and gas never replace a real alarm.", { tone = "dim" })
        said("The clock here says {time}. If that is hours off, choose your time zone in the console's Settings.",
             { icon = "timer", shown = "no_zone" })
    end)
    ui.group("Who answers when somebody asks?", { size = "large", pad = GAP, gap = GAP }, function()
        ui.rows("talkers", {}, function()
            ui.link("talker_is", { label = "{.name}", icon = "{.on?check:minus}" })
        end)
        ui.label("Whoever you choose does what Home Assistant lets it, for a child too. Garage doors are often "
                 .. "allowed: look first in its Settings, Voice assistants, Expose. For recipes alone, choose "
                 .. "an assistant that has no device control.", { wrap = "word", lines = 6, tone = "dim" })
        ui.button("found_done", { kind = "primary" })
    end)
end, { title = "Your home", shown = "page_shown" })

-- What is set, behind the bar's gear.
local function setup_again()
    s.trouble, s.behind, open_page = "", "", nil
    offered()
    ui.pop()
    ui.push("setup")
end
ui.action("again_open", "Setup", function()
    setup_again()
    if news then looked(news) end
end, { icon = "settings" })
ui.page("admin", function()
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
end, { title = "Your account", shown = "page_shown" })
ui.action("admin_setup", "Open Setup", setup_again)
ui.action("admin_keep", "Leave it as it is", function() shut() end)
ui.action("more", "Settings", function()
    open("more")
    ask_news()
end, { icon = "settings" })
ui.action("more_close", "Close", function() shut() end)
ui.page("more", function()
    ui.split({ dir = "col", sizes = { 5 * math.max(BAR, ROW) + 2 * PAD, BAR, "1*" }, gap = GAP, pad = GAP }, function()
        ui.group("", { look = "card", size = "large", pad = PAD, align = "center" }, function()
            ui.link("arrange", { label = "Arrange Home", icon = "layout" })
            if set_theme then ui.link("dress", { label = "Look", icon = "brush" }) end
            ui.link("night", { label = "Night clock", icon = "sleep" })
            ui.link("again_open", { label = "Setup", icon = "settings", value = "{news}" })
            ui.toggle("comes", { label = "Come back after 10 minutes", icon = "home", on = "comes_is" })
        end)
        keys(1, function() ui.button("more_close") end)
        ui.label("")
    end)
end, { title = "Moy Home", shown = "page_shown" })

-- -- night ----------------------------------------------------------------------

ui.action("wake", "Wake", function() shut() end, { icon = "sun" })
-- A touch anywhere on the night clock wakes it and does nothing else: it is over once the finger
-- is up, and so no key under it hears of it.
local waking = nil                      -- nil where the clock isn't shown, else whether a finger has touched it
ui.hook("night_look", function()
    if waking == nil or open_page ~= "night" or over == 0 then
        waking = nil
        return
    end
    local _, _, tapped, held = touch()
    waking = waking or tapped or held or false
    if waking and not held then
        waking = nil
        return shut()
    end
    ui.after(0, "night_look")           -- every tick: the shortest touch is one
end)
ui.action("night", "Night", function()
    ui.pop()
    open("night")
    waking = false
    ui.after(500, "night_look")         -- the finger that opened it is up by then
end, { icon = "sleep" })
ui.page("night", function()
    ui.split({ dir = "col", sizes = { "1*" }, gap = 1, pad = 0 }, function()
        ui.group("", { look = "night", size = "large", align = "center" }, function()
            ui.label("{time}", { face = "display", scale = 16, align = "center" })
            ui.label("{date}", { align = "center", tone = "dim" })
            ui.row("wake", function() ui.button("wake") end)
        end)
    end)
end, { title = "", shown = "page_shown", bar = false })      -- (a dark room: nothing shines over it)

-- -- the start ------------------------------------------------------------------

-- The scene lives: every other beat moves one thing in it, of which the console draws the place and no more.
-- It stands while a finger is down and a second after, under every other page and where the screen
-- is dimmed or dark, and where the page has no surface of its own.
local function drift()
    local _, _, _, held = touch()
    calm = (held or here ~= "home" or over ~= 0) and 0 or calm + 1
    if calm < 5 or calm % 2 == 0 or not (s.moving and scene_step) or not own_surface() or moybyte.lit() == 0 then return end
    local data = scene_step()
    if data then ui.pictures.put("scene", { data = data }) end
end

-- What the home tells by itself is on the page at once.
if moybyte.socket then moybyte.on("socket", function() ui.post("told") end) end
ui.hook("told", function() if src and src.line and not away then src.line:talk() end end)

-- While the home is asked, its answer is looked for sooner than on the beat: a page of
-- things is there in a moment and not a beat each.
local SOON, early = 40, 0               -- `early`: what the beat's own look has had of its time
ui.hook("soon", function()
    if not src then return end
    src:tick(SOON)
    early = early + SOON
    if src.r then ui.after(SOON, "soon") end
end)

-- Another app or a game is in front: the home is only listened to, and after AWAY seconds that
-- nobody touched the console Home comes back over it, which waits as it is. Not over music, which
-- moybyte.idle counts as a touch, a timer, or a recipe left open, nor over a game that could not be
-- picked up again, which moybyte.front says.
local guards                            -- whether only the sensors that warn are watched
local away, beats, unseen = false, 0, 0       -- `unseen`: the beats it has been away
local function left_alone()
    local cooks = over == 1 and (open_page == "recipe" or open_page == "ask")
    if s.comes and not s.timing and not cooks and moybyte.idle() >= AWAY then moybyte.front() end
end
function _minimise() away, unseen = true, 0 end
function _restore() away = false end

-- Somebody is called wherever they are: the screen lights, Home comes to the front, or a notification
-- where what is in front can't be put aside, and sound `n` comes again while page `on` stands, for `secs`.
local AGAIN, ring = 4, nil
local function call(n, on, secs, title, says)
    moybyte.at(moybyte.clock() + 1, function() end)
    if away and not moybyte.front() then moybyte.notify(title, says) end
    ring = { n = n, on = on, till = moybyte.clock() + secs, at = 0 }
end
local function ringing()
    local now = moybyte.clock()
    if over == 0 or open_page ~= ring.on or now > ring.till then ring = nil return end
    if now >= ring.at then
        ring.at = now + AGAIN
        sfx(ring.n)
    end
end

ui.hook("warn", function()
    local kinds, seen = {}, {}
    for _, it in ipairs(warns.on) do
        if not seen[it.of] then seen[it.of], kinds[#kinds + 1] = true, it.of end
    end
    s.warning = table.concat(kinds, ", ")
    for i = 1, WARN_LINES do
        local it = warns.on[i]
        s["warn" .. i] = it and (#kinds > 1 and warns.line(it) or it.name) or ""
    end
    call(1, "warning", 600, s.warning, s.warned)
    if over == 1 and open_page == "warning" then return end
    if over == 1 and open_page == "night" then ui.pop() end
    open("warning")
end)
ui.hook("warn_over", function() if over == 1 and open_page == "warning" then shut() end end)
ui.action("warn_seen", "I have seen it", function()
    warns.seen()
    shut()
end)
ui.page("warning", function()
    ui.split({ dir = "col", sizes = { "1*", BAR }, gap = GAP, pad = GAP }, function()
        ui.group("", { size = "large", pad = 0, align = "center" }, function()
            ui.label("{warning}", { face = "display", scale = 3 * STEP, tone = "danger", align = "center", wrap = "word", lines = 2 })
            for i = 1, WARN_LINES do ui.label("{warn" .. i .. "}", { face = "title", align = "center", shown = "warn" .. i }) end
        end)
        keys(1, function() ui.button("warn_seen", { kind = "primary" }) end)
    end)
end, { title = "Warning", shown = "page_shown" })

local TICK = 250
local let_is                    -- the word for the link a sign-in has and the source can't know
ui.hook("beat", function()
    ui.after(away and 1000 or TICK, "beat")
    if sized then fit_again() end
    if tree and over == 1 then cut_moved() end
    wear()                              -- by the hour
    if looking then
        if over == 1 then show_looks() else looking = false end
    end
    if ring then ringing() end
    beats = beats + 1
    if beats % (away and 5 or 20) == 0 then left_alone() end
    if beats % (away and 3 or 8) == 0 then let_is = let_in_again() end
    admin_said()
    if away then
        unseen = unseen + 1
        local line = src and src.line
        if #have.warns > 0 and not (line and line.up) then      -- where nothing tells of them they are asked for
            if unseen == 1 or not guards then guards = src and (src:watch(have.warns) or true) end
            if src then src:tick(1000) end
        elseif line then
            line:tick(1000)             -- it goes on telling
        end
        if unseen % 60 == 0 and not (line and line.up) then forget() end    -- what was so then isn't what is now
    elseif unseen > 0 then
        unseen, guards = 0, nil
        watch(here)
        if src then src:again() end
    end
    if src and not away then
        src:tick(math.max(0, TICK - early))
        early = 0
        ui.cancel("soon")
        if src.r then ui.after(SOON, "soon") end
        local is = let_is or src.link
        if s.link ~= "setup" and s.link ~= is then
            s.link = is
            if s.link ~= "ok" and s.link ~= "start" then forget() end
        end
    end
    local now = moybyte.clock(1)
    if now then
        local z = now // 86400
        s.time = ("%02d:%02d"):format(now // 3600 % 24, now // 60 % 60)
        s.no_zone = math.abs(now - moybyte.clock()) < 60        -- no zone chosen, or one where it is right
        show_scene()
        drift()
        local m, d = date_of(z)
        local rest = ", " .. d .. " " .. MONTHS[m]
        s.date, s.date_short = weekday(z) .. rest, weekday(z):sub(1, 3) .. ", " .. d .. " " .. MONTHS[m]:sub(1, 3)
    else
        s.time, s.date = "--:--", "The clock isn't set yet"
        s.date_short = s.date
    end
    local stands = (s.warned ~= "" or s.timing or s.word ~= "" or s.link == "lost" or s.link == "wifi" or s.link == "refused" or s.link == "out") and "yes" or "no"
    if s.over ~= stands then s.over = stands end
    if s.said == "wait" then
        local gone = moybyte.clock() - waited
        s.waiting = thinking(gone)
    end
    if s.timing then
        local left = ends - moybyte.clock()
        if left <= 0 then
            s.timing = false
            call(0, "rung", 60, "Time's up", s.timer_for)
            open("rung")
        else
            s.timer = ("%d:%02d"):format(left // 60, left % 60)
        end
    end
end)

ui.action("rung_ok", "OK", function() shut() end)
ui.page("rung", function()
    ui.empty("Time's up", { icon = "bell", lines = { "{timer_for}" } }, function()
        ui.button("rung_ok", { kind = "primary" })
    end)
end, { title = "Moy Home", shown = "page_shown" })

-- Apps: what is installed here, the apps and then the games (moybyte.installed), each by its
-- cover. Without the console's leave to see that the place says where they are.
local covers, have_covers = {}, {}      -- the ids whose picture is still to be read, and those read
local installed = ""                    -- the list as last heard
function show_shelf()
    local now = moybyte.installed() or ""
    if now == installed then return end
    installed = now
    local rows = {}
    for id, kind, name in now:gmatch("([^\t\n]+)\t(%a+)\t([^\n]+)") do
        local game = kind == "game"
        APPS[id] = APPS[id] or { name = name, icon = game and "play" or "app" }
        if not have_covers[id] then covers[#covers + 1] = id end
        rows[#rows + 1] = { id = id, name = name, part = game and "Games" or "Apps", icon = game and "play" or "grid",
                            pic = have_covers[id] and ui.image.own("cover:" .. id) or nil }
    end
    s.shelf:set(rows)
    ui.cancel("next_cover")
    ui.after(500, "next_cover")
end
-- The covers, one a beat's part: a console with forty of them opens Home at once all the same.
ui.hook("next_cover", function()
    local id = table.remove(covers, 1)
    if not id then return end
    local png = moybyte.cover(id)
    if png then
        have_covers[id] = true
        ui.pictures.put("cover:" .. id, { data = png })
        s.shelf:update(id, { pic = ui.image.own("cover:" .. id) })
    end
    ui.after(30, "next_cover")
end)
for _, p in ipairs(PINS) do APPS[p.id] = { name = p.name, icon = p.icon } end
ui.hook("opened", function()
    local _, _, w, h = content_rect()
    airy(w, h)                      -- the first time the console says whether it is a desk
    local worn, light, rows = prefs.get("look"), prefs.get("light"), {}
    for i, l in ipairs(OWN) do rows[i] = { id = l[1], name = l[2], says = l[3] } end
    s.looks:set(rows)
    if light == "day" or light == "night" then s.light = light end
    if type(worn) == "string" then s.worn = worn end
    s.moving = prefs.get("still") ~= true
    s.comes = prefs.get("stays") ~= true
    wear()
    restyled = false
    show_shelf()
    ui.after(1, "beat")
    prefs.clear("pin")              -- a trial kept one; nothing asks for it
    local address, things = prefs.get("address"), prefs.get("things")
    if type(address) == "string" then s.address = address end
    s.fresh = type(address) ~= "string"
    offered()
    if type(things) == "table" and (s.offer ~= "sign" or let_in() == ENDED) then
        for _, it in ipairs(things) do if it.id then off[it.id] = it.off or nil end end
        begin(things)
        connect()
        s.link = "start"
        go("home")
    else
        if type(things) == "table" then s.trouble = "This screen isn't signed in to Home Assistant." end
        ui.push("setup")
    end
end)

ui.page("home", home_page, { title = "Home", shown = "place_shown", beside = { "apps", "house" } })
ui.page("house", function() framed("house", house) end, { title = "House", shown = "place_shown", beside = { "home", "" } })
ui.action("open_card", "Open", function(row) open_app(row.id) end, { takes = "row" })
ui.action("console", "Settings and modes", function() open_app("console") end, { icon = "grid" })
ui.page("apps", function()
    framed("apps", function()
        if installed == "" then
            ui.empty("The console's apps and games", { icon = "grid",
                     lines = { "Moy Home may not see what is installed. Allow it in the console's Settings." } })
            return
        end
        ui.split({ dir = "col", sizes = { "1*", BAR }, gap = GAP, pad = 0 }, function()
            ui.group("", { look = "open", size = "large", pad = 0 }, function()
                ui.cards("shelf", { cur = "shelf_at", group = "{.part}", cols = math.max(3, room_of(BAR) // (125 * STEP)) }, function()
                    ui.card("open_card", { label = "{.name}", image = ".pic", icon = "{.icon}" })
                end)
            end)
            keys(1, function() ui.button("console") end)
        end)
    end)
end, { title = "Apps", shown = "place_shown", beside = { "", "home" } })
