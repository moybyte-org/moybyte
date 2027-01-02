-- What Moy Home knows and shows: three places in a row, Apps <- Home -> House, the one in the
-- middle the person's own to arrange. parts.lua has the parts, tree.lua where
-- they stand, service.lua, the other half, where what they show comes from.

PINS = {                            -- the apps the first page has a key for
    { id = "artwork", name = "Paint", icon = "brush" },
    { id = "myart", name = "My Art", icon = "art" },
}
APPS = {}                           -- what a key of the page opens, by its id: { name =, icon = }
-- The page the first setup makes, upright and on its side, each part that
-- finds nothing in this home left out, until the person arranges it.
FIRST = {
    up = { "col", { 22, 17, 23, 22, 10 }, "clock", "weather", "temps", "music", { "row", { 8, 6, 6 }, "ask", "app:artwork", "app:myart" } },
    side = { "col", { 44, 40, 16 }, { "row", { 1, 1 }, "clock", "weather" }, { "row", { 4, 3 }, "temps", "music" },
             { "row", { 8, 6, 6 }, "ask", "app:artwork", "app:myart" } },
}
TREES = {}
HOUSE = { "doors", "lights", "speakers", "music", "picks", "days", "warns" }
have = { rooms = {}, lamps = {}, players = {}, warns = {}, guards = {}, bells = {} }
names, off = {}, {}           -- a thing's name by its id; the things not to show

ui.app("Moy Home", { icon = "moyhome" })
LINKS = { setup = "", start = "Looking for your home", ok = "",
          lost = "No connection to your home. Trying again.",
          wifi = "This console has no Wi-Fi. Trying again.",
          refused = "Your home no longer takes this screen's token. Open Setup and sign in.",
          out = "This screen isn't signed in to Home Assistant. Sign in again in Setup." }
