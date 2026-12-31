-- The home's own line: Home Assistant's WebSocket (moybyte.socket), by which it
-- tells of a thing as it changes, and answers what a user who is no
-- administrator may ask. source.lua holds one beside its requests, which carry
-- on wherever there is none.
--
--   line:open(ids)         signs in, and hears of `ids` from then on
--   line:want(ids)         hears of these too from now on, and at its next opening of these alone
--   line:talk()            reads what came; line:tick(ms), its pauses
--   line:ask(msg, done)    one command: done(result), or done(nil, why); a fourth argument how long an
--                          answer may take, in ms
--   line:rooms(ids, done)  the room each is in, by its id: done(rooms), or done()
--   line.up                signed in, and every one of `ids` told
--   o.heard(e)             a thing's state object, as a request answers one
--   o.moved(is)            "up", "down" (it opens again by itself) or "refused"
--                          (the token is wrong, and it never asks again: the
--                          home counts wrong ones and shuts the address out)
--   o.news()               something came to it: time for the next call
--
-- With o.step a call asks for one thing or reads one message, a thing's own, and o.step() asks for
-- the next call: a service's has to be short. Without it a call does all there is.
--
-- `subscribe_entities` and `render_template` are the ones Home Assistant's own
-- page lives by, and stand in no manual: a home that has them no longer is a
-- line that never comes up.

local PAUSE = { 2000, 5000, 15000, 30000, 60000 }
local WAIT = 15000                              -- for the sign-in's end, and for an answer

local Line = {}
Line.__index = Line

function HomeLine(o)
    return setmetatable({ address = o.address, secret = o.secret, heard = o.heard, moved = o.moved, step = o.step, news = o.news, up = false,
                          now = 0, tries = 0, at = 0, n = 0, waits = {}, raw = {}, ids = {} }, Line)
end

function Line:open(ids)
    self.ids = ids
    self:close()
    self.over = false
    local url = self.address:gsub("^http", "ws") .. "/api/websocket"
    self.s = moybyte.socket and moybyte.socket.open(url, "", 262144, self.secret, "home-assistant")      -- the console signs in
    self.inside, self.next_id, self.amid = false, nil, false
    self.till, self.n, self.waits, self.raw, self.hears = self.now + WAIT, 0, {}, {}, {}
    if not self.s then return self:down() end
    if self.news then self.s:on(self.news) end
end

function Line:want(ids)
    self.ids = ids
    if self.next_id or self.up then self.next_id = 1 end
    if self.up then self.step() end
end

function Line:close()
    if self.s then self.s:close() end
    self.s, self.up = nil, false
end

function Line:down(why)
    local waits = self.waits
    self:close()
    self.waits = {}
    self.tries = math.min(self.tries + 1, #PAUSE)
    self.at = self.now + PAUSE[self.tries]
    self.over = why == "refused"
    self.moved(why or "down")
    for _, w in pairs(waits) do if w.done then w.done(nil, "lost") end end
end

function Line:ask(msg, done, event, wait)
    if not self.s then return done and done(nil, "lost") end
    self.n = self.n + 1
    msg.id = self.n
    self.waits[self.n] = { done = done, event = event, till = self.now + (wait or WAIT) }
    if not self.s:send(JSON.text(msg)) then
        self.waits[self.n] = nil
        if done then done(nil, "full") end
        return nil
    end
    return self.n
end

-- A thing as it was with what changed on it: `s` its state, `a` its
-- attributes; "+" what came or is another, "-" the attributes that went.
function Line:entities(ev)
    local raw = self.raw
    for id, e in pairs(ev.a or {}) do
        raw[id] = { entity_id = id, state = e.s, attributes = e.a or {} }
        self.heard(raw[id])
    end
    for id, d in pairs(ev.c or {}) do
        local e, more, less = raw[id], d["+"] or {}, d["-"] or {}
        if e then
            e.state = more.s or e.state
            for k, v in pairs(more.a or {}) do e.attributes[k] = v end
            for _, k in ipairs(less.a or {}) do e.attributes[k] = nil end
            self.heard(e)
        end
    end
    for _, id in ipairs(ev.r or {}) do
        if raw[id] then
            raw[id].state = "unavailable"
            self.heard(raw[id])
        end
    end
end

function Line:signed_in()
    local function up()
        self.up, self.tries = true, 0
        self.moved("up")
    end
    if #self.ids == 0 then return up() end
    local wait = self.step and #self.ids or 1
    self.asks = function(ids)
        local first = 1
        self:ask({ type = "subscribe_entities", entity_ids = ids }, function(_, why)
            if why and self.s then self:down() end
        end, function(ev)
            self:entities(ev)
            wait, first = wait - first, 0
            if not self.up and wait <= 0 then up() end
        end)
    end
    if not self.step then return self.asks(self.ids) end
    self.next_id = 1
    self.step()
end

function Line:take(text)
    local got = JSON.read(text)
    if type(got) ~= "table" then return end
    local w = self.waits[got.id or 0]
    if not w then return end
    if got.type == "result" then
        if not got.success or not w.event then self.waits[got.id] = nil else w.till = nil end
        if w.done then w.done(got.success and (got.result or true) or nil, not got.success and (got.error or {}).code or nil) end
    elseif got.type == "event" and w.event then
        w.event(got.event or {})
    end
end

-- A call the console cut off half way (a service's that ran too long) had taken a message and told
-- nobody of it, a warning maybe: the line is opened anew, and says it all again.
function Line:talk()
    if not self.s then return end
    if self.amid then return self:down() end
    self.amid = true
    self:read_on()
    self.amid = false
end

function Line:read_on()
    local is, why = self.s:state()
    if is == "open" and not self.inside then
        self.inside = true
        self:signed_in()
    end
    while self.next_id and self.hears[self.ids[self.next_id]] do self.next_id = self.next_id + 1 end
    local id = self.next_id and self.ids[self.next_id]
    if id and self.s then
        self.next_id, self.till, self.hears[id] = self.next_id + 1, self.now + WAIT, true
        self.asks({ id })
        return self.step()
    end
    while self.s do
        local text, how = self.s:read()
        if text then
            self:take(text)
            if self.step then return self.step() end
        elseif how ~= "long" then
            break
        end
    end
    if self.s and is == "closed" then self:down(why == "signin" and "refused" or nil) end
end

function Line:tick(ms)
    self.now = self.now + ms
    if not self.s then
        if not self.over and moybyte.socket and self.now >= self.at then self:open(self.ids) end
        return
    end
    self:talk()
    if self.s and not self.up and self.now > self.till then return self:down() end
    for id, w in pairs(self.waits) do
        if w.till and self.now > w.till then
            self.waits[id] = nil
            if w.done then w.done(nil, "no answer") end
        end
    end
end

-- The home knows a thing's room by itself or by its device's; a template asks for both at once.
function Line:rooms(ids, done)
    local id
    local function over(rooms)
        if not id then return end
        self.waits[id] = nil
        self:ask({ type = "unsubscribe_events", subscription = id })
        id = nil
        done(rooms)
    end
    id = self:ask({ type = "render_template", timeout = 5,
                    template = "{% for e in " .. JSON.text(ids) .. " %}{{ e }}\t{{ area_name(e) or '' }}\n{% endfor %}" },
        function(_, why)
            if why then
                id = nil
                done()
            end
        end,
        function(ev)
            local rooms = {}
            for e, room in tostring(ev.result or ""):gmatch("([^\t\n]+)\t([^\n]+)") do rooms[e] = room end
            over(rooms)
        end)
end
