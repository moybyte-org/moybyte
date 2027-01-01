-- Moy Home begins: the console as a device in the home, the night clock, and what moves with the time.

if moybyte.house then
    local WORDS = { unpaired = "Not added yet.", away = "Added. Home Assistant isn't connected right now.", here = "Connected.",
                    old = "This Home Assistant is too old: it takes 2026.10 or newer." }
    local word                              -- what was said last
    local function is(w) s.house_is, s.house_new = WORDS[w] or "", w == "unpaired" end
    function house_said(w)
        word = w
        is(s.housed and word)
    end
    local function pair() moybyte.house.pair() end
    ui.action("house_add", "Add to Home Assistant", pair, { icon = "plus", when = "house_new", off = "hide" })
    ui.action("house_end", "Connection", pair, { icon = "settings", when = "house_is && !house_new", off = "hide" })
    ui.action("house_open", "This console in Home Assistant", function()
        ui.close("more")
        ui.push("house_in")
        if PLACE_H < 340 * STEP then ui.focus("housed") end      -- it scrolls there: from its top
    end)
    ui.hook("housed_is", function()
        prefs.set("housed", s.housed)
        src.housed()
        is(nil)
    end)
    sheet("house_in", function()
        ui.split({ dir = "col", sizes = { "1*", BAR }, gap = air(GAP), pad = air(GAP) }, function()
            ui.group("", { look = "card", size = "large", pad = air(PAD), gap = air(GAP) }, function()
                ui.toggle("housed", { label = "Show this console", icon = "home", on = "housed_is" })
                said("Home Assistant can then play a sound here, show a message, and turn the screen on, off or brighter.", { tone = "dim" })
                said("It keeps Wi-Fi on, and a battery empties sooner.", { tone = "dim" })
                said("{house_is}", { shown = "house_is" })
                ui.row("house_keys", { shown = "house_is" }, function()
                    ui.button("house_add")
                    ui.button("house_end")
                end)
            end)
            keys(1, function() ui.button("house_shut") end)
        end)
    end, { title = "In Home Assistant", stay = true })
    ui.action("house_shut", "Close", function() ui.close("house_in") end)
end

-- -- night ----------------------------------------------------------------------

ui.action("wake", "Wake", function() ui.close("night") end, { icon = "sun" })
-- A touch anywhere on the night clock wakes it and does nothing else: it is over once the finger
-- is up, and so no key under it hears of it.
local waking = nil                      -- nil where the clock isn't shown, else whether a finger has touched it
ui.hook("night_look", function()
    if waking == nil or not on("night") then
        waking = nil
        return
    end
    local _, _, tapped, held = touch()
    waking = waking or tapped or held or false
    if waking and not held then
        waking = nil
        return ui.close("night")
    end
    ui.after(0, "night_look")           -- every tick: the shortest touch is one
end)
ui.action("night", "Night", function()
    ui.pictures.put("black", { data = PEN.drawing(0, "") })
    s.black = ui.image.own("black")
    ui.close("more")
    ui.push("night")
    waking = false
    ui.after(500, "night_look")         -- the finger that opened it is up by then
end, { icon = "sleep" })
sheet("night", function()
    ui.split({ dir = "col", sizes = { "1*" }, gap = air(1), pad = 0 }, function()
        ui.group("", { look = "open", image = "black", size = "large", align = "center" }, function()
            ui.label("{time}", { face = "display", scale = 16, align = "center", tone = "pale" })
            ui.label("{date}", { align = "center", tone = "pale" })
            ui.row("wake", function() ui.button("wake") end)
        end)
    end)
end, { title = "", stay = true, bar = false })      -- (a dark room: nothing shines over it)

-- -- the start ------------------------------------------------------------------

local beats = 0
-- The scene lives: a beat moves one thing in it at most, of which the console draws the place and no more
-- (what drifts and falls moves by itself, PEN.move). It stands while a finger is down and a second after, under every other page and where the screen
-- is dimmed or dark, and where the page has no surface of its own.
local function drift()
    local _, _, _, held = touch()
    calm = (held or not s.roam or at() ~= "home") and 0 or calm + 1
    if calm < 5 or away or not (s.moving and scene_step) or not own_surface() or not moybyte.lit() then return end
    local data = scene_step()
    if data then ui.pictures.put("scene", { data = data }) end
end

-- Another app or a game is in front, or a window over all of this one.
function _minimise()
    away = true
    src.rest()
end
function _restore()
    away = false
    src.open()
end

-- Somebody is called wherever they are: the screen lights, Home comes to the front, and sound `n` comes
-- again while page `on` stands, for `secs`. False where Home may not come.
AGAIN, ring = 4, nil
local function call(n, on, secs)
    light()
    local here = not away or moybyte.front()
    ring = { n = n, on = on, till = moybyte.clock() + secs, at = 0 }
    return here
end
local function ringing()
    local now = moybyte.clock()
    if now > ring.till or not (on(ring.on) or ring.on == "warning" and warns.waits()) then ring = nil return end
    if now >= ring.at then
        ring.at = now + AGAIN
        sfx(ring.n)
    end
