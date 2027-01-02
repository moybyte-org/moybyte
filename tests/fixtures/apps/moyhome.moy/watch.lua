-- The app's two halves. The service (service.lua) holds the home's line, always; the window shows what
-- the service has and asks it to do things. Both ends of what they say to each other are here.
--
--   the window sends    "tell" with one of these:
--       "open", new, known      somebody looks at it, everything is wanted; `new` where it has just begun,
--                               `known` the warnings it knows of
--       "rest", new, known      something is over it, what calls somebody is enough
--       "take"                  what the person chose, or how this screen is let in, has moved
--       "got", n                batch n is read
--       "do", id, verb, ...     a call of the source; "look" and "who" with an address are Setup's, of the
--                               home there, and the one shown goes on beside them; "act" and "guard" end with
--                               the second they were asked in
--       "seen", keys            the page with these stands on a lit screen
--       "read", keys            a person has read these warnings
--       "housed"                the switch behind the gear has moved
--       "timer"                 a recipe's timer, kept as prefs' "timer", began or is over
--   the service sends   "now", n, rows: a batch of rows, the next one once this is read
--
-- A row is an item of the source (service.lua), whose `told` says how far a warning is known, or
--   { kind = "link", is, up }            the source's link, or "out": no sign-in and no token lets it in
--   { kind = "house", is }               a word of h.is() (house.lua)
--   { kind = "ring", id, key, told }     somebody is at the door; `told` where the service says so itself
--   { kind = "part", n, data }, { kind = "did", n, ok, why }     what "do" n came to
-- Of a thing only how it stands now is sent. What warns, what rings and an answer go in order, each of them.

ME = "moyhome"
local FULL = -2                         -- moybyte.send's word for a box with no room

-- Whether a chosen thing calls somebody.
function calls(id, kind)
    return kind == "warns" or kind == "bell" or kind == "guard" and id:match("^alarm_control_panel%.") ~= nil
end

