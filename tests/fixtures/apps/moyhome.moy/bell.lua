-- Who rings: a doorbell's event, a button's, or a sensor that says yes or no, each picked by a
-- person in Setup and never by itself.
--
--   Bells(o)      o.ring(it), one was pressed; o.clock(), the seconds since 1970 (UTC)
--   b.heard(it)   a "bell" item of the source
--   b.last        how each last was, by its id
--
-- What a home first says of one is how it stood: only what moves after that rings, or an event since
-- the listening began. An event says when it was, so one that comes late (the line was lost meanwhile)
-- rings no more.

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
    local last, began = {}, o.clock()
    local B = { last = last }
    function B.heard(it)
        if not it.there then return end
        local is, was = it.at or it.on, last[it.id]
        last[it.id] = is
        local at, now = it.at and bell_time(it.at), o.clock()
        if was == nil and not (at and began and at >= began) or is == was or is == false then return end
        if it.silent or at and now and math.abs(now - at) > LATE then return end
        o.ring(it)
    end
    return B
end
