-- The service. In here alone is anything of the home's asked for: its line first, then the source beside
-- it, then what the service does with them.

-- The home's own line: Home Assistant's WebSocket (moybyte.socket), by which it
-- tells of a thing as it changes, and answers what a user who is no
-- administrator may ask. A source holds one beside its requests, which carry
-- on wherever there is none.
--
--   line:open(ids)         signs in, and hears of `ids` from then on
--   line:want(ids)         hears of these too from now on, and at its next opening of these alone
--   line:talk()            reads what came; line:tick(ms), its pauses
--   line:ask(msg, done)    one command: done(result), or done(nil, why), and true where that is the
--                          home's own word; a fourth argument how long an answer may take, in ms
--   line:rooms(ids, done)  the room each is in, by its id: done(rooms), or done()
--   line.up                signed in, and every one of `ids` told
--   o.heard(e)             a thing's state object, as a request answers one
--   o.gone(id)             one of `ids` is not in the home
--   o.moved(is)            "up", "down" (it opens again by itself) or "refused"
--                          (the token is wrong, and it never asks again: the
--                          home counts wrong ones and shuts the address out)
--   o.news()               something came to it: time for the next call
--
-- With o.step a call asks for one thing or reads one message, a long one in parts, and o.step() asks
-- for the next call: a service's has to be short. Without it a call does all there is.
--
-- `subscribe_entities` and `render_template` are the ones Home Assistant's own
-- page lives by, and stand in no manual: a home that has them no longer is a
-- line that never comes up.

local PAUSE = { 2000, 5000, 15000, 30000, 60000 }
local WAIT = 15000                              -- for the sign-in's end, and for an answer

local Line = {}
Line.__index = Line

function HomeLine(o)
    return setmetatable({ address = o.address, secret = o.secret, heard = o.heard, gone = o.gone, moved = o.moved, step = o.step, news = o.news, up = false,
                          now = 0, tries = 0, at = 0, n = 0, waits = {}, raw = {}, ids = {} }, Line)
end

function Line:open(ids)
    self.ids = ids
    self:close()
    self.over = false
    local url = self.address:gsub("^http", "ws") .. "/api/websocket"
    self.s = moybyte.socket and moybyte.socket.open(url, "", 262144, self.secret, "home-assistant")      -- the console signs in
    self.inside, self.next_id, self.amid, self.reads = false, nil, false, nil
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

-- The home has begun to say how all of it stands, and isn't through.
function Line:begun() return self.s ~= nil and not self.up and next(self.raw) ~= nil end

function Line:down(why)
    local waits = self.waits
    self:close()
    self.waits = {}
    self.tries = math.min(self.tries + 1, #PAUSE)
    self.at = self.now + PAUSE[self.tries]
    self.over = why == "refused"
    self.moved(why or "down")
    for _, w in pairs(waits) do if w.done then w.done(nil, "no answer") end end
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
            for _, gone in ipairs({ less.a or {}, more.a and JSON.nulls[more.a] or {} }) do
                for _, k in ipairs(gone) do e.attributes[k] = nil end
            end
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
            for _, id in ipairs(first > 0 and ids or {}) do
                if self.raw[id] == nil then
                    self.raw[id] = false
                    self.gone(id)
                end
            end
            wait, first = wait - first, 0
            if not self.up and wait <= 0 then up() end
        end)
    end
    if not self.step then return self.asks(self.ids) end
    self.next_id = 1
    self.step()
end

function Line:take(got)
    if type(got) ~= "table" then return end
    local w = self.waits[got.id or 0]
    if not w then return end
    if got.type == "result" then
        if not got.success or not w.event then self.waits[got.id] = nil else w.till = nil end
        if w.done then w.done(got.success and (got.result or true) or nil, not got.success and (got.error or {}).code or nil, not got.success) end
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
    if self.reads then
        local through, got = self.reads()
        if through then
            self.reads = nil
            self:take(got)
        end
        return self.step()
    end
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
        if text and self.step then
            self.reads = JSON.slowly(JSON.read, text)
            return self:read_on()
        elseif text then
            self:take(JSON.read(text))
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

