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
--                          done(true), or done(nil, why); the code goes with it and is kept nowhere
--   src:say(text, done, lang)  a sentence to `src.talker`, the item the person
--                          chose at the setup: done(answer), or done(nil, why);
--                          `lang` its language, the home's own where none is said
--   src:examples()         sentences it surely answers, whatever the home has,
--                          for somebody to tap, and their language
--   src:who(done)          whom the home takes this screen for, { name, is_admin, is_owner }: done(it), or
--                          done() where the home can't say
--   src:picture(id, piece, done)  its picture's bytes: piece(bytes) for each part as it comes, not before
--                          piece() says that the last was taken; the one asked for before is dropped
--   src.link               "start", "ok", "lost" or, the console itself on no network, "wifi" (it tries again by itself)
--                          or "refused" (it does not: the home won't let it in)
--   src.heard(item)        called with each item that came, whole
--
-- The home tells by its line (line.lua) where it has one, and is asked by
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

local function number(v)
    return type(v) == "number" and v or tonumber(v)
end

local function forecast(rows, day)
    local out = {}
    for i, r in ipairs(type(rows) == "table" and rows or {}) do
        out[i] = { at = r.datetime, look = r.condition, rain = number(r.precipitation_probability) }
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
    local id, a = e.entity_id, type(e.attributes) == "table" and e.attributes or {}
    if type(id) ~= "string" then return nil end
    local kind = KINDS[id:match("^[^.]+")]
    if kind == "temp" then kind = MEASURES[a.device_class] end
    local domain = id:match("^[^.]+")
    if domain == "binary_sensor" and a.device_class == nil then kind = "bell" end
    if domain == "event" and a.device_class and not RINGS[a.device_class] then return nil end
    if not kind or domain == "cover" and not DOORS[a.device_class] or kind == "warns" and not WARNS[a.device_class] then return nil end
    local it = { id = id, kind = kind, name = a.friendly_name or id }
    local there = e.state ~= "unavailable" and e.state ~= "unknown"
    if kind == "temp" or kind == "damp" then
        it.there = there
        it.value, it.unit = there and number(e.state) or nil, a.unit_of_measurement
    elseif kind == "sky" then
        it.look, it.value, it.unit = there and e.state or nil, number(a.temperature), a.temperature_unit
    elseif kind == "player" then
        it.there = there
        it.on = e.state == "playing"
        it.title, it.artist = a.media_title, a.media_artist
        it.volume = number(a.volume_level) and math.floor(a.volume_level * 100 + 0.5)
        it.picks, it.group = a.source_list or {}, a.group_members or { id }
        it.picture = a.entity_picture ~= nil or it.title ~= nil
    end
    if kind == "guard" then
        it.there, it.is, it.can = there, e.state, math.tointeger(number(a.supported_features) or 0) or 0
        it.of = domain == "lock" and "lock" or domain == "cover" and DOORS[a.device_class] or "alarm"
        local form = type(a.code_format) == "string" and a.code_format      -- a lock's is a pattern
        it.code = form and ((form == "number" or not form:gsub("\\d", ""):find("%a")) and "digits" or "text") or nil
        it.arms = a.code_arm_required ~= false
    end
    if kind == "bell" then
        it.there, it.of = there, domain == "event" and (RINGS[a.device_class] or "Button") or "Signal"
        if domain == "event" then
            it.at, it.silent = e.state, a.device_class == "doorbell" and a.event_type ~= nil and a.event_type ~= "ring"
        else
            it.on = e.state == "on"
        end
    end
    if kind == "warns" then it.there, it.on, it.of = there, e.state == "on", WARNS[a.device_class] end
    if kind == "lamp" then
        local modes = {}
        for _, m in ipairs(type(a.supported_color_modes) == "table" and a.supported_color_modes or {}) do modes[m] = true end
        it.there, it.on = there, e.state == "on"
        it.dims = next(modes) ~= nil and not modes.onoff
        it.level = it.on and (it.dims and number(a.brightness) and math.max(1, math.floor(a.brightness / 2.55 + 0.5)) or 100) or nil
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
-- token is kept under, moybyte.sign_in and moybyte.secret_set), heard.
function HomeAssistant(o)
    local self
    self = setmetatable({ address = o.address, secret = o.secret, talker = o.talker, heard = o.heard or function() end,
                          step = o.step, lamps = 0,
                          link = "start", now = 0, due = {}, ids = {}, jobs = {}, sky = {}, tries = 0,
                          wait = 0 }, Src)
    self.all = o.all or {}
    if moybyte.socket then
        self.line = HomeLine({ address = o.address, secret = o.secret, step = o.step, news = o.news, heard = function(e)
            local it = item_of(e)
            if it and it.kind ~= "sky" then return self.heard(it) end
            if it and self.told ~= it.id .. tostring(it.look) .. tostring(it.value) then    -- the weather comes with
                self.told = it.id .. tostring(it.look) .. tostring(it.value)                -- its days, by request
                if self.due[it.id] then self.due[it.id] = 0 end
            end
        end, moved = function(is)
            if is == "refused" then self:refused() end
            if is == "up" then self.link, self.tries, self.wait = "ok", 0, 0 else self:again() end
        end })
        self.line:open(self.all)
    end
    return self
