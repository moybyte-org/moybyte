-- This console as a device in the home (moybyte.house): a speaker, a screen, a place for a message.
-- The person switches it on behind the gear and adds the console in Home Assistant once, on the
-- console's own page. From then on the service holds it, and does what the home wants.
--
--   Housing()      nil where the console can't be one
--   h.open(on)     offers the console, or takes it back
--   h.on(fn)       fn() whenever the home wants something, until it is taken back
--   h.is()         moybyte.house.state()'s word
--   h.wish()       does the next thing the home wants: whether there was one
--   h.tell(beat)   says what changed here; `beat` where it is the service's, one a second

function Housing()
    local house, media = moybyte.house, moybyte.media
    if not house then return nil end
    local H, told, loud, stamp, play = {}, nil, nil, nil, "idle"
    -- A home that says something again and again would push a ring and a warning off the console's list:
    -- one is shown in APART beats, and of those that came meanwhile the last.
    local APART, wait, last = 5, 0, nil
    local function say(w)
        last = w or last
        if not last or wait > 0 then return end
        w, wait, last = last, APART, nil
        local title, text = w.title or "", w.text or ""         -- a popup shows the first line alone: all of it there
        moybyte.notify(title ~= "" and text ~= "" and title .. ": " .. text or title .. text, text)
    end
    local DO = {
        play = function(w) if w.announce then media.announce(w.url) else media.play(w.url) end end,
        pause = function() media.pause() end,
        resume = function() media.resume() end,
        stop = function() media.stop() end,
        volume = function(w)
            loud = nil
            media.volume(w.to)
        end,
        mute = function(w)
            if w.on and not loud then
                loud = media.volume()
                media.volume(0)
            elseif not w.on and loud then
                media.volume(loud)
                loud = nil
            end
        end,
        screen = function(w) moybyte.screen_light(w.on, w.level and math.max(w.level, 1)) end,
        message = say,
    }
    function H.open(on)
        told, stamp = nil, nil
        if not on then return house.close() end
        return house.open(media ~= nil, moybyte.screen_light() ~= nil, true)
    end
    function H.on(fn) return house.on(fn) end
    function H.is() return house.state() or "closed" end
    function H.wish()
        local w = house.read()
        if not w then return false end
        if DO[w.want] then DO[w.want](w) end
        H.tell()
        return true
    end
    function H.tell(beat)
        if beat then
            wait = math.max(0, wait - 1)
            say()
        end
        local level = moybyte.screen_light() or 0
        local volume = 0
        if media then
            volume = media.volume() or 0
            local at = media.stamp()
            if at ~= stamp then
                local now = media.now()
                stamp, play = at, now and (now.paused and "paused" or now.state == "playing" and "playing") or "idle"
            end
        end
        if loud and volume > 0 then loud = nil end          -- turned up here meanwhile
        local is = table.concat({ play, loud or volume, tostring(loud ~= nil), level }, " ")
        if is == told then return end
        if house.set(play, loud or volume, loud and 1 or 0, level > 0 and 1 or 0, level > 0 and level or nil) then told = is end
    end
    return H
end