ui.labels("LINKS", LINKS)
local STATE = {
    time = "", date = "", date_short = "", none = "",
    sky_now = "", sky_look = "", sky_today = "", words = "", sky_icon = "",
    temps = ui.model { key = "id", id = "", name = "", now = "" },
    players = ui.model { key = "id", id = "", name = "", line = "", volume = "" },
    days = ui.model { key = "id", id = "", day = "", temps = "", line = "", icon = "" },
    picks = ui.model { key = "id", id = "", name = "" },
    room_k = "", room = "", song = "", singer = "", playing = false, volume = 0, cover = ui.IMAGE,
    black = ui.IMAGE,               -- under the night clock, in every theme
    scene = ui.IMAGE,                 -- the theme's sky and hills (scene.lua), behind the clock
    moving = true,                  -- whether it moves, where it can
    behind = "",                    -- a token that still works at the home, told once
    link = ui.enum("setup", "start", "ok", "lost", "wifi", "refused", "out", { init = "setup" }),
    roam = false,                   -- on one of the three places, nothing over it
    -- asking
    question = "", asked = "", answer = "", waiting = "", said = ui.enum("ask", "wait", "told", { init = "ask" }),
    dish = "", needs = "", step = "", step_no = 0, steps = 0,
    step_secs = 0, step_wait = "", timer_step = 0, timer_does = "", timed_apart = false,
    step_at = ui.enum("s1", "s2", "s3", "s4", "s5", "s6", "s7", "s8", "s9", { init = "s1" }),
    first_step = true, last_step = true,
    -- a timer
    over = ui.enum("no", "yes", { init = "no" }), timing = false, no_zone = false, timer = "", timer_for = "",
    bar_is = ui.enum("dots", "timer", { init = "dots" }), rung_is = ui.enum("left", "up", { init = "up" }),
    timer_says = "", timer_text = "",
    warners = ui.model { key = "id", id = "", name = "", word = "" }, warned = "", warning = "", warn_ok = false,
    -- what is asked about first (doors.lua)
    guards = ui.model { key = "id", id = "", name = "", word = "", icon = "" },
    guard = "", guard_is = "", guard_acts = ui.model { key = "id", id = "", word = "" },
    ask_first = "", ask_is = "", code = "", yes_on = false,
    -- the setup
    address = "http://", trouble = "", fresh = false, seeking = false,
    offer = ui.enum("sign", "signed", "typed", "typing", { init = "sign" }),   -- what Setup has a key for
    found = ui.model { key = "id", id = "", name = "", what = "", on = true },
    lamp_at = "", places = ui.model { key = "id", id = "", name = "", on = false },
    talkers = ui.model { key = "id", id = "", name = "", on = false }, talker = "-",
    hushed = false,                 -- the doorbell only lights the screen at night
    housed = false, house_is = "", house_new = false,       -- the console is a device in the home, and how that stands
    rang = "",                      -- what rang
    news = "",                      -- how much the home has that Setup was never asked about
    made = 0,                       -- moves where the pages are to be built of something else (`remake`)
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
s = ui.state(STATE)
have.said = s                       -- what stands on the glass, for a part's `reach`
ui.derive("needed", { cond = "needs" })
ui.derive("needed_low", { cond = "needs && !timing" })          -- a timer takes its room where that is low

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
MONTHS = { "January", "February", "March", "April", "May", "June", "July", "August", "September",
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

function date_of(z)
    z = z + 719468
    local era = z // 146097
    local doe = z - era * 146097
    local yoe = (doe - doe // 1460 + doe // 36524 - doe // 146096) // 365
    local doy = doe - (365 * yoe + yoe // 4 - yoe // 100)
    local mp = (5 * doy + 2) // 153
    return mp + (mp < 10 and 3 or -9), doy - (153 * mp + 2) // 5 + 1
end

function weekday(z) return DAYS[(z + 3) % 7 + 1] end

-- -- what came ------------------------------------------------------------------

items = {}
chosen = false                -- whether the person picked the room, not the music
stays = 0                     -- till when a press holds the part to its speaker, by time()
loud = Asked(function() return time() end)      -- the volume a finger set

function show_room()
    local it = items[s.room_k]
    if not it then return end
    s.room = it.name
    s.playing = it.on or false
    s.song = it.title or (it.on and "Playing" or it.there and "Nothing playing" or "Not there now")
    s.singer = it.artist or ""
    if not loud.keeps(it.id, it, it.volume == s.volume) then s.volume = it.volume or 0 end
    local rows = {}
    for i, p in ipairs(it.picks) do rows[i] = { id = tostring(i), name = p } end
    s.picks:set(rows)
end

-- What the console's theme says of this page, read again whenever the theme moves (`dress`): its
-- margins and its scene, which is behind the clock, and its colours (docs/theme_and_shell_2026-11.md §2).
LOOK, picture = {}, nil
sky_look, scene_is = nil, ""
scene_step = nil              -- moves one thing in the scene that shows
dark = false                  -- the theme's night
away = false                  -- another app is in front
head_w, head_h = 0, 0         -- what the scene stands on, in pixels
clear = {}                    -- which sides of it the words leave free, and the rooms that are lit
stood, said_was = nil, nil    -- measures `clear` for the page that stands, and the words it was measured for
-- Whether the page has a surface of its own (a window on the desk), which a picture that moves
-- draws its place in: on the glass itself the whole page would be drawn for it.
function own_surface() return DESK and select(2, content_rect()) == 0 end
function show_scene()
    if not picture or head_h == 0 then return end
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
    for i = 1, (dark or picture.lamp) and #have.rooms or 0 do rooms = rooms .. (lit[i] == nil and "-" or lit[i] and "1" or "0") end
    PEN.still = not (s.moving and own_surface())
    local is = table.concat({ tostring(PEN.still), rooms, clear.clock, clear.sun, head_w, head_h, hour, sky_look or "", tostring(dark), tostring(clear.left), tostring(clear.right) }, " ")
    for _, at in ipairs(clear.words or {}) do is = is .. " " .. table.concat(at, ",") end
    if is == scene_is then return end
    scene_is = is
    local data
    data, scene_step = picture:at(head_w, head_h, hour, sky_look, dark, clear)
    s.words = picture.pale and "pale" or ""            -- on a sky too dark for the theme's own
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
function show_cover()
    local it = items[s.room_k]
    local want = it and it.picture and (it.id .. (it.title or "")) or ""
    if want == art then return end
    art = want
    if want == "" then
        s.cover = nil
        return
    end
    src:picture(it.id, function(got, why)
        if want ~= art then return end
        if why == "lost" then art = "" end      -- (asked for again as the service is back)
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

the_room = nil                    -- whose page is open, its place in have.rooms
WHITES = { warm = 2700, mid = 4000, cool = 5500 }
local LAMPS_SAY = {
    now = function() return time() end,
    say = function(verb, ids, v, n)
        src:act(ids, verb, v, function(ok)
            if ok then return end
            lights.undo(ids, n)
            tell("The light didn't answer")
        end)
    end,
    missed = function() tell("The light didn't answer") end,
    shown = function(id) show_lamp(id) end,
}
lights = Lights(LAMPS_SAY)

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

doors, asks_for = nil, nil       -- the locks, doors and alarms; the one whose page is open
untold = false                   -- a warning stands that nobody was told of
shows = {}                       -- the rings and warnings whose page is to be told of (watch.lua, "seen")
local WARNS_SAY = {
    raise = function(told)
        untold = untold or not told
        ui.post("warn")
    end,
    calm = function() ui.post("warn_over") end,
}
warns = Warns(WARNS_SAY)
-- Another home, or other things of it: nothing of what stood before is left.
function emptied()
    items, names, chosen, shows, loud = {}, {}, false, {}, Asked(function() return time() end)
    lights, warns, doors = Lights(LAMPS_SAY), Warns(WARNS_SAY), Guards(DOORS_SAY)
    for _, list in ipairs({ s.guards, s.warners, s.players, s.temps, s.days, s.picks }) do list:set({}) end
    s.room_k, s.room, s.song, s.singer, s.playing, s.volume = "", "", "", "", false, 0
    s.sky_now, s.sky_look, s.sky_today, s.sky_icon, s.warned = "", "", "", "", ""
    show_cover()
end
function rang(it)
    s.rang = names[it.id] or it.name
    ui.post("bell", not it.told and it.key or "")
end
function heard(it)
    if not names[it.id] then return end         -- (chosen no more: one of its rows was still on its way)
    items[it.id] = it
    if it.kind == "bell" then return end
    if it.kind == "guard" then doors.heard(it) end
    if it.kind == "warns" then
        warns.heard(it)
    elseif it.of == "alarm" then        -- one that went off
        warns.heard({ id = it.id, name = it.name, there = it.there, on = it.is == "triggered", of = "Alarm", told = it.told })
    end
    if it.kind == "warns" or it.kind == "guard" then
        if it.kind == "warns" then s.warners:put({ id = it.id, name = it.name or names[it.id], word = warns.word(it) }) end
        s.warned = #warns.on > 0 and warns.line(warns.on[1]) .. (#warns.on > 1 and (", and %d more warning%s"):format(#warns.on - 1, #warns.on > 2 and "s" or "") or "") or ""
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
        if s.room_k == "" or (it.on and not chosen and time() > stays and not items[s.room_k].on) then s.room_k = it.id end
        if s.room_k == it.id then
            show_room()
            show_cover()
        end
    end
end

-- A lost link: no old value stays on the glass as if it were now.
function forget()
    lights.forget()
    for id, it in pairs(items) do
        if it.kind ~= "lamp" then heard({ id = id, kind = it.kind, name = it.name, picks = it.kind == "player" and {} or nil,
                group = it.kind == "player" and { id } or nil }) end
    end
    s.sky_today = ""
end