end
-- What it holds open goes; it is asked nothing after that.
function Src:close()
    if self.line then self.line:close() end
    if self.r then self.r:close() end
    self.line, self.r = nil, nil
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
    if self.line then self.line:talk() end
end
function Src:busy() return self.r ~= nil or #self.jobs > 0 or self.asks_rooms ~= nil or self.asks_who ~= nil end

function Src:job(j, first)
    if self.link == "refused" then return j.done and j.done(nil, "refused") end
    table.insert(self.jobs, first and 1 or #self.jobs + 1, j)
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
    if self.line and self.line.up then
        self.line:ask({ type = "call_service", domain = "light", service = how[1], service_data = body }, told)
        return true
    end
    local j = post("/api/services/light/" .. how[1], body)
    j.once, j.done = true, told
    self:job(j, true)               -- a hand is waiting
    return true
end

function Src:act(id, verb, v, done)
    done = done or function() end
    if type(id) == "table" then return self:light(id, verb, v, done) end
    local how = VERBS[verb]
    if not how or KINDS[id:match("^[^.]+")] ~= "player" then return false end
    local body = { entity_id = id }
    if how[2] then body[how[2]] = how[3] and how[3](v) or v end
    if self.line and self.line.up then      -- what it changed comes by itself
        self.line:ask({ type = "call_service", domain = "media_player", service = how[1], service_data = body }, function(got, why)
            done(got and true or nil, why)
        end)
        return true
    end
    local j = post("/api/services/media_player/" .. how[1], body)
    j.once, j.done = true, function(changed, why)
        done(changed and true or nil, why)
        for _, e in ipairs(changed or {}) do
            local it = item_of(e)
            if it then self.heard(it) end
        end
        for other in pairs(self.due) do         -- a group moves with it
            if KINDS[other:match("^[^.]+")] == "player" then self.due[other] = self.now + 700 end
        end
    end
    self:job(j)
    return true
end

function Src:guard(id, verb, code, done)
    local domain = type(id) == "string" and id:match("^[^.]+")
    local how = MOVE[domain or ""] and MOVE[domain][verb]
    if not how then return false end
    local body = { entity_id = id, code = code }
    local function told(got, why)
        if self.due[id] then self.due[id] = 0 end
        done(got and true or nil, why)
    end
    if self.line and self.line.up then
        self.line:ask({ type = "call_service", domain = domain, service = how, service_data = body }, told, nil, 40000)
        return true
    end
    local j = post("/api/services/" .. domain .. "/" .. how, body)
    j.once, j.guard, j.done = true, true, told
    self:job(j, true)
    return true
end

-- The built-in agent knows sentences and these two need nothing of the home;
-- any other is a language model, which can talk with no device in its reach.
-- What form an answer in steps should have is said with the question (steps.lua): the conversation
-- API takes no other instruction, and to the built-in agent it would be part of the sentence.
-- "What's the weather?" is not among them: Assist sees no weather until the
-- person exposes it.
local BUILT_IN = "conversation.home_assistant"
function Examples(talker)
    if talker == BUILT_IN then return { "What time is it?", "What's the date?" }, "en" end
    return { "A recipe for pancakes", "A story about a bear", "Why is the sky blue?" }, "en"
end
function Src:examples() return Examples(self.talker) end

function Src:say(text, done, lang)
    if not self.talker then return done(nil, "nobody") end
    local j = post("/api/conversation/process",
                   { text = text .. (self.talker ~= BUILT_IN and STEPS.FORM or ""), conversation_id = self.talk, agent_id = self.talker, language = lang })
    j.once, j.done = true, function(got, why)
        local r = got and got.response
        if not r then return done(nil, why) end
        self.talk = got.conversation_id
        local plain = r.speech and r.speech.plain
        done(plain and plain.speech or "", r.response_type)
    end
    self:job(j)
end

function Src:look(done)
    local items = {}
    self:job({ path = "/api/states", list = JSON.each(function(e)
        local it = item_of(e)
        if it then items[#items + 1] = it end
    end), done = function(ok, why)
        table.sort(items, function(a, b) return a.id < b.id end)
        if not ok or not self.line then return done(ok and items, why) end
        self.asks_rooms = { items = items, done = done, till = self.now + 4000 }
    end })
end

-- What was found, once the line has said which rooms it is in, or can't.
function Src:ask_rooms()
    local a = self.asks_rooms
    if not (self.line and self.line.up) then
        if self.now < a.till and not (self.line and self.line.over) then return end
        self.asks_rooms = nil
        return a.done(a.items)
    end
    self.asks_rooms = nil
    local ids = {}
    for i, it in ipairs(a.items) do ids[i] = it.id end
    self.line:rooms(ids, function(rooms)
        for _, it in ipairs(a.items) do it.room = rooms and rooms[it.id] end
        a.done(a.items)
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
    for i = #self.jobs, 1, -1 do if self.jobs[i].raw then table.remove(self.jobs, i) end end
    if self.job_now and self.job_now.raw then self:over(self.job_now, nil, "another") end
    self:job({ path = "/api/media_player_proxy/" .. id, raw = piece, left = 256 * 1024, once = true, done = done })
end

function Src:poll(id)
    local kind = KINDS[id:match("^[^.]+")]
    -- a request a lamp, and never more of them than leave the rest its turn
    self.due[id] = self.now + math.max(EVERY[kind], kind == "lamp" and self.lamps * 750 or 0)
    return { path = "/api/states/" .. id, done = function(e)
        local it = e and item_of(e)
        if kind == "sky" and not (it and it.look) and self.due[id] then self.due[id] = self.now + 20000 end    -- a home that starts
        if not it then return end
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
    j.done = function(got)
        local r = got and got.service_response and got.service_response[id]
        if not r then return end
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
    if not r then return self:over(j, nil, why, true) end
    self.job_now, self.r, self.job_t = j, r, self.now
end

-- What `j` came to: nil where its answer is no use, a `why` with it.
function Src:over(j, got, why, lost)
    if self.r then self.r:close() end
    self.r, self.job_now, self.reads, self.bit = nil, nil, nil, nil
    if lost then
        self.tries = math.min(self.tries + 1, #AGAIN)
        self.wait = self.now + AGAIN[self.tries]
        if not (self.line and self.line.up) then self.link = why == "ABSENT" and "wifi" or "lost" end
        if not j.once and not j.list then return end        -- a poll comes round again
        -- what a person asked for is told lost, and never sent again
    end
    if j.done then j.done(got, why) end
end

function Src:tick(ms)
    self.now = self.now + ms
    if self.line then self.line:tick(ms) end
    if self.asks_rooms then self:ask_rooms() end
    if self.asks_who then self:ask_who() end
    if self.r and not (self.reads or self.bit) then self:answer() end
    if not self.r then self:next() end      -- the beat that ends one asks the next
end

-- A look at the request that runs; one a call where a call has to be short.
local BITE = 2048
function Src:answer()
    local j, r = self.job_now, self.r
    if self.reads then
        local through, got, why = self.reads()
        if through then return self:over(j, got, why) end
        return self.step()
    end
    if self.bit then
        local bit = self.bit
        self.bit = #bit > BITE and bit:sub(BITE + 1) or nil
        j.list(bit:sub(1, BITE))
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
        self:over(j, nil, "refused")
        if status == 401 and not j.guard then self:refused() end
        return
    end
    if self.tries > 0 then self:again() end
    self.tries, self.link = 0, "ok"
    if j.list and status == 200 then
        for _ = 1, 8 do
            local piece, cut = r:read()
            if not piece and cut then return self:over(j, nil, cut, true) end
            if piece and #piece > 0 then
                if self.step then
                    self.bit = piece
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
    if status ~= 200 then return self:over(j, nil, "answered " .. status) end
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
        self.reads = JSON.slowly(body)
        return self.step()
    end
    local got, why = JSON.read(body)
    return self:over(j, got, why)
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
