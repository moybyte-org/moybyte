-- Moy Home with no window in front: who is at the door, smoke, gas, water and an alarm that went off
-- are told over whatever is there. watch.lua says how the line goes from the window to here and back.
-- An extra notice, never a detector's stand-in. Two rare gaps stay: a window that goes in the very
-- step a warning came to it passes it on as told, though its page never opened; and where the
-- service's box is too full for the window's "take", both lines stand and a warning is told twice.

local BEAT, SILENT = 1000, 5000         -- ms: its step; how long a window may owe its answer
local LENT = 420                        -- beats a window may keep the console's device to pair it
local LOOK = 1500                       -- ms a window behind another app has to come forward
local src, names, renewed, quiet, beats = nil, {}, nil, 0, 0
local fresh, telling = {}, false        -- the warnings not told yet: a window may still show them itself
local C

local WORST = { Smoke = 1, ["Carbon monoxide"] = 2, Gas = 3, Alarm = 4, Water = 5 }

local function name(it) return names[it.id] or it.name or it.id end

C = Calls({
    calm = function() end,
    raise = function(told)
        if told then return end
        local it = C.warns.on[#C.warns.on]
        fresh[#fresh + 1], C.warns.known[it.id] = it, nil
        if telling then return end
        light()
        moybyte.after(moybyte.send(ME, "look", moybyte.clock()) > 0 and LOOK or 100, function()
            local all, first, kinds, named = fresh, fresh[1], {}, {}
            fresh, telling = {}, false
            if not first then return end
            local on = {}
            for _, one in ipairs(C.warns.on) do on[one.id] = "told" end
            for _, one in ipairs(all) do C.warns.known[one.id] = on[one.id] end
            for _, one in ipairs(all) do                -- many are one notice, which names each kind
                if WORST[one.of] < WORST[first.of] then first = one end
                if not named[one.of] then named[one.of], kinds[#kinds + 1] = true, one.of end
            end
            table.sort(kinds, function(a, b) return WORST[a] < WORST[b] end)
            moybyte.notify(table.concat(kinds, ", ") .. ": " .. name(first) .. (#all > 1 and (" and %d more"):format(#all - 1) or ""),
                           first.of == "Alarm" and "The alarm went off" or "Look there now")
        end)
        telling = true                  -- (last: the console may cut a long call off anywhere before)
    end,
    ring = function(it)
        light()
        moybyte.send(ME, "rang", moybyte.clock())
        moybyte.notify("Someone is at the door", name(it))
    end,
})

local function let_go()
    if src then src:close() end
    src, fresh = nil, {}
    C.warns.on = {}                     -- the next line says again what stands
end

-- The line is the service's: with what the person has chosen by now. Where none of it calls
-- anybody, or this screen isn't let in, there is nothing to stay for. In three parts: the console
-- suspends a service whose calls are long.
local opening, opened = nil, 0          -- the take under way, and the beat it began at
local idle = false                      -- nothing here calls anybody: the service is the house's alone
local house, housed, lent, stands = Housing(), false, 0, nil
-- The console offered to the home or taken back, as the person has it.
local function offer()
    housed = house ~= nil and prefs.get("housed") == true
    stands = nil
    if house and lent == 0 then house.open(housed) end
end
-- What the home wants, a thing a call.
local function wishes()
    if housed and lent == 0 and house.wish() then moybyte.after(1, wishes) end
end
local function at_home()
    if lent > 0 then
        lent = lent - 1                 -- (a window that ended with it)
        if lent == 0 then offer() end
    elseif housed then
        house.tell(true)
        local is = house.is()
        if is ~= stands and moybyte.send(ME, "house", is) >= 0 then stands = is end
    end
end
local reads = false                     -- a look at the line's next message is due
local function more()
    if reads then return end
    reads = true
    moybyte.after(1, function()
        reads = false
        if src and src.line then src.line:talk() end
    end)
end
-- Nothing lets it in, though there is somebody to tell of: the page says that nobody does.
local function shut_out()
    local call = prefs.get("calls")
    if type(call) ~= "table" or #call == 0 or let_in() ~= OUT or moybyte.secret_has("home") == 1 then return false end
    moybyte.send(ME, "deaf")
    return true
end
local function take()
    let_go()
    idle = false
    local this = {}
    local address, call, ids = prefs.get("address"), prefs.get("calls"), {}
    for i, it in ipairs(type(call) == "table" and call or {}) do ids[i], names[it[1]] = it[1], it[2] end
    moybyte.after(1, function()
        if opening ~= this then return end
        local is = let_in()
        if type(address) ~= "string" or #ids == 0 or is == OUT and moybyte.secret_has("home") ~= 1 then
            if not housed then return moybyte.exit() end
            opening, idle = nil, true
            return
        end
        renewed = is ~= OUT and (renewed or Renewals()) or nil
        moybyte.after(1, function()
            if opening ~= this then return end
            opening = nil
            src = HomeAssistant({ address = address, secret = "home", all = ids, heard = C.heard, step = more })
            src:watch(ids)
        end)
    end)
    opening, opened = this, beats       -- (last, too: with no timer under it nothing would open)
end

local function beat()
    beats = beats + 1
    if house then at_home() end
    if src then
        src:tick(BEAT)
        -- asked while the line stands too, now and then: that keeps the sign-in fresh
        if renewed and beats % (src.link == "ok" and 300 or 3) == 0 and renewed(let_in(), src.link) then take() end
        return
    end
    if idle or opening and beats - opened < 3 then return end       -- (one whose call was cut off opens nothing)
    quiet = quiet + BEAT
    if moybyte.send(ME, "who") == 0 or quiet > SILENT then take() end
end

function moy_start()
    moybyte.on("socket", more)
    local function window(_, known)
        quiet, idle = 0, false          -- (what calls may be another by now)
        if src then let_go() else C.knows(known) end
        opening = nil
    end
    moybyte.on("take", function(...)
        local untold = { table.unpack(fresh, 1, 4) }            -- (a message holds no more)
        window(...)
        moybyte.send(ME, "yours", C.known(), untold)
    end)
    moybyte.on("here", window)
    moybyte.on("gone", function(_, known)
        C.knows(known)
        take()
    end)
    moybyte.on("house", function(from, what)
        if from == "system" then return wishes() end
        if what == "lend" then
            if house then house.open(false) end
            lent = LENT
            moybyte.send(ME, "house", "lent")
        elseif what == "how" then
            stands = nil                -- said at the next beat, to a window that has come since
        elseif what == "on" or what == "off" then
            lent = 0
            offer()
            if idle and not housed then moybyte.exit() end
        end
    end)
    offer()
    moybyte.every(BEAT, beat)
    beat()
    if shut_out() and not housed then moybyte.exit() end        -- (last: a long call is cut off)
end
