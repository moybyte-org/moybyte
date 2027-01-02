-- The setup: signing in, what was found, what is shown of it, and the page behind the gear.

function begin(list)
    homed = true
    emptied()
    have = { rooms = {}, lamps = {}, players = {}, warns = {}, guards = {}, bells = {}, known = {}, said = s, look = LOOK, scene = picture ~= nil, up = picture and picture.up, talks = type(prefs.get("talker")) == "string" }
    local shown = {}
    for _, it in ipairs(list) do
        if not off[it.id] then names[it.id], shown[#shown + 1] = it.name, it end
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
        TREES[side] = tree_ok(kept, function() return true end) and kept or nil      -- (a key of an app that is gone waits for it)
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

-- What the window has of the home is the service's (watch.lua).
src = Home({
    heard = function(it) heard(it) end,
    ring = function(it) rang(it) end,
    link = function()
        if not homed or src.link == "start" and s.link == "ok" then return end
        if s.link ~= src.link and src.link ~= "ok" and src.link ~= "start" then forget() end
        s.link = src.link
    end,
    house = function(is) house_said(is) end,
    known = function() return warns.known end,
})
function house_said() end                -- (where the console can be a device: below)
ui.hook("told", function() src.tell() end)

function home_now() return { rooms = have.rooms, lights = lights, doors = doors, word = s.word, sky = have.sky, shown = s, look = LOOK, src = src.link, away = away } end     -- for the tests
function setup_now()                                -- for the tests
    return ("%s, %s; %s; %s"):format(s.link, s.trouble, src.asking() or "no request", s.offer)
end

-- What was chosen the last time, by its id, `n` its place.
local function kept_things()
    local out = {}
    for i, t in ipairs(chosen_things() or {}) do t.n, out[t.id] = i, t end
    return out
end

-- What came into the home since: the gear's page says so on Setup's row, which then begins at what
-- was found. Nothing of it shows before the person says so.
news = nil
local asking_news = false            -- `news`: the list with something new in it; whether it is asked for
function ask_news()
    if src.link ~= "ok" or asking_news then return end
    asking_news = true
    src:look(function(list)
        asking_news = false
        if not list then return end
        local kept, fresh = kept_things(), {}
        for _, it in ipairs(list) do        -- (a group of lamps is offered with them, not for itself)
            if not kept[it.id] and it.kind ~= "talker" and it.kind ~= "damp" and not it.many and it.of ~= "Signal" then fresh[#fresh + 1] = it end
        end
        news = #fresh > 0 and list or nil
        s.news = #fresh == 0 and "" or #fresh == 1 and "1 new thing" or #fresh .. " new things"     -- (a longer word is left out of a small glass)
    end)
end

-- Setup's own: it looks at the home at the address typed there, and the one shown goes on till "Make my home".
local look_n = 0                        -- which look is the one waited for
local waits, was_let                    -- a sign-in the person was sent to; how it stood
function left_setup()
    look_n, waits, s.seeking = look_n + 1, nil, false
    local kept = prefs.get("address")
    if type(kept) == "string" then s.address = kept end
end
local let_was                           -- how the sign-in stood when last looked at
local admin, asked_at = "ask", 0        -- whether a typed token is an administrator's: "ask", "asked", "tell"
local NOT_SIGNED = "This screen isn't signed in. Sign in again."
local had_typed = false                 -- a typed token was in use as the sign-in began
local ADMIN = "That's an admin account. This screen needs a normal one. In Home Assistant, open Settings, then "
    .. "People, and add a person for this screen who can log in, with Administrator turned off."
function offered()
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
    src.take()
    s.trouble = ADMIN
    s.behind = gone and OLD or "This console couldn't forget the token you typed. Delete it in Home Assistant: your "
        .. "profile, then Security."
    offered()
end
function let_in_again()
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
            src.take()
            find_home()
        elseif is ~= WORKS then
            was_let = is
        end
    end
end
-- Whose a typed token is, asked once the home's line is up. One typed before anybody asked is told
-- once and stays; an administrator's that Setup couldn't ask about goes.
function admin_said()
    if away or s.link ~= "ok" or not s.roam or s.offer ~= "typed" and admin ~= "tell" then return end      -- (Setup asks for itself)
    if prefs.get("unasked") then
        local now = moybyte.clock()
        if not src.up or now - asked_at < 60 and asked_at > 0 then return end
        asked_at = now
        src:who(function(user)
            if not user or not prefs.get("unasked") then return end
            if not is_admin(user) then return prefs.set("unasked", false) end
            turned_away()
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
        ui.push("admin")
    end
end

local WHAT = { temp = "Temperature", sky = "Weather", player = "Speaker", warns = "Warning",
               lock = "Lock", garage = "Garage door", gate = "Gate", door = "Door", alarm = "Alarm",
               Doorbell = "Doorbell", Button = "Button", Signal = "On or off" }
-- As the console asks at a sign-in: whoever isn't plainly said to be none is one.
function is_admin(user) return user.is_admin ~= false or user.is_owner == true end
function looked(list, why, told)
    if list and not told and let_in() == OUT and prefs.get("unasked") then       -- it works; whose is it?
        local mine = look_n
        return src:who(function(user)
            if mine ~= look_n then return end
            if user and is_admin(user) then return turned_away() end
            if user then prefs.set("unasked", false) end
            looked(list, nil, true)
        end, s.address)
    end
    if not list then
        s.trouble = why == "refused" and (let_in() ~= OUT and "Home Assistant didn't take this sign-in. Sign in again."
                                          or "Your home did not take this token.")
            or why == "DENIED" and (let_in() ~= OUT and "You signed in at another address. Sign in again for this one."
                                    or "This token was typed for another address. Type it again.")
            or why == "ABSENT" and "This console has no Wi-Fi. Choose your network in the console's Settings, then come back and connect."
            or why == "lost" and "Moy Home stopped while it was looking. Try again in a minute."     -- (its service: paused, or ended)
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
    offered()
    ui.push("found")
end

local function tidy()
    s.address, s.trouble = s.address:gsub("%s", ""):gsub("/+$", ""), ""
    s.fresh = false
    if prefs.get("things") == nil then prefs.set("address", s.address) end   -- there again if this place is left to choose a network
end
function find_home()
    look_n, s.seeking = look_n + 1, true
    local mine = look_n
    src:look(function(...)
        if mine ~= look_n then return end       -- (Setup was left, or looks again)
        s.seeking = false
        looked(...)
    end, s.address)
end
local function look_again()
    waits = nil
    tidy()
    offered()
    if s.offer == "sign" then
        s.trouble = NOT_SIGNED
        return
    end
    find_home()
end
ui.action("connect", "Connect", look_again, { icon = "check", when = "address", off = "grey" })
ui.action("look_again", "Look for my things again", look_again, { icon = "check", when = "address", off = "grey" })
-- The console's own page takes the glass, and `let_in_again` sees what became of it.
local function sign_in()
    tidy()
    was_let = let_in()
    local typed = s.offer == "typed" and src.link ~= "refused"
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
local function type_one() s.offer, s.trouble, s.behind = "typing", "", "" end
-- On the console's own page: this app is only told that one was kept.
ui.action("type_it", "Type the token", function()
    tidy()
    prefs.set("unasked", true)
    if not moybyte.secret_ask("home", s.address, "Access token", "Authorization: Bearer ") then
        s.trouble = "This console can't keep a token."
    end
end, { icon = "key", when = "address", off = "grey" })
moybyte.on("secret", function() ui.post("typed_it") end)
ui.hook("typed_it", function()
    prefs.set("admin_told", false)
    admin, asked_at, s.behind = "ask", 0, ""
    src.take()
    look_again()
end)
ui.action("type_token", "I have an access token", type_one)
ui.action("type_another", "Type another token", type_one)
ui.action("no_token", "Sign in with your phone instead", function()
    s.trouble = ""
    offered()
end)
function found(id)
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
    ui.close("place")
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
    prefs.set("address", s.address)
    prefs.set("talker", s.talker ~= "-" and s.talker or false)
    keep_things()
    news, s.news = nil, ""
    begin(FOUND)
    src.take()
    s.link = "start"
    remake()
    go("home")
end, { icon = "home" })

-- The setup's things stand a finger high. On a big glass its words are read from standing, as the
-- console's own sign-in pages are: a bold title, and the rest plain.
function asked(...)           -- a step of the setup: what to read and what to press, in turn
    local parts = { ... }
    ui.group("", { pad = air(GAP), gap = air(LARGE and GAP or GAP // 2) }, function() for _, part in ipairs(parts) do part() end end)
end
function to_read(build, shown)
    return function() ui.group("", { size = LARGE and "large" or nil, gap = air(GAP), shown = shown }, build) end
end
function to_press(build, shown)
    return function() ui.group("", { size = "large", gap = air(GAP), shown = shown }, build) end
end
function headed(text)
    ui.label(text, LARGE and { face = "display", scale = 4, wrap = "word", lines = 3 }
                   or { face = "title", wrap = "word", lines = 3 })
end
function said(text, p)
    p = p or {}
    p.wrap, p.lines = "word", 8
    if LARGE then p.face, p.scale = "caption", 3 end
    ui.label(text, p)
end

sheet("setup", function()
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
        said("With this token the app can reach everything in Home Assistant, locks and garage doors too.",
             { icon = "warn", shown = "offer=typing && !trouble" })
        said("{trouble}", { tone = "danger", shown = "trouble" })
        said("{behind}", { tone = "dim", shown = "behind" })
    end, "offer=typing || trouble || behind"),
    to_press(function()
        ui.button("sign_in", { kind = "primary", shown = "offer=sign" })
        ui.button("look_again", { kind = "primary", shown = "offer=signed" })
        ui.button("connect", { kind = "primary", shown = "offer=typed" })
        ui.button("type_it", { kind = "primary", shown = "offer=typing" })
        ui.button("sign_again", { shown = "offer=signed" })
        ui.button("sign_instead", { shown = "offer=typed" })
        ui.button("type_another", { shown = "offer=typed" })
        ui.button("no_token", { shown = "offer=typing" })
    end),
    to_read(function()
        said("Looking for your things\u{2026}", { shown = "seeking" })
        said("First make an account for this screen: in Home Assistant, open Settings, then People, leave "
             .. "Administrator off, and let that person log in.", { tone = "dim", shown = "offer=typing" })
        said("Then sign in as that person in a browser, open the profile, then Security, and make a token. It stays "
             .. "on this console and is never shown again.", { tone = "dim", shown = "offer=typing" })
        ui.row("other", { shown = "offer=sign" }, function() ui.button("type_token") end)
    end))
end, { title = "Moy Home", stay = true })

sheet("place", function()
    ui.group("Which room is it in?", { size = "large", pad = air(GAP), gap = air(GAP) }, function()
        ui.rows("places", {}, function()
            ui.link("place_is", { label = "{.name}", icon = "{.on?check:minus}" })
        end)
    end)
end, { title = "{lamp_at}", stay = true })

sheet("found", function()
    ui.group("", { size = "large", pad = air(GAP), gap = air(GAP) }, function()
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
             .. "off is told the same way. The console's Settings, Running in the background, turns that off.", { tone = "dim" })
        said("Just an extra notice. For smoke, gas and fire you need real detectors.", { tone = "dim" })
        said("The clock here says {time}. If that is hours off, choose your time zone in the console's Settings.",
             { icon = "timer", shown = "no_zone" })
    end)
    ui.group("Who answers when somebody asks?", { size = "large", pad = air(GAP), gap = air(GAP) }, function()
        ui.rows("talkers", {}, function()
            ui.link("talker_is", { label = "{.name}", icon = "{.on?check:minus}" })
        end)
        ui.label("Whoever you choose may do whatever Home Assistant lets it, locks and garage doors too, for a "
                 .. "child as well, and this screen doesn't ask first. Look in its Settings, Voice assistants, Expose. For "
                 .. "recipes alone, choose an assistant that has no device control.", { wrap = "word", lines = 7, tone = "dim" })
        said("A console that should open Moy Home whenever it starts: its Settings, Start page, Start in.", { tone = "dim" })
    end)
    ui.foot(function() ui.button("found_done", { kind = "primary" }) end)
end, { title = "Your home", stay = true })