-- Where the home's things come from. The pages know a SOURCE and never Home
-- Assistant: another one (a weather service) takes its place by
-- answering the same calls.
--
--   src:look(done)         every thing it can show and who answers a sentence
--                          ("talker"), a list of items without
--                          their values: done(items), or done(nil, why)
--   src:again()            what is watched, asked for anew
--   src:watch(ids)         the things on the glass now; no other is asked for
--   src:want(ids)          what the line is to tell of from now on
--   src:tick(ms)           its work, a step at a time
--   src:act(id, verb, v, done)  a player's: play, next, prev, volume (0 to 100), pick
--                          (one of its picks), join (another player's id), leave;
--                          a lamp's, or a list of lamps' in one go: on, off,
--                          level (1 to 100), white (in kelvin); done(true), or done(nil, why)
--   src:guard(id, verb, code, done)   one lock, door or alarm told to move (doors.lua asks first):
--                          done(true), or done(nil, why), "no answer" for all but the home's own word; the
--                          code goes with it and is kept nowhere
--   src:say(text, done, lang)  a sentence to `src.talker`, the item the person
--                          chose at the setup: done(answer), or done(nil, why): "lost" (or "nobody") where
--                          it never went out, "no answer" where it did and none came, else the
--                          home's own word; `lang` its language, the home's own where none is said
--   src:who(done)          whom the home takes this screen for, { name, is_admin, is_owner }: done(it), or
--                          done() where the home can't say
--   src:picture(id, piece, done)  its picture's bytes: piece(bytes) for each part as it comes, not before
--                          piece() says that the last was taken; the one asked for before is dropped
--   src.link               "start", "ok", "lost" or, the console itself on no network, "wifi" (it tries again by itself)
--                          or "refused" (it does not: the home won't let it in)
--   src.heard(item)        called with each item that came, whole; o.gone(id) with one the home hasn't
--
-- The home tells by its line where it has one, and is asked by
-- requests where it has none; `o.all` names what the line is to tell of.
--
-- An item is { id, kind, name, room (where the home says it), ... }:
--   temp    value, unit, there                 there false: it has no reading now
--   damp    value, there                       a room's humidity, in percent
--   sky     look, value, unit, days = { { at, look, hi, lo, rain }, ... },
--           hours = { { at, look, value, rain }, ... }
--   player  on, title, artist, volume, picks, group, picture (it has one)
--   lamp    there, on, level (1 to 100, while it is on), dims, kelvin, lo, hi
--           (the whites it can be; nil where it has one), many (a group, whose
--           lamps the home has one by one too)
--
--   warns   there, on, of ("Water", "Smoke", "Gas", "Carbon monoxide")
--
--   bell    there, at (when it last was pressed) or on, of ("Doorbell", "Button", "Signal"), silent (it told
--           of something else than a ring)
--
--   guard   there, is (the home's word), of ("lock", "garage", "gate", "door", "alarm"), can (the
--           home's bits), code ("digits" or "text": it wants one), arms (one to turn it on too)
--
-- KINDS is the whole of what is shown and VERBS, LAMP and MOVE of what is ever sent: a plug, a
-- valve and a heater are in none, so no page and no setting can reach one. What MOVE has, a person
-- is asked about each time (doors.lua: the owner, 26 December 2026, #476). A sentence is the one way
-- past that: a talker does what Home Assistant lets it, a garage door too, so none is asked before
-- the person chose it.

local KINDS = { sensor = "temp", weather = "sky", media_player = "player", light = "lamp", conversation = "talker",
                binary_sensor = "warns", event = "bell", lock = "guard", cover = "guard", alarm_control_panel = "guard" }
local DOORS = { garage = "garage", gate = "gate", door = "door" }       -- the covers among them, no blind
local MEASURES = { temperature = "temp", humidity = "damp" }    -- the sensors among them
-- Of the sensors that say yes or no, those that warn: no door, lock or movement is shown.
local WARNS = { moisture = "Water", smoke = "Smoke", gas = "Gas", carbon_monoxide = "Carbon monoxide" }
local RINGS = { doorbell = "Doorbell", button = "Button" }      -- the events among what rings
local VERBS = {
    play = { "media_play_pause" },
    next = { "media_next_track" },
    prev = { "media_previous_track" },
    volume = { "volume_set", "volume_level", function(v) return math.max(0, math.min(100, v)) / 100 end },
    pick = { "select_source", "source" },
    join = { "join", "group_members", function(v) return { v } end },
    leave = { "unjoin" },
}
local LAMP = {
    on = { "turn_on" },
    off = { "turn_off" },
    level = { "turn_on", "brightness_pct" },
    white = { "turn_on", "color_temp_kelvin" },
}
local MOVE = {
    lock = { lock = "lock", unlock = "unlock" },
    cover = { open = "open_cover", close = "close_cover" },
    alarm_control_panel = { off = "alarm_disarm", home = "alarm_arm_home", away = "alarm_arm_away", night = "alarm_arm_night",
                            vacation = "alarm_arm_vacation" },
}
local EVERY = { temp = 30000, sky = 600000, player = 2000, lamp = 5000, warns = 10000, guard = 5000, bell = 5000 }     -- ms between two asks
local AGAIN = { 2000, 5000, 10000, 30000, 60000 }               -- after a lost link
local DOUBT = 4000
local HAND, DOOR, THINKS = 5000, 3000, 120000                   -- how long what a hand asked may wait to be sent, a
                                                                -- door's too; how long who was asked may think

-- What the home says, as the kind of value it is shown as: a number no measure of a home is past (a sensor
-- nobody ever set says 3.4e38), and words, nil for none.
local function number(v)
    v = tonumber(v)
    return v and math.abs(v) < 1e6 and v or nil
end
local function words(v)
    v = type(v) == "number" and tostring(v) or v
    return type(v) == "string" and v ~= "" and v or nil
end
local function list_of(list)
    local out = {}
    for _, v in ipairs(type(list) == "table" and list or {}) do out[#out + 1] = words(v) end
    return out
end
local function share(v) return v and math.max(0, math.min(100, math.floor(v + 0.5))) end        -- in percent

local function forecast(rows, day)
    local out = {}
    for i, r in ipairs(type(rows) == "table" and rows or {}) do
        r = type(r) == "table" and r or {}
        out[i] = { at = words(r.datetime), look = words(r.condition), rain = share(number(r.precipitation_probability)) }
        if day then
            out[i].hi, out[i].lo = number(r.temperature), number(r.templow)
        else
            out[i].value = number(r.temperature)
        end
    end
    return out
end

-- Home Assistant's state object as an item, nil for what is not shown.
local function item_of(e)
    if type(e) ~= "table" then return nil end
    local id, a, state = e.entity_id, type(e.attributes) == "table" and e.attributes or {}, words(e.state) or "unknown"
    if type(id) ~= "string" then return nil end
    local kind = KINDS[id:match("^[^.]+")]
    if kind == "temp" then kind = MEASURES[a.device_class] end
    local domain = id:match("^[^.]+")
    if domain == "binary_sensor" and a.device_class == nil then kind = "bell" end
    if domain == "event" and a.device_class and not RINGS[a.device_class] then return nil end
    if not kind or domain == "cover" and not DOORS[a.device_class] or kind == "warns" and not WARNS[a.device_class] then return nil end
    local it = { id = id, kind = kind, name = words(a.friendly_name) or id }
    local there = state ~= "unavailable" and state ~= "unknown"
    if kind == "temp" or kind == "damp" then
        it.there = there
        it.value, it.unit = there and number(state) or nil, words(a.unit_of_measurement)
    elseif kind == "sky" then
        it.look, it.value, it.unit = there and state or nil, number(a.temperature), words(a.temperature_unit)
    elseif kind == "player" then
        it.there = there
        it.on = state == "playing"
        it.title, it.artist = words(a.media_title), words(a.media_artist)
        local loud = number(a.volume_level)
        it.volume = loud and share(loud * 100)
        it.picks, it.group = list_of(a.source_list), a.group_members and list_of(a.group_members) or { id }
        it.picture = a.entity_picture ~= nil or it.title ~= nil
    end
    if kind == "guard" then
        it.there, it.is, it.can = there, state, math.tointeger(number(a.supported_features) or 0) or 0
        it.of = domain == "lock" and "lock" or domain == "cover" and DOORS[a.device_class] or "alarm"
        local form = type(a.code_format) == "string" and a.code_format      -- a lock's is a pattern
        it.code = form and ((form == "number" or not form:gsub("\\d", ""):find("%a")) and "digits" or "text") or nil
        it.arms = a.code_arm_required ~= false
    end
    if kind == "bell" then
        it.there, it.of = there, domain == "event" and (RINGS[a.device_class] or "Button") or "Signal"
        if domain == "event" then
            it.at, it.silent = state, a.device_class == "doorbell" and a.event_type ~= nil and a.event_type ~= "ring"
        else
            it.on = state == "on"
        end
    end
    if kind == "warns" then it.there, it.on, it.of = there, state == "on", WARNS[a.device_class] end
    if kind == "lamp" then
        local modes = {}
        for _, m in ipairs(type(a.supported_color_modes) == "table" and a.supported_color_modes or {}) do modes[m] = true end
        it.there, it.on = there, state == "on"
        it.dims = next(modes) ~= nil and not modes.onoff
        local bright = it.dims and number(a.brightness)
        it.level = it.on and (bright and math.max(1, share(bright / 2.55)) or 100) or nil
        if modes.color_temp then
            it.kelvin, it.lo, it.hi = number(a.color_temp_kelvin), number(a.min_color_temp_kelvin) or 2700,
                                      number(a.max_color_temp_kelvin) or 6500
        end
        it.many = type(a.entity_id) == "table"
    end
    return it
end

local Src = {}
Src.__index = Src

-- `o`: address ("http://192.168.1.5:8123"), secret (the name its sign-in or
-- token is kept under, moybyte.sign_in and moybyte.secret_set), heard, gone.
function HomeAssistant(o)
    local self
    self = setmetatable({ address = o.address, secret = o.secret, talker = o.talker, heard = o.heard or function() end,
                          gone = o.gone or function() end, step = o.step, lamps = 0,
                          link = "start", now = 0, due = {}, ids = {}, jobs = {}, sky = {}, tries = 0,
                          wait = 0, no = 0 }, Src)
    self.all = o.all or {}
    if moybyte.socket then
        self.line = HomeLine({ address = o.address, secret = o.secret, step = o.step, news = o.news, gone = self.gone, heard = function(e)
            local it = item_of(e)
            if not it then return self.gone(e.entity_id) end        -- (no such thing any more: its kind was taken away)
            if it.kind ~= "sky" then return self.heard(it) end
            local says = it.id .. tostring(it.look) .. tostring(it.value)
            if self.sky_said ~= says then               -- the weather comes with its days, by request
                self.sky_said = says
                if self.due[it.id] then self.due[it.id] = 0 end
            end
        end, moved = function(is)
            if is == "refused" then self:refused() end
            if is == "up" or self.link == "ok" then self.wait = 0 end      -- (is it still there? asked at once)
            if is == "up" then self.link, self.tries, self.no = "ok", 0, 0 else self:again() end
        end })
        self.line:open(self.all)
    end
    return self
end
-- What it holds open goes, and who still waits for an answer is told there will be none.
function Src:close()
    local line, jobs, rooms, who = self.line, self.jobs, self.asks_rooms, self.asks_who
    if self.job_now then jobs[#jobs + 1] = self.job_now end
    if self.r then self.r:close() end
    self.line, self.r, self.jobs, self.job_now, self.asks_rooms, self.asks_who = nil, nil, {}, nil, nil, nil
    if line then
        line:close()
        for _, w in pairs(line.waits) do if w.done then w.done(nil, "lost") end end
    end
    for _, j in ipairs(jobs) do if j.done then j.done(nil, "lost") end end
    if rooms then rooms.done(nil, "lost") end
    if who then who.done() end
end

function Src:watch(ids)
    local due, known = {}, {}
    self.lamps = 0
    for _, id in ipairs(ids) do
        local kind = KINDS[id:match("^[^.]+")]
        if EVERY[kind or ""] then       -- of another it knows nothing to ask
            known[#known + 1], due[id] = id, self.due[id] or 0
        end
        if kind == "lamp" then self.lamps = self.lamps + 1 end
    end
    self.ids, self.due = known, due
end

function Src:want(ids)
    self.all = ids
    if self.line then self.line:want(ids) end
end

-- Everything watched is asked for anew.
function Src:again()
    for id in pairs(self.due) do self.due[id] = 0 end
end

-- The next short call of one with o.step, and whether a request's answer is worth a look before the beat.
function Src:go_on()
    if self.reads or self.bit then return self:answer() end
    if self.asks_rooms and self.line and self.line.up then return self:ask_rooms() end
    if self.line then self.line:talk() end
end
function Src:busy() return self.r ~= nil or #self.jobs > 0 or self.asks_rooms ~= nil or self.asks_who ~= nil end

function Src:job(j)
    if self.link == "refused" then return j.done and j.done(nil, "refused") end
    self.jobs[#self.jobs + 1] = j
end
-- What a hand asked goes before what nobody waits for and after what a hand asked before it, and soon or not at all.
function Src:hand(j, most)
    if self.link ~= "ok" and self.link ~= "start" then return j.done(nil, self.link == "refused" and "refused" or "lost") end
    local at = 1
    while self.jobs[at] and self.jobs[at].hand do at = at + 1 end
    j.once, j.hand, j.till = true, true, self.now + (most or HAND)
    table.insert(self.jobs, at, j)
end
-- Whether the line takes it: not ahead of what waits for a request.
function Src:direct()
    local now, first = self.job_now, self.jobs[1]
    return self.line and self.line.up and not (now and now.hand or first and first.hand)
end
-- The home won't let it in: nothing more is asked, and who waits is told.
function Src:refused()
    local jobs = self.jobs
    self.link, self.jobs = "refused", {}
    for _, j in ipairs(jobs) do if j.done then j.done(nil, "refused") end end
end

local function post(path, body)
    return { method = "POST", path = path, body = JSON.text(body) }
end

-- Each lamp of `ids` told the same in one request, its new state asked for once it has moved: what
-- the home answers with is a lamp still on its way.
function Src:light(ids, verb, v, done)
    local how = LAMP[verb]
    if not how or #ids == 0 then return false end
    for _, id in ipairs(ids) do
        if KINDS[id:match("^[^.]+")] ~= "lamp" then return false end
    end
    local body = { entity_id = ids }
    if how[2] then body[how[2]] = v end
    local function told(got, why)
        done(got and true or nil, why)
        for _, id in ipairs(ids) do
            if self.due[id] then self.due[id] = got and self.now + 1500 or 0 end
        end
    end
    if self:direct() then
        self.line:ask({ type = "call_service", domain = "light", service = how[1], service_data = body }, told)
        return true
    end
    local j = post("/api/services/light/" .. how[1], body)
    j.done = told
    self:hand(j)
    return true
end

function Src:act(id, verb, v, done)
    done = done or function() end
    if type(id) == "table" then return self:light(id, verb, v, done) end
    local how = VERBS[verb]
    if not how or KINDS[id:match("^[^.]+")] ~= "player" then return false end
    local body = { entity_id = id }
    if how[2] then body[how[2]] = how[3] and how[3](v) or v end
    if self:direct() then                   -- what it changed comes by itself
        self.line:ask({ type = "call_service", domain = "media_player", service = how[1], service_data = body }, function(got, why)
            done(got and true or nil, why)
        end)
        return true
    end
    local j = post("/api/services/media_player/" .. how[1], body)
    j.done = function(changed, why)
        done(changed and true or nil, why)
        for _, e in ipairs(type(changed) == "table" and changed or {}) do
            local it = item_of(e)
            if it then self.heard(it) end
        end
        for other in pairs(self.due) do         -- a group moves with it
            if KINDS[other:match("^[^.]+")] == "player" then self.due[other] = self.now + 700 end
        end
    end
    self:hand(j)
    return true
end

function Src:guard(id, verb, code, done)
    local domain = type(id) == "string" and id:match("^[^.]+")
    local how = MOVE[domain or ""] and MOVE[domain][verb]
    if not how then return false end
    local body = { entity_id = id, code = code }
    local function told(got, why, its)
        if self.due[id] then self.due[id] = 0 end
        done(got and true or nil, its and why or "no answer")
    end
    if self:direct() then
        self.line:ask({ type = "call_service", domain = domain, service = how, service_data = body }, told, nil, 40000)
        return true
    end
    local j = post("/api/services/" .. domain .. "/" .. how, body)
    j.done = told
    self:hand(j, DOOR)
    return true
end

-- Why a request or a command never left the console.
local UNSENT = { lost = true, full = true, ABSENT = true, DENIED = true }

-- The form an answer in steps should have is said with the question: the conversation API takes no
-- other instruction, and to the built-in agent it would be part of the sentence.
function Src:say(text, done, lang)
    if not self.talker then return done(nil, "nobody") end
    local ask = { text = text .. (self.talker ~= STEPS.BUILT_IN and STEPS.FORM or ""), conversation_id = self.talk, agent_id = self.talker, language = lang }
    local direct, j = self:direct(), nil
    local function told(got, why, its)
        local r = type(got) == "table" and got.response
        if type(r) ~= "table" then
            why = tostring(why)
            if why == "refused" or its and (direct or why:find("^answered")) then return done(nil, why) end
            return done(nil, (j and j.unsent or UNSENT[why]) and "lost" or "no answer")
        end
        self.talk = words(got.conversation_id)
        local plain = type(r.speech) == "table" and r.speech.plain
        done(type(plain) == "table" and words(plain.speech) or "", r.response_type)
    end
    if direct then                          -- a request ends after some seconds of silence
        ask.type = "conversation/process"
        return self.line:ask(ask, told, nil, THINKS)
    end
    j = post("/api/conversation/process", ask)
    j.done = told
    self:hand(j)
end

function Src:look(done)
    local items, any, tail = {}, false, ""
    local each = JSON.each(function(e)
        local it = item_of(e)
        any = true
        if it then items[#items + 1] = it end
    end)
    self:job({ path = "/api/states", list = function(piece)
        tail = (tail .. piece):sub(-9)
        return each(piece)
    end, done = function(ok, why)
        table.sort(items, function(a, b) return a.id < b.id end)
        -- (a page of something else's holds no thing at all, and one that was cut off has no end)
        ok = ok and any and tail:find("%]%s*$") ~= nil
        if not ok or not self.line then return done(ok and items, why) end
        self.asks_rooms = { items = items, done = done, till = self.now + 4000 }
    end })
end

-- What was found, once the line has said which rooms it is in, some at a time, or can't.
local SOME = 12
function Src:ask_rooms()
    local a = self.asks_rooms
    if not (self.line and self.line.up) then
        if self.now < a.till and not (self.line and self.line.over) then return end
        self.asks_rooms = nil
        return a.done(a.items)
    end
    self.asks_rooms = nil
    local from, ids = a.from or 1, {}
    for i = from, math.min(from + SOME - 1, #a.items) do ids[#ids + 1] = a.items[i].id end
    self.line:rooms(ids, function(rooms)
        for i = from, from + #ids - 1 do a.items[i].room = rooms and rooms[a.items[i].id] end
        a.from = from + SOME
        if not rooms or a.from > #a.items then return a.done(a.items) end
        self.asks_rooms = a
        if self.step then self.step() end
    end)
end

function Src:who(done)
    self.asks_who = { done = done, till = self.now + 8000 }
end

function Src:ask_who()
    local a, up = self.asks_who, self.line and self.line.up
    if not up and self.now < a.till and self.line and not self.line.over then return end
    self.asks_who = nil
    if not up then return a.done() end
    self.line:ask({ type = "auth/current_user" }, function(user) a.done(type(user) == "table" and user or nil) end)
end

function Src:picture(id, piece, done)
    for i = #self.jobs, 1, -1 do
        if self.jobs[i].raw then table.remove(self.jobs, i).done(nil, "another") end
    end
    if self.job_now and self.job_now.raw then self:over(self.job_now, nil, "another") end
    self:job({ path = "/api/media_player_proxy/" .. id, raw = piece, left = 256 * 1024, once = true, done = done })
end

-- The home itself answered: no other machine at its address, and no proxy in its place.
function Src:good()
    if self.tries > 0 or self.link == "lost" then
        self:again()
        if self.line then self.line.at = 0 end      -- (its own next try can be a minute off)
    end
    self.tries, self.no, self.link = 0, 0, "ok"
end

function Src:poll(id)
    local kind = KINDS[id:match("^[^.]+")]
    -- a request a lamp, and never more of them than leave the rest its turn
    self.due[id] = self.now + math.max(EVERY[kind], kind == "lamp" and self.lamps * 750 or 0)
    return { path = "/api/states/" .. id, poll = id, of = id, done = function(e, why)
        if why == "none" then self.gone(id) end
        local it = e and item_of(e)
        if kind == "sky" and not (it and it.look) and self.due[id] then self.due[id] = self.now + 20000 end    -- a home that starts
        if not it then return e and self.gone(id) end
        -- asked before the line opened, it is older than what the line has said since: a smoke
        -- alarm's "off" would end its warning
        if kind ~= "sky" and self.line and self.line.s and self.line.raw[id] then return end
        if kind == "sky" then
            local f = self.sky[id] or {}
            it.days, it.hours = f.days, f.hours
            self:job(self:forecast(id, "daily", it))
            self:job(self:forecast(id, "hourly", it))
        end
        self.heard(it)
    end }
end

function Src:forecast(id, type_, it)
    local j = post("/api/services/weather/get_forecasts?return_response", { entity_id = id, type = type_ })
    j.of = id
    j.done = function(got)
        local r = type(got) == "table" and type(got.service_response) == "table" and got.service_response[id]
        if type(r) ~= "table" then return end
        local f = self.sky[id] or {}
        self.sky[id] = f
        f[type_ == "daily" and "days" or "hours"] = forecast(r.forecast, type_ == "daily")
        it.days, it.hours = f.days, f.hours
        self.heard(it)
    end
    return j
end

function Src:start(j)
    local http, url, r, why = moybyte.http, self.address .. j.path
    if j.list or j.raw then
        r, why = http.stream(url, 16384, 0, self.secret)
    else
        r, why = http.request(url, j.method or "GET", j.body and "Content-Type: application/json" or "",
                              j.body or "", j.cap or 65536, self.secret)
    end
    if not r then
        j.unsent = true
        return self:over(j, nil, why, true)
    end
    self.job_now, self.r, self.job_t = j, r, self.now
end

-- What `j` came to: nil where its answer is no use, a `why` with it; `lost` where it is not the home's word.
function Src:over(j, got, why, lost)
    if self.r then self.r:close() end
    self.r, self.job_now, self.reads, self.bit = nil, nil, nil, nil
    if lost then
        self.tries = math.min(self.tries + 1, #AGAIN)
        self.wait = self.now + AGAIN[self.tries]
        if not (self.line and self.line.up) then
            self.link = why == "ABSENT" and "wifi" or why == "DENIED" and "out" or "lost"      -- ("out": let in at another address)
        end
        if j.of and self.due[j.of] then self.due[j.of] = self.wait end      -- (the weather's turn is ten minutes)
        if not j.once and not j.list then return end        -- a poll comes round again
        -- what a person asked for is told lost, and never sent again
    end
    if j.done then j.done(got, why, not lost) end
end

function Src:tick(ms)
    self.now = self.now + ms
    if self.line then self.line:tick(ms) end
    -- with no line, what stands is as good as the last answer
    if self.link == "ok" and self.r and self.now - self.job_t > DOUBT and not (self.line and self.line.up) then self.link = "lost" end
    for i = #self.jobs, 1, -1 do
        local j = self.jobs[i]
        if j.till and self.now > j.till then
            table.remove(self.jobs, i)
            j.done(nil, "lost")
        end
    end
    if self.asks_rooms then self:ask_rooms() end
    if self.asks_who then self:ask_who() end
    if self.r and not (self.reads or self.bit) then self:answer() end
    if not self.r then self:next() end      -- the beat that ends one asks the next
end

-- A look at the request that runs; one a call where a call has to be short.
local BITE = 512
function Src:answer()
    local j, r = self.job_now, self.r
    if self.bit and not self.reads then
        local bit, at = self.bit, self.bit_at
        self.reads = JSON.slowly(j.list, bit:sub(at, at + BITE - 1))
        self.bit_at = at + BITE
        if self.bit_at > #bit then self.bit = nil end
    end
    if self.reads then
        local through, got, why = self.reads()
        if through then self.reads = nil end
        if through and not j.list then return self:told(j, got, why) end
        return self.step()
    end
    local status, bad = r:state()          -- nil and an error's name, or nil while it runs
    if not status and bad then return self:over(j, nil, bad, true) end
    if not status then
        -- (a request waits up to 30 s for the console to join its network)
        if self.now - self.job_t > 35000 then self:over(j, nil, "no answer", true) end
        return
    end
    if status == 401 or status == 403 then
        -- one may be about this request alone: the line says whether the home lets it in, and with none a second in a row
        if status == 401 and not j.once and not (self.line and self.line.up) then
            self.no, self.wait = self.no + 1, self.now + AGAIN[1]
        end
        self:over(j, nil, "refused")
        if self.no > 1 then self:refused() end
        return
    end
    if j.list and status == 200 then
        for _ = 1, 8 do
            local piece, cut = r:read()
            if not piece and cut then return self:over(j, nil, cut, true) end
            if piece and #piece > 0 then
                if self.step then
                    self.bit, self.bit_at = piece, 1
                    return self.step()
                end
                j.list(piece)
            elseif r:ended() then
                return self:over(j, true)
            else
                return
            end
        end
        return
    end
    if status ~= 200 then
        local said = j.poll and status == 404 and JSON.read(r:body())
        if type(said) == "table" and said.message then      -- the home's own word for a thing it hasn't
            self:good()
            return self:over(j, nil, "none")
        end
        return self:over(j, nil, "answered " .. status, j.poll ~= nil or status > 500)
    end
    if j.raw then
        if not j.raw() then return end
        local piece, cut = r:read()
        if not piece and cut then return self:over(j, nil, cut, true) end
        if piece and #piece > 0 then
            j.left = j.left - #piece
            if j.left < 0 then return self:over(j, nil, "too large") end
            j.raw(piece)
        elseif r:ended() then
            self:over(j, true)
        end
        return
    end
    local body = r:body()
    if self.step then
        self.reads = JSON.slowly(JSON.read, body)
        return self.step()
    end
    self:told(j, JSON.read(body))
end

function Src:told(j, got, why)
    if j.poll then
        if type(got) ~= "table" or got.entity_id ~= j.poll then return self:over(j, nil, why or "not the home", true) end
        self:good()
    end
    if j.hand and got == nil then got = true end        -- (taken, whatever was said with it)
    self:over(j, got, why)
end

function Src:next()
    if self.link == "refused" or self.now < self.wait then return end
    local j = table.remove(self.jobs, 1)
    if not j then
        local line = self.line
        if line and line.step and line.s and not line.up then return end    -- it is about to say it all
        local soon = self.now + 1
        for _, id in ipairs(self.ids) do
            local told = self.line and self.line.up and self.line.raw[id] and KINDS[id:match("^[^.]+")] ~= "sky"
            if not told and self.due[id] < soon then j, soon = id, self.due[id] end
        end
        j = j and self:poll(j)
    end
    if j then self:start(j) end
end

-- THE SERVICE. The app's one line to the home, and who tells of what calls somebody: watch.lua says what goes
-- between it and the window. A ring, smoke, gas, water and an alarm that went off are the window's to
-- show, where one has their page on a lit screen in time; else they are a notification. In doubt a
-- person is told twice, never not at all. An extra notice, never a detector's stand-in.
--
-- The console cuts a long call off where it is and suspends a service that makes them: each does one
-- thing, and what must not be lost stands somewhere the beat finds it.

local BEAT, SOON, LATE = 1000, 40, 1500 -- ms: its step; a look at a request's answer; how long a window has
local HANDS = 4                         -- seconds

-- What calls somebody.
local bells
local known, fresh, rings, ring_n = {}, {}, {}, 0       -- of a warning "told" or "seen"; those not told yet; rings not told yet
local chosen, src = {}, nil             -- what the person chose, by its id
local rows, warns

local function name(it) return chosen[it.id] and chosen[it.id].name or it.name or it.id end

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
    raise = function(told, it)
        if told then return end
        fresh[it.id] = it
        light()
        tells()
    end,
})
bells = Bells({ clock = moybyte.clock, ring = function(it)
    local key
    for k, r in pairs(rings) do if r.id == it.id then key = k end end
    local waits = key ~= nil            -- (its last ring still waits to be: a button that bounces has one timer)
    if not waits then
        ring_n = ring_n + 1
        key = "ring" .. ring_n
        rings[key] = it
    end
    local looks = rows.window == "open"
    rows.put({ kind = "ring", id = it.id, key = key, name = it.name, told = not looks })
    light()
    if waits then return end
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
    local c = chosen[it.id]
    if c and c.kind ~= it.kind then it = gone(c.id, c.kind, c.name) end        -- (a leak sensor that is a plain switch now)
    if it.kind == "bell" then return bells.heard(it) end
    local w = warning(it)
    if w then
        warns.heard(w)
    end
    rows.put(it)
end

-- The line: to all that was chosen while a window is there, else to what calls somebody.
local all, call = {}, {}
local opening, began = nil, 0           -- the take under way, and the beat it began at
local seeker, sought = nil, 0           -- Setup's own look at the address typed there, and the beat it was last asked at
local waits, renewed, signed, beats = {}, nil, false, 0
local house, housed, stands, said = Housing(), false, nil, nil
local more, soon

local function link(is)
    if src and src.link == "lost" and src.line and src.line:begun() then return end      -- (said to be lost after that, all it told now would go)
    is = is or not src and "start" or signed and (let_in() == OUT or let_in() == ENDED) and "out"
        or signed and src.link == "refused" and "lost" or src.link
    local up = src ~= nil and src.line ~= nil and src.line.up
    if said == is .. tostring(up) then return end
    said = is .. tostring(up)
    if not up then bells.lost() end
    if is ~= "ok" and is ~= "start" then        -- what stood is not known to stand
        rows.forget(function(it) return it.kind == "house" or warns.known[it.id] ~= nil end)
    end
    rows.put({ kind = "link", id = "link", is = is, up = up })
end
local function wanted() return rows.window and all or call end
local function let_go()
    if src then src:close() end
    bells.lost()
    src, warns.on = nil, {}             -- the next line says again what stands
end
local ask
local function take()
    let_go()
    local this = {}
    moybyte.after(1, function()
        if opening ~= this then return end
        all, call, chosen = {}, {}, {}
        for _, it in ipairs(chosen_things() or {}) do
            if not it.off then
                all[#all + 1], chosen[it.id] = it.id, it
                if calls(it.id, it.kind) then call[#call + 1] = it.id end
            end
        end
        moybyte.after(1, function()
            if opening ~= this then return end
            local address, talker = prefs.get("address"), prefs.get("talker")
            signed = let_in() ~= OUT
            local let = type(address) == "string" and (signed or moybyte.secret_has("home"))
            if let and #wanted() > 0 then
                renewed = signed and (renewed or Renewals()) or nil
                src = HomeAssistant({ address = address, secret = "home", all = wanted(), heard = heard, gone = function(id)
                    local c = chosen[id]
                    if c then heard(gone(id, c.kind, c.name)) end
                end, step = more, news = more,
                                      talker = type(talker) == "string" and talker or nil })
                src:watch(wanted())
                link()
            else
                link(let and "ok" or "out")
            end
            local held = waits
            opening, waits = nil, {}
            for _, a in ipairs(held) do ask(table.unpack(a, 1, a.n)) end
        end)
    end)
    opening, began = this, beats        -- (last: with no timer under it nothing would open)
end

local function sought_all()             -- Setup's own is done with
    local old = seeker
    seeker = nil
    if old then old:close() end
end
-- The home at `address`, asked for Setup; nil the one shown.
local function home_at(address, anew)
    if not address then return src end
    if anew or seeker and seeker.address ~= address then sought_all() end
    seeker = seeker or HomeAssistant({ address = address, secret = "home", step = more, news = more })
    sought = beats
    return seeker
end

-- What a hand asked while this service stood still (the console pauses one that was busy too long) is not done late.
local function late(at) return at and math.abs(moybyte.clock() - at) > HANDS end
-- What the window asks for: each call of the source, its answer in rows.
local parts = {}                        -- what is left of long answers, a part each time the window read the last
local window_n = 0                      -- which window asks: one that went is answered no more
local ASKS = {
    act = function(done, id, verb, v, at) if late(at) or not src:act(id, verb, v, done) then done(nil, "none") end end,
    guard = function(done, id, verb, code, at)          -- (chosen, or not touched)
        if late(at) or not chosen[id] or not src:guard(id, verb, code, done) then done(nil, "no answer") end
    end,
    say = function(done, text, lang) src:say(text, done, lang) end,
    who = function(done, address) home_at(address):who(function(user)
        done(user and { is_admin = user.is_admin, is_owner = user.is_owner } or nil)
    end) end,
    look = function(done, address, put)
        home_at(address, true):look(function(items, why)
            if not items then return done(nil, why) end
            parts[#parts + 1] = function()
                put(table.move(items, 1, 12, 1, {}))
                items = table.move(items, 13, #items, 1, {})
                if #items == 0 then
                    table.remove(parts, 1)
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
    local asker = window_n
    local function done(ok, why) if asker == window_n then rows.put({ kind = "did", n = n, ok = ok, why = why }) end end
    local a, b, c, d = ...
    if not ASKS[verb] or not src and not ((verb == "look" or verb == "who") and a) then return done(nil, "lost") end
    if verb == "look" or verb == "picture" then
        b = function(data) if asker == window_n then rows.put({ kind = "part", n = n, data = data }) end end
    end
    ASKS[verb](done, a, b, c, d)
    soon()
end

-- The next look at what came: one small thing after another, for BRIEF at most and the last one's end. A
-- call is timed by the clock, and on some consoles the radio's work comes in between.
local BRIEF = 0.005                     -- seconds
local looks, asked_on = false, false
function more()
    asked_on = true
    if looks then return end
    moybyte.after(1, function()
        looks = false
        local from = os.clock()
        repeat
            asked_on = false
            if src then src:go_on() end
            if seeker then seeker:go_on() end
        until not asked_on or os.clock() - from > BRIEF
        if src then link() end
    end)
    looks = true
end
-- While an answer is under way it is looked for sooner than on the beat.
local early, sooner = 0, false          -- `early`: what the beat's own look has had of its time
local function busy() return parts[1] or src and src:busy() or seeker and seeker:busy() end
local function look(ms)
    if src then src:tick(ms) end
    if seeker then seeker:tick(ms) end
end
function soon()
    if sooner then return end
    moybyte.after(SOON, function()
        sooner = false
        if not parts[1] then
            early = early + SOON
            look(SOON)
        elseif rows.idle() then
            parts[1]()
        end
        if busy() then soon() end
    end)
    sooner = true
end

-- A recipe's timer is kept from its start to its end (asking.lua), and a window rings it. One that is still
-- kept a moment after its time has none to, and is told of here.
local alarm = nil
local function timer()
    if alarm then moybyte.cancel(alarm) end
    alarm = nil
    local kept = prefs.get("timer")
    local at = type(kept) == "table" and math.tointeger(kept.at) or nil
    if not at then return end
    if rows.window then at = at + 3 end
    local late = moybyte.clock() - at
    if late < 0 then
        alarm = moybyte.at(at, timer)
        return
    end
    prefs.clear("timer")
    if late < 3600 then moybyte.notify("Time's up", tostring(kept.what or "")) end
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
    if opening and beats - began > 3 then take() end       -- (one whose call was cut off opens nothing)
    if housed then house.tell(true) end
    local is = housed and house.is() or ""
    if is ~= stands then
        stands = is
        rows.put({ kind = "house", id = "house", is = is })
    end
    if rows.window or housed or opening or alarm or src and #call > 0 then
        alone = 0
    else                                -- nobody looks and nothing calls anybody: there is nothing to stay for
        alone = alone + 1
        if alone > 5 then return moybyte.exit() end
    end
    if seeker and beats - sought > 30 and not seeker:busy() then sought_all() end
    look(math.max(0, BEAT - early))
    early = 0
    if busy() then soon() end
    if not src then                     -- (let in since, or allowed to by now)
        if not opening and beats % 5 == 0 and #wanted() > 0 and (let_in() ~= OUT or moybyte.secret_has("home")) then take() end
        return
    end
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
        if new then
            window_n, waits = window_n + 1, {}
            rows.opens(true)
        end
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
        take = function()
            sought_all()
            take()
        end,
        ["do"] = function(...) ask(...) end,
        seen = function(keys) for _, k in ipairs(keys) do fresh[k], rings[k] = nil, nil end end,
        read = function(keys)
            for _, k in ipairs(keys) do fresh[k] = nil end
            warns.seen(keys)
        end,
        housed = offer,
        timer = timer,
    }
    moybyte.on("tell", function(_, what, ...) HEARS[what](...) end)
    offer()
    moybyte.after(1, timer)
    moybyte.every(BEAT, beat)
    take()
end