-- What the person chose, as it is kept: { id, name, kind, room, off, late } each, once. Nil before the first Setup.
function chosen_things()
    local kept, out, seen = prefs.get("things"), {}, {}
    if type(kept) ~= "table" then return nil end
    for _, it in ipairs(kept) do
        if type(it) == "table" and type(it.id) == "string" and type(it.name) == "string" and not seen[it.id] then
            seen[it.id], it.room = true, type(it.room) == "string" and it.room or nil
            out[#out + 1] = it
        end
    end
    return out
end

-- A chosen thing the home no longer names.
function gone(id, kind, name) return { id = id, kind = kind, name = name, there = false, picks = {}, group = { id } } end

--   Rows(o)          the service's end: o.row(it), an item before it goes; o.gone(), no window is left
--   r.put(it)        what stands now, or what happened
--   r.window         "open", "rest", or nil
--   r.opens(new), r.rests(), r.got(n)    what a window said
--   r.forget(stays)  of what stands only the rows `stays` is true of are left
--   r.idle()         whether everything put was read: time for the next part of something long
--   r.beat()         once a second
function Rows(o)
    local R = { window = nil }
    local last, order, moved, queue = {}, {}, {}, {}        -- what stands, by its id; ids and events still to go
    local batch, n, stood, due = nil, 0, 0, false
    local function send()
        stood = 0
        local got = moybyte.send(ME, "now", n, batch)
        if got ~= 0 then return end
        R.window, batch, queue, moved = nil, nil, {}, {}
        o.gone()
    end
    local function flush()
        due = false
        if not R.window or batch or #queue == 0 then return end
        batch, n = {}, n + 1
        while #batch < 16 and queue[1] do
            local q = table.remove(queue, 1)
            if type(q) == "string" then
                moved[q], q = nil, last[q]
            end
            batch[#batch + 1] = o.row(q)
            if q.kind == "part" then break end
        end
        send()
    end
    local function soon()
        if due or batch then return end
        moybyte.after(1, flush)
        due = true                      -- (last: the console may cut a long call off anywhere before)
    end
    local function move(id)
        if moved[id] then return end
        moved[id], queue[#queue + 1] = true, id
    end
    function R.put(it)
        local events = it.kind == "ring" or it.kind == "part" or it.kind == "did"
        if not events then
            if not last[it.id] then order[#order + 1] = it.id end
            last[it.id] = it
        end
        if events or calls(it.id, it.kind) then
            if R.window then queue[#queue + 1] = it end
        elseif R.window == "open" then
            move(it.id)
        end
        soon()
    end
    function R.opens(new)
        if new then batch, queue, moved = nil, {}, {} end
        R.window = "open"
        for _, id in ipairs(order) do move(id) end
        soon()
    end
    function R.rests() R.window = "rest" end
    function R.got(which)
        if which ~= n then return end
        batch = nil
        soon()
    end
    function R.idle() return not batch and #queue == 0 end
    function R.forget(stays)
        local had, asked = order, queue
        order, queue = {}, {}
        for _, id in ipairs(had) do
            if stays(last[id]) then order[#order + 1] = id else last[id], moved[id] = nil, nil end
        end
        for _, q in ipairs(asked) do
            if type(q) ~= "string" or last[q] then queue[#queue + 1] = q end
        end
    end
    -- A batch nobody read is sent again (a window reads one once), and an empty one now and then: that is
    -- how a window that ended is noticed.
    function R.beat()
        if not R.window then return end
        stood = stood + 1
        if stood < 3 then return end
        if not batch then batch, n = {}, n + 1 end
        send()
    end
    return R
end

--   Home(o)          the window's end, which answers a source's calls: o.heard(it), o.ring(row), o.link(),
--                    o.house(is); o.known(), the warnings it knows of
--   h.open(), h.rest(), h.take(), h.seen(keys), h.read(keys), h.housed(), h.timer()    as the messages above
--   h.link, h.up     the source's, "lost" while no service is there
--   h.tell()         reads what came, in a handler
function Home(o)
    local H, asks, n, came, read, new = { link = "start", up = false }, {}, 0, {}, nil, true
    local there, looks, down = false, true, 0
    local full = {}                     -- what the service's box had no room for, in its order
    local function say(...)
        local got = #full > 0 and FULL or moybyte.send(ME, "tell", ...)
        if got == FULL then full[#full + 1] = table.pack(...) end
        return got ~= 0
    end
    local function again()
        while full[1] and moybyte.send(ME, "tell", table.unpack(full[1], 1, full[1].n)) ~= FULL do table.remove(full, 1) end
    end
    local function hello()
        there = say(looks and "open" or "rest", new, o.known())
        if not there then return end
        new = false
        if H.takes and say("take") then H.takes = nil end
        for _, a in pairs(asks) do
            if a.held and say(table.unpack(a.held, 1, a.held.n)) then a.held = nil end
        end
    end
    local function lost(why)
        local all = asks
        asks = {}
        for _, a in pairs(all) do a.done(nil, a.verb == "say" and "no answer" or why) end      -- (it may have gone out)
    end
    local function ask(verb, done, part, ...)
        n = n + 1
        local waits = (verb == "look" or verb == "who") and ... ~= nil      -- Setup's: it may be what starts the service
        local a = { done = done, part = part, verb = verb }
        if there and say("do", n, verb, ...) then
            asks[n] = a
        elseif waits then
            a.held, asks[n] = table.pack("do", n, verb, ...), a
            moybyte.service_start()
            hello()
        else
            done(nil, "lost")
        end
    end
    function H.open()
        moybyte.service_start()
        looks = true
        hello()
    end
    function H.rest()
        looks = false
        hello()
    end
    function H.take()
        moybyte.service_start()
        H.link, H.up, H.takes = "start", false, true
        hello()
    end
    function H.seen(keys) say("seen", keys) end
    function H.read(keys) say("read", keys) end
    function H.housed()
        moybyte.service_start()
        say("housed")
    end
    function H.timer()
        moybyte.service_start()
        say("timer")
    end
    function H.act(_, id, verb, v, done) ask("act", done or function() end, nil, id, verb, v, moybyte.clock()) end
    function H.guard(_, id, verb, code, done) ask("guard", done, nil, id, verb, code, moybyte.clock()) end
    function H.say(_, text, done, lang) ask("say", done, nil, text, lang) end
    function H.who(_, done, address) ask("who", done, nil, address) end
    function H.look(_, done, address)
        local items = {}
        ask("look", function(ok, why) done(ok and items, why) end, function(data)
            for _, it in ipairs(data) do items[#items + 1] = it end
        end, address)
    end
    function H.picture(_, id, done)
        for _, a in pairs(asks) do if a.verb == "picture" then a.part = function() end end end
        local parts = {}
        ask("picture", function(ok, why) done(ok and table.concat(parts), why) end, function(data) parts[#parts + 1] = data end, id)
    end
    function H.asking()                 -- for the tests
        for _, a in pairs(asks) do return a.verb end
    end
    local ROWS = {
        link = function(it)
            H.link, H.up = it.is, it.up
            o.link()
        end,
        house = function(it) o.house(it.is) end,
        ring = o.ring,
        part = function(it) if asks[it.n] and asks[it.n].part then asks[it.n].part(it.data) end end,
        did = function(it)
            local a = asks[it.n]
            asks[it.n] = nil
            if a then a.done(it.ok, it.why) end
        end,
    }
    function H.tell()
        local all = came
        came = {}
        for _, b in ipairs(all) do
            if b[1] ~= read then
                read = b[1]
                for _, it in ipairs(b[2]) do (ROWS[it.kind] or o.heard)(it) end
            end
            say("got", b[1])
        end
        if H.gone then
            H.gone = nil
            lost("lost")
            H.link, H.up = "lost", false
            o.link()
        end
    end
    -- Once a second: a service that ended, whoever ended it, is asked for again.
    function H.beat()
        again()
        if there then down = 0 return end
        down = down + 1
        if down % 5 == 0 then moybyte.service_start() end
        if down == 20 then lost("lost") end
    end
    moybyte.on("now", function(_, which, rows)
        came[#came + 1] = { which, rows }
        ui.post("told")
    end)
    moybyte.on("service", function(_, is)
        full = {}
        if is == "up" then
            read = nil
            hello()
        else
            there, H.gone = false, true
            ui.post("told")
        end
    end)
    return H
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
