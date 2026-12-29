-- Moy Home with no window in front: who is at the door, smoke, gas, water and an alarm that went off
-- are told over whatever is there. watch.lua says how the line goes from the window to here and back.

local BEAT, SILENT = 1000, 5000         -- ms: its step; how long a window may owe its answer
local LOOK = 1500                       -- ms a window behind another app has to come forward
local src, names, renewed, quiet, beats = nil, {}, nil, 0, 0
local fresh = {}                        -- the warnings not told yet: a window may still show them itself
local C

local function light() moybyte.at(moybyte.clock() + 1, function() end) end
local function name(it) return names[it.id] or it.name or it.id end

C = Calls({
    calm = function() end,
    raise = function(told)
        if told then return end
        local it = C.warns.on[#C.warns.on]
        fresh[it.id], C.warns.known[it.id] = it, nil
        light()
        local function tell()
            if fresh[it.id] ~= it then return end
            fresh[it.id], C.warns.known[it.id] = nil, "told"
            moybyte.notify(it.of .. ": " .. name(it), it.of == "Alarm" and "The alarm went off" or "Look there now")
        end
        if moybyte.send(ME, "look", moybyte.clock()) > 0 then moybyte.after(LOOK, tell) else tell() end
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
local opening                           -- the take under way
local function take()
    let_go()
    local this = {}
    opening = this
    local address, things, ids = prefs.get("address"), prefs.get("things"), {}
    for _, t in ipairs(type(things) == "table" and things or {}) do
        if type(t.id) == "string" and not t.off and calls(t.id, t.kind) then
            ids[#ids + 1], names[t.id] = t.id, t.name
        end
    end
    moybyte.after(1, function()
        if opening ~= this then return end
        local is = let_in()
        if type(address) ~= "string" or #ids == 0 or is == OUT and moybyte.secret_has("home") ~= 1 then return exit() end
        renewed = is ~= OUT and (renewed or Renewals()) or nil
        moybyte.after(1, function()
            if opening ~= this then return end
            opening = nil
            src = HomeAssistant({ address = address, secret = "home", all = ids, heard = C.heard })
            src:watch(ids)
        end)
    end)
end

local function beat()
    beats = beats + 1
    if src then
        src:tick(BEAT)
        -- asked while the line stands too, now and then: that keeps the sign-in fresh
        if renewed and beats % (src.link == "ok" and 300 or 3) == 0 and renewed(let_in(), src.link) then take() end
        return
    end
    if opening then return end
    quiet = quiet + BEAT
    if moybyte.send(ME, "who") == 0 or quiet > SILENT then take() end
end

function moy_start()
    moybyte.on("socket", function() if src then src:tick(0) end end)
    local function window(_, known)
        quiet = 0
        if src then let_go() else C.knows(known) end
        opening = nil
    end
    moybyte.on("take", function(...)
        window(...)
        moybyte.send(ME, "yours", C.known())
    end)
    moybyte.on("here", window)
    moybyte.on("gone", function(_, known)
        C.knows(known)
        take()
    end)
    moybyte.every(BEAT, beat)
    beat()
end
