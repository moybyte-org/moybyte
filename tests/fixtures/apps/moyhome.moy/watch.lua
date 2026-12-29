-- What calls somebody wherever they are, and who listens for it: the window while it is in front,
-- the app's service (service.lua) behind anything else and with no window. One of them holds the
-- home's line at a time, and what it was told goes along when it hands over, so nothing is told
-- twice and what begins in between is told by the next.
--
--   the window sends    "take" and "gone": the line is wanted, is given back; "here", the answer to "who"
--   the service sends   "yours", its answer to "take"; "who", is a window there; "look" and "rang",
--                       what a window behind another app can do that a service can't
--   both send          "house": "on" and "off", the switch behind the gear; "lend", the window wants the
--                       console's device to pair it, and "lent", the service has let go of it; "how", and a
--                       word of h.is() (house.lua), how it stands
--
-- "take", "gone", "here" and "yours" carry what Calls' `known` answers, and "yours" the warnings
-- the service has told nobody of yet.

ME = "moyhome"

-- Whether a chosen thing calls somebody.
function calls(id, kind)
    return kind == "warns" or kind == "bell" or kind == "guard" and id:match("^alarm_control_panel%.") ~= nil
end

--   Calls(o)         o.raise(told), a warning stands, told already or not; o.calm(), none is left;
--                    o.ring(it), somebody is at the door
--   c.heard(it)      an item of the source
--   c.known()        what was told of, to hand over, nil from one that has heard of nothing yet;
--                    c.knows(t) takes it: a warning not in it is over
--   c.warns          Warns
function Calls(o)
    local C = { warns = Warns(o) }
    local bells = Bells({ ring = o.ring, clock = moybyte.clock })
    local sure = false                      -- it has heard how things stand: what it doesn't know is over
    function C.heard(it)
        sure = sure or it.there ~= nil and calls(it.id, it.kind)        -- (what a page begins with says nothing)
        if it.kind == "bell" then
            bells.heard(it)
        elseif it.kind == "warns" then
            C.warns.heard(it)
        elseif it.kind == "guard" and it.of == "alarm" then     -- one that went off
            C.warns.heard({ id = it.id, name = it.name, there = it.there, on = it.is == "triggered", of = "Alarm" })
        end
    end
    function C.known() return sure and { warns = C.warns.known, bells = bells.last } or nil end
    function C.knows(t)
        if type(t) ~= "table" then return end
        sure = true
        local stand, over = type(t.warns) == "table" and t.warns or {}, {}
        for id in pairs(C.warns.known) do if not stand[id] then over[#over + 1] = id end end
        for _, id in ipairs(over) do C.warns.heard({ id = id, there = true }) end       -- it ended meanwhile
        for id, how in pairs(stand) do C.warns.known[id] = how end
        for id, is in pairs(type(t.bells) == "table" and t.bells or {}) do bells.last[id] = is end
    end
    return C
end

-- The screen lit for a call, by an alarm (which lights it): one at a time, for a process has 16 timers
-- and a home may say forty things in a second.
local lit = 0
function light()
    local now = moybyte.clock()
    if now < lit and lit - now <= 1 then return end
    lit = now + 1
    moybyte.at(lit, function() end)
end

-- How this screen is let in: by a sign-in the console keeps (moybyte.sign_in), or by a token that
-- was typed in. A sign-in stands as moybyte.signed_in says, and the console renews it only while it
-- is asked how.
OUT, WORKS, RENEWED, ENDED = 0, 1, 2, 3
function let_in() return moybyte.signed_in("home") or OUT end       -- (nil where the person forbade it)

-- Whether a source on a sign-in is to be made anew: `is` as let_in says, `link` the source's. The
-- console makes a sign-in new that the home's line refused. The home counts what it refused and
-- shuts an address out, so one that isn't new is tried a second time after five minutes.
function Renewals()
    local shut_out, tried, renews
    return function(is, link)
        if is ~= WORKS then renews, tried = true, false end
        if link == "ok" then
            shut_out, tried = nil, false
        elseif link == "refused" then
            shut_out = shut_out or moybyte.clock()
        end
        if is ~= WORKS then return false end
        local anew = link ~= "ok" and (renews or shut_out and moybyte.clock() - shut_out >= (tried and 300 or 5))
        if anew then shut_out, tried = nil, not renews end
        renews = false
        return anew
    end
end
