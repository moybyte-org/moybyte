-- The app's one line to the home, and who tells of what calls somebody: watch.lua says what goes
-- between it and the window. A ring, smoke, gas, water and an alarm that went off are the window's to
-- show, where one has their page on a lit screen in time; else they are a notification. In doubt a
-- person is told twice, never not at all. An extra notice, never a detector's stand-in.
--
-- The console cuts a long call off where it is and suspends a service that makes them: each does one
-- thing, and what must not be lost stands somewhere the beat finds it.

local BEAT, SOON, LATE = 1000, 40, 1500 -- ms: its step; a look at a request's answer; how long a window has

-- What calls somebody.
local bells
local known, fresh, rings, ring_n = {}, {}, {}, 0       -- of a warning "told" or "seen"; those not told yet; rings not told yet
local names, src = {}, nil
local rows, warns

local WORST = { Smoke = 1, ["Carbon monoxide"] = 2, Gas = 3, Alarm = 4, Water = 5 }
local function name(it) return names[it.id] or it.name or it.id end

local telling = false
local function tell()
    telling = false
    local first, kinds, named = nil, {}, {}
    local n = 0
    for _, it in pairs(fresh) do                        -- many are one notice, which names each kind
        n = n + 1
        if not first or WORST[it.of] < WORST[first.of] then first = it end
        if not named[it.of] then named[it.of], kinds[#kinds + 1] = true, it.of end
    end
    if not first then return end
    table.sort(kinds, function(a, b) return WORST[a] < WORST[b] end)
    moybyte.notify(table.concat(kinds, ", ") .. ": " .. name(first) .. (n > 1 and (" and %d more"):format(n - 1) or ""),
                   first.of == "Alarm" and "The alarm went off" or "Look there now")
    fresh = {}
end
local function tells()
    if telling or next(fresh) == nil then return end
    moybyte.after(rows.window and LATE or 100, tell)
    telling = true
end
warns = Warns({
    calm = function() end,
    raise = function(told)
        if told then return end
        local it = warns.on[#warns.on]
        fresh[it.id] = it
        light()
        tells()
    end,
})
bells = Bells({ clock = moybyte.clock, ring = function(it)
    ring_n = ring_n + 1
    local key = "ring" .. ring_n
    rings[key] = it
    local looks = rows.window == "open"
    rows.put({ kind = "ring", id = it.id, key = key, name = it.name, told = not looks })
    light()
    moybyte.after(looks and LATE or 1, function()
        if not rings[key] then return end
        rings[key] = nil
        moybyte.notify("Someone is at the door", name(it))
    end)
end })
local function warning(it)
    if it.kind == "warns" then return it end
    if it.kind == "guard" and it.of == "alarm" then     -- one that went off
        return { id = it.id, name = it.name, there = it.there, on = it.is == "triggered", of = "Alarm" }
    end
end
local function heard(it)
    if it.kind == "bell" then return bells.heard(it) end
    local w = warning(it)
    if w then
        warns.heard(w)
    end
    rows.put(it)
end

-- The line: to all that was chosen while a window is there, else to what calls somebody.
local address, all, call = nil, {}, {}
local opening, began, asked = nil, 0, nil       -- the take under way, the beat it began at and its address
local waits, renewed, signed, beats = {}, nil, false, 0
local house, housed, stands, said = Housing(), false, nil, nil
local more, soon

local function link(is)
    is = is or not src and "start" or signed and (let_in() == OUT or let_in() == ENDED) and "out"
        or signed and src.link == "refused" and "lost" or src.link
    local up = src ~= nil and src.line ~= nil and src.line.up
    if said == is .. tostring(up) then return end
    said = is .. tostring(up)
    rows.put({ kind = "link", id = "link", is = is, up = up })
end
local function wanted() return rows.window and all or call end
local function let_go()
    if src then src:close() end
    src, warns.on = nil, {}             -- the next line says again what stands
end
local ask
local function take(at)
    let_go()
    local this = {}
    moybyte.after(1, function()
        if opening ~= this then return end
        address = at or prefs.get("address")
        all, call = {}, {}
        local things = prefs.get("things")
        for _, it in ipairs(type(things) == "table" and things or {}) do
            if type(it.id) == "string" and not it.off then
                all[#all + 1], names[it.id] = it.id, it.name
                if calls(it.id, it.kind) then call[#call + 1] = it.id end
            end
        end
        moybyte.after(1, function()
            if opening ~= this then return end
            local talker = prefs.get("talker")
            signed = let_in() ~= OUT
            if type(address) == "string" and (signed or moybyte.secret_has("home")) and (at or #wanted() > 0) then
                renewed = signed and (renewed or Renewals()) or nil
                src = HomeAssistant({ address = address, secret = "home", all = wanted(), heard = heard, step = more, news = more,
                                      talker = type(talker) == "string" and talker or nil })
                src:watch(wanted())
                link()
            else
                link("out")
            end
            local held = waits
            opening, waits = nil, {}
            for _, a in ipairs(held) do ask(table.unpack(a, 1, a.n)) end
        end)
    end)
    opening, began, asked = this, beats, at     -- (last: with no timer under it nothing would open)
end

-- What the window asks for: each call of the source, its answer in rows.
local parts                             -- what is left of a long answer, a part each time the window read the last
local ASKS = {
    act = function(done, id, verb, v) if not src:act(id, verb, v, done) then done(nil, "none") end end,
    guard = function(done, id, verb, code) if not src:guard(id, verb, code, done) then done(nil, "none") end end,
    say = function(done, text, lang) src:say(text, done, lang) end,
    who = function(done) src:who(function(user)
        done(user and { is_admin = user.is_admin, is_owner = user.is_owner } or nil)
    end) end,
    look = function(done, _, put)
        src:look(function(items, why)
            if not items then return done(nil, why) end
            parts = function()
                put(table.move(items, 1, 12, 1, {}))
                items = table.move(items, 13, #items, 1, {})
                if #items == 0 then
                    parts = nil
                    done(true)
                end
            end
            soon()
        end)
    end,
    picture = function(done, id, put)
        src:picture(id, function(piece)
            if piece then put(piece) end
            return rows.idle()
        end, done)
    end,
}
function ask(n, verb, ...)
    if opening then
        waits[#waits + 1] = table.pack(n, verb, ...)
        return
    end
    local function done(ok, why) rows.put({ kind = "did", n = n, ok = ok, why = why }) end
    if not (src and ASKS[verb]) then return done(nil, "lost") end
    local a, b, c = ...
    if verb == "look" or verb == "picture" then
        c = nil
        b = function(data) rows.put({ kind = "part", n = n, data = data }) end
    end
    ASKS[verb](done, a, b, c)
    soon()
end

-- The next look at what came, one thing a look.
local looks = false
function more()
    if looks then return end
    moybyte.after(1, function()
        looks = false
        if not src then return end
        src:go_on()
        link()
    end)
    looks = true
end
-- While an answer is under way it is looked for sooner than on the beat.
local early, sooner = 0, false          -- `early`: what the beat's own look has had of its time
function soon()
    if sooner then return end
    moybyte.after(SOON, function()
        sooner = false
        if parts then
            if rows.idle() then parts() end
        elseif src then
            early = early + SOON
            src:tick(SOON)
        end
        if parts or src and src:busy() then soon() end
    end)
    sooner = true
end

-- What the home wants of the console as its device, a thing a call.
local function wishes() if housed and house.wish() then moybyte.after(1, wishes) end end
local function offer()
    housed, stands = house ~= nil and prefs.get("housed") == true, nil
    if not house then return end
    house.open(housed)
    if housed then house.on(wishes) end
end

local alone = 0                         -- beats with nothing to do
local function beat()
    beats = beats + 1
    rows.beat()
    tells()
    if opening and beats - began > 3 then take(asked) end       -- (one whose call was cut off opens nothing)
    if housed then house.tell(true) end
    local is = housed and house.is() or ""
    if is ~= stands then
        stands = is
        rows.put({ kind = "house", id = "house", is = is })
    end
    if rows.window or housed or opening or src and #call > 0 then
        alone = 0
    else                                -- nobody looks and nothing calls anybody: there is nothing to stay for
        alone = alone + 1
        if alone > 5 then return moybyte.exit() end
    end
    if not src then                     -- (let in since, or allowed to by now)
        if not opening and beats % 5 == 0 and #wanted() > 0 and (let_in() ~= OUT or moybyte.secret_has("home")) then take() end
        return
    end
    src:tick(math.max(0, BEAT - early))
    early = 0
    if parts or src:busy() then soon() end
    -- asked while the line stands too, now and then: that keeps the sign-in fresh
    if renewed and beats % (src.link == "ok" and 300 or 3) == 0 and renewed(let_in(), src.link) then return take() end
    link()
end

rows = Rows({
    row = function(it)
        if it.kind == "warns" or it.kind == "guard" then it.told = not fresh[it.id] and warns.known[it.id] or nil end
        return it
    end,
    gone = function()
        if src then
            src:watch(call)
            src:want(call)
        end
    end,
})

-- When a source on a sign-in is made anew: `is` as let_in says, `link` the source's. The
-- console makes a sign-in new that the home's line refused. The home counts what it refused and
-- shuts an address out, so one that isn't new is tried a second time after five minutes.
function Renewals()
    local shut_out, tried, renews
    return function(is, was)
        if is ~= WORKS then renews, tried = true, false end
        if was == "ok" then
            shut_out, tried = nil, false
        elseif was == "refused" then
            shut_out = shut_out or moybyte.clock()
        end
        if is ~= WORKS then return false end
        local anew = was ~= "ok" and (renews or shut_out and moybyte.clock() - shut_out >= (tried and 300 or 5))
        if anew then shut_out, tried = nil, not renews end
        renews = false
        return anew
    end
end

function moy_start()
    local function window(new, knows)
        for id, how in pairs(type(knows) == "table" and knows or {}) do warns.known[id] = warns.known[id] or how end
        if new then rows.opens(true) end
        if not src and not opening then take() end
    end
    local HEARS = {
        open = function(new, knows)
            window(new, knows)
            rows.opens()
            if src then
                src:watch(all)
                src:want(all)
            end
        end,
        rest = function(new, knows)
            window(new, knows)
            rows.rests()
            if src then src:watch(call) end
        end,
        got = function(n) rows.got(n) end,
        take = function(at) take(at) end,
        ["do"] = function(...) ask(...) end,
        seen = function(keys) for _, k in ipairs(keys) do fresh[k], rings[k] = nil, nil end end,
        read = function(keys)
            for _, k in ipairs(keys) do fresh[k] = nil end
            warns.seen(keys)
        end,
        housed = offer,
    }
    moybyte.on("tell", function(_, what, ...) HEARS[what](...) end)
    offer()
    moybyte.every(BEAT, beat)
    take()
end
