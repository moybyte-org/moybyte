-- What a person is asked about first: locks, garage doors, gates and house doors that move, and
-- alarms. The owner decided it on 26 December 2026 (#476): no PIN of this app's, a plain question
-- before each, and Home Assistant's own code where it asks for one. None is shown before the person
-- picks it in the setup, and each is told alone, by Src:guard and never with the lamps.
--
--   Guards(o)          o.told(id): how a thing stands has moved; o.closed(why): the question is over,
--                      with a line to say or nil; o.said(line): what became of a command, "" nothing;
--                      o.send(id, verb, code, done): done(got, or nil and why)
--   g.heard(it)        a "guard" item of the source
--   g.word(id)         how it stands, as the home says it, and g.icon(id)
--   g.acts(id)         what can be asked of it now: { verb, key's word, question }
--   g.raise(id, verb)  the question stands: true, or false where that can't be asked now
--   g.now()            { id, verb, ask, is, code = "digits" or "text" where one is wanted }, or nil
--   g.typed()          the person writes the code: it stands longer
--   g.ready()          Yes counts: not for the first moment, which a second tap may fall in
--   g.yes(code)        it is sent, once: false where it no longer stands
--   g.drop(why)        No, or it can't stand any more
--   g.tick(ms)

local WORDS = {
    locked = "Locked", unlocked = "Unlocked", locking = "Locking", unlocking = "Unlocking", jammed = "Jammed",
    open = "Open", closed = "Closed", opening = "Opening", closing = "Closing",
    disarmed = "Off", armed_home = "On, at home", armed_away = "On, away", armed_night = "On, at night",
    armed_vacation = "On, holiday", armed_custom_bypass = "On", arming = "Turning on", disarming = "Turning off",
    pending = "Wants its code", triggered = "Alarm!",
}
local MOVES = { locking = true, unlocking = true, opening = true, closing = true, arming = true, disarming = true }
local ARMS = { { "home", "at home", 1 }, { "away", "away", 2 }, { "night", "at night", 4 }, { "vacation", "holiday", 32 } }
local READY, STANDS, TYPES, LATE = 1000, 20000, 60000, 45000    -- ms

function Guards(o)
    local G, at, Q, sent = {}, {}, nil, nil
    local function there(id) return at[id] and at[id].there and at[id] or nil end

    function G.word(id)
        local it = there(id)
        return it and (WORDS[it.is] or it.is) or "Not there now"
    end
    function G.icon(id)
        local it = there(id)
        if not it then return "warn" end
        return it.of == "alarm" and (it.is == "triggered" and "warn" or "bell") or it.of == "lock" and "lock" or "home"
    end

    function G.acts(id)
        local it, out = there(id), {}
        if not it or MOVES[it.is] and it.of ~= "alarm" then return out end
        local function add(verb, word, ask) out[#out + 1] = { verb, word, ask } end
        if it.of == "lock" then
            if it.is ~= "unlocked" and it.is ~= "open" then add("unlock", "Unlock", "Unlock " .. it.name .. "?") end
            if it.is ~= "locked" then add("lock", "Lock", "Lock " .. it.name .. "?") end
        elseif it.of ~= "alarm" then
            if it.is ~= "open" and it.can & 1 ~= 0 then add("open", "Open", "Open " .. it.name .. "?") end
            if it.is ~= "closed" and it.can & 2 ~= 0 then add("close", "Close", "Close " .. it.name .. "?") end
        elseif it.is == "disarmed" then
            for _, a in ipairs(ARMS) do
                if it.can & a[3] ~= 0 then add(a[1], "Turn on, " .. a[2], "Turn on " .. it.name .. ", " .. a[2] .. "?") end
            end
        elseif it.is ~= "disarming" then
            add("off", "Turn off", "Turn off " .. it.name .. "?")
        end
        return out
    end

    local function over(why)
        Q = nil
        o.closed(why)
    end
    function G.now() return Q end
    function G.raise(id, verb)
        for _, a in ipairs(G.acts(id)) do
            if a[1] == verb then
                local it = at[id]
                local wants = it.code and (it.of ~= "alarm" or verb == "off" or it.arms)
                Q = { id = id, verb = verb, ask = a[3], was = it.is, age = 0, till = wants and TYPES or STANDS,
                      code = wants and it.code or nil,
                      is = "Now: " .. G.word(id) }
                return true
            end
        end
        return false
    end
    function G.typed() if Q then Q.till = Q.age + TYPES end end
    function G.ready() return Q ~= nil and Q.age >= READY end
    function G.drop(why) if Q then over(why) end end

    local function name(id) return at[id] and at[id].name or "It" end
    function G.yes(code)
        if not G.ready() or Q.code and (code or "") == "" then return false end
        local id, verb, coded = Q.id, Q.verb, Q.code ~= nil
        local mine = { id = id, was = Q.was, from = Q.was, age = 0 }
        sent = mine
        Q = nil
        o.closed("Asked. Waiting for " .. name(id))
        o.send(id, verb, coded and code or nil, function(got, why)
            if got or sent ~= mine then return end          -- the thing itself says the rest
            sent = nil
            if why == "no answer" or why == "lost" then      -- (anything but a word of the home's)
                o.said("No answer. Look at " .. name(id) .. " yourself")
            elseif why == "unauthorized" or why == "refused" then
                o.said("This screen's account may not do that")
            elseif coded and (why == "service_validation_error" or why == "answered 400") then
                o.said("Home Assistant didn't take that code")
            else
                o.said("Home Assistant said no. " .. name(id) .. ": " .. G.word(id))
            end
        end)
        return true
    end

    function G.heard(it)
        local was = at[it.id]
        it.name = it.name or was and was.name or it.id
        at[it.id] = it
        o.told(it.id)
        if sent and sent.id == it.id and it.there and it.is ~= sent.was and not MOVES[it.is] then
            local back = it.is == sent.from
            sent = nil
            o.said(it.is == "jammed" and name(it.id) .. " is jammed" or back and "It went back. " .. name(it.id) .. ": " .. G.word(it.id) or "")
        elseif sent and sent.id == it.id and MOVES[it.is] then
            sent.was = ""                   -- on its way: where it stops is news, the old place too
        end
        -- Last: the line of a question that ends stands over the last command's.
        if Q and Q.id == it.id and (not it.there or it.is ~= Q.was) then
            over(it.there and "It moved meanwhile. " .. name(it.id) .. ": " .. G.word(it.id) or name(it.id) .. " isn't there now")
        end
    end
    function G.tick(ms)
        if Q then
            Q.age = Q.age + ms
            if Q.age >= Q.till then over() end
        end
        if sent then
            sent.age = sent.age + ms
            if sent.age >= LATE and not MOVES[at[sent.id] and at[sent.id].is] then       -- (an alarm may take a minute)
                local id = sent.id
                sent = nil
                o.said("Nothing moved. " .. name(id) .. ": " .. G.word(id))
            end
        end
    end
    return G
end