end

local stands = {}                       -- the warnings its page tells of
ui.hook("warn_ready", function() s.warn_ok = true end)
ui.hook("warn", function()
    if #warns.on == 0 then return end           -- (over by now: the service tells of it)
    local kinds, seen = {}, {}
    for _, it in ipairs(warns.on) do
        if not seen[it.of] then seen[it.of], kinds[#kinds + 1] = true, it.of end
    end
    s.warning = table.concat(kinds, ", ")
    for i = 1, WARN_LINES do
        local it, more = warns.on[i], #warns.on - WARN_LINES + 1
        s["warn" .. i] = it and (i == WARN_LINES and more > 1 and ("and %d more"):format(more) or #kinds > 1 and warns.line(it) or it.name) or ""
    end
    s.warn_ok = false                           -- a hand on its way to another key is not one that has read it
    ui.cancel("warn_ready")
    ui.after(1000, "warn_ready")
    if untold then call(1, "warning", 600) end
    untold = false
    stands = {}
    for i, it in ipairs(warns.on) do stands[i], shows[it.id] = it.id, "warning" end
    if on("warning") then return end
    ui.close("night")
    ui.push("warning")
end)
-- Somebody is at the door: a page for half a minute where Home shows, else a notification over what is
-- in front, which goes on. One ring, one chime.
local function chime()
    local hour = (moybyte.clock(1) or 43200) // 3600 % 24
    if not (s.hushed and (hour >= 22 or hour < 7)) then sfx(2) end
end
ui.hook("bell", function(key)
    light()
    chime()
    if key == "" then return end
    ui.cancel("bell_over")
    if not away then ui.close("night") end
    local _, over = at()
    if away or over and over ~= "bell" then return end          -- (the service tells)
    shows[key] = "bell"
    ui.after(30000, "bell_over")
    if not over then ui.push("bell") end
end, { takes = "arg" })
-- The service is told of what a person can see: its page drawn, on a lit screen with nothing over it.
local seen_at, seen_page = 0, nil
function shown()
    if next(shows) == nil then return end
    local page = not away and moybyte.lit() ~= false and (on("warning") and "warning" or on("bell") and "bell") or nil
    if page ~= seen_page then
        seen_at, seen_page = time(), page
    elseif page and time() - seen_at >= 200 then
        local keys = {}
        for k, p in pairs(shows) do if p == page then keys[#keys + 1] = k end end
        for _, k in ipairs(keys) do shows[k] = nil end
        if keys[1] then src.seen(keys) end
    end
end
ui.hook("bell_over", function() ui.close("bell") end)
ui.action("bell_seen", "OK", function() ui.close("bell") end)
ui.hook("hushed_is", function() prefs.set("hushed", s.hushed) end)
sheet("bell", function(w, h)
    w, h = w * FS, h * FS
    ui.split({ dir = "col", sizes = { "1*", BAR }, gap = air(GAP), pad = air(GAP) }, function()
        ui.group("", { size = "large", pad = 0, align = "center" }, function()
            ui.label("Someone is at the door", { face = "display", scale = math.max(2, math.min(w // 130, h // 90)), align = "center", wrap = "word", lines = 3 })
            ui.label("{rang}", { face = "title", align = "center" })
        end)
        keys(1, function() ui.button("bell_seen", { kind = "primary" }) end)
    end)
end, { title = "Doorbell", stay = true })

ui.hook("warn_over", function() ui.close("warning") end)
ui.action("warn_seen", "I have seen it", function()
    warns.seen(stands)
    src.read(stands)
    if not warns.waits() then ui.close("warning") end
end, { when = "warn_ok", off = "grey" })
sheet("warning", function(w, h)
    w, h = w * FS, h * FS
    ui.split({ dir = "col", sizes = { "1*", BAR }, gap = air(GAP), pad = air(GAP) }, function()
        ui.group("", { size = "large", pad = 0, align = "center" }, function()
            ui.label("{warning}", { face = "display", scale = math.max(2, math.min(w // 130, h // 90)), tone = "danger", align = "center", wrap = "word", lines = 2 })
            for i = 1, WARN_LINES do ui.label("{warn" .. i .. "}", { face = "title", align = "center", shown = "warn" .. i }) end
        end)
        keys(1, function() ui.button("warn_seen", { kind = "primary" }) end)
    end)
end, { title = "Warning", stay = true })

local TICK = 250
local clocked = moybyte.clock()         -- the last beat's
ui.hook("beat", function()
    ui.after(away and 1000 or TICK, "beat")
    if tree and on("arrange") then cut_moved() end
    if ring then ringing() end
    shown()
    guard_beat(away and 1000 or TICK)
    asked_beat()
    beats = beats + 1
    if beats % (away and 3 or 8) == 0 then let_in_again() end
    if beats % (away and 1 or 4) == 0 then src.beat() end
    admin_said()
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
    local clock = moybyte.clock()
    if s.timing and math.abs(clock - clocked) > 86400 then      -- it was set just now: a timer is so long, not till then
        ends = ends + clock - clocked
        keep_timer()
    end
    clocked = clock
    if s.timing then
        local left = ends - clock
        if left <= 0 then drop_timer() end                      -- (rung from here)
        if left <= 0 and not away and on("warning") and warns.waits() then
            s.timer = STEPS.span(0)     -- the warning first: its page and its sound stand until somebody saw it
        elseif left <= 0 then
            s.timing = false
            timer_key()
            timer_page("up", "Time's up")
            if not call(0, "rung", 60) then moybyte.notify("Time's up", s.timer_for) end
        else
            s.timer = STEPS.span(left)
            if s.rung_is == "left" then s.timer_says = s.timer end
        end
    end
end)

-- The timer's page, as large as a step: how long there is left, and then that it is up.
function timer_page(is, says)
    s.rung_is, s.timer_says = is, says
    if not on("rung") then ui.push("rung") end
end
ui.action("timer_open", "The timer", function() timer_page("left", s.timer) end)
ui.action("rung_ok", "OK", function() ui.close("rung") end)
ui.action("rung_shut", "Close", function() ui.close("rung") end)
sheet("rung", function(w, h)
    local n = 6
    local gap, pad, room_w, room_h = card_room(w, h, 40)
    while n > least_scale(w, h) and tall_at("Time's up", n, room_w) + tall_at(s.timer_for, n - 1, room_w)
        + tall_at(s.timer_text, n, room_w) > room_h do n = n - 1 end
    ui.split({ dir = "col", sizes = { "1*", KEY }, gap = air(gap), pad = air(gap) }, function()
        ui.group("", { look = "card", size = "large", pad = air(pad), gap = air(8), align = "center" }, function()
            ui.label("{timer_says}", { face = "display", icon = "timer", scale = n, tone = "value" })
            ui.label("{timer_for}", { face = "display", scale = n - 1, wrap = "word", lines = 3, tone = "dim" })
            ui.label("{timer_text}", { face = "display", scale = n, wrap = "word", lines = 8 })
        end)
        ui.switch("rung_is", {
            left = function() keys(2, function()
                ui.button("rung_shut")
                ui.button("timer_stop", { kind = "tonal" })
            end) end,
            up = function() keys(1, function() ui.button("rung_ok", { kind = "primary" }) end) end,
        })
    end)
end, { title = "Timer", stay = "!timing", reads = { "made", "timer_for", "timer_text" } })

-- Apps: what is installed here, the apps and then the games (moybyte.installed), each by its
-- cover. Without the console's leave to see that the place says where they are.
local covers, have_covers = {}, {}      -- the ids whose picture is still to be read, and those read
local installed = ""                    -- the list as last heard
function show_shelf()
    local all, now = moybyte.installed() or {}, ""
    for _, c in ipairs(all) do now = now .. c.id .. "\t" .. c.kind .. "\t" .. c.name .. "\n" end
    if now == installed then return end
    if installed == "" then remake() end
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
    s.moving, s.hushed, s.housed = prefs.get("still") ~= true, prefs.get("hushed") == true, prefs.get("housed") == true
    dress()
    show_shelf()
    ui.after(1, "beat")
    prefs.clear("pin")              -- (nothing asks for these: a trial's, and what Settings' "Back after" is now)
    prefs.clear("back")
    prefs.clear("calls")
    timer_kept()
    local address, things = prefs.get("address"), chosen_things()
    if type(address) == "string" then s.address = address end
    s.fresh = type(address) ~= "string"
    offered()
    if things and (s.offer ~= "sign" or let_in() == ENDED) then
        for _, it in ipairs(things) do off[it.id] = it.off or nil end
        begin(things)
        src.open()
        s.link, s.roam = "start", true
    else
        if things then s.trouble = "This screen isn't signed in to Home Assistant." end
        ui.push("setup")
    end
end)

ui.page("house", function() framed("house", house) end,
        { title = "House", shown = "shown", beside = { "home", "" }, reads = { "made", "over" } })
ui.action("open_card", "Open", function(row) open_app(row.id) end, { takes = "row" })
ui.action("console", "Settings and modes", function() open_app("console") end, { icon = "grid" })
ui.page("apps", function()
    framed("apps", function(w)
        if installed == "" then
            ui.empty("The console's apps and games", { icon = "grid",
                     lines = { "Moy Home may not see what is installed. Allow it in the console's Settings." } })
            return
        end
        ui.split({ dir = "col", sizes = { "1*", BAR }, gap = air(GAP), pad = 0 }, function()
            ui.group("", { look = "open", size = "large", pad = 0 }, function()
                ui.cards("shelf", { cur = "shelf_at", group = "{.part}", cols = math.max(3, w // (125 * STEP)) }, function()
                    ui.card("open_card", { label = "{.name}", image = ".pic", icon = "{.icon}" })
                end)
            end)
            keys(1, function() ui.button("console") end)
        end)
    end)
end, { title = "Apps", shown = "shown", beside = { "", "home" }, reads = { "made", "over" } })
