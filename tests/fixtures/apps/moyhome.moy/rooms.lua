-- The rooms of a home and the lamps in them: which there are, how each room's
-- lights stand, and what a hand does to them.
--
-- A room is { name, temp, damp, lamps }: the ids of its sensors and of its
-- lamps. The home says which one a thing is in (`room`); where it doesn't, a
-- lamp's is the one its name begins with, among those another thing names, or
-- its own name.

ROOMS = 12                              -- the rooms things.lua keeps lights for
LAMPS = 8                               -- the lamps a room's page shows

-- "Kitchen temperature" is the kitchen, "Hall light" the hall.
function room_name(name)
    local s = name:gsub("%s+[Tt]emperature$", ""):gsub("%s+[Ll]ights?$", ""):gsub("%s+[Ll]amps?$", "")
    return s ~= "" and s or name
end

-- Whether `name` begins with room `room`, and what is left of it.
local function after(name, room)
    if name:sub(1, #room):lower() ~= room:lower() then return nil end
    local rest = name:sub(#room + 1)
    if rest ~= "" and not rest:find("^%s") then return nil end
    rest = rest:gsub("^%s+", "")
    return rest:sub(1, 1):upper() .. rest:sub(2)
end

-- A lamp's name in its own room: "Kitchen ceiling" is the ceiling there.
function lamp_name(name, room)
    local rest = after(name, room)
    return rest and rest ~= "" and rest or name
end

function lamp_room(name, known)
    local best
    for _, room in ipairs(known) do
        if after(name, room) and (not best or #room > #best) then best = room end
    end
    return best or room_name(name)
end

-- The rooms of `list`, the things to show, those with a temperature first; what came into the
-- home after its page was made (`late`) moves no room from its place: a new one stands last.
-- `known`, the names a lamp's begins with, filled as well.
function rooms_of(list, known)
    local out, by, damp = {}, {}, {}
    local function room(name)
        local r = by[name:lower()]
        if not r then
            r = { name = name, lamps = {} }
            by[name:lower()], out[#out + 1] = r, r
        end
        return r
    end
    for _, it in ipairs(list) do
        if it.kind == "damp" then damp[it.id:gsub("_humidity$", "")] = it.id end
    end
    for _, early in ipairs({ true, false }) do
        for _, it in ipairs(list) do
            if it.kind == "temp" and not it.late == early then
                local name = it.room or room_name(it.name)
                known[#known + 1] = name
                local r = room(name)
                if r.temp then                          -- a second one there stands by its own name
                    r = { name = it.name, lamps = {} }
                    out[#out + 1] = r
                end
                r.temp, r.damp = it.id, damp[it.id:gsub("_temperature$", "")]
            elseif it.kind == "player" and not it.late == early then
                known[#known + 1] = it.name
            end
        end
        for _, it in ipairs(list) do
            if it.kind == "lamp" and not it.late == early then
                local r = room(it.room or lamp_room(it.name, known))
                r.lamps[#r.lamps + 1] = it.id
            end
        end
    end
    return out
end

-- -- how they stand -------------------------------------------------------------

-- What a hand did shows at once. The home hears of it a moment later, and what
-- it says before then is the lamp as it was: for HOLD ms only an answer that
-- agrees is taken.
local HOLD = 1800

-- The lamps, by id: `now(ms)` the clock, `say(verb, ids, v)` sends, `shown(id)`
-- is called for each that changed.
function Lights(o)
    local L = { at = {}, held = {}, was = {} }

    local function put(id, it)
        L.at[id] = it
        o.shown(id)
    end

    function L.heard(it)
        local held, now = L.held[it.id], L.at[it.id]
        if held then
            local same = now and it.on == now.on and math.abs((it.level or 0) - (now.level or 0)) <= 2
            if not same and o.now() < held.till then return end
            L.held[it.id] = nil
        end
        it.last = it.level or now and now.last      -- how bright it comes on again
        put(it.id, it)
    end

    -- The link is lost: nothing is known of any.
    function L.forget()
        L.held = {}
        for id, it in pairs(L.at) do put(id, { id = id, last = it.last }) end
    end

    -- `ids` did not do it: each as it was.
    function L.undo(ids)
        for _, id in ipairs(ids) do
            local held = L.held[id]
            L.held[id] = nil
            if held then put(id, held.was) end
        end
    end

    local function set(ids, change)
        for _, id in ipairs(ids) do
            local was, held = L.at[id], L.held[id]
            local it = {}
            for k, v in pairs(was) do it[k] = v end
            change(it)
            it.last = it.level or it.last
            L.held[id] = { till = o.now() + HOLD, was = held and held.was or was }
            put(id, it)
        end
    end

    function L.on(ids)
        set(ids, function(it) it.on, it.level = true, it.last or 100 end)
        o.say("on", ids)
    end

    function L.off(ids)
        set(ids, function(it) it.on, it.level = false, nil end)
        o.say("off", ids)
    end

    -- How bright, 0 for off. `sent` false: shown alone, a finger is still on it.
    function L.level(ids, v, sent)
        if v <= 0 then
            if sent ~= false then L.off(ids) else set(ids, function(it) it.on, it.level = false, nil end) end
            return
        end
        set(ids, function(it) it.on, it.level = true, it.dims and v or 100 end)
        if sent ~= false then o.say("level", ids, v) end
    end

    -- The lamps of `ids` that are on, that are off, and those nobody hears of.
    function L.sorted(ids)
        local on, dark, gone = {}, {}, {}
        for _, id in ipairs(ids) do
            local it = L.at[id]
            local to = not (it and it.there) and gone or it.on and on or dark
            to[#to + 1] = id
        end
        return on, dark, gone
    end

    -- A room's lights in one: { on, dark, gone (how many), level }.
    function L.sum(ids)
        local on, dark, gone = L.sorted(ids)
        local all = 0
        for _, id in ipairs(on) do all = all + (L.at[id].level or 100) end
        return { on = #on, dark = #dark, gone = #gone, level = #on > 0 and (all + #on // 2) // #on or 0 }
    end

    -- A room's key: any on, all of them off; none on, those that were the last
    -- time come on again, or all.
    function L.press(room)
        local on, dark = L.sorted(room.lamps)
        if #on > 0 then
            L.was[room.name] = on
            return L.off(on)
        end
        local ids = {}
        for _, id in ipairs(L.was[room.name] or dark) do
            local it = L.at[id]
            if it and it.there then ids[#ids + 1] = id end
        end
        if #ids == 0 then ids = dark end
        if #ids > 0 then L.on(ids) end
    end

    -- A room's slider: the ones that are on, or all of them where none is. One drag is about the
    -- same lamps to its end, down to nothing and up again.
    function L.room_level(room, v, sent)
        local hand, now = L.hand, o.now()
        if not hand or hand.room ~= room or now > hand.till then
            local on, dark = L.sorted(room.lamps)
            hand = { room = room, ids = #on > 0 and on or dark }
            L.hand = hand
        end
        hand.till = now + HOLD
        if #hand.ids > 0 then L.level(hand.ids, v, sent) end
    end

    -- A room's white: of the lamps on, or of all of them where none is, those that have one.
    function L.white(room, k)
        local on, dark = L.sorted(room.lamps)
        local by = {}
        for _, id in ipairs(#on > 0 and on or dark) do
            local it = L.at[id]
            if it.lo then
                local v = math.max(it.lo, math.min(it.hi, k))
                by[v] = by[v] or {}
                table.insert(by[v], id)
            end
        end
        for v, ids in pairs(by) do
            set(ids, function(it) it.on, it.level, it.kelvin = true, it.level or it.last or 100, v end)
            o.say("white", ids, v)
        end
    end
    return L
end
