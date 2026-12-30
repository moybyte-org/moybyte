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
local HOUSE = { "doors", "lights", "speakers", "music", "picks", "days", "warns" }
local have = { rooms = {}, lamps = {}, players = {}, warns = {}, guards = {}, bells = {} }
local names, off = {}, {}           -- a thing's name by its id; the things not to show
local src
IDLE = 180000                       -- ms without a touch or a key, back to Home: BACK's
AWAY = 600000                       -- and at least as long over another app, whose person may only think

ui.app("Moy Home", { icon = "moyhome" })
ui.labels("LINKS", { setup = "", start = "Looking for your home", ok = "",
                     lost = "No connection to your home. Trying again.",
                     wifi = "This console has no Wi-Fi. Trying again.",
                     refused = "Your home no longer takes this screen's token. Open Setup and sign in.",
                     out = "This screen isn't signed in to Home Assistant. Sign in again in Setup." })
local STATE = {
    time = "", date = "", date_short = "", none = "",
    sky_now = "", sky_look = "", sky_today = "", words = "", sky_icon = "",
    temps = ui.model { key = "id", id = "", name = "", now = "" },
    players = ui.model { key = "id", id = "", name = "", line = "", volume = "" },
    days = ui.model { key = "id", id = "", day = "", temps = "", line = "", icon = "" },
    picks = ui.model { key = "id", id = "", name = "" },
    room_k = "", room = "", song = "", singer = "", playing = false, volume = 0, cover = ui.IMAGE,
    black = ui.IMAGE,               -- under the night clock, in every theme
    scene = ui.IMAGE,               -- the theme's sky and hills (scene.lua), behind the clock
    deaf = false,                   -- the service that tells while another app is open isn't let in
    moving = true,                  -- whether it moves, where it can
    behind = "",                    -- a token that still works at the home, told once
    link = ui.enum("setup", "start", "ok", "lost", "wifi", "refused", "out", { init = "setup" }),
    roam = false,                   -- on one of the three places, nothing over it
    -- asking
    question = "", asked = "", answer = "", waiting = "", said = ui.enum("ask", "wait", "told", { init = "ask" }),
    dish = "", needs = "", step = "", step_size = 4, needs_size = 3, low = false, step_no = 0, steps = 0,
    step_secs = 0, step_wait = "", timer_step = 0, timer_does = "", timed_apart = false,
    step_at = ui.enum("s1", "s2", "s3", "s4", "s5", "s6", "s7", "s8", "s9", { init = "s1" }),
    first_step = true, last_step = true,
    -- a timer
    over = ui.enum("no", "yes", { init = "no" }), timing = false, no_zone = false, timer = "", timer_for = "",
    bar_is = ui.enum("dots", "timer", { init = "dots" }), rung_is = ui.enum("left", "up", { init = "up" }),
    timer_says = "", timer_text = "", rung_size = 4, rung_under = 3,
    warners = ui.model { key = "id", id = "", name = "", word = "" }, warned = "", warning = "",
    -- what is asked about first (doors.lua)
    guards = ui.model { key = "id", id = "", name = "", word = "", icon = "" },
    guard = "", guard_is = "", guard_acts = ui.model { key = "id", id = "", word = "" },
    ask_first = "", ask_is = "", code = "", yes_on = false,
    back_in = "",                   -- after how long it comes back by itself
    -- the setup
    address = "http://", token = "", trouble = "", fresh = false,
    offer = ui.enum("sign", "signed", "typed", "typing", { init = "sign" }),   -- what Setup has a key for
    found = ui.model { key = "id", id = "", name = "", what = "", on = true },
    lamp_at = "", places = ui.model { key = "id", id = "", name = "", on = false },
    talkers = ui.model { key = "id", id = "", name = "", on = false }, talker = "-",
    hushed = false,                 -- the doorbell only lights the screen at night
    housed = false, house_is = "", house_new = false,       -- the console is a device in the home, and how that stands
    rang = "",                      -- what rang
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
    STATE["t" .. i], STATE["t" .. i .. "_note"] = "", ""
    STATE["t" .. i .. "_at"] = ui.enum("here", "away", { init = "here" })
end
CUTS = 14                               -- the dividers' sizes, a cell or a row of them each
for i = 1, CUTS do STATE["cut" .. i] = ui.opt(0) end
local s = ui.state(STATE)
have.said = s                       -- what stands on the glass, for a part's `reach`
ui.derive("needed", { cond = "needs && (!low || !timing)" })    -- a timer takes its room where that is low

-- -- words ----------------------------------------------------------------------

local LOOKS = {
    ["clear-night"] = "Clear night", cloudy = "Cloudy", fog = "Fog", hail = "Hail", lightning = "Thunder",
    ["lightning-rainy"] = "Thunder, rain", partlycloudy = "Partly cloudy", pouring = "Heavy rain",
    rainy = "Rain", snowy = "Snow", ["snowy-rainy"] = "Sleet", sunny = "Sunny", windy = "Windy",
    ["windy-variant"] = "Windy", exceptional = "Take care",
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
    s.song = it.title or (it.on and "Playing" or it.there and "Nothing playing" or "Not there now")
    s.singer = it.artist or ""
    s.volume = it.volume or 0
    local rows = {}
    for i, p in ipairs(it.picks) do rows[i] = { id = tostring(i), name = p } end
    s.picks:set(rows)
end

-- What the console's theme says of this page, read again whenever the theme moves (`dress`): its
-- margins and its scene, which is behind the clock, and its colours (docs/theme_and_shell_2026-11.md §2).
local LOOK, scene = {}, nil
local sky_look, scene_is = nil, ""
local scene_step = nil              -- moves one thing in the scene that shows
local dark = false                  -- the theme's night
local lights                        -- the lamps (rooms.lua)
local away = false                  -- another app is in front
local head_w, head_h = 0, 0         -- what the scene stands on, in pixels
local clear = {}                    -- which sides of it the words leave free, and the rooms that are lit
local stood, said_was = nil, nil    -- measures `clear` for the page that stands, and the words it was measured for
-- Whether the page has a surface of its own (a window on the desk), which a picture that moves
-- draws its place in: on the glass itself the whole page would be drawn for it. DESK is the
-- console's word, which a build can't ask for.
local function own_surface() return DESK and select(2, content_rect()) == 0 end
function show_scene()
    if not scene or head_h == 0 then return end
    local said = s.sky_look .. s.sky_today .. s.date
    if stood and said ~= said_was then
        said_was = said
        stood()
    end
    local hour = sky_hour()
    local lit = {}                  -- a room whose lamps have said nothing yet is as one without
    for i, room in ipairs(have.rooms) do
        local sum = #room.lamps > 0 and lights.sum(room.lamps)
        if sum and sum.on + sum.dark > 0 then lit[i] = sum.on > 0 end
    end
    clear.lit, clear.clock, clear.sun = lit, (moybyte.clock(1) or 43200) // 600 % 144 / 6, sun_hour()
    local rooms = ""
    for i = 1, (dark or scene.lamp) and #have.rooms or 0 do rooms = rooms .. (lit[i] == nil and "-" or lit[i] and "1" or "0") end
    PEN.still = not (s.moving and own_surface())
    local is = table.concat({ tostring(PEN.still), rooms, clear.clock, clear.sun, head_w, head_h, hour, sky_look or "", tostring(dark), tostring(clear.left), tostring(clear.right) }, " ")
    for _, at in ipairs(clear.words or {}) do is = is .. " " .. table.concat(at, ",") end
    if is == scene_is then return end
    scene_is = is
    local data
    data, scene_step = scene:at(head_w, head_h, hour, sky_look, dark, clear)
    s.words = scene.pale and "pale" or ""            -- on a sky too dark for the theme's own
    ui.pictures.put("scene", { data = data })
    s.scene = ui.image.own("scene")
end

-- The hour by the sun: 7 as it rises and 20 as it sets, whatever the clock says then. The two hours
-- before it rises are 5 to 7, and from when it sets the evening runs on to half past ten by the clock.
function sun_hour()
    local m = (moybyte.clock(1) or 43200) // 600 % 144 * 10     -- the sky moves every ten minutes
    local day = moybyte.sun() or { 420, 1200 }
    local rises, sets = day[1], day[2]
    local at = { { 0, 0 }, { rises - 120, 5 }, { rises, 7 }, { sets, 20 }, { 1350, 22.5 }, { 1440, 24 } }
    if rises <= 120 then at[1], at[2] = { rises - 121, 0 }, { rises - 120, 5 } end
    if sets >= 1340 then at[5] = { sets, 22.6 } end
    local hour = 0
    for i = 2, #at do
        local a, b = at[i - 1], at[i]
        if m >= a[1] and m < b[1] then hour = a[2] + (b[2] - a[2]) * (m - a[1]) / (b[1] - a[1]) end
    end
    return hour
end

-- The hour in the sky: the sun's, but where the theme shows the other light, its own middle.
function sky_hour()
    local hour = sun_hour()
    if dark and hour >= 8 and hour < 17.5 then return 23 end
    if not dark and (hour >= 20.5 or hour < 5.5) then return 12 end
    return hour
end

local art = ""
local function show_cover()
    local it = items[s.room_k]
    local want = it and it.picture and (it.id .. (it.title or "")) or ""
    if want == art or want ~= "" and not src then return end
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

local doors, asks_for = nil, nil       -- the locks, doors and alarms; the one whose page is open
local untold = false                   -- a warning stands that nobody was told of
local callers = Calls({
    raise = function(told)
        untold = untold or not told
        ui.post("warn")
    end,
    calm = function() ui.post("warn_over") end,
    ring = function(it)
        s.rang = names[it.id] or it.name
        ui.post("bell")
    end,
})
local warns = callers.warns
local function heard(it)
    items[it.id] = it
    callers.heard(it)
    if it.kind == "bell" then return end
    if it.kind == "guard" then doors.heard(it) end
    if it.kind == "warns" or it.kind == "guard" then
        if it.kind == "warns" then s.warners:put({ id = it.id, name = it.name or names[it.id], word = warns.word(it) }) end
        s.warned = #warns.on > 0 and warns.line(warns.on[1]) .. (#warns.on > 1 and (" and %d more"):format(#warns.on - 1) or "") or ""
        return
    end
    if it.kind == "lamp" then return lights.heard(it) end
    for i, room in ipairs(have.rooms) do
        if i <= FIGURES and (room.temp == it.id or room.damp == it.id) then
            s["t" .. i .. "_note"] = note_of(room)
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
            if d.rain and d.rain >= 30 then line = line .. (WORDY and " \u{b7} rain " or " \u{b7} ") .. d.rain .. "%" end
            if i == 1 then
                local long = "High " .. degrees(d.hi) .. "  Low " .. degrees(d.lo)
                s.sky_today = #long > 18 and temps or long        -- two of two figures: shorter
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
    BAR, KEY, ROW, STRIP = two and 56 or 40, two and 72 or 40, two and 70 or 36, two and 72 or 40
    OPEN = much and 10 or 8           -- so that its words stand over the plates' edge
    EDGE, GAP, PAD = much and (LOOK.edge or 20) or GAP, much and LOOK.gap or GAP, much and (LOOK.pad or 6) or PAD
    KEYS = much and LOOK.keys or 0
    NAV = BAR + (much and 10 or 0)
    STEP, UPRIGHT = two and 2 or 1, h > w
    WORDY = (h > w and w or w // 2) // FS >= 290    -- what House's lists have across
    EDGE, GAP, PAD, OPEN, KEYS, LEAN = EDGE * STEP, GAP * STEP, PAD * STEP, OPEN * STEP, KEYS * STEP, 8 * STEP
end

-- All spacing here is in pixels at 1x. The toolkit's is on a desk two pixels a step, whatever the
-- text size.
STEP = 1
WORDY = false                       -- a list has room for more than its figures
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
-- The surface as last told (`now`), the rooms the place [0] and the page over it [1] were built in, and
-- the beats what shows has had another. A page over a place has the console's bar where the place
-- hides it, and is built before the bar is there: in the room such a page had the last time (`less`).
local fit = { beats = 0, less = {} }
do
    local rect = content_rect
    function content_rect() if fit.as then return table.unpack(fit.as) end return rect() end
    function fit.room() local _, _, w, h = content_rect() return w .. "x" .. h end
    function fit.learn() fit.less[fit[1]] = { rect() } end
end
function _layout(w, h, fs)
    local now = w .. "x" .. h .. "x" .. (fs or 1)
    if fit.now and fit.now ~= now then ui.post("sized") end
    fit.now = now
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
    local tree, own = tree_copy(FIRST[way()]), LOOK.shares or {}       -- a theme's own shares of its height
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

-- What calls somebody, wherever they are.
local function calling()
    local out = table.move(have.bells, 1, #have.bells, #have.warns + 1, { table.unpack(have.warns) })
    for _, id in ipairs(have.guards) do if calls(id, "guard") then out[#out + 1] = id end end
    return out
end
local function watch(place)
    if not src then return end
    local ids, seen = calling(), {}         -- these on every place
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
                ui.group("", { size = "large", pad = 4 }, function() ui.label(PARTS[id].name, { face = "caption", caps = true, tone = "dim" }) end)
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
        if here == "home" then props.tone = "{words?#fff1e8:}" end
        ui.group("", { size = "large", pad = 0 }, function()
            ui.grid({ cols = 1, rows = 1, gap = 1 }, function() if id then ui.button(id, props) end end)
        end)
    end
    ui.split({ dir = "row", sizes = { 88, "1*", 88, BAR }, gap = 0, pad = 4, align = "center" }, function()
        key(at > 1 and "to_" .. ROAD[at - 1], { icon = "back" })
        local function dots() ui.group("", { size = "large", pad = 0, align = "center" }, function()
            if LOOK.here == "name" then         -- a theme says how: the place's name, or a dot each
                ui.split({ dir = "row", sizes = { "1*" }, gap = 0, pad = 0 }, function()
                    ui.label(({ "Apps", "Home", "House" })[at], { face = "caption", caps = true, align = "center", tone = here == "home" and "{words?pale:value}" or "value" })
                end)
                return
            end
            ui.split({ dir = "row", sizes = { "1*", 16, 16, 16, "1*" }, gap = 0, pad = 0 }, function()
                ui.label("", { face = "caption", caps = true })
                for i = 1, 3 do
                    ui.label("\u{2022}", { align = "center", tone = i ~= at and "dim" or here == "home" and "{words}" or nil })
                end
                ui.label("", { face = "caption", caps = true })
            end)
        end) end
        local w = select(3, content_rect()) // FS
        ui.switch("bar_is", { dots = dots, timer = function()
            local function pill()
                ui.group("", { size = "large", pad = 0 }, function()
                    ui.grid({ cols = 1, rows = 1, gap = 1 }, function()     -- what it is of, where there is room
                        ui.button("timer_open", { label = w >= 440 and "{timer}  {timer_for}" or "{timer}", icon = "timer", kind = "tonal" })
                    end)
                end)
            end
            if w < 700 then return pill() end
            ui.split({ dir = "row", sizes = { "1*", 320, "1*" }, gap = 0, pad = 0 }, function()
                ui.label("")
                pill()
                ui.label("")
            end)
        end })
        key(at < 3 and "to_" .. ROAD[at + 1], { icon = "forward" })
        key("more", { alone = true })
    end)
end

-- What stands over a place: a warning, a lost link. (A running timer is in its bar.)
local function strip()
    ui.group("", { look = "card", size = "large", pad = 4, align = "center" }, function()
        ui.row("warned", { shown = "warned" }, function() ui.label("{warned}", { tone = "danger", icon = "warn" }) end)
        ui.row("lost", { shown = "link!=ok && !word && !warned" }, function()
            ui.label("{link|map LINKS}", { tone = "danger", icon = "wifi_off" })
        end)
        ui.row("word", { shown = "word && !warned" }, function() ui.label("{word}", { icon = "warn" }) end)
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

-- The sizes of `head` in w x h. Where the words stand high on a wall they follow each other from the
-- top, the last with the room that is left.
local function head_sizes(head, w, h)
    local sizes = tree_sizes(head, head[1] == "row" and w or h, least_of, 0)
    if not have.up or head[1] == "row" then return sizes end
    for i = 1, #sizes - 1 do
        local part = PARTS[head[i + 2]]
        local high = part and part.deep(w - 2 * OPEN, sizes[i] - 2 * LEAN, have) or sizes[i]
        local much = math.min(sizes[i], math.tointeger(high // 1) + 5 * LEAN)
        sizes[i], sizes[#sizes] = much, sizes[#sizes] + sizes[i] - much
    end
    return sizes
end

-- Where the words of `node` stand, all of it open, in w x h at (x, y): { left, right, foot } each, in
-- pixels at 1x.
local function words_of(node, x, y, w, h, out, sizes)
    if type(node) == "string" then
        local part = PARTS[node]
        local far, high = part.reach(w - 2 * OPEN, h - 2 * LEAN, have), part.deep(w - 2 * OPEN, h - 2 * LEAN, have)
        out[#out + 1] = { x + OPEN + 8 * STEP, x + OPEN + far + 12 * STEP, y + ((have.up or part.high) and LEAN + high or (h + high) // 2) }
        return out
    end
    local row = node[1] == "row"
    for i, v in ipairs(sizes or tree_sizes(node, row and w or h, least_of, 0)) do
        words_of(node[i + 2], x, y, row and v or w, row and h or v, out)
        if row then x = x + v else y = y + v end
    end
    return out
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

-- Home: the bar and what stands on the page itself on the theme's scene, the rest under it.
local function home_body(taken)
    local _, _, pw, ph = content_rect()
    local w, h, head, rest, tall = home_plan()
    local rw = home_room()
    if head_w ~= pw or head_h ~= tall * FS then
        head_w, head_h = pw, tall * FS      -- the beat draws it
    end
    if scene and #head > 2 and not taken then
        said_was = nil
        function stood()
            local far, words = 0, words_of(head, 0, NAV, w, tall - NAV, {}, head_sizes(head, w, tall - NAV))
            for _, at in ipairs(words) do
                far = math.max(far, at[2] - 12 * STEP)      -- the words alone, without the air round them
                for i = 1, 3 do at[i] = at[i] * FS end
            end
            clear = { left = tall >= 230, right = w - far >= scene:keeps(tall), words = words }
        end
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
                local under = tall - NAV - (taken and STRIP or 0)
                if #head > 3 then stand(head, w, under, 0, 0, head_sizes(head, w, under))
                elseif #head > 2 then stand(head[3], w, under, 0) end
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
local restyled = false              -- the pages under this one are in another theme
local alone = false                 -- nothing is open over the page under them all
local over = 0                      -- 1 while a page is open over the place
local open_page = nil               -- which, where it is built by the room it has
local opened = {}                   -- the pages that came over a place
do
    local page = ui.page
    function ui.page(name, build, o)
        if o and o.shown == "page_shown" then       -- come to, or come back to from one over it
            o.shown = "over_" .. name
            ui.hook(o.shown, function()
                open_page = opened[name] and name or nil
                fit.over()
                if name == "warning" or name == "bell" then ui.post(name .. "_stands") end
            end)
        end
        return page(name, function(...)
            local place = name == "home" or name == "house" or name == "apps"
            fit.as = not place and name ~= "night" and fit.less[fit.room()] or nil
            if place then fit[0] = fit.room() else fit[1] = name == open_page and fit.room() or nil end
            build(...)
            fit.as = nil
        end, o)
    end
end
local tree = nil                    -- Home's, while it is arranged

-- The place shown, whether a page is open over it, and what asking has come to.
function where_now() return ("%s %d %s"):format(here, over, s.said) end

local calm = 0                      -- the beats Home has shown with nobody touching it
local homing = { quiet = 0, idle = 0 }        -- the ms nobody touched the console, and the seconds it says so
local function touched()
    calm, homing.quiet = 0, 0
end

-- A page over the place shown, and back from it.
local function open(page)
    over, open_page, s.roam, fit.fresh, opened[page] = 1, page, false, true, true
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

-- The page shown, built again for the surface it stands on now: the window made larger, the glass
-- turned, or a page over a place, which has the console's bar where the place hides it. What was
-- being arranged is kept, and Home shows it.
function fit.ok()
    local is, r = fit.room(), fit.less[fit.room()]
    return fit[over] == nil or fit[over] == is or over == 1 and r ~= nil and fit[1] == r[3] .. "x" .. r[4]     -- (the bar comes)
end
local function fit_again()
    local fresh = fit.fresh
    if fresh and over == 1 and open_page ~= "ask" then fit.learn() end      -- (its keyboard takes room as well)
    fit.beats, fit.fresh, fit[over] = 0, false, fit.room()
    if here == "start" then return end
    if over == 0 then
        local place = here
        ui.pop()
        here = "start"
        return go(place)
    end
    if tree and not fresh then return shut() end
    local page = open_page
    if page then
        ui.pop()
        ui.push(page)
    end
end

-- The page is built for the size it has once that stands still, or on a beat while it doesn't; one that
-- has just come over a place, at once: that is the bar.
ui.hook("sized", function()
    if fit.fresh and over == 1 and not fit.ok() then return fit_again() end
    ui.after(60, "sized_still")
end)
ui.hook("sized_still", function()
    if not fit.ok() then fit_again() end
    fit.look = (fit.look or 0) - 1          -- the first frames of a page over a place: the bar comes, then a keyboard
    if over == 1 and fit.look > 0 then ui.after(1, "sized_still") else fit.fresh = false end
end)

local function beside(d)
    for i, p in ipairs(ROAD) do
        if p == here and ROAD[i + d] then return go(ROAD[i + d]) end
    end
end

-- a place on top, and a page over one: pushed, or come back to, by the console's Back too
ui.hook("place_shown", function()
    alone, over, s.roam = false, 0, true
    if tree or restyled then ui.after(1, "arranged_out") elseif not fit.ok() then ui.post("sized") end
    touched()
end)
function fit.over(page)
    alone, over, s.roam, open_page = false, 1, false, page or open_page
    if fit.fresh then
        fit.look = 10
        ui.after(1, "sized_still")
    end
    touched()
end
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
-- Home again after a while from a place and from a page over one, but not from what somebody is in the
-- middle of: a recipe, a timer that rings, a warning, the night clock, arranging, the setup, words
-- half typed or a question on its way. A question of doors.lua ends by itself.
do
    local LEAVES = { room = true, more = true, guard = true, rung = function() return s.timing end,
                     ask = function() return s.said == "told" or s.said == "ask" and s.question == "" end }
    function homing.tick(ms)
        local _, _, _, held = touch()
        local idle = moybyte.idle and moybyte.idle() or 0       -- (whole seconds)
        local moved = held or idle < homing.idle                      -- a finger, a key or a pad
        homing.quiet, homing.idle = moved and 0 or homing.quiet + ms, idle
        if not IDLE or homing.quiet < IDLE or here == "start" then return end
        if over == 1 then
            local leaves = LEAVES[open_page]
            if not leaves or leaves ~= true and not leaves() then return end
            asks_for = nil
            shut()
            over = 0
        elseif here == "home" then
            return
        end
        homing.quiet = 0
        go("home")
    end
    local BACK = { 60, 180, 600, 0 }                            -- seconds; 0 never
    function homing.is(secs)
        IDLE = secs > 0 and secs * 1000 or nil
        s.back_in = secs == 0 and "Never" or secs == 60 and "1 minute" or secs // 60 .. " minutes"
    end
    ui.action("back_after", "Back to Home after", function()
        local at = prefs.get("back") or BACK[2]
        local n = BACK[1]
        for i, secs in ipairs(BACK) do if secs == at then n = BACK[i % #BACK + 1] end end
        prefs.set("back", n)
        homing.is(n)
    end)
end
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
    local tall = 120 * STEP
    local high = side and math.min(tall * 3 // 2, h // FS - 3 * GAP) or tall
    local small = side and w // FS < 400                -- its lamps need more of it than its own light
    local both = w // FS - 3 * GAP
    local wide = not side and both + GAP or small and both * 3 // 5 or both // 2        -- the lamps' column
    local function key() light_key("l" .. the_room, "room_light", the_room, "{l" .. the_room .. "_is=on?All off:On}") end
    local function level()
        ui.group("", { align = "center" }, function()
            ui.slider("lev" .. the_room, { label = "", look = "seek", lo = 0, hi = 100, on = "lev_moved" .. the_room })
        end)
    end
    local function head()
        if small then                       -- one under the other; its name is the page's
            return ui.group("", { look = "card", size = "large", pad = PAD }, function()
                ui.split({ dir = "col", sizes = { "1*", "1*", KEY }, gap = 4, pad = 0, align = "center" }, function()
                    ui.group("", { align = "center" }, function()
                        ui.label("{the_level}", { face = "display", scale = display_scale(90, 40, 40, 6), align = "center" })
                    end)
                    level()
                    key()
                end)
            end)
        end
        ui.group("", { look = "card", size = "large", pad = PAD, align = "center" }, function()
            ui.split({ dir = "row", sizes = { "1*", 110 * STEP }, gap = GAP, pad = 4 }, function()
                ui.split({ dir = "col", sizes = { "1*", KEY }, gap = 4, pad = 0 }, function()
                    ui.group("", { align = "center" }, function()
                        ui.label("{the_room}", { face = "title" })
                        ui.label("{the_level}", { face = "display", scale = display_scale(180 * STEP, high - 2 * PAD - KEY - 36 * STEP, 40, 6) })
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
            ui.grid({ cols = 3, rows = 1, gap = GAP }, function()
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
        lamps(h // FS - low)
        if whites then white() end
        keys(1, function() ui.button("room_shut") end)
    end
    if side then
        return ui.split({ dir = "row", sizes = small and { "2*", "3*" } or { "1*", "1*" }, gap = GAP, pad = GAP }, function()
            ui.split({ dir = "col", sizes = { high, "1*" }, gap = GAP, pad = 0 }, function()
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

-- An answer in steps (steps.lua) is a page of its own, a step at a time, what it needs under them.
local recipe = {}

-- The least display scale words are read at: a panel's from the counter, a small console's in the hand.
local function least_scale()
    local _, _, w, h = content_rect()
    return math.min(w, h) >= 500 and 3 or 2
end

-- The largest display scale at which `text` fits w x h pixels.
local function fitting(text, w, h)
    local low = least_scale()
    for n = 8, low, -1 do
        if STEPS.tall_at(text, n, w) <= h then return n end
    end
    return low
end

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
    for _, step in ipairs(recipe) do clock = clock or not s.low and step.secs > 0 end
    local function fits(n, needs)
        local room = h - (clock and 20 * n + 28 * STEP * FS or 0) - (s.needs == "" and 0 or STEPS.tall_at(s.needs, needs, w))
        for _, step in ipairs(recipe) do
            if STEPS.tall_at(STEPS.kept(step.text), n, w) > room then return false end
        end
        return true
    end
    local low = least_scale()
    s.step_size, s.needs_size = low, low - 1
    for n = 6, low, -1 do
        for needs = 3, low - 1, -1 do
            if fits(n, needs) then
                s.step_size, s.needs_size = n, needs
                return
            end
        end
    end
end

local timer_key
local function show_step(n)
    s.step_no, s.first_step, s.last_step, s.step_at = n, n == 1, n == #recipe, "s" .. (n - 1) % 9 + 1
    s.step, s.step_secs, s.step_wait = STEPS.kept(recipe[n].text), recipe[n].secs, STEPS.span(recipe[n].secs)
    timer_key()
end

local asking, waited = 0, 0         -- which question is out, and since when
local function answered(text)
    if not text then
        s.step_size = 2 * FS
        s.said, s.answer = "told", "No answer: the connection to your home was lost."
        return
    end
    local got = STEPS.read(text)
    if not got then
        text = STEPS.plain(text)
        local _, _, w, h = content_rect()
        s.step_size = math.min(3 * FS, fitting(text, w - 6 * GAP * FS, h - 200 * FS))
        s.said, s.answer = "told", text
        return
    end
    recipe = got.steps
    s.dish = got.title ~= "" and got.title or s.asked
    s.needs, s.steps, s.said = STEPS.kept(table.concat(got.needs, " \u{b7} ")), #recipe, "ask"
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
    if not src then return end          -- (the line is on its way back from the service)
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
    if not src then return end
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
            local small = select(4, content_rect()) // FS < 240         -- the answer needs all of it
            ui.group("", { look = "card", size = "large", pad = small and 4 or 2 * GAP, gap = 8, align = "center" }, function()
                if not small then ui.label("{asked}", { align = "center", tone = "dim" }) end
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
    local function tries(cols, rows)
        keys(cols, function()
            for i, q in ipairs(try) do ui.button("ask_try", { arg = i, label = q }) end
        end, rows)
    end
    ui.switch("said", {
        ask = function()
            if not across and h // FS < KEY + 20 + BAR + n * (tall + GAP) + 2 * GAP then
                return asked_page({ "1*" }, function() ui.group("", { size = "large", pad = 0, gap = GAP }, function()
                    for i, q in ipairs(try) do ui.button("ask_try", { arg = i, label = q }) end
                end) end, true)
            end
            asked_page({ across and tall or (tall + GAP) * n - GAP, "1*" }, function()
                tries(across and n or 1, across and 1 or n)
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
        return { face = STEP == 2 and "display" or "title", scale = STEP == 2 and 2 or nil, tone = "value", caps = true, shown = shown }
    end
    local gap, pad = airs()
    local function card()
        ui.group("", { look = "card", size = "large", pad = pad, gap = 8, align = "center" }, function()
            ui.label("Step {step_no} of {steps}", heading())
            ui.label("{step}", { face = "display", scale = "{step_size}", wrap = "word", lines = 8 })
            ui.label("Timer of step {timer_step}", heading("timed_apart"))
            ui.label("{timer}", { face = "display", icon = "timer", scale = "{step_size}", tone = "value", shown = "timing" })
            ui.label("You need", heading("needed"))
            ui.label("{needs}", { face = "display", scale = "{needs_size}", wrap = "word", lines = 5, tone = "dim",
                                  shown = "needed" })
        end)
    end
    local each = { _ = card }       -- a step starts at its head, however far down the last one stood
    for i = 1, math.min(#recipe, 8) do each["s" .. i] = card end
    ui.split({ dir = "col", sizes = { "1*", KEY }, gap = gap, pad = gap }, function()
        ui.switch("step_at", each)
        keys(4, function()
            local plain = select(3, content_rect()) // FS < 400 and "" or nil       -- the words alone where it is narrow
            ui.button("recipe_done")
            ui.button("timer_key", { label = "{timer_does}", icon = plain or "timer", kind = "tonal" })
            ui.button("step_prev", { icon = plain })
            ui.button("step_next", { icon = plain, kind = "primary" })
        end)
    end)
end, { title = "{dish}", shown = "recipe_shown" })

-- It is come back to from the timer over it, too.
ui.hook("recipe_shown", function() fit.over("recipe") end)

-- -- a timer --------------------------------------------------------------------

local ends = 0
-- A step's key: it starts the step's wait, and stops the one that runs, whichever step it is of.
function timer_key()
    s.timer_does = s.timing and "Stop" or s.step_wait
    s.timed_apart = s.timing and s.timer_step ~= s.step_no
    s.bar_is = s.timing and "timer" or "dots"
end
ui.action("timer_key", "Start a timer", function()
    if s.timing then
        s.timing = false
    else
        ends = moybyte.clock() + s.step_secs
        s.timer, s.timer_for, s.timer_step, s.timing = s.step_wait, s.dish, s.step_no, true
        s.timer_text = s.step
    end
    timer_key()
end, { when = "step_secs || timing", off = "hide" })
ui.action("timer_stop", "Stop", function()
    s.timing = false
    timer_key()
    shut()
end, { icon = "timer" })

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
    local two = h > w or w < 440
    return w - 2 * CUT, h - (two and 2 or 1) * (BAR + CUT) - 2 * CUT, two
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
    -- its keys take room Home has: all the parts are there all the same, each a little smaller
    local mw, mh = tree_least(tree, least_of, CUT)
    mw, mh = math.min(1, w * 0.9 / mw), math.min(1, h * 0.9 / mh)
    local function pane(node, pw, ph, props)
        local lw, lh = tree_least(node, least_of, CUT)
        if type(node) == "string" then
            npane = npane + 1
            cells["c" .. npane] = node
            props.min, props.head, props.still = { lw * mw // 1 | 0, lh * mh // 1 | 0 }, false, true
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
        ui.button(act, { kind = kind, icon = (w < 440 or not two and w < 560) and "" or nil })     -- the words alone where it is narrow
    end
    local function four()
        for _, act in ipairs({ "cut_beside", "cut_under", "cell_swap", "cell_away" }) do key(act) end
    end
    local function done() key("arranged", "primary") end
    ui.split({ dir = "col", sizes = two and { BAR, "1*", BAR } or { "1*", BAR }, gap = CUT, pad = CUT }, function()
        if two then
            ui.split({ dir = "row", sizes = { 96, "1*", 96 }, gap = 6, pad = 0, align = "center" }, function()
                row(1, function() key("arrange_undo") end)
                ui.group("", { size = "large", pad = 0, align = "center" }, function() ui.label("Arrange", { align = "center", caps = true }) end)
                row(1, done)
            end)
        end
        if type(tree) == "string" then          -- a part alone is a cell to hold, too
            ui.panes("row", "s0", { focused = "at", gap = CUT }, function() pane(tree, w, h, { grow = true }) end)
        else
            pane(tree, w, h, { focused = "at" })
        end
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

-- -- the theme ------------------------------------------------------------------

-- The page in the console's theme, whenever that moves. It is built again only for other margins.
local theme_was, shape_was = nil, nil
local function dress()
    DESK = ui.sys.desk
    local is = theme.gen()
    if is == theme_was then return end
    theme_was = is
    LOOK, dark = Look(), not theme.light()
    scene, scene_is = Scene(LOOK), ""
    have.look, have.scene, have.up = LOOK, scene ~= nil, scene and scene.up
    if not scene then s.scene, scene_step = nil, nil end
    local _, _, w, h = content_rect()
    airy(w, h)
    local shape = { tostring(have.scene), tostring(have.up) }
    for _, k in ipairs({ "here", "chip", "loud", "edge", "gap", "pad", "keys" }) do shape[#shape + 1] = tostring(LOOK[k]) end
    for id, v in pairs(LOOK.shares or {}) do shape[#shape + 1] = id .. v end
    table.sort(shape)
    shape = table.concat(shape, " ")
    if shape_was and shape ~= shape_was then
        restyled = over == 1        -- the place under it, once this one is shut
        fit_again()
    end
    shape_was = shape
end
ui.hook("moving_is", function() prefs.set("still", not s.moving) show_scene() end)

-- -- the first setup ------------------------------------------------------------

local function begin(list)
    have = { rooms = {}, lamps = {}, players = {}, warns = {}, guards = {}, bells = {}, known = {}, said = s, look = LOOK, scene = scene ~= nil, up = scene and scene.up, talks = type(prefs.get("talker")) == "string" }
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
        elseif it.kind == "guard" then
            have.guards[#have.guards + 1] = it.id
            s.guards:put({ id = it.id, name = it.name, word = "", icon = "lock" })
        elseif it.kind == "bell" then have.bells[#have.bells + 1] = it.id
        elseif it.kind == "warns" then
            have.warns[#have.warns + 1] = it.id
            s.warners:put({ id = it.id, name = it.name, word = "" })
        end
    end
    -- every row in its place before the first answer
    for i, room in ipairs(have.rooms) do
        if i <= FIGURES then s["t" .. i], s["t" .. i .. "_note"] = "", "" end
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

local signed = false                    -- the source stands on a sign-in
local awaits = false                    -- the service's "yours" is waited for
local function connect()
    local talker, all = prefs.get("talker"), { table.unpack(have.lamps) }
    for _, room in ipairs(have.rooms) do
        all[#all + 1] = room.temp
        all[#all + 1] = room.damp
    end
    for _, id in ipairs(have.players) do all[#all + 1] = id end
    for _, id in ipairs(have.warns) do all[#all + 1] = id end
    for _, id in ipairs(have.guards) do all[#all + 1] = id end
    for _, id in ipairs(have.bells) do all[#all + 1] = id end
    all[#all + 1] = have.sky
    if src then src:close() end
    signed = let_in() ~= OUT
    src = HomeAssistant({ address = s.address, secret = "home", all = all, heard = heard, unheard = unheard,
                          talker = type(talker) == "string" and talker or nil, held = true })
    watch(here)
    -- its line waits for the service to have closed its own (watch.lua)
    local call = {}
    for i, id in ipairs(calling()) do call[i] = { id, names[id] or id } end
    if JSON.text(call) ~= JSON.text(prefs.get("calls") or {}) then prefs.set("calls", call) end    -- the service's, short to read
    ui.post("deaf_not")
    if #call > 0 or s.housed then moybyte.service_start() end
    awaits = moybyte.send(ME, "take", callers.known()) > 0
    if awaits then ui.after(1500, "line_free") else src:go() end
end
local passed_on = {}                    -- the warnings the service told nobody of yet
ui.hook("line_free", function()
    ui.cancel("line_free")
    awaits = false
    local now = passed_on
    passed_on = {}
    for _, it in ipairs(now) do heard(it) end
    if src then src:go() end
end)
-- (One that comes late, from a service the console had paused, is of before this window's own line
-- opened: what that said since holds, and only where it says nothing is what was told nobody taken.)
ui.hook("deaf_is", function() s.deaf = true end)
ui.hook("deaf_not", function() s.deaf = false end)
moybyte.on("deaf", function() ui.post("deaf_is") end)        -- (the service isn't let in: nobody tells while this page is away)
moybyte.on("yours", function(_, known, untold)
    if awaits then
        callers.knows(known)
    elseif src and src.line and src.line.up then
        return
    end
    passed_on = type(untold) == "table" and untold or {}
    ui.post("line_free")
end)
local function hand_over()
    if src and moybyte.send(ME, "gone", callers.known()) > 0 then
        src:close()
        src = nil
    end
end
moybyte.on("who", function()
    if not away then return src and moybyte.send(ME, "here", callers.known()) end
    if src then return hand_over() end
    moybyte.send(ME, "gone", callers.known())       -- (a service that began since, or that never got it)
end)

function home_now() return { rooms = have.rooms, lights = lights, doors = doors, word = s.word, sky = have.sky, shown = s, look = LOOK, src = src and src.link } end     -- for the tests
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
            if not kept[it.id] and it.kind ~= "talker" and it.kind ~= "damp" and not it.many and it.of ~= "Signal" then fresh[#fresh + 1] = it end
        end
        news = #fresh > 0 and list or nil
        s.news = #fresh == 0 and "" or #fresh == 1 and "1 new thing" or #fresh .. " new things"     -- (a longer word is left out of a small glass)
    end)
end

local waits, was_let                    -- a sign-in the person was sent to; how it stood
local renewed = Renewals()
local let_was                           -- how the sign-in stood when last looked at
local admin, asked_at = "ask", 0        -- whether a typed token is an administrator's: "ask", "asked", "tell"
local NOT_SIGNED = "This screen isn't signed in. Sign in again."
local had_typed = false                 -- a typed token was in use as the sign-in began
local ADMIN = "That's an admin account. This screen needs a normal one. In Home Assistant, open Settings, then "
    .. "People, and add a person for this screen who can log in, with Administrator turned off."
local function offered()
    local is = let_in()
    s.offer = (is == WORKS or is == RENEWED) and "signed" or moybyte.secret_has("home") and "typed" or "sign"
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
    if renewed(is, src.link) then connect() end
    return (is == OUT or is == ENDED) and "out" or src.link == "refused" and "lost" or nil
end
-- Whose a typed token is, asked once the home's line is up. One typed before anybody asked is told
-- once and stays; an administrator's that Setup couldn't ask about goes.
local function admin_said()
    if not src or away or s.link ~= "ok" or not s.roam or s.offer ~= "typed" and admin ~= "tell" then return end      -- (Setup asks for itself)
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

local WHAT = { temp = "Temperature", sky = "Weather", player = "Speaker", warns = "Warning",
               lock = "Lock", garage = "Garage door", gate = "Gate", door = "Door", alarm = "Alarm",
               Doorbell = "Doorbell", Button = "Button", Signal = "On or off" }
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
        if not t and (it.many or it.kind == "guard" or it.kind == "bell") then off[it.id] = true end     -- (never picked for the person)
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
                local fresh = again and not before[it.id] and not it.many and it.of ~= "Signal"
                if fresh then top = top + 1 end     -- to be seen first
                table.insert(rows, fresh and top or #rows + 1, { id = it.id, name = it.name, on = not off[it.id],
                    what = (fresh and "New: " or "") .. (it.kind == "lamp" and "Light, " .. it.room or WHAT[it.of] or WHAT[it.kind]) })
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
        or s.offer == "typing" and was_let == OUT and moybyte.secret_has("home")
    local up, why = moybyte.sign_in("home", s.address)
    waits = up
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
        said("Locks, garage doors, alarms and doorbells aren't shown until you tap them.", { tone = "dim" })
        said("Moy Home only changes what is ticked here, and asks each time before it moves a lock, a door or an alarm.", { tone = "dim" })
        said("The doorbell rings over games too, and while Moy Home is closed. A leak, smoke, gas or an alarm that goes "
             .. "off is told the same way. The console's Settings, Services turns that off.", { tone = "dim" })
        said("Just an extra notice. For smoke, gas and fire you need real detectors.", { tone = "dim" })
        said("The clock here says {time}. If that is hours off, choose your time zone in the console's Settings.",
             { icon = "timer", shown = "no_zone" })
    end)
    ui.group("Who answers when somebody asks?", { size = "large", pad = GAP, gap = GAP }, function()
        ui.rows("talkers", {}, function()
            ui.link("talker_is", { label = "{.name}", icon = "{.on?check:minus}" })
        end)
        ui.label("Whoever you choose may do whatever Home Assistant lets it, locks and garage doors too, for a "
                 .. "child as well, and this screen doesn't ask first. Look in its Settings, Voice assistants, Expose. For "
                 .. "recipes alone, choose an assistant that has no device control.", { wrap = "word", lines = 7, tone = "dim" })
        said("A console that should open Moy Home whenever it starts: its Settings, Front page, Start in.", { tone = "dim" })
    end)
    ui.foot(function() ui.button("found_done", { kind = "primary" }) end)
end, { title = "Your home", shown = "page_shown" })

-- -- locks, doors and alarms -------------------------------------------------------

local function tell(line)
    s.word = line
    ui.cancel("word_gone")
    if line ~= "" then ui.after(8000, "word_gone") end
end
local moved_on = nil                    -- its page is to go as soon as it stands on top
local function ask_over()
    s.code = ""
    if over == 1 and open_page == "guard_ask" then
        shut()
        if asks_for then moved_on = true end
    end
end
doors = Guards({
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
        if not (src and src:guard(id, verb, code, done)) then done(nil, "lost") end
    end,
})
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
    open("guard_ask")
end
ui.action("guard_open", "Open", function(row)
    touched()
    asks_for = nil
    local acts = doors.acts(row.id)
    if #acts == 0 then return tell((names[row.id] or row.name) .. ": " .. doors.word(row.id)) end
    if #acts == 1 then return ask_about(row.id, acts[1][1]) end
    asks_for = row.id
    show_acts()
    open("guard")
end, { takes = "row" })
ui.action("guard_act", "Ask", function(row) if asks_for then ask_about(asks_for, row.id) end end, { takes = "row" })
ui.action("guard_shut", "Close", function() asks_for = nil shut() end)
ui.action("guard_no", "No", function() doors.drop() end)
ui.action("guard_yes", "Yes", function() doors.yes(s.code) end, { when = "yes_on", off = "grey" })
ui.hook("guard_shown", function()
    touched()
    alone, over, s.roam, open_page = false, 1, false, "guard"
    if moved_on then ui.after(1, "guard_done") end
    moved_on = nil
end)
ui.hook("guard_done", function() if open_page == "guard" and over == 1 then asks_for = nil shut() end end)
ui.hook("ask_shown", function()
    touched()
    alone, over, s.roam, open_page = false, 1, false, "guard_ask"
    if not doors.now() then return ui.after(1, "ask_done") end
    ui.focus("guard_no")
end)
-- (A question over in the frame it opened in is off the glass by now: only a page that still stands goes.)
ui.hook("ask_done", function() if open_page == "guard_ask" and over == 1 and not doors.now() then shut() end end)
-- The beat's: how long the question has stood, and whether Yes counts yet.
local coded = ""
local function guard_beat(ms)
    doors.tick(ms)
    local q = doors.now()
    if not q then return end
    if away or over ~= 1 or open_page ~= "guard_ask" then return doors.drop() end      -- (the console's Back, a warning)
    if s.code ~= coded then coded = s.code doors.typed() end
    local on = doors.ready() and (not q.code or s.code ~= "")
    if s.yes_on ~= on then s.yes_on = on end
end

-- An alarm turned off has more than one thing to ask of it.
ui.page("guard", function()
    ui.split({ dir = "col", sizes = { "1*", BAR }, gap = GAP, pad = GAP }, function()
        ui.scroll("acts", function()
            ui.group("", { size = LARGE and "large" or nil, gap = GAP }, function() said("Now: {guard_is}") end)
            ui.group("", { size = "large", gap = GAP }, function()
                ui.rows("guard_acts", {}, function() ui.link("guard_act", { label = "{.word}" }) end)
            end)
        end)
        keys(1, function() ui.button("guard_shut") end)
    end)
end, { title = "{guard}", shown = "guard_shown" })
ui.page("guard_ask", function()
    local q = doors.now() or {}
    ui.split({ dir = "col", sizes = { "1*", BAR }, gap = GAP, pad = GAP }, function()
        ui.scroll("question", function()
            ui.group("", { size = LARGE and "large" or nil, gap = GAP }, function()
                headed("{ask_first}")
                said("{ask_is}", { tone = "dim" })
                if q.code then said("Home Assistant wants its code for this. It is not kept here.") end
            end)
            if q.code then
                ui.group("", { size = "large", gap = GAP }, function()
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
end, { title = "Moy Home", shown = "ask_shown" })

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
    local lives = scene and own_surface()
    local rows = ((lives and 5 or 4) + (moybyte.house and 1 or 0) + (#have.bells > 0 and 1 or 0)) * math.max(BAR, ROW) + 3 * PAD + ROW
    rows = math.min(rows, select(4, content_rect()) // FS - BAR - 4 * GAP)      -- they scroll in less
    ui.split({ dir = "col", sizes = { rows, BAR, "1*" }, gap = GAP, pad = GAP }, function()
        ui.group("", { look = "card", size = "large", pad = PAD, align = "center" }, function()
            said("Moy Home can't show you notices while another app is open. Open Setup and sign in again.", { tone = "danger", shown = "deaf" })
            ui.link("arrange", { label = "Arrange Home", icon = "layout" })
            ui.link("night", { label = "Night clock", icon = "sleep" })
            ui.link("again_open", { label = "Setup", icon = "settings", value = "{news}" })
            ui.link("back_after", { label = "Back to Home after", icon = "home", value = "{back_in}" })
            said("Over another app or a game, not before 10 minutes.", { tone = "dim" })
            if #have.bells > 0 then ui.toggle("hushed", { label = "Quiet doorbell at night", icon = "bell", on = "hushed_is" }) end
            if lives then ui.toggle("moving", { label = "Moving picture", icon = "art", on = "moving_is" }) end
            if moybyte.house then ui.link("house_open", { label = "This console in Home Assistant", icon = "wifi" }) end
        end)
        keys(1, function() ui.button("more_close") end)
        ui.label("")
    end)
end, { title = "Moy Home", shown = "page_shown" })

-- -- the console in the home ----------------------------------------------------

if moybyte.house then
    local WORDS = { unpaired = "Not added yet.", away = "Added. Home Assistant isn't connected right now.", here = "Connected.",
                    old = "This Home Assistant is too old: it takes 2026.10 or newer." }
    local ours, word = false, nil           -- whether the window has the device, for the console's page; what was said last
    local function is(w) s.house_is, s.house_new = WORDS[w] or "", w == "unpaired" end
    ui.hook("house_said", function() is(s.housed and word) end)
    ui.hook("house_pair", function()
        ours = moybyte.house.open(moybyte.media ~= nil, moybyte.screen_light() ~= nil, true) and moybyte.pair_home() and 0
        ui.after(1000, "house_back")
    end)
    -- The service has the device again once the home has it (and a moment to look round in it), or this
    -- page is left without.
    ui.hook("house_back", function()
        word = moybyte.house.state()
        if ours and (word == "unpaired" and open_page == "house_in" and over == 1 and not away or word == "here" and ours < 5) then
            ours = word == "here" and ours + 1 or 0
            return ui.after(1000, "house_back")
        end
        is(word)
        ours = false
        moybyte.house.close()
        moybyte.service_start()
        moybyte.send(ME, "house", "on")
    end)
    moybyte.on("house", function(from, what)
        if from == "system" or away then return end
        if what ~= "lent" then word = what end
        ui.post(what == "lent" and "house_pair" or "house_said")
    end)
    local function pair()
        if ours then return moybyte.pair_home() end
        if moybyte.send(ME, "house", "lend") == 0 then ui.post("house_pair") end
    end
    ui.action("house_add", "Add to Home Assistant", pair, { icon = "plus", when = "house_new", off = "hide" })
    ui.action("house_end", "Connection", pair, { icon = "settings", when = "house_is && !house_new", off = "hide" })
    ui.action("house_open", "This console in Home Assistant", function()
        ui.pop()
        if not ours then moybyte.send(ME, "house", "how") end
        open("house_in")
        if select(4, content_rect()) // FS < 340 * STEP then ui.focus("housed") end      -- it scrolls there: from its top
    end)
    ui.hook("housed_is", function()
        prefs.set("housed", s.housed)
        if s.housed then moybyte.service_start() end
        moybyte.send(ME, "house", s.housed and "on" or "off")
        is(nil)
    end)
    ui.page("house_in", function()
        ui.split({ dir = "col", sizes = { "1*", BAR }, gap = GAP, pad = GAP }, function()
            ui.group("", { look = "card", size = "large", pad = PAD, gap = GAP }, function()
                ui.toggle("housed", { label = "Show this console", icon = "home", on = "housed_is" })
                said("Home Assistant can then play a sound here, show a message, and turn the screen on, off or brighter.", { tone = "dim" })
                said("It keeps Wi-Fi on, and a battery empties sooner.", { tone = "dim" })
                said("{house_is}", { shown = "house_is" })
                ui.row("house_keys", { shown = "house_is" }, function()
                    ui.button("house_add")
                    ui.button("house_end")
                end)
            end)
            keys(1, function() ui.button("more_close") end)
        end)
    end, { title = "In Home Assistant", shown = "page_shown" })
end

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
    ui.pictures.put("black", { data = PEN.drawing(0, "") })
    s.black = ui.image.own("black")
    ui.pop()
    open("night")
    waking = false
    ui.after(500, "night_look")         -- the finger that opened it is up by then
end, { icon = "sleep" })
ui.page("night", function()
    ui.split({ dir = "col", sizes = { "1*" }, gap = 1, pad = 0 }, function()
        ui.group("", { look = "open", image = "black", size = "large", align = "center" }, function()
            ui.label("{time}", { face = "display", scale = 16, align = "center", tone = "pale" })
            ui.label("{date}", { align = "center", tone = "pale" })
            ui.row("wake", function() ui.button("wake") end)
        end)
    end)
end, { title = "", shown = "page_shown", bar = false })      -- (a dark room: nothing shines over it)

-- -- the start ------------------------------------------------------------------

local beats, unseen = 0, 0              -- `unseen`: the beats another app has been in front
-- The scene lives: a beat moves one thing in it at most, of which the console draws the place and no more
-- (what drifts and falls moves by itself, PEN.move). It stands while a finger is down and a second after, under every other page and where the screen
-- is dimmed or dark, and where the page has no surface of its own.
local function drift()
    local _, _, _, held = touch()
    calm = (held or here ~= "home" or over ~= 0) and 0 or calm + 1
    if calm < 5 or away or not (s.moving and scene_step) or not own_surface() or not moybyte.lit() then return end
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

-- Another app or a game is in front: the home is only listened to, and after AWAY ms that
-- nobody touched the console Home comes back over it, which waits as it is. Not over music, a timer, or a recipe left open, nor over a game that could not be
-- picked up again, which moybyte.front says.
local guards                            -- whether only the sensors that warn are watched
local function left_alone()
    local cooks = over == 1 and (open_page == "recipe" or open_page == "ask")
    if IDLE and not s.timing and not cooks and (moybyte.idle() or 0) * 1000 >= math.max(IDLE, AWAY)
        and not (moybyte.media and moybyte.media.now()) then moybyte.front() end
end
-- (the line goes to the service meanwhile, where one runs)
function _minimise()
    away, unseen = true, 0
    hand_over()
end
function _restore()
    away = false
    if not src and s.link ~= "setup" and s.address ~= "" then ui.post("line_back") end
end
ui.hook("line_back", function() if not src then connect() end end)
moybyte.on("look", function(_, at) if away and moybyte.clock() - at < 3 then moybyte.front() end end)
moybyte.on("rang", function(_, at) if away and moybyte.clock() - at < 3 then ui.post("chime") end end)

-- Somebody is called wherever they are: the screen lights, Home comes to the front, or a notification
-- where what is in front can't be put aside, and sound `n` comes again while page `on` stands, for `secs`.
local AGAIN, ring = 4, nil
local function call(n, on, secs, title, says)
    light()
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
    if untold then call(1, "warning", 600, s.warning, s.warned) end
    untold = false
    if over == 1 and open_page == "warning" then return end
    if over == 1 and open_page == "night" then ui.pop() end
    open("warning")
end)
-- Somebody is at the door: a page for half a minute where Home shows, else a notification over what is
-- in front, which goes on. One ring, one chime.
local function chime()
    local hour = (moybyte.clock(1) or 43200) // 3600 % 24
    if not (s.hushed and (hour >= 22 or hour < 7)) then sfx(2) end
end
ui.hook("chime", chime)
local rings = false                     -- the doorbell's page has its half minute yet
ui.hook("bell", function()
    light()
    chime()
    ui.cancel("bell_over")
    if over == 1 and open_page == "night" and not away then ui.pop() over = 0 end
    if away or over == 1 and open_page ~= "bell" then return moybyte.notify("Someone is at the door", s.rang) end
    ui.after(30000, "bell_over")
    rings = true
    if over == 0 then open("bell") end
end)
ui.hook("bell_over", function()
    rings = false
    ui.post("bell_stands")
end)
ui.hook("bell_stands", function() if not rings and over == 1 and open_page == "bell" then shut() end end)
ui.action("bell_seen", "OK", function() shut() end)
ui.hook("hushed_is", function() prefs.set("hushed", s.hushed) end)
ui.page("bell", function()
    local _, _, w, h = content_rect()
    ui.split({ dir = "col", sizes = { "1*", BAR }, gap = GAP, pad = GAP }, function()
        ui.group("", { size = "large", pad = 0, align = "center" }, function()
            ui.label("Someone is at the door", { face = "display", scale = math.max(2, math.min(w // 130, h // 90)), align = "center", wrap = "word", lines = 3 })
            ui.label("{rang}", { face = "title", align = "center" })
        end)
        keys(1, function() ui.button("bell_seen", { kind = "primary" }) end)
    end)
end, { title = "Doorbell", shown = "page_shown" })

ui.hook("warn_over", function() if over == 1 and open_page == "warning" then shut() end end)
ui.hook("warning_stands", function() if not warns.waits() then ui.post("warn_over") end end)
ui.action("warn_seen", "I have seen it", function()
    warns.seen()
    shut()
end)
ui.page("warning", function()
    local _, _, w, h = content_rect()               -- as large as four kinds on two lines leave it
    ui.split({ dir = "col", sizes = { "1*", BAR }, gap = GAP, pad = GAP }, function()
        ui.group("", { size = "large", pad = 0, align = "center" }, function()
            ui.label("{warning}", { face = "display", scale = math.max(2, math.min(w // 130, h // 90)), tone = "danger", align = "center", wrap = "word", lines = 2 })
            for i = 1, WARN_LINES do ui.label("{warn" .. i .. "}", { face = "title", align = "center", shown = "warn" .. i }) end
        end)
        keys(1, function() ui.button("warn_seen", { kind = "primary" }) end)
    end)
end, { title = "Warning", shown = "page_shown" })

local TICK = 250
local let_is                    -- the word for the link a sign-in has and the source can't know
ui.hook("beat", function()
    ui.after(away and 1000 or TICK, "beat")
    fit.beats = fit.ok() and 0 or fit.beats + 1
    if fit.beats > (fit.fresh and 0 or 1) and not away then fit_again() end
    if tree and over == 1 then cut_moved() end
    dress()
    if ring then ringing() end
    guard_beat(away and 1000 or TICK)
    if not away then homing.tick(TICK) end
    beats = beats + 1
    if beats % (away and 5 or 20) == 0 then left_alone() end
    if beats % (away and 3 or 8) == 0 then let_is = let_in_again() end
    admin_said()
    if away then
        unseen = unseen + 1
        if not src and s.link ~= "setup" and moybyte.service_running() == 0 then connect() end      -- it was stopped
        local line = src and src.line
        if src and #calling() > 0 and not (line and line.up) then        -- where nothing tells of them they are asked for
            if unseen == 1 or not guards then guards = src and (src:watch(calling()) or true) end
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
        if s.link ~= "setup" and s.link ~= is and not (is == "start" and s.link == "ok") then
            s.link = is
            if s.link ~= "ok" and s.link ~= "start" then forget() end
        end
    end
    local now = moybyte.clock(1)
    if now then
        local z = now // 86400
        s.time = ("%02d:%02d"):format(now // 3600 % 24, now // 60 % 60)
        s.no_zone = math.abs(now - moybyte.clock()) < 60        -- no zone chosen, or one where it is right
        local m, d = date_of(z)
        local rest = ", " .. d .. " " .. MONTHS[m]
        s.date, s.date_short = weekday(z) .. rest, weekday(z):sub(1, 3) .. ", " .. d .. " " .. MONTHS[m]:sub(1, 3)
        show_scene()
        drift()
    else
        s.time, s.date = "--:--", "The clock isn't set yet"
        s.date_short = s.date
    end
    local stands = (s.warned ~= "" or s.word ~= "" or s.link == "lost" or s.link == "wifi" or s.link == "refused" or s.link == "out") and "yes" or "no"
    if s.over ~= stands then s.over = stands end
    if s.said == "wait" then
        local gone = moybyte.clock() - waited
        s.waiting = thinking(gone)
    end
    if s.timing then
        local left = ends - moybyte.clock()
        if left <= 0 and not away and over == 1 and open_page == "warning" and warns.waits() then
            s.timer = STEPS.span(0)     -- the warning first: its page and its sound stand until somebody saw it
        elseif left <= 0 then
            s.timing = false
            timer_key()
            homing.timer("up", "Time's up")
            call(0, "rung", 60, "Time's up", s.timer_for)
        else
            s.timer = STEPS.span(left)
            if s.rung_is == "left" then s.timer_says = s.timer end
        end
    end
end)

-- The timer's page, as large as a step: how long there is left, and then that it is up.
function homing.timer(is, says)
    s.rung_is, s.timer_says = is, says
    local _, _, w, h = content_rect()
    local gap, pad = airs()
    w, h = w - 2 * (gap + pad + 12 * STEP) * FS, h - (KEY + 3 * gap + 2 * pad + 40 * STEP) * FS
    for n = 6, least_scale(), -1 do
        s.rung_size = n
        if STEPS.tall_at("Time's up", n, w) + STEPS.tall_at(s.timer_for, n - 1, w) + STEPS.tall_at(s.timer_text, n, w) <= h then break end
    end
    s.rung_under = s.rung_size - 1
    if over == 0 or open_page ~= "rung" then open("rung") end
end
ui.action("timer_open", "The timer", function() homing.timer("left", s.timer) end)
ui.action("rung_ok", "OK", function() shut() end)
ui.action("rung_shut", "Close", function() shut() end)
ui.hook("rung_shown", function() fit.over("rung") end)
ui.page("rung", function()
    local gap, pad = airs()
    ui.split({ dir = "col", sizes = { "1*", KEY }, gap = gap, pad = gap }, function()
        ui.group("", { look = "card", size = "large", pad = pad, gap = 8, align = "center" }, function()
            ui.label("{timer_says}", { face = "display", icon = "timer", scale = "{rung_size}", tone = "value" })
            ui.label("{timer_for}", { face = "display", scale = "{rung_under}", wrap = "word", lines = 3, tone = "dim" })
            ui.label("{timer_text}", { face = "display", scale = "{rung_size}", wrap = "word", lines = 8 })
        end)
        ui.switch("rung_is", {
            left = function() keys(2, function()
                ui.button("rung_shut")
                ui.button("timer_stop", { kind = "tonal" })
            end) end,
            up = function() keys(1, function() ui.button("rung_ok", { kind = "primary" }) end) end,
        })
    end)
end, { title = "Timer", shown = "rung_shown" })

-- Apps: what is installed here, the apps and then the games (moybyte.installed), each by its
-- cover. Without the console's leave to see that the place says where they are.
local covers, have_covers = {}, {}      -- the ids whose picture is still to be read, and those read
local installed = ""                    -- the list as last heard
function show_shelf()
    local all, now = moybyte.installed() or {}, ""
    for _, c in ipairs(all) do now = now .. c.id .. "\t" .. c.kind .. "\t" .. c.name .. "\n" end
    if now == installed then return end
    installed = now
    local rows = {}
    for _, c in ipairs(all) do
        local id, name, game = c.id, c.name, c.kind == "game"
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
    s.moving, s.hushed, s.housed = prefs.get("still") ~= true, prefs.get("hushed") == true, prefs.get("housed") == true
    homing.is(math.tointeger(tonumber(prefs.get("back")) or 180) or 180)
    dress()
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
