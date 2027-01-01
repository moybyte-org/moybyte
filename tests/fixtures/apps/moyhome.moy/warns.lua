-- The sensors that warn: water where none should be, smoke, gas and carbon
-- monoxide. A warning stands from the sensor's first word of it until that
-- sensor says it is over: seen by a person it is only quieter, and a sensor
-- that falls silent takes none back.
--
--   Warns(o)       o.raise(told, it), a warning nobody has seen, `told` where somebody was told of it
--                  before, or with no `it` fewer of them stand; o.calm(), none is left nobody has seen
--   w.heard(it)    a "warns" item of the source, `it.told` how far it is known already
--   w.seen(ids)    a person read these
--   w.on           the items that warn, the worst first, then the oldest
--   w.known        the ids that warn, each "told" or "seen"
--   w.line(it)     "Water: Kitchen sink"
--   w.word(it)     how the sensor is, in two words

WORST = { Smoke = 1, ["Carbon monoxide"] = 2, Gas = 3, Alarm = 4, Water = 5 }

function Warns(o)
    local W, unseen = { on = {}, known = {} }, {}
    function W.heard(it)
        local at
        for i, other in ipairs(W.on) do if other.id == it.id then at = i end end
        if it.there and not it.on then
            unseen[it.id], W.known[it.id] = nil, nil
            if at then table.remove(W.on, at) end
            if at then if next(unseen) == nil then o.calm() else o.raise(true) end end
        elseif it.on and not at then
            local was = it.told or W.known[it.id]
            local i = #W.on
            while i > 0 and WORST[W.on[i].of] > WORST[it.of] do i = i - 1 end
            table.insert(W.on, i + 1, it)
            if was == "seen" then return end
            unseen[it.id], W.known[it.id] = true, "told"
            o.raise(was == "told", it)
        end
    end
    function W.seen(ids)
        for _, id in ipairs(ids) do
            if unseen[id] then unseen[id], W.known[id] = nil, "seen" end
        end
    end
    function W.waits() return next(unseen) ~= nil end
    function W.line(it) return it.of .. ": " .. it.name end
    function W.word(it)
        if it.on then return it.of .. "!" end
        return it.there and "All well" or "Not there now"
    end
    return W
end

-- Who rings: a doorbell's event, a button's, or a sensor that says yes or no, each picked by a
-- person in Setup and never by itself.
--
--   Bells(o)      o.ring(it), one was pressed; o.clock(), the seconds since 1970 (UTC)
--   b.heard(it)   a "bell" item of the source
--   b.lost()      nobody listens, till each is heard of again
--   b.last        how each last was, by its id
--
-- What a home first says of one is how it stood: only what moves after that rings, or an event since
-- the listening began. What moves while somebody listens rings, whatever time the event says: the home's
-- clock and this one's may be far apart. Where nobody did for longer than LATE its time has to do, so one
-- from ten minutes ago rings no more.

local LATE = 60                         -- seconds
local BEFORE = { 0, 31, 59, 90, 120, 151, 181, 212, 243, 273, 304, 334 }

-- "2026-12-29T11:02:03.123+00:00" as seconds since 1970, nil for another text.
function bell_time(text)
    local y, m, d, h, min, sec, zone = tostring(text):match("^(%d+)-(%d+)-(%d+)T(%d+):(%d+):(%d+)%.?%d*(.*)$")
    y, m, d = math.tointeger(tonumber(y)), math.tointeger(tonumber(m)), math.tointeger(tonumber(d))
    if not y or not BEFORE[m] then return nil end
    local leap = y % 4 == 0 and (y % 100 ~= 0 or y % 400 == 0)
    local past = y - 1
    local days = (y - 1970) * 365 + past // 4 - past // 100 + past // 400 - 477 + BEFORE[m] + (leap and m > 2 and 1 or 0) + d - 1
    local side, zh, zm = zone:match("^([+-])(%d%d):?(%d%d)$")
    local off = side and (math.tointeger(tonumber(zh)) * 60 + math.tointeger(tonumber(zm))) * (side == "-" and -60 or 60) or 0
    return days * 86400 + math.tointeger(tonumber(h)) * 3600 + math.tointeger(tonumber(min)) * 60 + math.tointeger(tonumber(sec)) - off
end

function Bells(o)
    local last, since, began = {}, {}, o.clock()
    local B = { last = last }
    function B.lost()
        for id in pairs(last) do since[id] = since[id] or o.clock() end
    end
    function B.heard(it)
        if not it.there then return end
        local is, was, gap = it.at or it.on, last[it.id], since[it.id]
        last[it.id], since[it.id] = is, nil
        local at, now = it.at and bell_time(it.at), o.clock()
        if was == nil and not (at and at >= began) or is == was or is == false or it.silent then return end
        local missed = was == nil or gap and now - gap > LATE
        if at and missed and math.abs(now - at) > LATE then return end
        o.ring(it)
    end
    return B
end
